package booths

/** Decide cuándo empieza y acaba una orden hablada, a partir del volumen de cada trozo de audio. */
class Endpointer(private val patience: Int = 5000, private val silence: Int = 1100, private val longest: Int = 12_000) {
    enum class State { WAITING, TALKING, DONE, NOTHING }
    var state = State.WAITING; private set
    private var total = 0
    private var voiced = 0
    private var quiet = 0

    fun feed(loud: Boolean, ms: Int): State {
        if (state == State.DONE || state == State.NOTHING) return state
        total += ms
        if (loud) { voiced += ms; quiet = 0 } else quiet += ms
        if (state == State.WAITING && voiced >= 200) state = State.TALKING
        if (state == State.TALKING && (quiet >= silence || total >= longest)) state = State.DONE
        if (state == State.WAITING && total >= patience) state = State.NOTHING
        return state
    }
}

/** Compuerta de sonido: en silencio no se analiza nada, y así apenas gasta batería. Se adapta al ruido del sitio. */
class NoiseGate(private val hold: Int = 1200) {
    private var floor = 200.0
    private var open = 0
    fun isLoud(rms: Double) = rms > maxOf(floor * 2.0, 180.0)
    /** Devuelve si hay que analizar este trozo. */
    fun feed(rms: Double, ms: Int): Boolean {
        val loud = isLoud(rms)
        // Baja rápido y sube despacio: una frase no se confunde con ruido de fondo, pero un ventilador sí acaba siéndolo.
        floor += (rms - floor) * if (rms < floor) 0.2 else 0.01 * ms / 100
        open = if (loud) hold else (open - ms).coerceAtLeast(0)
        return open > 0
    }
}

/** Audio en el formato que espera el reconocimiento: 16 kHz, mono, 16 bits. */
object Sound {
    const val RATE = 16_000
    const val MS = 100
    const val FRAME = RATE * MS / 1000

    fun rms(f: ShortArray): Double = if (f.isEmpty()) 0.0 else kotlin.math.sqrt(f.sumOf { it.toDouble() * it } / f.size)
    fun bytes(pcm: ShortArray) = ByteArray(pcm.size * 2) { (pcm[it / 2].toInt() shr it % 2 * 8).toByte() }
    fun wav(pcm: ShortArray): ByteArray {
        val out = ByteArray(44 + pcm.size * 2)
        fun int(at: Int, v: Int, bytes: Int = 4) { for (k in 0 until bytes) out[at + k] = (v shr 8 * k).toByte() }
        "RIFF".encodeToByteArray().copyInto(out); "WAVEfmt ".encodeToByteArray().copyInto(out, 8); "data".encodeToByteArray().copyInto(out, 36)
        int(4, out.size - 8); int(16, 16); int(20, 1, 2); int(22, 1, 2); int(24, RATE); int(28, RATE * 2); int(32, 2, 2); int(34, 16, 2); int(40, pcm.size * 2)
        bytes(pcm).copyInto(out, 44)
        return out
    }
}

object Orders {
    private val greetings = setOf("oye", "hey", "ey", "ok", "hola")
    private val calls = setOf("bus", "buses", "but", "boot", "boots", "booth", "buzz", "bud")
    /** Palabras corrientes, para que una frase cualquiera se parezca a ellas y no a la fuerza al nombre. Sin ellas saltaba la mitad de las veces. */
    private const val COMMON = "de la que el en y a los se del las un por con no una su para es al lo como más o pero sus le ha me si sin sobre este ya entre cuando todo esta ser son dos " +
        "también fue había era muy años hasta desde está mi porque qué sólo han yo hay vez puede todos así nos ni parte tiene él uno donde bien tiempo mismo ese ahora cada e vida otro después te " +
        "otros aunque esa eso hace otra gobierno tan durante siempre día tanto ella tres sí dijo sido gran país según menos mundo año antes estado quiero mientras caso nada hacer general estaba poco " +
        "estos presidente mayor ante unos les algo hacia casa ellos ayer hecho primera mucho mucha además casi luego gusto pues puse puso voz voces luz luces busca buscar busco buscando bueno buena " +
        "buenas buenos botas bote votos voto busto vamos venga vale mira oiga claro entonces mañana noche tarde trabajo agua comida coche calle ciudad gente niño niña madre padre hermano hermana amigo " +
        "amiga libro mesa puerta música televisión teléfono dinero escuela perro gato gracias favor vos usted ustedes nosotros autobús pasa pasan puedo puedes quieres tienes tengo voy vas va vengo " +
        "viene ven dame dime sabes creo ver mal mejor nuevo nueva perdí llega abre cierra pon pausa sube baja estoy estás están cómo quién cuál dónde"
    /** El modelo local no conoce la palabra «Booths»: se buscan las que suenan casi igual. */
    val GRAMMAR = (greetings + calls + COMMON.split(' ') + "[unk]").distinct().joinToString(",", "[", "]") { "\"$it\"" }
    private val name = Regex("^[\\s¡¿,.]*(?:(?:oye|hey|ey|ok|hola)[\\s,]+)?(?:booths?|bu(?:th|d|t|z|g)s?|pubs?|put|butz|buzz|boots?|bus|vuts?)\\b[\\s,.:;!¡?]*", RegexOption.IGNORE_CASE)
    private val yes = Regex("^(si|sip|claro|dale|adelante|hazlo|ok|okey|vale|confirmo|apruebo|procede)( por favor| hazlo| claro)?$")
    private val no = Regex("^(no|nop|cancela|cancelalo|mejor no|dejalo|detente|para|stop)( gracias| lo hagas)?$")

