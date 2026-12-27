package booths

import java.io.ByteArrayInputStream
import javax.sound.sampled.AudioSystem
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class ListeningTest {
    private fun Endpointer.play(vararg parts: Pair<Boolean, Int>): Endpointer.State {
        for ((loud, ms) in parts) repeat(ms / 100) { feed(loud, 100) }
        return state
    }

    @Test fun `la orden acaba con el silencio y no con una pausa corta`() {
        assertEquals(Endpointer.State.TALKING, Endpointer().play(true to 800, false to 700, true to 500, false to 900))
        assertEquals(Endpointer.State.DONE, Endpointer().play(true to 800, false to 1200))
        assertEquals(Endpointer.State.NOTHING, Endpointer().play(true to 100, false to 5000))
        assertEquals(Endpointer.State.DONE, Endpointer().play(true to 12_000)) // con música de fondo también termina
    }

    @Test fun `en silencio no se analiza nada y el ruido constante acaba siendo silencio`() {
        val g = NoiseGate()
        assertFalse((1..50).any { g.feed(60.0, 100) })
        assertTrue(g.feed(2500.0, 100)); assertTrue(g.feed(60.0, 100)) // aguanta entre palabras
        repeat(20) { g.feed(60.0, 100) }; assertFalse(g.feed(60.0, 100))
        val fan = NoiseGate(); repeat(600) { fan.feed(700.0, 100) }
        assertFalse(fan.feed(700.0, 100)); assertTrue(fan.feed(3000.0, 100))
    }

    @Test fun `solo cuenta el nombre al principio de la frase`() {
        for (s in listOf("bus", "oye bus [unk]", "buzz pon música", "hey boots")) assertTrue(Orders.isCall(s), s)
        for (s in listOf("", "[unk]", "perdí el bus", "hola", "oye [unk] bus")) assertFalse(Orders.isCall(s), s)
        assertEquals("pon Thriller en Trebel", Orders.withoutName("Booths, pon Thriller en Trebel"))
        assertEquals("pausa", Orders.withoutName("¡Oye, Boots! pausa")); assertEquals("", Orders.withoutName("Booths."))
        assertEquals("pon cielito lindo en música prueba", Orders.fromPhone("but con cielito lindo en música prueba")); assertEquals("con", Orders.fromPhone("bus con"))
        assertEquals("busca gatos", Orders.withoutName("busca gatos")); assertEquals("pon la 5", Orders.withoutName("Buzz: pon la 5"))
    }

    @Test fun `entra en la platica solo si se lo piden`() {
        for (s in listOf("únete a la plática", "Únete a la conversación, por favor.", "escucha la reunión", "métete en la plática y opina", "modo plática", "acompáñanos en la junta", "participa en esta charla"))
            assertTrue(Orders.isTalk(s), s)
        for (s in listOf("escucha, apunta que tengo reunión mañana", "entra a la reunión de Zoom", "escucha la conversación con Ana en WhatsApp", "recuérdame la reunión", "¿a qué hora es la reunión?", "pon la plática", ""))
            assertFalse(Orders.isTalk(s), s)
    }

    @Test fun `un permiso solo vale con un si claro`() {
        assertEquals(true, Orders.yesNo("Sí, hazlo.")); assertEquals(false, Orders.yesNo("¡No!"))
        for (s in listOf("", "sí pero mañana", "no sé", "pon música")) assertNull(Orders.yesNo(s), s)
    }

    @Test fun `el audio se envia como un WAV valido`() {
        val pcm = ShortArray(1600) { (it * 7 - 3000).toShort() }
        val a = AudioSystem.getAudioInputStream(ByteArrayInputStream(Sound.wav(pcm)))
        assertEquals(16_000f, a.format.sampleRate); assertEquals(1, a.format.channels); assertEquals(1600L, a.frameLength)
        val b = a.readAllBytes(); assertEquals(pcm[5], (b[10].toInt() and 255 or (b[11].toInt() shl 8)).toShort())
        assertEquals(0.0, Sound.rms(ShortArray(100))); assertEquals(1000.0, Sound.rms(ShortArray(100) { 1000 }))
    }

    @Test fun `los botones con consecuencias piden permiso`() {
        for (s in listOf("Enviar", "send_button", "sendButton", "Comprar ahora", "Botón de enviar mensaje a Ana García López del trabajo", "Eliminar", "Llamar", "Publicar", "Suscribirse", "Me gusta", "Realizar transferencia", "", "Aceptar"))
            assertTrue(AppRules.isSensitive(s), s)
        for (s in listOf("Buscar", "Reproducir", "Saltar anuncio", "Michael Jackson - Thriller (Official 4K Video)", "Inicio", "Siguiente", "Tutorial completo de cocina: cómo comprar pescado fresco y barato"))
            assertFalse(AppRules.isSensitive(s), s)
    }

    @Test fun `no se manejan bancos ni claves ni ajustes`() {
        for (p in listOf("com.bbva.bancomer", "com.mercadopago.wallet", "com.android.settings", "com.google.android.apps.walletnfcrel", "com.miui.securitycenter", "booths.assistant", "com.termux", "com.nu.production", "com.x8bit.bitwarden", "com.android.vending", "com.android.systemui"))
            assertTrue(AppRules.isBlocked(p), p)
        for (p in listOf("com.google.android.youtube", "com.mmm.trebelmusic", "com.zhiliaoapp.musically", "com.spotify.music", "com.android.chrome"))
            assertFalse(AppRules.isBlocked(p), p)
        assertTrue(AppRules.isSearchField("Buscar en YouTube")); assertFalse(AppRules.isSearchField("Escribe un mensaje"))
    }
}
