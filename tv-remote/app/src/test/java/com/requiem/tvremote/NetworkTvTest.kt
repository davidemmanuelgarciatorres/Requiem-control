package com.requiem.tvremote

import com.requiem.tvremote.core.Learned
import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.TvApp
import com.requiem.tvremote.core.TvException
import com.requiem.tvremote.core.TvKind
import com.requiem.tvremote.net.Discovery
import com.requiem.tvremote.net.LgClient
import com.requiem.tvremote.net.LocalHttp
import com.requiem.tvremote.net.RokuClient
import com.requiem.tvremote.net.SamsungClient
import com.requiem.tvremote.net.WakeOnLan
import com.requiem.tvremote.net.isLocalAddress
import kotlinx.coroutines.runBlocking
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.io.IOException
import java.util.concurrent.CopyOnWriteArrayList

private const val HOST = "127.0.0.1"

/** Teles simuladas que hablan el protocolo real por red. */
@RunWith(RobolectricTestRunner::class)
class NetworkTvTest {
    private val servers = mutableListOf<MockWebServer>()
    private val closedPort = java.net.ServerSocket(0).use { it.localPort }

    private fun server(tls: Boolean = false, handler: (RecordedRequest) -> MockResponse) = MockWebServer().also {
        if (tls) {
            val cert = HeldCertificate.Builder().commonName("SmartViewSDK").build()
            it.useHttps(HandshakeCertificates.Builder().heldCertificate(cert).build().sslSocketFactory(), false)
        }
        it.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest) = handler(request)
        }
        it.start(java.net.InetAddress.getByName(HOST), 0)
        servers += it
    }

    private fun ws(onMessage: (WebSocket, String) -> Unit = { _, _ -> }, onOpen: (WebSocket) -> Unit = {}) =
        MockResponse().withWebSocketUpgrade(object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) = onOpen(webSocket)
            override fun onMessage(webSocket: WebSocket, text: String) = onMessage(webSocket, text)
        })

    @After
    fun stop() = servers.forEach { runCatching { it.shutdown() } }

    // --- Roku ---

    @Test
    fun `Roku recibe teclas, texto y apps`() = runBlocking {
        val seen = CopyOnWriteArrayList<String>()
        val s = server { r ->
            seen += "${r.method} ${r.path}"
            MockResponse().setBody("<device-info></device-info>")
        }
        val tv = RokuClient(HOST, s.port)
        tv.connect()
        assertTrue(tv.isConnected)
        tv.press(RemoteKey.VOL_UP)
        tv.press(RemoteKey.N7)
        tv.type("a ñ/")
        tv.launch(TvApp.NETFLIX)
        assertEquals(
            listOf(
                "GET /query/device-info", "POST /keypress/VolumeUp", "POST /keypress/Lit_7", "POST /keypress/Lit_a",
                "POST /keypress/Lit_%20", "POST /keypress/Lit_%C3%B1", "POST /keypress/Lit_%2F", "POST /launch/12",
            ), seen
        )
    }

    @Test
    fun `Roku con control movil limitado explica como activarlo`() {
        val s = server { r -> MockResponse().setResponseCode(if (r.method == "POST") 403 else 200) }
        val tv = RokuClient(HOST, s.port)
        val e = assertThrows(TvException.Denied::class.java) { runBlocking { tv.connect(); tv.press(RemoteKey.HOME) } }
        assertTrue(e.message!!.contains("Control por aplicaciones móviles"))
    }

    @Test
    fun `una tele apagada da un error claro`() {
        assertThrows(TvException.Unreachable::class.java) { runBlocking { RokuClient(HOST, closedPort).connect() } }
        assertThrows(TvException.Unreachable::class.java) { runBlocking { SamsungClient(HOST, null, closedPort, closedPort).connect() } }
        assertThrows(TvException.Unreachable::class.java) { runBlocking { LgClient(HOST, null, closedPort, closedPort).connect() } }
        Unit
    }

    // --- Samsung ---

    private fun samsungInfo(tokenAuth: String = "true") = MockResponse().setBody(
        """{"device":{"duid":"uuid:s1","name":"[TV] Sala","modelName":"UN55","wifiMac":"a0:b1:c2:d3:e4:f5","TokenAuthSupport":"$tokenAuth"}}"""
    )

    @Test
    fun `Samsung entrega clave la primera vez y luego la usa`() = runBlocking {
        val got = CopyOnWriteArrayList<String>()
        val paths = CopyOnWriteArrayList<String>()
        val plain = server { r ->
            if (r.method == "POST") {
                paths += r.path!!
                MockResponse().setResponseCode(if (r.path!!.endsWith("11101200001")) 200 else 404)
            } else samsungInfo()
        }
        val secure = server(tls = true) { r ->
            paths += r.path!!
            ws(onMessage = { _, t -> got += t }, onOpen = {
                it.send("""{"event":"ed.edenTV.update","data":{}}""")
                it.send("""{"event":"ms.channel.connect","data":{"token":"12345678"}}""")
            })
        }
        val learned = CopyOnWriteArrayList<Learned>()
        val tv = SamsungClient(HOST, null, secure.port, plain.port) { learned += it }
        tv.connect()
        assertEquals("/api/v2/channels/samsung.remote.control?name=Q29udHJvbCBUVg==", paths[0])
        assertEquals(listOf("a0:b1:c2:d3:e4:f5"), learned[0].macs)
        assertEquals("12345678", learned[1].token)

        tv.press(RemoteKey.VOL_DOWN)
        tv.type("hola")
        eventually("mensajes") { got.size == 3 }
        val key = JSONObject(got[0])
        assertEquals("ms.remote.control", key.getString("method"))
        assertEquals("KEY_VOLDOWN", key.getJSONObject("params").getString("DataOfCmd"))
        assertEquals("Click", key.getJSONObject("params").getString("Cmd"))
        assertEquals("aG9sYQ==", JSONObject(got[2]).getJSONObject("params").getString("Cmd"))

        tv.launch(TvApp.NETFLIX) // el identificador nuevo da 404 y prueba el viejo
        assertTrue(paths.last().endsWith("/applications/11101200001"))
        tv.close()

        SamsungClient(HOST, "12345678", secure.port, plain.port).connect()
        assertTrue(paths.last().endsWith("&token=12345678"))
    }

    @Test
    fun `Samsung 2016 usa el puerto sin cifrar`() = runBlocking {
        val s = server { r ->
            if (r.path!!.contains("channels")) ws(onOpen = { it.send("""{"event":"ms.channel.connect","data":{}}""") })
            else samsungInfo("false")
        }
        val tv = SamsungClient(HOST, null, closedPort, s.port)
        tv.connect()
        assertTrue(tv.isConnected)
    }

    @Test
    fun `Samsung rechazada explica donde permitirlo`() {
        val plain = server { samsungInfo() }
        val secure = server(tls = true) { ws(onOpen = { it.send("""{"event":"ms.channel.unauthorized"}""") }) }
        val e = assertThrows(TvException.Denied::class.java) {
            runBlocking { SamsungClient(HOST, null, secure.port, plain.port).connect() }
        }
        assertTrue(e.message!!.contains("Administrador de dispositivos"))
    }

    // --- LG ---

    /** [rejectSigned]: firmware reciente que no acepta el manifiesto firmado. */
    private fun lg(rejectSigned: Boolean, deny: Boolean, log: MutableList<String>, buttons: MutableList<String>): MockWebServer {
        lateinit var s: MockWebServer
        s = server(tls = true) { r ->
            if (r.path == "/botones") ws(onMessage = { _, t -> buttons += t })
            else ws(onMessage = { ws, text ->
                val m = JSONObject(text)
                val id = m.getString("id")
                log += if (m.getString("type") == "request") m.getString("uri") else m.getString("type")
                fun reply(type: String, payload: String) = ws.send("""{"id":"$id","type":"$type","payload":$payload}""")
                when {
                    m.getString("type") == "hello" -> reply("hello", """{"deviceOS":"webOS","deviceType":"tv","deviceUUID":"lg-1"}""")
                    m.getString("type") == "register" -> {
                        val p = m.getJSONObject("payload")
                        val signed = p.getJSONObject("manifest").has("signatures")
                        if (signed && rejectSigned) ws.send("""{"id":"$id","type":"error","error":"401 bad signature"}""")
                        else if (p.has("client-key")) reply("registered", """{"client-key":"${p.getString("client-key")}"}""")
                        else {
                            reply("response", """{"pairingType":"PROMPT","returnValue":true}""")
                            if (deny) ws.send("""{"id":"$id","type":"error","error":"403 User denied access"}""")
                            else reply("registered", """{"client-key":"clave-lg"}""")
                        }
                    }
                    else -> when (m.getString("uri").removePrefix("ssap://")) {
                        "system/getSystemInfo" -> reply("response", """{"returnValue":true,"modelName":"55UQ7500"}""")
                        "com.webos.service.networkinput/getPointerInputSocket" ->
                            reply("response", """{"returnValue":true,"socketPath":"wss://$HOST:${s.port}/botones"}""")
                        "com.webos.service.connectionmanager/getinfo" ->
                            reply("response", """{"returnValue":true,"wifiInfo":{"macAddress":"aa:bb:cc:dd:ee:ff"}}""")
                        "com.webos.service.tvpower/power/getPowerState" -> reply("response", """{"returnValue":true,"state":"Active"}""")
                        "system.launcher/launch" -> reply("error", """{"returnValue":false}""")
                        else -> reply("response", """{"returnValue":true}""")
                    }
                }
            })
        }
        return s
    }

    @Test
    fun `LG se empareja, manda botones y se apaga`() = runBlocking {
        for (rejectSigned in listOf(false, true)) {
            val log = CopyOnWriteArrayList<String>()
            val buttons = CopyOnWriteArrayList<String>()
            val learned = CopyOnWriteArrayList<Learned>()
            val s = lg(rejectSigned, deny = false, log, buttons)
            val tv = LgClient(HOST, null, s.port, closedPort) { learned += it }
            tv.connect()
            assertEquals(if (rejectSigned) 2 else 1, log.count { it == "register" })
            assertTrue(log.indexOf("ssap://system/getSystemInfo") < log.indexOf("register"))
            eventually("datos") { learned.any { it.macs == listOf("aa:bb:cc:dd:ee:ff") } }
            assertTrue(learned.any { it.token == "clave-lg" } && learned.any { it.name == "LG 55UQ7500" })

            tv.press(RemoteKey.OK)
            tv.press(RemoteKey.N3)
            eventually("botones") { buttons.size == 2 }
            assertEquals(listOf("type:button\nname:ENTER\n\n", "type:button\nname:3\n\n"), buttons)
            tv.type("cine")
            assertTrue("ssap://com.webos.service.ime/insertText" in log)
            tv.press(RemoteKey.POWER)
            assertEquals("ssap://system/turnOff", log.last())
            val e = runCatching { tv.launch(TvApp.DISNEY) }.exceptionOrNull()
            assertTrue("$e", e is TvException.NotSupported && e.message!!.contains("Disney+"))
            assertTrue(tv.isConnected)
            tv.close()
            assertFalse(tv.isConnected)
        }
    }

    @Test
    fun `LG con clave guardada no vuelve a preguntar y el rechazo se explica`() {
        val log = CopyOnWriteArrayList<String>()
        val s = lg(rejectSigned = false, deny = true, log, CopyOnWriteArrayList())
        assertThrows(TvException.Denied::class.java) { runBlocking { LgClient(HOST, null, s.port, closedPort).connect() } }
        assertEquals("no debe insistir si la persona dijo que no", 1, log.count { it == "register" })
        runBlocking { LgClient(HOST, "clave-lg", s.port, closedPort).connect() }
    }

    // --- Búsqueda, red y encendido ---

    @Test
    fun `identifica cada tele y descarta lo que no es`() = runBlocking {
        val roku = server { MockResponse().setBody("<device-info><user-device-name>Cuarto &amp; Sala</user-device-name><serial-number>YN00</serial-number></device-info>") }
        val samsung = server { samsungInfo() }
        val lg = lg(false, false, CopyOnWriteArrayList(), CopyOnWriteArrayList())
        val web = server { MockResponse().setBody("<html>router</html>") }
        val p = closedPort

        suspend fun find(roku: Int = p, samsung: Int = p, lg: Int = p, plain: Int = p, android: Int = p, cast: Int = p) =
            Discovery(roku, samsung, lg, plain, android, cast).identify(HOST)
        assertEquals(TvKind.ROKU to "Cuarto & Sala", find(roku = roku.port)!!.let { it.kind to it.name })
        assertEquals(TvKind.SAMSUNG to "Sala", find(samsung = samsung.port)!!.let { it.kind to it.name })
        assertEquals(TvKind.LG, find(lg = lg.port)!!.kind)
        assertEquals(listOf("YN00", "uuid:s1", "lg-1"), listOf(find(roku = roku.port), find(samsung = samsung.port), find(lg = lg.port)).map { it?.uid })
        val cast = server { MockResponse().setBody("""{"name":"Tele del cuarto"}""") }
        assertEquals("Tele del cuarto", find(android = web.port, cast = cast.port)!!.name)
        assertNull(find(roku = web.port, samsung = web.port, plain = web.port))
        assertNull(find())
    }

    @Test
    fun `recorre la red completa y avisa el avance`() = runBlocking {
        val roku = server { MockResponse().setBody("<device-info><model-name>TCL Roku</model-name></device-info>") }
        val p = closedPort
        val found = CopyOnWriteArrayList<String>()
        var top = 0f
        val lock = Any()
        // En Linux todo 127.0.0.x responde, pero el servidor solo escucha en .1
        Discovery(roku.port, p, p, p, p, p).scan(listOf("127.0.0"), { synchronized(lock) { top = maxOf(top, it) } }, { found += it.host })
        assertEquals(listOf(HOST), found.toList())
        assertEquals(1f, top)
    }

    @Test
    fun `solo habla con la red local`() {
        for (ok in listOf("192.168.1.50", "10.0.0.7", "172.20.10.2", "127.0.0.1")) assertTrue(ok, isLocalAddress(ok))
        for (bad in listOf("8.8.8.8", "172.32.0.1", "example.com", "192.168.1", "192.168.1.300", "", "1.2.3.4.5")) assertFalse(bad, isLocalAddress(bad))
        assertThrows(IOException::class.java) { runBlocking { LocalHttp.get("http://8.8.8.8/") } }
    }

    @Test
    fun `paquete de encendido`() {
        val p = WakeOnLan.packet("a0:b1:c2:d3:e4:f5")!!
        assertEquals(102, p.size)
        assertTrue(p.take(6).all { it == (-1).toByte() })
        assertEquals(listOf(0xA0, 0xB1, 0xC2, 0xD3, 0xE4, 0xF5), p.takeLast(6).map { it.toInt() and 0xFF })
        for (bad in listOf("none", "", "00:00:00:00:00:00", "a0:b1:c2")) assertNull(bad, WakeOnLan.packet(bad))
    }
}