    /** ¿Lo oído empieza por el nombre? En mitad de una frase («perdí el bus») no cuenta. */
    fun isCall(text: String): Boolean = text.split(' ').filter { it.isNotEmpty() }.dropWhile { it in greetings }.firstOrNull() in calls
    /** Quita el nombre del principio: «Booths, pon música» → «pon música». */
    fun withoutName(text: String) = text.replace(name, "").trim()
    /** El reconocedor del teléfono, más tosco, confunde «pon» con palabras por las que ninguna orden empieza. */
    fun fromPhone(text: String) = withoutName(text).replace(Regex("^(?:con|don|pan|pong|pom|ponte) (?=\\S)"), "pon ")
    private fun bare(text: String) = AppRules.plain(text).filter { it.isLetter() || it == ' ' }.replace(Regex(" +"), " ").trim()
    private val talk = Regex(
        "^(?:por favor )?(?:(?:unete|unetenos|entra|metete|sumate|participa|escucha|acompa[ñn]anos|acompa[ñn]ame|quedate)(?: (?:a|en|con))?(?: (?:la|esta|nuestra|mi|una))?|modo) " +
            "(?:platica|conversacion|reunion|charla|junta|debate)(?: (?:y|con|por favor|que|para)\\b.*)?$",
    )
    /** «Únete a la plática». Las reuniones por videollamada son otra cosa: eso es abrir una app. */
    fun isTalk(text: String) = bare(text).let { talk.matches(it) && !Regex("\\b(zoom|meet|teams|discord|whatsapp|videollamada|llamada)\\b").containsMatchIn(it) }
    fun yesNo(text: String): Boolean? {
        val t = bare(text)
        return if (yes.matches(t)) true else if (no.matches(t)) false else null
    }
}

/** Qué se puede tocar en otras apps sin preguntar. Lo decide el teléfono, no el modelo. */
object AppRules {
    private val sensitive = Regex(
        "\\b(envi(ar|a|o)|send|public(ar|a)|post(ear)?|tweet|repost|comentar|respond(er|e)|reply|compr(ar|a)|buy|pag(ar|a|o)|pay|checkout|pedir|order|" +
            "transfer(ir|encia)?|elimin(ar|a)|borr(ar|a)|delete|remove|llam(ar|a|ada)|call|videollamada|suscrib(irse|irme|ete|ir)|subscribe|seguir|follow|compartir|share|" +
            "acept(ar|o)|accept|permitir|allow|confirm(ar|a)?|autorizar|reserv(ar|a)|book|donar|donate|instalar|install|cerrar sesion|log ?out|sign ?out|" +
            "me gusta|like|bloquear|block|denunciar|report|actualizar plan|prueba gratis|free trial)\\b",
    )
    private val blocked = Regex(
        "(^android$|settings|packageinstaller|permissioncontroller|securitycenter|com\\.android\\.vending|com\\.termux|^booths\\.|systemui|" +
            "bank|banc[oa]|bbva|santander|banamex|citi|hsbc|paypal|wallet|walletnfc|mercadopago|nequi|daviplata|revolut|nubank|\\.nu\\.|crypto|binance|coinbase|" +
            "authenticator|1password|bitwarden|lastpass|dashlane|keepass|password)", RegexOption.IGNORE_CASE,
    )

    fun plain(s: String) = s.lowercase().map { c -> "áàäâ".indexOf(c).let { if (it >= 0) 'a' else c } }.joinToString("")
        .replace(Regex("[éèëê]"), "e").replace(Regex("[íìïî]"), "i").replace(Regex("[óòöô]"), "o").replace(Regex("[úùüû]"), "u")

    /** Un botón corto con esas palabras, o cualquiera que las lleve al principio. El título largo de un vídeo no cuenta. */
    fun isSensitive(label: String): Boolean {
        val t = plain(label.replace(Regex("([a-z])([A-Z])"), "$1 $2")).replace('_', ' ').trim()
        if (t.isEmpty()) return true // un botón sin nombre puede ser cualquier cosa
        return sensitive.containsMatchIn(if (t.length <= 40) t else t.split(' ').take(4).joinToString(" "))
    }
    fun isBlocked(pkg: String) = blocked.containsMatchIn(pkg)
    fun isSearchField(label: String) = Regex("busc|search|url|query|direccion web|explor").containsMatchIn(plain(label))
}
