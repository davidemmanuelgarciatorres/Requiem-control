package booths

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertIs
import kotlin.test.assertNull
import kotlin.test.assertTrue

class SharedTest {
    @Test fun servidorEnElPropioTelefono() {
        assertTrue("Termux" in Address.unreachable(ok("127.0.0.1:8765").url))
        assertFalse(Address.isHere("http://127.0.0.1.malo.com:8765"))
        assertTrue("Termux" !in Address.unreachable(ok("192.168.1.20:8765").url))
    }

    private fun ok(s: String) = assertIs<Address.Ok>(Address.parse(s))

    @Test fun `el token nunca viaja sin cifrar por internet`() {
        assertEquals("http://192.168.1.20:8765", ok("192.168.1.20:8765").url)
        assertFalse(ok("http://100.101.2.3:8765").encrypted)
        assertEquals("https://mi-casa.example.com", ok("mi-casa.example.com/").url)
        assertEquals("http://pc.tail1234.ts.net:8765", ok("pc.tail1234.ts.net:8765").url)
        for (bad in listOf("http://example.com", "http://8.8.8.8:8765", "http://192.168.1.1.evil.com", "http://192.168.1.1@evil.com", "http://172.32.0.1",
            "ftp://10.0.0.1", "http://10.0.0.1/otra", "", "10.0.0.1:99999", "http://10.0.0.999")) assertIs<Address.Bad>(Address.parse(bad), bad)
    }

    @Test fun `los eventos cortados en lineas se unen`() {
        val p = SseParser()
        assertNull(p.line("data: {\"type\":")); assertNull(p.line(": comentario")); assertNull(p.line("data: \"ping\"}"))
        assertEquals("{\"type\":\n\"ping\"}", p.line("")); assertNull(p.line(""))
        assertEquals(RunEvent.Ignored, RunEvent.parse("{\"type\":\"algo_futuro\",\"x\":1}"))
    }

    @Test fun `una reconexion no duplica texto ni acciones`() {
        val a = Action("a", "r", "device_timer", "dispositivo", device = "yo")
        val live = LiveRun(Run("r", status = "en_marcha")).apply(RunEvent.Text("Ho")).apply(RunEvent.Text("la")).apply(RunEvent.ActionChanged(a))
        assertEquals("Hola", live.text)
        assertTrue(live.run.actions.single().isFor("yo")); assertFalse(live.run.actions.single().isFor("otro"))
        val again = live.apply(RunEvent.Snapshot(live.run, "Hola, ")).apply(RunEvent.Text("David")).apply(RunEvent.ActionChanged(a.copy(status = "hecha")))
        assertEquals("Hola, David", again.text); assertEquals("hecha", again.run.actions.single().status)
    }

    @Test fun `la voz no lee marcas ni direcciones`() {
        assertEquals("Título\nMira esto y enlace\nuno", Speech.clean("## Título\n\nMira **esto** y https://x.y/z\n- uno"))
        assertTrue(Speech.chunks("palabra ".repeat(200)).all { it.length <= 300 })
        assertEquals("palabra ".repeat(200).trim(), Speech.chunks("palabra ".repeat(200)).joinToString(" "))
        val long = "Una frase que mide bastante más de cuarenta letras seguidas. ".repeat(20).trim()
        assertEquals(listOf(long), Speech.pages(long)); assertTrue(Speech.pages(long, 500).let { it.size == 3 && it.joinToString(" ") == long })
        assertTrue(Speech.isStop("¡Cállate!")); assertFalse(Speech.isStop("para mañana compra pan"))
    }
}
