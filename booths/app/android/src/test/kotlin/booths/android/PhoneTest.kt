package booths.android

import android.app.Application
import android.app.NotificationManager
import android.content.ComponentName
import android.content.Intent
import android.content.IntentFilter
import android.media.AudioManager
import android.view.accessibility.AccessibilityNodeInfo
import androidx.test.core.app.ApplicationProvider
import booths.Action
import booths.boothsJson
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import kotlin.test.BeforeTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.jsonObject
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

private const val TUBE = "com.google.android.youtube"

class FakeHands : Hands() {
    var screen: AccessibilityNodeInfo? = null
    override fun view() = screen
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [36])
class PhoneTest {
    private val app: Application = ApplicationProvider.getApplicationContext()
    private val store = Store(app)
    private val hands = Robolectric.buildService(FakeHands::class.java).create().get()
    private val tapped = mutableListOf<String>()

    @BeforeTest fun setup() {
        FakeKeystore.install()
        shadowOf(app).grantPermissions(android.Manifest.permission.POST_NOTIFICATIONS)
        for ((pkg, name) in listOf(TUBE to "YouTube", "com.bbva.bancomer" to "BBVA")) {
            val c = ComponentName(pkg, "$pkg.Main")
            shadowOf(app.packageManager).run {
                addActivityIfNotPresent(c).apply { applicationInfo.name = name; nonLocalizedLabel = name; applicationInfo.nonLocalizedLabel = name }
                addIntentFilterForActivity(c, IntentFilter(Intent.ACTION_MAIN).apply { addCategory(Intent.CATEGORY_LAUNCHER) })
            }
        }
    }

    private fun node(text: String = "", id: String? = null, click: Boolean = false, edit: Boolean = false, secret: Boolean = false, pkg: String = TUBE, vararg kids: AccessibilityNodeInfo): AccessibilityNodeInfo {
        @Suppress("DEPRECATION") val n = AccessibilityNodeInfo.obtain()
        n.text = text; n.packageName = pkg; n.isClickable = click; n.isEditable = edit; n.isPassword = secret; n.isVisibleToUser = true
        id?.let { n.viewIdResourceName = "$pkg:id/$it" }
        shadowOf(n).setOnPerformActionListener { a, _ -> tapped += "$text:$a"; true }
        kids.forEach { shadowOf(n).addChild(it) }
        return n
    }
    private fun act(action: String, ref: Int? = null, text: String = "", submit: Boolean = false) = runBlocking { hands.act(action, "", ref, text, submit) }

    @Test fun `lee la pantalla como una lista numerada y toca lo que se le dice`() {
        store.handsApps = setOf(TUBE)
        hands.screen = node(kids = arrayOf(node("Inicio"), node(click = true, kids = arrayOf(node("Thriller"), node("Michael Jackson"))), node("Buscar", edit = true)))
        assertEquals("App: YouTube\n· Inicio\n[1] botón: Thriller · Michael Jackson\n[2] campo: Buscar", act("read"))
        act("tap", 1)
        assertEquals(":${AccessibilityNodeInfo.ACTION_CLICK}", tapped.single())
        assertFailsWith<DeviceError> { act("tap", 9) }
        act("type", 2, "gatos"); assertTrue("Buscar:${AccessibilityNodeInfo.ACTION_SET_TEXT}" in tapped)
    }

    @Test fun `sin marcar la app no lee ni una palabra`() {
        hands.screen = node(kids = arrayOf(node("secreto")))
        val e = assertFailsWith<DeviceError> { act("read") }
        assertFalse("secreto" in e.message!!); assertTrue("Elegir" in e.message!! || "Sistemas" in e.message!!)
        store.handsApps = setOf("com.bbva.bancomer") // ni aunque alguien lo cuele en las preferencias
        hands.screen = node(pkg = "com.bbva.bancomer", kids = arrayOf(node("Saldo", pkg = "com.bbva.bancomer")))
        assertFailsWith<DeviceError> { act("read") }
    }

