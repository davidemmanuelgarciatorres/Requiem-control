package booths

/** Prepara texto para leerlo en voz alta: sin marcas ni direcciones, y en trozos para poder interrumpirlo pronto. */
object Speech {
    fun clean(markdown: String): String = markdown
        .replace(Regex("```.*?```", RegexOption.DOT_MATCHES_ALL), " Te dejo el código en pantalla. ")
        .replace(Regex("!?\\[([^]]*)]\\([^)]*\\)"), "$1")
        .replace(Regex("https?://\\S+"), "enlace")
        .replace(Regex("(?m)^\\s{0,3}(#{1,6}|[-*+]|>)\\s+"), "")
        .replace(Regex("[*_`~|]+"), "")
        .replace(Regex("[ \\t]+"), " ").replace(Regex("\\n{2,}"), "\n").trim()

    fun chunks(markdown: String, max: Int = 300): List<String> {
        val out = mutableListOf<String>()
        for (sentence in clean(markdown).split(Regex("(?<=[.!?…:])\\s+|\\n"))) {
            var rest = sentence.trim()
            while (rest.length > max) {
                val cut = rest.lastIndexOf(' ', max).takeIf { it > 0 } ?: max
                out += rest.take(cut); rest = rest.drop(cut).trim()
            }
            if (rest.isEmpty()) continue
            val last = out.lastOrNull()
            if (last != null && last.length < 40 && last.length + rest.length < max) out[out.lastIndex] = "$last $rest" else out += rest
        }
        return out
    }

    /** Para la voz propia: trozos largos, que suenan más naturales y gastan menos cuota. */
    fun pages(markdown: String, max: Int = 3000): List<String> = chunks(markdown).fold(mutableListOf<String>()) { out, c ->
        val last = out.lastOrNull()
        if (last != null && last.length + c.length < max) out[out.lastIndex] = "$last $c" else out += c
        out
    }

    /** «Para», «cállate»…: se atienden en el propio dispositivo, sin mandar nada. */
    fun isStop(text: String) = text.trim().trim('.', '!', '¡').lowercase() in
        setOf("para", "cállate", "callate", "silencio", "basta", "detente", "alto", "ya", "stop")
}
