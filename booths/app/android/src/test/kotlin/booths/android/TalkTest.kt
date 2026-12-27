package booths.android

import android.app.Application
import android.app.NotificationManager
import android.content.Intent
import android.os.Looper
import androidx.test.core.app.ApplicationProvider
import booths.ApiException
import booths.BoothsClient
import booths.Sound
import java.io.File
import java.net.ServerSocket
import java.nio.file.Files
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.test.AfterTest
import kotlin.test.BeforeTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue
import kotlinx.coroutines.runBlocking
import org.junit.Assume.assumeTrue
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowAudioTrack
import org.robolectric.shadows.ShadowLog

/** Una plática entera: micrófono de mentira → app → servidor real → Gemini de mentira → altavoz. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [36])
class TalkTest {
    private val app: Application = ApplicationProvider.getApplicationContext()
    private val python = System.getenv("BOOTHS_PYTHON").orEmpty()
    private val data = Files.createTempDirectory("booths").toFile()
    private val port = ServerSocket(0).use { it.localPort }
    private val google = generateSequence { ServerSocket(0).use { it.localPort } }.first { p -> runCatching { ServerSocket(p + 1).close() }.isSuccess }
    private val started = mutableListOf<Process>()
    private val real = WakeService.microphone
    private val heard = AtomicInteger() // bytes que salieron por el altavoz
    private val speaker = ShadowAudioTrack.OnAudioDataWrittenListener { _, b, _ -> heard.addAndGet(b.size) }

    private fun python(vararg args: String): Process = ProcessBuilder(python, *args).redirectErrorStream(true)
        .also { it.environment() += mapOf("BOOTHS_DATA_DIR" to data.path, "BOOTHS_PORT" to "$port", "ANTHROPIC_API_KEY" to "", "GEMINI_API_KEY" to "prueba-de-mentira",
            "BOOTHS_GEMINI_LIVE_URL" to "ws://127.0.0.1:$google/live", "BOOTHS_GEMINI_BASE_URL" to "http://127.0.0.1:${google + 1}/v1beta/openai") }.start()

    private fun until(what: String, ok: () -> Boolean) {
        val end = System.currentTimeMillis() + 20_000
        while (!ok()) { assertTrue(System.currentTimeMillis() < end, "No llegó: $what"); shadowOf(Looper.getMainLooper()).idle(); Thread.sleep(20) }
    }
    private fun title() = shadowOf(app.getSystemService(NotificationManager::class.java)).allNotifications.lastOrNull()?.extras?.getString("android.title")

    @BeforeTest fun start() {
        assumeTrue(python.isNotEmpty())
        ShadowLog.stream = System.out
        FakeKeystore.install()
        shadowOf(app).grantPermissions(android.Manifest.permission.POST_NOTIFICATIONS, android.Manifest.permission.RECORD_AUDIO)
        started += python(File("../../server/tests/fake_live.py").canonicalPath, "$google"); started += python("-m", "booths.cli", "serve")
        started.forEach { p -> Thread { p.inputStream.readBytes() }.start() }
        val url = "http://127.0.0.1:$port"
        until("el servidor") { runCatching { runBlocking { BoothsClient(url, null).me() } }.exceptionOrNull().let { it is ApiException && it.unpaired } }
        val code = Regex(": ([A-Z0-9-]+)").find(python("-m", "booths.cli", "pair").inputStream.readBytes().decodeToString())!!.groupValues[1]
        val p = runBlocking { BoothsClient(url, null).pair(code, "Prueba", "America/Mexico_City") }
        Store(app).session = Session(url, p.id, p.name, p.token)
        ShadowAudioTrack.addAudioDataListener(speaker)
    }
    @AfterTest fun stop() {
        WakeService.microphone = real; ShadowAudioTrack.removeAudioDataListener(speaker)
        started.forEach { it.destroy(); it.waitFor(10, TimeUnit.SECONDS) }; data.deleteRecursively()
    }

    @Test fun `entra avisando, contesta a lo que oye y se va cuando se lo piden`() {
        val frames = AtomicInteger(); val talking = AtomicInteger()
        WakeService.microphone = { object : Mic {
            override fun frame(): ShortArray { Thread.sleep(20); frames.incrementAndGet(); return ShortArray(Sound.FRAME) { if (talking.get() > 0) (if (it % 2 == 0) 8000 else -8000) else 0 }.also { talking.updateAndGet { n -> maxOf(0, n - 1) } } }
            override fun release() = Unit
        } }
        WakeService.talk(app)
        val service = Robolectric.buildService(WakeService::class.java, shadowOf(app).nextStartedService).create().startCommand(0, 1)
        until("el saludo en voz alta") { heard.get() == 24_000 }
        assertTrue(WakeService.talking.value); assertEquals("BOOTHS está en la plática", title())
        until("el micrófono") { frames.get() > 20 }
        talking.set(10)
        until("su respuesta") { heard.get() == 24_000 + 48_000 }
        assertEquals("operativa", runBlocking { with(Store(app).session!!) { BoothsClient(url, token) }.diagnostics() }.first { it.name == "Pláticas en vivo" }.level)

        WakeService.leave(app)
        service.withIntent(shadowOf(app).nextStartedService).startCommand(0, 2)
        until("la salida") { !WakeService.talking.value }
        until("que el servicio se apague") { shadowOf(service.get()).isStoppedBySelf }
        val before = frames.get(); Thread.sleep(200); assertEquals(before, frames.get()) // el micrófono quedó cerrado
        service.destroy()
    }

    @Test fun `sin permiso o sin emparejar no entra`() {
        shadowOf(app).denyPermissions(android.Manifest.permission.RECORD_AUDIO)
        WakeService.talk(app); assertEquals(null, shadowOf(app).nextStartedService)
        shadowOf(app).grantPermissions(android.Manifest.permission.RECORD_AUDIO)
        Store(app).session = null
        assertFalse(WakeService.canTalk(app)); WakeService.leave(app); assertEquals(null, shadowOf(app).nextStartedService as Intent?)
    }
}
