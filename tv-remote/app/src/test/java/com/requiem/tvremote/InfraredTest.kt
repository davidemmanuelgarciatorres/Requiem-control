package com.requiem.tvremote

import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.ir.IrCode
import com.requiem.tvremote.ir.IrDatabase
import com.requiem.tvremote.ir.IrFinder
import com.requiem.tvremote.ir.IrSet
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import kotlin.math.abs

@RunWith(RobolectricTestRunner::class)
class InfraredTest {
    private val db by lazy {
        IrDatabase(RuntimeEnvironment.getApplication().assets.open("ir_db.json").bufferedReader().readText())
    }

    @Test
    fun `las señales coinciden con una implementacion independiente`() {
        val cases = Reference.json.getJSONObject("ir")
        for (code in cases.keys()) {
            val expected = cases.getJSONArray(code).let { a -> List(a.length()) { a.getInt(it) } }
            val actual = IrCode.parse(code).signal().pattern
            // La referencia trae una sola trama; la nuestra puede repetirla y siempre cierra con silencio.
            val frame = if (expected.size % 2 == 0) expected.dropLast(1) else expected
            assertTrue("$code: muy corta", actual.size > frame.size)
            frame.forEachIndexed { i, us ->
                assertTrue("$code[$i]: ${actual[i]} contra $us", abs(actual[i] - us) <= us * 0.08 + 25)
            }
        }
    }

    /** Vector conocido de RC6: líder, bit de inicio, modo 0, toggle doble y encendido (0x0C) de Philips. */
    @Test
    fun `RC6 encendido de Philips`() {
        val p = IrCode.parse("RC6:0:C").signal().pattern.toList()
        val expected = listOf(
            2664, 888, 444, 888, 444, 444, 444, 444, 444, 1332, 888, 444, 444, 444, 444, 444, 444, 444, 444, 444, 444, 444,
            444, 444, 444, 444, 444, 444, 444, 444, 444, 444, 888, 444, 444, 888, 444, 444,
        )
        // Se reconstruyen los niveles por medio periodo para compararlos sin depender de cómo se juntan los tramos.
        fun levels(list: List<Int>) = list.flatMapIndexed { i, us -> List(us / 444) { i % 2 == 0 } }
        assertEquals(6, levels(p).takeWhile { it }.size)
        val bits = levels(p).drop(8)
        fun bit(at: Int) = bits[at] to bits[at + 1]
        assertEquals("inicio = 1", true to false, bit(0))
        for (i in 1..3) assertEquals("modo 0", false to true, bit(i * 2))
        assertEquals("toggle doble", listOf(false, false, true, true), bits.subList(8, 12))
        val data = (0 until 16).fold(0) { acc, i ->
            val (a, b) = bit(12 + i * 2)
            assertTrue("bit $i mal formado", a != b)
            (acc shl 1) or (if (a) 1 else 0)
        }
        assertEquals(0x000C, data)
        assertEquals(expected.first(), p.first())
    }

    @Test
    fun `RCA encendido manda 0xF 0x2A y su inverso`() {
        val p = IrCode.parse("RCA:F:54").signal().pattern
        assertEquals(4000, p[0]); assertEquals(4000, p[1])
        val bits = (0 until 24).fold(0) { acc, i -> (acc shl 1) or (if (p[3 + 2 * i] > 1500) 1 else 0) }
        assertEquals(0xF2A0D5, bits)
    }

    @Test
    fun `toda la base se puede transmitir`() {
        var count = 0
        for (brand in db.brands) for (set in db.candidates(brand)) {
            assertTrue(brand, RemoteKey.POWER in set.codes)
            for ((key, code) in set.codes) {
                val s = IrCode.parse(code).signal()
                assertTrue("$brand $key frecuencia ${s.frequency}", s.frequency in 30_000..60_000)
                assertEquals("$brand $key debe terminar en silencio", 0, s.pattern.size % 2)
                assertTrue("$brand $key tiene un tramo vacío", s.pattern.all { it > 0 })
                assertTrue("$brand $key dura demasiado", s.pattern.sumOf { it.toLong() } < 2_000_000)
                count++
            }
        }
        assertTrue("$count códigos", count > 3000)
        assertTrue(IrDatabase.COMMON.all { it in db.brands })
    }

    private fun set(name: String, power: String, vol: String) =
        IrSet(name, 0, 1, mapOf(RemoteKey.POWER to power, RemoteKey.VOL_UP to vol))

    @Test
    fun `la prueba guiada no repite encendidos y distingue por volumen`() {
        val f = IrFinder(listOf(set("a", "P1", "V1"), set("b", "P1", "V2"), set("c", "P2", "V3")))
        assertEquals(2, f.total)
        f.yes()
        assertEquals(IrFinder.Step.VOLUME, f.step)
        f.no()
        assertEquals("b", f.current!!.brand)
        f.yes()
        assertEquals(IrFinder.Step.FOUND, f.step)
        assertEquals("b", f.current!!.brand)
    }

    @Test
    fun `se acaba cuando nada responde y se puede retroceder`() {
        val f = IrFinder(listOf(set("a", "P1", "V1"), set("c", "P2", "V3"), set("d", "P3", "V3")))
        repeat(3) { f.no() }
        assertEquals(IrFinder.Step.EXHAUSTED, f.step)
        f.rewind(2)
        assertEquals(IrFinder.Step.POWER, f.step)
        assertEquals("a", f.current!!.brand)
        assertFalse(IrFinder(emptyList()).step == IrFinder.Step.POWER)
    }

    @Test
    fun `sin saber la marca empieza por las mas comunes`() {
        val first = db.allCandidates().take(6).map { it.codes[RemoteKey.POWER] }
        assertTrue("$first", "Samsung32:7:2" in first && "NEC:4:8" in first)
    }
}
