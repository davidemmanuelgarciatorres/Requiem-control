package com.requiem.tvremote

import android.app.Application
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.longClick
import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.TvApp
import com.requiem.tvremote.core.TvClient
import com.requiem.tvremote.core.TvException
import com.requiem.tvremote.core.TvKind
import com.requiem.tvremote.data.DeviceStore
import com.requiem.tvremote.data.TvDevice
import com.requiem.tvremote.ir.IrBlaster
import com.requiem.tvremote.ir.IrSignal
import com.requiem.tvremote.net.Discovery
import com.requiem.tvremote.ui.App
import com.requiem.tvremote.ui.AppTheme
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** Recorre la app como lo haría una persona. Con -Dshots=carpeta guarda además capturas. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "es-w393dp-h851dp-xhdpi")
class AppUiTest {
    @get:Rule
    val rule = createAndroidComposeRule<ComponentActivity>()

    private val app: Application get() = RuntimeEnvironment.getApplication()
    private val sent = mutableListOf<IrSignal>()

    private class Tv(private val typed: MutableList<String> = mutableListOf(), private val inner: FakeClient = FakeClient()) : TvClient by inner {
        val pressed get() = inner.pressed
        override val apps = TvApp.entries.toSet()
        override val canType = true
        override suspend fun type(text: String) { typed += text }
        override suspend fun launch(app: TvApp): Unit = throw TvException.NotSupported("Esa app no está instalada en la tele.")
        val texts get() = typed.toList()
    }

    private fun start(
        ir: Boolean = true, discovery: Discovery = Discovery(), prefixes: List<String> = emptyList(), client: ((TvDevice) -> TvClient)? = null,
    ): MainViewModel {
        val blaster = object : IrBlaster {
            override val available = ir
            override fun send(signal: IrSignal) { sent += signal }
        }
        val vm = MainViewModel(app, blaster, discovery, { prefixes }, client)
        rule.setContent { AppTheme { App(vm) } }
        rule.waitForIdle()
        return vm
    }

    /** Como waitUntil, pero deja correr lo que otros hilos mandan al hilo principal (Robolectric lo tiene en pausa). */
    private fun until(ms: Long, check: () -> Boolean) = rule.waitUntil(ms) {
        org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idle()
        check()
    }

