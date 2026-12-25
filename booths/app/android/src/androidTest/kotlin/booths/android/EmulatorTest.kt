package booths.android

import android.content.Context
import android.content.Intent
import android.os.PowerManager
import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.runner.lifecycle.ActivityLifecycleMonitorRegistry
import androidx.test.runner.lifecycle.Stage
import booths.BoothsClient
import booths.Sound
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import org.junit.Before
import org.junit.runner.RunWith
import org.vosk.Model
import org.vosk.Recognizer
import booths.Orders

private const val APP = "Música Prueba"
private const val PKG = "org.ejemplo.musica"

/** En un Android de verdad (emulador), con los permisos que daría el usuario. Lo lanza emulador.sh, que también enciende el servidor. */
@RunWith(AndroidJUnit4::class)
class EmulatorTest {
    private val inst = InstrumentationRegistry.getInstrumentation()
    private val app: Context = inst.targetContext
    private val store = Store(app)

    private fun <T> until(what: String, seconds: Int = 40, get: () -> T?): T {
        val end = SystemClock.elapsedRealtime() + seconds * 1000
        while (SystemClock.elapsedRealtime() < end) { get()?.let { return it }; Thread.sleep(200) }
        throw AssertionError("No llegó: $what")
    }
    private fun hands() = until("el servicio de accesibilidad") { Hands.active }
    private fun act(action: String, ref: Int? = null, text: String = "", submit: Boolean = false) = runBlocking { hands().act(action, if (action == "open") APP else "", ref, text, submit) }
    private fun ref(screen: String, label: String) = Regex("\\[(\\d+)] [^:]+: ${Regex.escape(label)}(\n|$)").find(screen)?.groupValues?.get(1)?.toInt() ?: throw AssertionError("No está «$label» en:\n$screen")
    private fun wav(name: String): ShortArray { val b = inst.context.assets.open(name).readBytes(); return ShortArray((b.size - 44) / 2) { (b[44 + it * 2].toInt() and 255 or (b[45 + it * 2].toInt() shl 8)).toShort() } }
    private fun model() { if (!WakeModel.ready(app)) runBlocking { WakeModel.download(app) { } } }

    @Before fun clean() { store.handsApps = emptySet() }

    @Test fun usa_una_app_de_principio_a_fin() {
        assertFailsWith<DeviceError> { act("open") } // sin marcarla, no
        store.handsApps = setOf(PKG)
        var s = act("open"); android.util.Log.i("prueba", s)
        act("type", ref(s, "Buscar"), "gatos", submit = true); s = act("read"); android.util.Log.i("prueba", s)
        s = act("tap", ref(s, "gatos 2"))
        assertTrue("Suena gatos 2" in s, s)
        val further = act("scroll_down"); assertTrue(further != s, further)
        s = act("scroll_up")
        val send = ref(s, "Enviar")
        assertTrue("device_screen_confirm" in assertFailsWith<DeviceError> { act("tap", send) }.message!!)
        act("read")
        assertTrue("Enviado" in runBlocking { hands().confirmed(send, "Enviar") })
        act("home")
        assertFailsWith<DeviceError> { act("read") } // la pantalla de inicio no está marcada
    }

    @Test fun pone_musica_sin_abrir_la_app() {
        val said = runBlocking { withContext(Dispatchers.Main) { Media.play(app, store, "Cielito lindo", APP, false) } }
        assertEquals("Suena «Cielito lindo» de Artista en $APP.", said)
        assertEquals(said, Media.control(app, "what"))
        Media.control(app, "pause"); until("la pausa") { if (Media.control(app, "what") == "No suena nada.") true else null }
        assertEquals("Suena «La bamba» de Artista en $APP.", runBlocking { withContext(Dispatchers.Main) { Media.play(app, store, "La bamba", "", false) } }) // recuerda la app
        Media.control(app, "pause")
        Hands.active?.view()?.let { assertTrue(it.packageName != PKG) }
    }

