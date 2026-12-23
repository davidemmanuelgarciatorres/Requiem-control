package booths.android

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.provider.AlarmClock
import android.provider.CalendarContract
import booths.Action
import java.text.Normalizer
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonPrimitive

class DeviceError(message: String) : Exception(message)

/** Acciones reales en el teléfono, siempre mediante las apps del sistema. El texto devuelto dice solo lo que se sabe seguro. */
object DeviceTools {
    val names = listOf("device_alarm", "device_timer", "device_calendar", "device_map", "device_open_url", "device_open_app", "device_share", "device_notify")

    fun run(a: Activity, action: Action): String {
        fun text(k: String) = action.input[k]?.jsonPrimitive?.contentOrNull.orEmpty()
        fun int(k: String) = action.input[k]?.jsonPrimitive?.intOrNull ?: throw DeviceError("Falta el dato «$k».")
        fun start(i: Intent, missing: String) = try { a.startActivity(i) } catch (_: ActivityNotFoundException) { throw DeviceError(missing) }
        return when (action.tool) {
            "device_alarm" -> {
                start(Intent(AlarmClock.ACTION_SET_ALARM).putExtra(AlarmClock.EXTRA_HOUR, int("hour")).putExtra(AlarmClock.EXTRA_MINUTES, int("minute"))
                    .putExtra(AlarmClock.EXTRA_MESSAGE, text("label")).putExtra(AlarmClock.EXTRA_SKIP_UI, true), "No hay ninguna app de reloj que acepte alarmas.")
                "Alarma pedida a la app de reloj para las %02d:%02d.".format(int("hour"), int("minute"))
            }
            "device_timer" -> {
                start(Intent(AlarmClock.ACTION_SET_TIMER).putExtra(AlarmClock.EXTRA_LENGTH, int("seconds")).putExtra(AlarmClock.EXTRA_MESSAGE, text("label"))
                    .putExtra(AlarmClock.EXTRA_SKIP_UI, true), "No hay ninguna app de reloj que acepte temporizadores.")
                "Temporizador pedido a la app de reloj."
            }
            "device_calendar" -> {
                val i = Intent(Intent.ACTION_INSERT, CalendarContract.Events.CONTENT_URI).putExtra(CalendarContract.Events.TITLE, text("title"))
                    .putExtra(CalendarContract.Events.EVENT_LOCATION, text("location")).putExtra(CalendarContract.Events.DESCRIPTION, text("notes"))
                    .putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, millis(text("start")))
                if (text("end").isNotEmpty()) i.putExtra(CalendarContract.EXTRA_EVENT_END_TIME, millis(text("end")))
                start(i, "No hay app de calendario.")
                "Calendario abierto con el evento relleno. Falta que el usuario pulse Guardar."
            }
            "device_map" -> {
                val q = Uri.encode(text("query"))
                val go = action.input["navigate"]?.jsonPrimitive?.booleanOrNull == true
                try { a.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(if (go) "google.navigation:q=$q" else "geo:0,0?q=$q"))) } catch (_: ActivityNotFoundException) {
                    start(Intent(Intent.ACTION_VIEW, Uri.parse(if (go) "https://www.google.com/maps/dir/?api=1&destination=$q" else "https://www.google.com/maps/search/?api=1&query=$q")), "No hay app de mapas ni navegador.")
                }
                "Mapa abierto."
            }
            "device_open_url" -> {
                val uri = Uri.parse(text("url"))
                if (uri.scheme?.lowercase() !in setOf("http", "https")) throw DeviceError("Solo abro direcciones web.")
                start(Intent(Intent.ACTION_VIEW, uri).addCategory(Intent.CATEGORY_BROWSABLE), "No hay navegador.")
                "Enlace abierto."
            }
            "device_open_app" -> openApp(a, text("name"))
            "device_share" -> {
                start(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text("text")), null), "No hay con qué compartir.")
                "Menú de compartir abierto. El usuario decide a quién."
            }
            "device_notify" -> if (Notices.show(a, Notices.GENERAL, action.id.hashCode(), text("title"), text("body"))) "Notificación mostrada."
                else throw DeviceError("Las notificaciones de BOOTHS están desactivadas en el teléfono.")
            else -> throw DeviceError("Esta versión de la app no sabe hacer eso.")
        }
    }

    private fun openApp(a: Activity, name: String): String {
        val pm = a.packageManager
        val apps = pm.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0).associateBy({ it.loadLabel(pm).toString() }, { it.activityInfo.packageName })
        val label = pickApp(name, apps.keys)
        a.startActivity(pm.getLaunchIntentForPackage(apps.getValue(label)) ?: throw DeviceError("$label no se puede abrir."))
        return "$label abierta."
    }

    fun pickApp(name: String, labels: Collection<String>): String {
        fun norm(s: String) = Normalizer.normalize(s, Normalizer.Form.NFD).replace(Regex("\\p{M}+"), "").lowercase().trim()
        val n = norm(name)
        if (n.isEmpty()) throw DeviceError("Falta el nombre de la app.")
        labels.firstOrNull { norm(it) == n }?.let { return it }
        val near = labels.filter { n in norm(it) }
        return when (near.size) {
            1 -> near.single()
            0 -> throw DeviceError("No encuentro ninguna app llamada «$name».")
            else -> throw DeviceError("Hay varias: ${near.sorted().take(6).joinToString()}. ¿Cuál?")
        }
    }

    fun millis(iso: String, zone: ZoneId = ZoneId.systemDefault()): Long = runCatching { OffsetDateTime.parse(iso).toInstant() }
        .recoverCatching { LocalDateTime.parse(iso.replace(' ', 'T')).atZone(zone).toInstant() }
        .getOrElse { throw DeviceError("No entiendo la fecha «$iso».") }.toEpochMilli()
}
