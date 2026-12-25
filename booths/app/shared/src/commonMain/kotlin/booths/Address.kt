package booths

/** Resultado de revisar la dirección del servidor antes de mandarle nada. */
sealed interface Address {
    data class Ok(val url: String, val encrypted: Boolean) : Address
    data class Bad(val reason: String) : Address

    companion object {
        /** HTTPS vale siempre. HTTP sin cifrar solo dentro de una red privada o de Tailscale, nunca por internet. */
        fun parse(input: String): Address {
            var s = input.trim().trimEnd('/')
            if (s.isEmpty()) return Bad("Escribe la dirección del servidor.")
            val guess = "://" !in s
            if (guess) s = "http://$s"
            val m = Regex("^(https?)://(\\[[0-9a-fA-F:.]+]|[A-Za-z0-9.-]+)(?::(\\d{1,5}))?$").matchEntire(s)
                ?: return Bad("Esa dirección no es válida. Ejemplo: 192.168.1.20:8765")
            val (scheme, host, port) = m.destructured
            if (port.isNotEmpty() && port.toInt() !in 1..65535) return Bad("El puerto no es válido.")
            val end = host.lowercase() + if (port.isEmpty()) "" else ":$port"
            if (scheme == "https") return Ok("https://$end", true)
            if (isPrivate(host.lowercase())) return Ok("http://$end", false)
            return if (guess) Ok("https://$end", true) else Bad("Fuera de tu red hace falta https. Con Tailscale es gratis y va cifrado.")
        }

        fun unreachable(url: String): String =
            if (isHere(url)) "BOOTHS está apagado en este teléfono. Abre Termux y escribe: booths"
            else "No llego al servidor de BOOTHS."

        /** El servidor vive en este mismo teléfono. */
        fun isHere(url: String) = Regex("^http://(127\\.[\\d.]+|localhost)(:\\d+)?$").matches(url)

        fun isPrivate(host: String): Boolean {
            if (host == "localhost" || host.endsWith(".local") || host.endsWith(".ts.net")) return true
            if (host.startsWith("[")) {
                val h = host.trim('[', ']')
                return h == "::1" || h.startsWith("fd") || h.startsWith("fc") || h.startsWith("fe80:")
            }
            val o = host.split('.').map { it.toIntOrNull() ?: return false }
            if (o.size != 4 || o.any { it !in 0..255 }) return false
            return o[0] == 10 || o[0] == 127 || (o[0] == 192 && o[1] == 168) || (o[0] == 172 && o[1] in 16..31) ||
                (o[0] == 169 && o[1] == 254) || (o[0] == 100 && o[1] in 64..127)
        }
    }
}