    private fun shot(name: String) {
        rule.waitForIdle()
        val dir = System.getProperty("shots") ?: return
        val view = rule.activity.window.decorView
        val bitmap = android.graphics.Bitmap.createBitmap(view.width, view.height, android.graphics.Bitmap.Config.ARGB_8888)
        view.draw(android.graphics.Canvas(bitmap))
        File(dir).mkdirs()
        File(dir, "$name.png").outputStream().use { bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test
    fun `primera vez - busca por wifi y ofrece infrarrojo`() {
        start()
        shot("1-agregar")
        rule.onNodeWithText("Buscar mi tele").performClick()
        rule.onNodeWithText("Conéctate al mismo Wi‑Fi", substring = true).assertIsDisplayed()
        rule.onNodeWithText("Escribir la dirección IP a mano").performClick()
        rule.onNode(hasSetTextAction()).performTextInput("8.8.8.8")
        rule.onNodeWithText("Conectar").performClick()
        rule.onNodeWithText("no es una dirección de red local", substring = true).assertExists()
    }

    @Test
    fun `sin emisor infrarrojo lo dice claro`() {
        start(ir = false)
        rule.onNodeWithText("Tu teléfono no tiene emisor infrarrojo", substring = true).assertExists()
        rule.onNodeWithText("Usar infrarrojo").assertDoesNotExist()
        shot("2-sin-ir")
    }

    @Test
    fun `infrarrojo de punta a punta`() {
        val vm = start()
        rule.onNodeWithText("Usar infrarrojo").performScrollTo().performClick()
        until(10_000) { vm.ui.value.brands.isNotEmpty() }
        shot("3-marcas")
        rule.onNodeWithText("Samsung").performClick()
        until(5_000) { vm.ui.value.screen == Screen.IR_TEST }
        rule.onNodeWithText("Sí funcionó").assertIsNotEnabled()
        rule.onNodeWithContentDescription("Probar encendido").performClick()
        until(5_000) { sent.size == 1 && vm.ui.value.irTest!!.sent }
        shot("4-probar")
        rule.onNodeWithText("Sí funcionó").assertIsEnabled().performClick()
        rule.onNodeWithContentDescription("Probar volumen").performClick()
        until(5_000) { sent.size == 2 && vm.ui.value.irTest!!.sent }
        rule.onNodeWithText("Sí funcionó").performClick()
        until(5_000) { vm.ui.value.screen == Screen.REMOTE }
        rule.onNodeWithText("Tele Samsung").assertIsDisplayed()
        rule.onNodeWithContentDescription("Escribir").assertIsNotEnabled()
        rule.onNodeWithContentDescription("Silencio").performClick()
        until(5_000) { sent.size == 3 }
        shot("5-control-ir")
        // y sigue ahí al volver a abrir la app
        val saved = DeviceStore(app).load().single()
        assertEquals("Samsung32:7:7", saved.irCodes[RemoteKey.VOL_UP])
    }

    @Test
    fun `control por wifi - teclas, volumen sostenido, texto y avisos`() {
        DeviceStore(app).save(listOf(TvDevice(TvKind.SAMSUNG, "Sala", "192.168.1.20", token = "t"), TvDevice(TvKind.ROKU, "Cuarto", "192.168.1.30")))
        val tv = Tv()
        val vm = start { tv }
        until(5_000) { vm.link.value == Link.Ready }
        shot("6-control")
        for ((label, key) in listOf("Arriba" to RemoteKey.UP, "Aceptar" to RemoteKey.OK, "Encender o apagar" to RemoteKey.POWER, "Canal arriba" to RemoteKey.CH_UP)) {
            rule.onNodeWithContentDescription(label).performClick()
            until(5_000) { tv.pressed.lastOrNull() == key }
        }
        val before = tv.pressed.size
        rule.onNodeWithContentDescription("Volumen arriba").performTouchInput { longClick(durationMillis = 1_000) }
        until(5_000) { tv.pressed.size >= before + 3 }
        assertTrue(tv.pressed.drop(before).all { it == RemoteKey.VOL_UP })
        assertTrue(vm.volumeButton(up = false))

        rule.onNodeWithContentDescription("Abrir Disney+").performScrollTo().performClick()
        until(5_000) { rule.onAllNodes(androidx.compose.ui.test.hasText("Esa app no está instalada en la tele.")).fetchSemanticsNodes().isNotEmpty() }

        rule.onNodeWithContentDescription("Escribir").performScrollTo().performClick()
        rule.onNode(hasSetTextAction()).performTextInput("Coco")
        rule.onNodeWithText("Enviar").performClick()
        until(5_000) { tv.texts == listOf("Coco") }
    }

    @Test
    fun `varias teles - cambiar, renombrar y quitar`() {
        val a = TvDevice(TvKind.LG, "Sala", "192.168.1.20", token = "t")
        val b = TvDevice(TvKind.ROKU, "Cuarto", "192.168.1.30")
        DeviceStore(app).save(listOf(a, b))
        val vm = start { Tv() }
        rule.onNodeWithText("Sala").performClick()
        rule.onNodeWithText("Cuarto").performClick()
        until(5_000) { vm.ui.value.currentId == b.id }
        rule.runOnIdle { vm.rename(b.id, "Recámara") }
        rule.onNodeWithText("Recámara").assertIsDisplayed()
        rule.runOnIdle { vm.delete(b.id) }
        rule.onNodeWithText("Sala").assertIsDisplayed()
        assertEquals(listOf(a), DeviceStore(app).load())
        rule.runOnIdle { vm.delete(a.id) }
        rule.onNodeWithText("Buscar mi tele").assertIsDisplayed()
    }

    /** Una Roku de verdad en 127.0.0.1; las demás direcciones 127.0.0.x no tienen nada. */
    private fun roku(serial: String, answer: CountDownLatch = CountDownLatch(0), block: (Discovery) -> Unit) = MockWebServer().use { s ->
        s.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                answer.await(3, TimeUnit.SECONDS)
                return MockResponse()
                    .setBody("<device-info><serial-number>$serial</serial-number><user-device-name>Roku</user-device-name></device-info>")
            }
        }
        s.start(java.net.InetAddress.getByName("127.0.0.1"), 0)
        val closed = java.net.ServerSocket(0).use { it.localPort }
        block(Discovery(s.port, closed, closed, closed, closed, closed))
    }