    @Test fun `enviar exige la via con permiso y el texto exacto`() {
        store.handsApps = setOf(TUBE)
        hands.screen = node(kids = arrayOf(node("hola", id = "mensaje", edit = true), node("Enviar", click = true), node(id = "send_icon", click = true)))
        act("read")
        assertTrue("device_screen_confirm" in assertFailsWith<DeviceError> { act("tap", 2) }.message!!)
        assertFailsWith<DeviceError> { act("tap", 3) }
        assertFailsWith<DeviceError> { act("type", 1, "hola", submit = true) } // Intro en un chat envía
        assertTrue(tapped.none { it.startsWith("Enviar") })
        assertFailsWith<DeviceError> { runBlocking { hands.confirmed(2, "Cancelar") } }
        assertTrue(tapped.none { it.startsWith("Enviar") })
        runBlocking { hands.confirmed(2, "Enviar"); hands.confirmed(3, "sin nombre (send_icon)") }
        assertEquals(listOf("Enviar:16", ":16"), tapped.takeLast(2))
    }

    @Test fun `nunca toca contrasenas`() {
        store.handsApps = setOf(TUBE)
        hands.screen = node(kids = arrayOf(node("1234", edit = true, secret = true)))
        assertFalse("1234" in act("read"))
        assertFailsWith<DeviceError> { act("type", 1, "x") }
    }

    @Test fun `musica sin permisos se explica en vez de fingir`() {
        fun play(json: String) = runBlocking { DeviceTools.run(app, Action("a", "r", "device_media_play", "dispositivo", input = boothsJson.parseToJsonElement(json).jsonObject)) }
        assertTrue("sin abrirla" in assertFailsWith<DeviceError> { play("""{"query":"Thriller","app":"youtube"}""") }.message!!)
        assertTrue("¿En qué app" in assertFailsWith<DeviceError> { play("""{"query":"Thriller"}""") }.message!!)
        assertFailsWith<DeviceError> { play("""{"query":"Thriller","app":"Trebel"}""") }
        val audio = app.getSystemService(AudioManager::class.java); audio.setStreamVolume(AudioManager.STREAM_MUSIC, 5, 0)
        Media.control(app, "louder"); assertEquals(7, audio.getStreamVolume(AudioManager.STREAM_MUSIC))
        assertNull(shadowOf(app).nextStartedActivity)
    }

    @Test fun `solo escucha si el usuario lo activo y todo esta listo`() {
        assertFalse(WakeService.can(app)); WakeService.start(app); assertNull(shadowOf(app).nextStartedService)
        store.session = Session("http://127.0.0.1:8765", "s", "Tel", "t"); store.wake = true
        shadowOf(app).grantPermissions(android.Manifest.permission.RECORD_AUDIO)
        assertFalse(WakeService.can(app)) // falta el modelo
        WakeModel.dir(app).mkdirs(); File(WakeModel.dir(app), "listo").createNewFile()
        assertTrue(WakeService.can(app)); WakeService.start(app)
        assertEquals(WakeService::class.java.name, shadowOf(app).nextStartedService.component!!.className)
        BootReceiver().onReceive(app, Intent(Intent.ACTION_BOOT_COMPLETED))
        assertNull(shadowOf(app).nextStartedService) // tras reiniciar no lo intenta: lo pide
        assertEquals("BOOTHS no está escuchando", shadowOf(app.getSystemService(NotificationManager::class.java)).allNotifications.last().extras.getString("android.title"))
    }

    @Test fun `avisa una vez si Android apaga el permiso y nunca lo enciende solo`() {
        val manager = shadowOf(app.getSystemService(NotificationManager::class.java))
        fun told() = manager.allNotifications.count { it.extras.getString("android.title") == "Se apagó «Usar apps por ti»" }
        fun why() = assertFailsWith<DeviceError> { Hands.require(app) }.message!!
        val key = android.provider.Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES
        fun set(v: String) = android.provider.Settings.Secure.putString(app.contentResolver, key, v)
        set(""); Hands.checkLost(app); assertEquals(0, told()); assertTrue("falta activar" in why()) // nunca lo activó: no hay nada que avisar
        set("${app.packageName}/booths.android.Hands"); Hands.checkLost(app); assertTrue(store.handsOn); assertTrue("no lo ha arrancado" in why())
        set("otra.app/.Lector"); Hands.checkLost(app)
        assertEquals(1, told()); assertTrue(Hands.lost(app)); assertTrue("Android apagó el permiso" in why())
        manager.setNotificationsEnabled(true); app.getSystemService(NotificationManager::class.java).cancelAll(); Hands.checkLost(app); assertEquals(0, told())
        assertEquals("otra.app/.Lector", android.provider.Settings.Secure.getString(app.contentResolver, key))
        set("${app.packageName}/booths.android.Hands"); Hands.checkLost(app); set(""); Hands.checkLost(app); assertEquals(1, told()) // otro apagón, otro aviso
    }

