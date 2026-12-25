package booths.android

import android.app.Application
import android.graphics.Bitmap
import android.provider.AlarmClock
import android.provider.Settings
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.core.app.ApplicationProvider
import booths.BoothsClient
import java.io.File
import java.net.ServerSocket
import java.net.SocketException
import java.nio.file.Files
import java.util.concurrent.TimeUnit
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.ExternalResource
import org.junit.rules.RuleChain
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** La app entera contra el servidor real. Necesita BOOTHS_PYTHON; sin él se omite. SHOTS=carpeta guarda capturas. */
@OptIn(ExperimentalTestApi::class)
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [36], qualifiers = "es-rMX-w400dp-h860dp-420dpi")
class AppTest {
    private val python = System.getenv("BOOTHS_PYTHON")
    private val data = Files.createTempDirectory("booths").toFile()
    private val port = ServerSocket(0).use { it.localPort }
    private var server: Process? = null
    private fun booths(vararg args: String): Process = ProcessBuilder(python, "-m", "booths.cli", *args).redirectErrorStream(true)
        .also { it.environment() += mapOf("BOOTHS_DATA_DIR" to data.path, "BOOTHS_PORT" to "$port", "ANTHROPIC_API_KEY" to "") }.start()

    private val setup = object : ExternalResource() {
        override fun before() {
            assumeTrue(!python.isNullOrEmpty())
            FakeKeystore.install()
            org.robolectric.shadows.ShadowLog.stream = System.out
            // Sin animaciones: el núcleo gira siempre y la prueba nunca vería la pantalla en reposo.
            Settings.Global.putFloat(ApplicationProvider.getApplicationContext<Application>().contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 0f)
            server = booths("serve").also { p -> Thread { p.inputStream.readBytes() }.start() }
        }
        override fun after() { server?.run { destroy(); waitFor(10, TimeUnit.SECONDS) }; data.deleteRecursively() }
    }
    private val ui = createAndroidComposeRule<MainActivity>()
    @get:Rule val rules: RuleChain = RuleChain.outerRule(setup).around(ui)

    private fun see(text: String) = try { ui.waitUntilAtLeastOneExists(hasText(text, substring = true), 15_000) } catch (e: ComposeTimeoutException) {
        val seen = ui.onAllNodes(SemanticsMatcher("con texto") { SemanticsProperties.Text in it.config }).fetchSemanticsNodes().flatMap { it.config[SemanticsProperties.Text] }
        throw AssertionError("No aparece «$text». En pantalla: $seen", e)
    }
    private fun tab(name: String) = ui.onNode(hasText(name) and hasClickAction()).performClick()
    private fun shot(name: String) = System.getenv("SHOTS")?.let { dir ->
        File(dir, "$name.png").outputStream().use { ui.onRoot().captureToImage().asAndroidBitmap().compress(Bitmap.CompressFormat.PNG, 100, it) }
    }
    private fun say(text: String) {
        ui.onNode(hasSetTextAction()).performTextReplacement(text)
        ui.onNodeWithContentDescription("Enviar").performClick()
    }

