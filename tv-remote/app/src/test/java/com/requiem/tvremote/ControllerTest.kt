package com.requiem.tvremote

import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.TvClient
import com.requiem.tvremote.core.TvException
import com.requiem.tvremote.core.TvKind
import com.requiem.tvremote.data.TvDevice
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.concurrent.CopyOnWriteArrayList

class FakeClient : TvClient {
    val pressed = CopyOnWriteArrayList<RemoteKey>()
    @Volatile var connects = 0
    @Volatile var reachable = true
    @Volatile var connected = false
    @Volatile var failWith: TvException? = null
    override val isConnected get() = connected
    override fun supports(key: RemoteKey) = true
    override suspend fun connect() {
        connects++
        if (!reachable) throw TvException.Unreachable()
        connected = true
    }
    override suspend fun press(key: RemoteKey) {
        failWith?.let { throw it }
        if (!connected) throw TvException.Unreachable()
        pressed += key
    }
    override fun close() { connected = false }
}

class ControllerTest {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default.limitedParallelism(1))
    private val fake = FakeClient()
    private val woken = CopyOnWriteArrayList<String>()

    private fun controller(onWake: () -> Unit = {}) =
        RemoteController(scope, wakeAttempts = 1, wake = { macs, _ -> woken += macs; onWake() }) { fake }

    @After
    fun stop() = scope.cancel()

    @Test
    fun `conecta solo y manda en orden`() = runBlocking {
        val c = controller()
        c.select(TvDevice(TvKind.ROKU, "x", "192.168.1.5"))
        eventually("listo") { c.link.value == Link.Ready }
        val keys = listOf(RemoteKey.UP, RemoteKey.OK, RemoteKey.BACK)
        keys.forEach(c::press)
        eventually("teclas") { fake.pressed.size == 3 }
        assertEquals(keys, fake.pressed.toList())
        assertEquals(1, fake.connects)
    }

    @Test
    fun `si la conexion se cayo, la siguiente tecla reconecta y se entrega una sola vez`() = runBlocking {
        val c = controller()
        c.select(TvDevice(TvKind.SAMSUNG, "x", "192.168.1.5", token = "t"))
        eventually("listo") { c.link.value == Link.Ready }
        fake.connected = false
        c.press(RemoteKey.VOL_UP)
        eventually("tecla") { fake.pressed.isNotEmpty() }
        eventually("listo") { c.link.value == Link.Ready }
        assertEquals(listOf(RemoteKey.VOL_UP), fake.pressed.toList())
        assertEquals(2, fake.connects)
    }

    @Test
    fun `apagada - la prende por red si conoce su direccion`() = runBlocking {
        fake.reachable = false
        val c = controller(onWake = { fake.reachable = true })
        c.select(TvDevice(TvKind.LG, "x", "192.168.1.5", token = "t", macs = listOf("aa:bb:cc:dd:ee:ff")))
        eventually("falla") { c.link.value is Link.Failed }
        c.press(RemoteKey.POWER)
        eventually("prende") { c.link.value == Link.Ready }
        assertEquals(listOf("aa:bb:cc:dd:ee:ff"), woken.toList())
        assertTrue("prenderla no debe mandar además el botón, porque la apagaría", fake.pressed.isEmpty())
    }

    @Test
    fun `conexion vencida con la tele prendida - el boton la apaga, no la despierta`() = runBlocking {
        val c = controller()
        c.select(TvDevice(TvKind.LG, "x", "192.168.1.5", token = "t", macs = listOf("aa:bb:cc:dd:ee:ff")))
        eventually("listo") { c.link.value == Link.Ready }
        var first = true
        c.submit { tv -> // simula el primer envío perdido
            if (first) { first = false; (tv as FakeClient).connected = false; throw TvException.Unreachable() }
        }
        c.press(RemoteKey.POWER)
        eventually("apaga") { fake.pressed.toList() == listOf(RemoteKey.POWER) }
        assertTrue(woken.isEmpty())
    }

    @Test
    fun `apagada sin direccion conocida - explica que hacer`() = runBlocking {
        fake.reachable = false
        val c = controller()
        c.select(TvDevice(TvKind.SAMSUNG, "x", "192.168.1.5", token = "t"))
        c.press(RemoteKey.POWER)
        eventually("mensaje") { (c.link.value as? Link.Failed)?.message?.contains("Préndela con su botón") == true }
    }

    @Test
    fun `un boton no disponible avisa sin tirar la conexion`() = runBlocking {
        val c = controller()
        c.select(TvDevice(TvKind.ROKU, "x", "192.168.1.5"))
        eventually("listo") { c.link.value == Link.Ready }
        fake.failWith = TvException.NotSupported("no hay")
        c.press(RemoteKey.INFO)
        assertEquals("no hay", c.notices.receive())
        assertEquals(Link.Ready, c.link.value)
    }

    @Test
    fun `una falla inesperada no mata al controlador`() = runBlocking {
        val c = controller()
        c.select(TvDevice(TvKind.ROKU, "x", "192.168.1.5"))
        c.submit { throw IllegalStateException("respuesta rara") }
        eventually("falla") { c.link.value is Link.Failed }
        c.press(RemoteKey.HOME)
        eventually("sigue vivo") { fake.pressed.toList() == listOf(RemoteKey.HOME) }
    }
}