    @Test fun `dormida no escucha ni avisa y despierta con todo en su sitio`() {
        val alarms = shadowOf(app.getSystemService(android.app.AlarmManager::class.java))
        val at = java.time.Instant.now().plusSeconds(3600).toString()
        store.session = Session("http://127.0.0.1:8765", "d", "Prueba", "t")
        shadowOf(app).grantPermissions(android.Manifest.permission.RECORD_AUDIO)
        Reminders.sync(app, store, listOf(booths.Reminder("a", "Pan", at)))
        assertEquals(1, alarms.scheduledAlarms.size); assertTrue(WakeService.canTalk(app))

        Sleep.on(app)
        assertEquals(0, alarms.scheduledAlarms.size); assertFalse(WakeService.canTalk(app))
        BootReceiver().onReceive(app, Intent(Intent.ACTION_BOOT_COMPLETED)); assertEquals(0, alarms.scheduledAlarms.size) // reiniciar no la despierta
        assertTrue("dormido" in assertFailsWith<DeviceError> { Hands.require(app) }.message!!)

        Sleep.off(app)
        assertEquals(1, alarms.scheduledAlarms.size); assertTrue(WakeService.canTalk(app))
    }

    @Test fun `solo se duerme si el servidor de este telefono esta apagado`() {
        fun ask(url: String?): Boolean {
            store.asleep = false; store.session = url?.let { Session(it, "d", "Prueba", "t") }
            val power = Robolectric.buildActivity(Power::class.java).setup()
            val end = System.currentTimeMillis() + 10_000
            while (!power.get().isFinishing) { check(System.currentTimeMillis() < end) { "Power no terminó" }; shadowOf(android.os.Looper.getMainLooper()).idle(); Thread.sleep(20) }
            return store.asleep
        }
        val server = java.net.ServerSocket(0, 5, java.net.InetAddress.getByName("127.0.0.1"))
        val here = "http://127.0.0.1:${server.localPort}"
        val reply = kotlin.concurrent.thread(isDaemon = true) { runCatching { while (true) server.accept().use { it.getInputStream().read(ByteArray(2048)); it.getOutputStream().write("HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}".toByteArray()) } } }
        assertFalse(ask(here)) // contesta: otra app no puede dejarlo sordo
        server.close(); reply.join(2_000)
        assertTrue(ask(here))
        assertFalse(ask("http://192.168.1.20:8765")); assertFalse(ask(null)) // el servidor no vive aquí, o no hay
    }

    @Test fun `reconoce la burbuja de accesibilidad puesta para BOOTHS`() {
        fun set(v: String) = android.provider.Settings.Secure.putString(app.contentResolver, "accessibility_button_targets", v)
        set("otra.app/.Lector"); assertFalse(Hands.shortcut(app))
        set("otra.app/.Lector:${app.packageName}/booths.android.Hands"); assertTrue(Hands.shortcut(app))
    }

    @Test fun `el permiso en notificacion no deja borrar y exige desbloquear`() {
        val manager = shadowOf(app.getSystemService(NotificationManager::class.java))
        fun action(risk: String) = Action("x$risk", "r", "device_screen_confirm", "pendiente", risk = risk, input = boothsJson.parseToJsonElement("""{"label":"Enviar","purpose":"Mandar «hola» a Ana"}""").jsonObject)
        Approvals.show(app, action("confirmar"))
        val n = manager.allNotifications.last()
        assertTrue("Mandar «hola» a Ana" in n.extras.getCharSequence("android.text").toString())
        assertEquals(2, n.actions.size); assertTrue(n.actions.all { it.isAuthenticationRequired })
        Approvals.show(app, action("destructiva")); assertNull(manager.allNotifications.last().actions)
    }

    @Test fun `un zip manipulado no escribe fuera de su carpeta`() {
        val zip = File(app.cacheDir, "m.zip"); val into = File(app.cacheDir, "m").apply { mkdirs() }
        fun make(name: String) = ZipOutputStream(zip.outputStream()).use { it.putNextEntry(ZipEntry(name)); it.write(1) }
        make("a/b.txt"); WakeModel.unzip(zip, into); assertTrue(File(into, "a/b.txt").exists())
        make("../fuera.txt"); assertFailsWith<java.io.IOException> { WakeModel.unzip(zip, into) }; assertFalse(File(app.cacheDir, "fuera.txt").exists())
    }
}
