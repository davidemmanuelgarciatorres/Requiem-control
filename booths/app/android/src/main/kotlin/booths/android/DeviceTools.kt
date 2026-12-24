package booths.android

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.AlarmClock
import android.provider.CalendarContract
import booths.Action
import booths.BoothsClient
import java.text.Normalizer
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonPrimitive

class DeviceError(message: String) : Exception(message)

/** Acciones reales en el teléfono, siempre mediante las apps del sistema. El texto devuelto dice solo lo que se sabe seguro. */
object DeviceTools {
    val names = listOf("device_alarm", "device_timer", "device_calendar", "device_map", "device_open_url", "device_open_app", "device_share", "device_notify",
        "device_media_play", "device_media_control", "device_screen", "device_screen_confirm")

    /** Lo que se ofrece al servidor: sin el servicio de accesibilidad, usar apps ni se menciona. */
    fun offered(c: Context) = if (Hands.included(c)) names else names.filterNot { it.startsWith("device_screen") }

    /** Una acción se hace una sola vez, aunque la vean a la vez la app y el servicio que escucha. */
    private val claimed = mutableSetOf<String>()
    fun claim(id: String) = synchronized(claimed) { claimed.add(id) }

    /** De una en una y en orden: dos toques a la vez en la misma pantalla no acaban bien. */
    private val turn = Mutex()
    suspend fun carryOut(a: Context, c: BoothsClient, action: Action) {
        val (ok, detail) = try { true to turn.withLock { withContext(Dispatchers.Main) { run(a, action) } } } catch (e: CancellationException) { throw e } catch (e: Exception) { false to (e.message ?: "No se pudo.") }
        c.deviceResult(action.id, ok, detail)
    }

    /** `a`: la actividad si BOOTHS está en pantalla; si no, el servicio. */
    suspend fun run(a: Context, action: Action): String {
        fun text(k: String) = action.input[k]?.jsonPrimitive?.contentOrNull.orEmpty()
        fun int(k: String) = action.input[k]?.jsonPrimitive?.intOrNull ?: throw DeviceError("Falta el dato «$k».")
        fun flag(k: String) = action.input[k]?.jsonPrimitive?.booleanOrNull == true
        suspend fun start(i: Intent, missing: String) { if (a !is Activity && !action.tool.startsWith("device_alarm") && action.tool != "device_timer") Unlock.ensure(a); Apps.launch(a, i, missing) }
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
                val direct = Intent(Intent.ACTION_VIEW, Uri.parse(if (go) "google.navigation:q=$q" else "geo:0,0?q=$q"))
                try { start(direct, SIN_MAPAS) } catch (e: DeviceError) {
                    if (e.message != SIN_MAPAS) throw e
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
            "device_open_app" -> {
                val apps = Apps.installed(a)
                val label = pickApp(text("name"), apps.keys)
                start(a.packageManager.getLaunchIntentForPackage(apps.getValue(label)) ?: throw DeviceError("$label no se puede abrir."), "$label no se puede abrir.")
                "$label abierta. Solo eso: dentro no se ha hecho nada."
            }
            "device_media_play" -> Media.play(a, Store(a), text("query"), text("app"), flag("may_open"))
            "device_media_control" -> Media.control(a, text("action"))
            "device_screen" -> Hands.require(a).act(text("action"), text("app"), action.input["ref"]?.jsonPrimitive?.intOrNull, text("text"), flag("submit"))
            "device_screen_confirm" -> Hands.require(a).confirmed(int("ref"), text("label"))
            "device_share" -> {
                start(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text("text")), null), "No hay con qué compartir.")
                "Menú de compartir abierto. El usuario decide a quién."
            }
            "device_notify" -> if (Notices.show(a, Notices.GENERAL, action.id.hashCode(), text("title"), text("body"))) "Notificación mostrada."
                else throw DeviceError("Las notificaciones de BOOTHS están desactivadas en el teléfono.")
            else -> throw DeviceError("Esta versión de la app no sabe hacer eso.")
        }
    }

    private const val SIN_MAPAS = "No hay app de mapas."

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