    private fun onlyAt(host: String): (TvDevice) -> TvClient = { d -> FakeClient().apply { reachable = d.host == host } }

    @Test
    fun `al abrir recibe el control de la ultima tele usada`() {
        val a = TvDevice(TvKind.INFRARED, "Cuarto", irCodes = mapOf(RemoteKey.POWER to "NEC:4:8"))
        val b = TvDevice(TvKind.INFRARED, "Sala", irCodes = mapOf(RemoteKey.POWER to "NEC:4:8"))
        DeviceStore(app).apply { save(listOf(a, b)); lastId = b.id }
        val vm = start()
        assertEquals(Screen.REMOTE, vm.ui.value.screen)
        rule.onNodeWithText("Sala").assertIsDisplayed()
        rule.onNodeWithText("Buscar mi tele").assertDoesNotExist()
    }

    @Test
    fun `si el modem le cambio la direccion, la encuentra sola y lo guarda`() = roku("S1") { discovery ->
        DeviceStore(app).save(listOf(TvDevice(TvKind.ROKU, "Sala", "127.0.0.9", uid = "S1")))
        val vm = start(discovery = discovery, prefixes = listOf("127.0.0"), client = onlyAt("127.0.0.1"))
        until(20_000) { vm.link.value == Link.Ready }
        rule.onNodeWithText("Sala").assertIsDisplayed() // conserva el nombre que le puso la persona
        assertEquals("127.0.0.1", DeviceStore(app).load().single().host)
    }

    @Test
    fun `no se conecta a otra tele parecida`() = CountDownLatch(1).let { answer -> roku("DE-OTRO", answer) { discovery ->
        DeviceStore(app).save(listOf(TvDevice(TvKind.ROKU, "Sala", "127.0.0.9", uid = "S1")))
        val vm = start(discovery = discovery, prefixes = listOf("127.0.0"), client = onlyAt("127.0.0.1"))
        until(5_000) { vm.ui.value.searching }
        rule.onNodeWithText("La estoy buscando", substring = true).assertIsDisplayed()
        answer.countDown()
        until(20_000) { !vm.ui.value.searching }
        assertTrue(vm.link.value is Link.Failed)
        assertEquals("127.0.0.9", DeviceStore(app).load().single().host)
        rule.onNodeWithText("No encuentro la tele", substring = true).assertIsDisplayed()
    } }

    @Test
    fun `las teles de la version anterior aprenden su identificador al conectar`() = roku("S1") { discovery ->
        val old = TvDevice(TvKind.ROKU, "Sala", "127.0.0.1").toJson().apply { remove("uid") }
        app.getSharedPreferences("teles", 0).edit().putString("lista", "[$old]").commit()
        val vm = start(discovery = discovery, client = onlyAt("127.0.0.1"))
        until(5_000) { vm.ui.value.current?.uid == "S1" }
        assertEquals("S1", DeviceStore(app).load().single().uid)
    }

    @Test
    fun `si abre antes de que haya wifi, conecta en cuanto llega`() {
        DeviceStore(app).save(listOf(TvDevice(TvKind.LG, "Sala", "192.168.1.20", token = "t", uid = "U")))
        val fake = FakeClient().apply { reachable = false }
        val vm = start { fake }
        until(5_000) { vm.link.value is Link.Failed }
        fake.reachable = true
        rule.runOnIdle { vm.onWifi(rerouted = false) }
        until(5_000) { vm.link.value == Link.Ready }
        rule.runOnIdle { vm.onWifi(rerouted = true) } // ya conectada: no la interrumpe
        assertEquals(2, fake.connects)
    }

    @Test
    fun `si falla la conexion se explica y se puede reintentar`() {
        DeviceStore(app).save(listOf(TvDevice(TvKind.LG, "Sala", "192.168.1.20", token = "t")))
        val fake = FakeClient().apply { reachable = false }
        val vm = start { fake }
        until(5_000) { vm.link.value is Link.Failed }
        shot("7-falla")
        fake.reachable = true
        rule.onNodeWithText("Reintentar").performClick()
        until(5_000) { vm.link.value == Link.Ready }
        rule.onNodeWithText("Reintentar").assertDoesNotExist()
        rule.onRoot().assertExists()
    }
}