    @Test fun `de emparejar a poner una alarma`() {
        ui.onNode(hasSetTextAction() and hasText("Dirección del servidor")).performTextReplacement("http://example.com")
        ui.onNode(hasSetTextAction() and hasText("Código")).performTextReplacement("AAAA-AAAA")
        ui.onNodeWithText("Emparejar").performClick()
        see("hace falta https")

        val deadline = System.currentTimeMillis() + 20_000
        while (runCatching { java.net.Socket("127.0.0.1", port).close() }.isFailure) { check(System.currentTimeMillis() < deadline); Thread.sleep(100) }
        val code = Regex(": ([A-Z0-9-]+)").find(booths("pair").inputStream.readBytes().decodeToString())!!.groupValues[1]
        ui.onNode(hasSetTextAction() and hasText("Dirección del servidor")).performTextReplacement("127.0.0.1:$port")
        ui.onNode(hasSetTextAction() and hasText("Código")).performTextReplacement(code)
        shot("a-emparejar")
        ui.onNodeWithText("Emparejar").performClick()
        see("Manos libres")
        shot("a-inicio")

        say("¿Cuánto es (19*23)+4?"); see("441")
        say("pon una alarma a las 7:30 de la mañana"); see("Poner alarma")
        val alarms = mutableListOf<android.content.Intent>()
        fun collect() = ui.activityRule.scenario.onActivity { a -> generateSequence { shadowOf(a).nextStartedActivity }.filterTo(alarms) { it.action == AlarmClock.ACTION_SET_ALARM } }
        ui.waitUntil(15_000) { collect(); alarms.isNotEmpty() }
        see("Alarma pedida a la app de reloj para las 07:30."); collect()
        assertEquals(30, alarms.single().getIntExtra(AlarmClock.EXTRA_MINUTES, 0)) // una sola vez
        say("recuérdame comprar pan mañana a las 9"); see("Te aviso el")
        say("Recuerda que prefiero reuniones por la tarde"); see("Apuntado")
        shot("a-conversacion")

        tab("Memoria"); see("prefiero reuniones por la tarde"); shot("a-memoria")
        // Un modelo pide borrar: sin el botón no pasa nada; si se rechaza, el recuerdo sigue; si se autoriza, se va.
        runBlocking {
            val c = with(Store(ApplicationProvider.getApplicationContext()).session!!) { BoothsClient(url, token) }
            val id = c.memories().single().id
            FakeModel(id).use { model ->
                c.changeSettings(mapOf("compatible_url" to JsonPrimitive(model.url), "compatible_model" to JsonPrimitive("falso")))
                tab("Hablar"); say("olvida lo de las reuniones"); see("Sí, borrar"); see("borra información. «prefiero reuniones por la tarde»"); shot("a-permiso")
                assertEquals(1, c.memories().size)
                ui.onNodeWithText("Rechazar").performClick(); see("Vale, lo dejo."); assertEquals(1, c.memories().size)
                ui.onNodeWithText("Nueva").performClick()
                say("bórralo de una vez"); see("Sí, borrar"); ui.onNodeWithText("Sí, borrar").performClick(); see("Vale, lo dejo."); assertEquals(0, c.memories().size)
            }
        }
        tab("Proyectos"); see("Nuevo proyecto")
        ui.onNode(hasSetTextAction()).performTextReplacement("Brazo robótico"); ui.onNodeWithText("Añadir").performClick()
        see("0 de 0 tareas"); ui.onNodeWithText("Brazo robótico").performClick(); see("Nueva tarea")
        ui.onNode(hasSetTextAction()).performTextReplacement("Elegir servos"); ui.onNodeWithText("Añadir").performClick(); see("0 de 1 tareas")
        ui.onNode(isToggleable()).performClick(); see("1 de 1 tareas"); shot("a-proyecto")
        tab("Misiones"); see("comprar pan"); shot("a-misiones")
        org.robolectric.shadows.ShadowBuild.setManufacturer("Xiaomi"); Store(ApplicationProvider.getApplicationContext()).handsOn = true // lo tuvo activado y Android lo apagó
        tab("Sistemas"); see("Este teléfono"); shot("a-sistemas")
        ui.onNode(hasSetTextAction() and hasText("Tu perfil")).performScrollTo().performTextReplacement("Vivo en Marte.")
        ui.onNodeWithText("Guardar perfil").performScrollTo().performClick(); see("ya sé con quién hablo")
        ui.waitUntilDoesNotExist(hasText("ya sé con quién hablo", substring = true), 15_000) // el aviso tapa lo de abajo
        ui.onNodeWithText("Serena").performScrollTo().performClick(); ui.onNodeWithText("Solo si me nombran").performScrollTo().performClick()
        val kept = with(Store(ApplicationProvider.getApplicationContext()).session!!) { BoothsClient(url, token) }
        ui.waitUntil(15_000) { runBlocking { kept.settings() }.let { it.profile == "Vivo en Marte." && it.voice == "Charon" && it.talkLevel == "llamado" } }
        ui.onNodeWithText("Entrar en la plática").performScrollTo(); shot("a-trato"); ui.onNodeWithText("Entrar en la plática").performClick()
        see("Antes de entrar"); shot("a-platica"); ui.onNodeWithText("Cancelar").performClick()
        ui.onNode(hasText("Estaba activado y se apagó", substring = true)).performScrollTo(); ui.onNodeWithText("Elegir apps").performScrollTo()
        ui.onNode(hasText("ponle el candado", substring = true)).assertExists(); shot("a-permiso-apagado")
        ui.onNodeWithText("Conseguir la clave de Tavily").performScrollTo(); shot("a-tavily")
        ui.onNodeWithText("Desemparejar este teléfono").performScrollTo().performClick(); ui.onNodeWithText("¿Seguro?").performClick()
        see("Conecta este teléfono")
        assertNull(Store(ApplicationProvider.getApplicationContext()).session)
        assertNotNull(server).also { assertEquals(true, it.isAlive) }
    }
}

/** Servidor mínimo con el protocolo de /chat/completions: primero pide borrar el recuerdo y, con el resultado, contesta. */
private class FakeModel(memory: String) : AutoCloseable {
    private val socket = ServerSocket(0)
    val url = "http://127.0.0.1:${socket.localPort}/v1"
    private val call = """{"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"x1","type":"function","function":{"name":"memory_delete","arguments":"{\"id\":\"$memory\"}"}}]},"finish_reason":"tool_calls"}]}"""
    private val text = """{"choices":[{"index":0,"delta":{"content":"Vale, lo dejo."},"finish_reason":"stop"}]}"""
    init {
        Thread {
            try { while (true) socket.accept().use { s ->
                val input = s.getInputStream().bufferedReader(Charsets.ISO_8859_1)
                var length = 0
                while (true) { val l = input.readLine() ?: break; if (l.isEmpty()) break; if (l.startsWith("content-length:", true)) length = l.substringAfter(':').trim().toInt() }
                val body = CharArray(length).also { var n = 0; while (n < length) n += input.read(it, n, length - n) }.concatToString()
                val last = body.substringAfterLast("\"role\":").trim()
                val out = "data: ${if (last.startsWith("\"tool\"")) text else call}\n\ndata: [DONE]\n\n".encodeToByteArray()
                s.getOutputStream().apply { write("HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nContent-Length: ${out.size}\r\nConnection: close\r\n\r\n".encodeToByteArray() + out); flush() }
            } } catch (_: SocketException) { /* cerrado */ }
        }.apply { isDaemon = true }.start()
    }
    override fun close() = socket.close()
}
