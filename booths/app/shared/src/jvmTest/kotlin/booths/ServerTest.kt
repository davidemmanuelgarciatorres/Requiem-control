package booths

import java.io.File
import java.net.ServerSocket
import java.nio.file.Files
import java.util.concurrent.TimeUnit
import kotlin.test.AfterTest
import kotlin.test.BeforeTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertIs
import kotlin.test.assertTrue
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.JsonPrimitive
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable

/** Contra el servidor de verdad. Necesita BOOTHS_PYTHON con el servidor instalado; si no, se marca como omitida. */
@EnabledIfEnvironmentVariable(named = "BOOTHS_PYTHON", matches = ".+")
class ServerTest {
    private val python = System.getenv("BOOTHS_PYTHON").orEmpty()
    private val data: File = Files.createTempDirectory("booths").toFile()
    private val port = ServerSocket(0).use { it.localPort }
    private lateinit var server: Process

    private fun booths(vararg args: String): Process = ProcessBuilder(python, "-m", "booths.cli", *args).redirectErrorStream(true)
        .also { it.environment() += mapOf("BOOTHS_DATA_DIR" to data.path, "BOOTHS_PORT" to "$port", "ANTHROPIC_API_KEY" to "") }.start()

    @BeforeTest fun start() { server = booths("serve"); Thread { server.inputStream.readBytes() }.start() }
    @AfterTest fun stop() { server.destroy(); server.waitFor(10, TimeUnit.SECONDS); data.deleteRecursively() }

    @Test fun `el cliente habla con el servidor real`() = runBlocking { withTimeout(60_000) {
        val base = "http://127.0.0.1:$port"
        assertEquals(0, assertFailsWith<ApiException> { BoothsClient("http://127.0.0.1:1", null).me() }.status)
        while (true) try { BoothsClient(base, null).me() } catch (e: ApiException) { if (e.unpaired) break; delay(150) }

        val code = Regex(": ([A-Z0-9-]+)").find(booths("pair").inputStream.readBytes().decodeToString())!!.groupValues[1]
        val paired = BoothsClient(base, null).pair(code, "Prueba", "America/Mexico_City")
        val c = BoothsClient(base, paired.token)
        assertEquals("Prueba", c.me().name)

        val run = c.chat("¿Cuánto es (19*23)+4?", null, emptyList(), emptyList())
        val events = c.events(run.id).toList()
        assertTrue("441" in events.fold(LiveRun(run)) { s, e -> s.apply(e) }.run.message!!.text)

        // Acción local: el servidor espera, el dispositivo responde y la conversación sigue.
        val alarm = c.chat("pon una alarma a las 7:30", run.conversationId, emptyList(), listOf("device_alarm"))
        var live = LiveRun(alarm)
        c.events(alarm.id).collect { e ->
            live = live.apply(e)
            live.run.actions.firstOrNull { it.isFor(paired.id) }?.let { if (e !is RunEvent.StatusChanged && live.run.active) runCatching { c.deviceResult(it.id, true, "Puesta") } }
        }
        assertEquals("terminada", live.run.status); assertEquals("hecha", live.run.actions.single().status)

        val p = c.createProject("Brazo", ""); val t = c.createTask(p.id, "Servos")
        assertEquals("hecha", c.setTask(t.id, "hecha").status); assertEquals(100, c.project(p.id).progress)
        val m = c.createMemory("Horario", "Reuniones por la tarde"); assertEquals(m.id, c.memories().single().id); c.deleteMemory(m.id)
        assertEquals("equilibrado", c.changeSettings(mapOf("mode" to JsonPrimitive("equilibrado"))).mode)
        assertTrue(c.costs().budget.daily > 0); assertTrue(c.status().limited); c.agenda(); c.notifications(0)
        assertEquals(2, c.missions().recent.size); assertEquals(4, c.conversation(run.conversationId!!).messages.size)

        // Sin clave de Gemini lo dicen; con el token quitado, ni entra.
        assertEquals(503, assertFailsWith<ApiException> { c.speech("Hola").toList() }.status)
        c.talk(false).use { assertTrue("Falta la clave" in assertIs<TalkEvent.End>(it.events.receive()).reason) }
        assertEquals("Vivo en Marte.", c.changeSettings(mapOf("profile" to JsonPrimitive("Vivo en Marte."))).profile)

        c.unpair(paired.id)
        c.talk(false).use { assertTrue("emparejado" in assertIs<TalkEvent.End>(it.events.receive()).reason) }
        assertTrue(assertFailsWith<ApiException> { c.me() }.unpaired)
    } }
}