    @Test fun el_oido_distingue_el_nombre() {
        model()
        Model(WakeModel.dir(app).path).use { m -> Recognizer(m, Sound.RATE.toFloat(), Orders.GRAMMAR).use { r ->
            fun heard(name: String) = Ear(r).let { ear -> (List(10) { ShortArray(Sound.FRAME) } + wav(name).toList().chunked(Sound.FRAME) { it.toShortArray() } + List(15) { ShortArray(Sound.FRAME) }).filter { it.size == Sound.FRAME }.any(ear::feed) }
            assertTrue(heard("orden.wav")); assertFalse(heard("charla.wav"))
        } }
    }

    /** Lo que pidió el usuario, entero: pantalla apagada, app cerrada, «Booths, pon cierta canción en tal app». */
    @Test fun con_la_pantalla_apagada_oye_la_orden_y_pone_la_cancion() {
        model()
        val args = InstrumentationRegistry.getArguments()
        val url = "http://127.0.0.1:8765"
        val p = runBlocking { BoothsClient(url, null).pair(args.getString("codigo")!!, "Emulador", "America/Mexico_City") }
        store.session = Session(url, p.id, p.name, p.token); store.wake = true
        val frames = ArrayDeque(List(20) { ShortArray(Sound.FRAME) } + wav("orden.wav").toList().chunked(Sound.FRAME) { it.toShortArray() }.filter { it.size == Sound.FRAME })
        var next = SystemClock.elapsedRealtime(); var heard = 0L
        val real = WakeService.microphone
        val opened = java.util.concurrent.atomic.AtomicBoolean()
        WakeService.microphone = { real()?.also { it.release(); opened.set(true) }?.let { object : Mic { // el micrófono de verdad también se abre
            override fun frame(): ShortArray { next = maxOf(next + 100, SystemClock.elapsedRealtime()); SystemClock.sleep((next - SystemClock.elapsedRealtime()).coerceAtLeast(0)); return if (screenOff()) frames.removeFirstOrNull()?.also { heard = next } ?: ShortArray(Sound.FRAME) else ShortArray(Sound.FRAME) }
            override fun release() = Unit
        } } }
        try {
            // Como el usuario: abre BOOTHS, y luego lo deja.
            app.startActivity(Intent(app, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            until("el servicio") { app.getSystemService(android.app.NotificationManager::class.java).activeNotifications.firstOrNull { it.notification.extras.getString("android.title") == "BOOTHS está escuchando" } }
            until("el micrófono abierto") { opened.get().takeIf { it } }
            until("la pantalla apagada por emulador.sh", 90) { screenOff().takeIf { it } }
            val playing = until("la canción", 60) { runCatching { Media.control(app, "what") }.getOrNull()?.takeIf { APP in it } }
            android.util.Log.i("prueba", "$playing ${(SystemClock.elapsedRealtime() - heard) / 1000.0} s después de acabar la orden")
            assertTrue("cielito lindo" in playing.lowercase(), playing); assertTrue(screenOff())
        } finally { WakeService.microphone = real; store.wake = false; WakeService.stop(app); Media.control(app, "pause") }
    }

    /** Lo que hacen «booths parar» y «booths»: emulador.sh corta el servidor y abre Power; luego lo devuelve y abre la app. */
    @Test fun se_duerme_y_se_despierta_desde_termux() {
        model()
        val url = "http://127.0.0.1:8765"
        val p = runBlocking { BoothsClient(url, null).pair(InstrumentationRegistry.getArguments().getString("codigo")!!, "Emulador", "America/Mexico_City") }
        store.session = Session(url, p.id, p.name, p.token); store.wake = true; store.asleep = false
        val notes = app.getSystemService(android.app.NotificationManager::class.java)
        fun listening() = notes.activeNotifications.any { it.notification.extras.getString("android.title") == "BOOTHS está escuchando" }
        fun watching() = Hands.active?.serviceInfo?.eventTypes ?: -1
        fun open() = app.startActivity(Intent(app, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        try {
            open()
            until("la escucha") { listening().takeIf { it } }; hands(); until("la vista") { (watching() > 0).takeIf { it } }
            until("dormir", 60) { store.asleep.takeIf { it } }
            until("el micrófono cerrado") { listening().not().takeIf { it } }
            until("la vista cerrada") { (watching() == 0).takeIf { it } }
            assertTrue(Hands.enabled(app)) // el permiso se conserva
            assertFailsWith<DeviceError> { act("read") }
            open(); Thread.sleep(6_000)
            assertTrue(store.asleep); assertFalse(listening()) // abrirla con el servidor apagado no enciende nada
            until("despertar", 60) { store.asleep.not().takeIf { it } }
            until("la escucha de vuelta") { listening().takeIf { it } }; until("la vista de vuelta") { (watching() > 0).takeIf { it } }
        } finally { store.asleep = false; store.wake = false; WakeService.stop(app) }
    }

    /** Botón «Plática», pantalla apagada, alguien habla y BOOTHS contesta por el altavoz. Gemini es de mentira; lo demás, no. */
    @Test fun entra_en_una_platica_y_responde_sin_que_lo_llamen() {
        val url = "http://127.0.0.1:8766"
        val p = runBlocking { BoothsClient(url, null).pair(InstrumentationRegistry.getArguments().getString("codigo_platica")!!, "Emulador", "America/Mexico_City") }
        store.session = Session(url, p.id, p.name, p.token); store.wake = false
        val audio = app.getSystemService(android.media.AudioManager::class.java)
        fun speaking() = audio.activePlaybackConfigurations.any { it.audioAttributes.usage == android.media.AudioAttributes.USAGE_ASSISTANT }
        val phrase = wav("charla.wav").toList().chunked(Sound.FRAME) { it.toShortArray() }.take(25) // dos segundos y medio
        val frames = java.util.concurrent.ConcurrentLinkedQueue<ShortArray>()
        var next = SystemClock.elapsedRealtime()
        val real = WakeService.microphone
        val open = java.util.concurrent.atomic.AtomicBoolean()
        WakeService.microphone = { real()?.also { it.release(); open.set(true) }?.let { object : Mic {
            override fun frame(): ShortArray { next = maxOf(next + 100, SystemClock.elapsedRealtime()); SystemClock.sleep((next - SystemClock.elapsedRealtime()).coerceAtLeast(0)); return frames.poll() ?: ShortArray(Sound.FRAME) }
            override fun release() { open.set(false) }
        } } }
        try {
            app.startActivity(Intent(app, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            until("la app delante") { var up = false; inst.runOnMainSync { up = ActivityLifecycleMonitorRegistry.getInstance().getActivitiesInStage(Stage.RESUMED).isNotEmpty() }; up.takeIf { it } }
            WakeService.talk(app)
            until("el saludo en voz alta") { speaking().takeIf { it } }
            until("el micrófono abierto") { (open.get() && !speaking()).takeIf { it } }
            until("la pantalla apagada por emulador.sh", 90) { screenOff().takeIf { it } }
            frames += phrase
            val asked = SystemClock.elapsedRealtime() + phrase.size * 100
            until("su respuesta") { speaking().takeIf { it } }
            android.util.Log.i("prueba", "contesta ${(SystemClock.elapsedRealtime() - asked) / 1000.0} s después de callarse la gente")
            until("que termine") { (!speaking()).takeIf { it } }
            assertTrue(WakeService.talking.value); assertTrue(screenOff())
            WakeService.leave(app)
            until("la salida") { (!WakeService.talking.value).takeIf { it } }
            until("el micrófono cerrado") { (!open.get()).takeIf { it } }
        } finally { WakeService.microphone = real; WakeService.stop(app) }
    }
    private fun screenOff() = !app.getSystemService(PowerManager::class.java).isInteractive
}
