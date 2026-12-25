package com.requiem.tvremote.net

import com.requiem.tvremote.core.TvKind
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject
import java.net.Inet4Address
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.Socket as TcpSocket

/** [uid] es propio de cada tele y no cambia con la red; null si la tele no lo dice. */
data class FoundTv(val kind: TvKind, val host: String, val name: String, val uid: String? = null)

/**
 * Busca teles preguntando a cada dirección de la red de la casa. Es más lento que los anuncios automáticos
 * (SSDP/mDNS), pero funciona en los muchos módems que los bloquean y sirve igual para todas las marcas.
 */
class Discovery(
    private val rokuPort: Int = RokuClient.PORT,
    private val samsungPort: Int = 8001,
    private val lgSecurePort: Int = 3001,
    private val lgPlainPort: Int = 3000,
    private val androidPort: Int = AndroidTvClient.PORT,
    private val castPort: Int = 8008,
) {
    /** [onProgress] recibe de 0 a 1; [onFound], cada tele en cuanto aparece. */
    @OptIn(ExperimentalCoroutinesApi::class)
    suspend fun scan(prefixes: List<String>, onProgress: (Float) -> Unit, onFound: (FoundTv) -> Unit) = coroutineScope {
        val io = Dispatchers.IO.limitedParallelism(SCAN_THREADS)
        val hosts = prefixes.flatMap { p -> (1..254).map { "$p.$it" } }
        val done = java.util.concurrent.atomic.AtomicInteger()
        hosts.map { host ->
            async(io) {
                identify(host)?.let(onFound)
                onProgress(done.incrementAndGet() / hosts.size.toFloat())
            }
        }.awaitAll()
        Unit
    }

    /** Busca una tele en particular y termina en cuanto aparece. */
    suspend fun find(prefixes: List<String>, kind: TvKind, uid: String): FoundTv? = coroutineScope {
        val hit = CompletableDeferred<FoundTv?>()
        val search = launch {
            scan(prefixes, onProgress = {}, onFound = { if (it.kind == kind && it.uid == uid) hit.complete(it) })
            hit.complete(null)
        }
        hit.await().also { search.cancel() }
    }

    /** Dice qué tele hay en [host], o null si no hay ninguna conocida. */
    suspend fun identify(host: String): FoundTv? = coroutineScope {
        val ports = listOf(rokuPort, samsungPort, lgSecurePort, lgPlainPort, androidPort)
        val open = ports.map { port -> async(Dispatchers.IO) { port.takeIf { isOpen(host, it) } } }.awaitAll().filterNotNull().toSet()
        if (open.isEmpty()) return@coroutineScope null
        (if (rokuPort in open) roku(host) else null)
            ?: (if (samsungPort in open) samsung(host) else null)
            ?: (if (lgSecurePort in open) lg(host, "wss://$host:$lgSecurePort") else null)
            ?: (if (lgPlainPort in open) lg(host, "ws://$host:$lgPlainPort") else null)
            ?: (if (androidPort in open) FoundTv(TvKind.ANDROID_TV, host, castName(host) ?: "Android TV", certificateId(host, androidPort)) else null)
    }

    private fun isOpen(host: String, port: Int) = runCatching {
        TcpSocket().use { it.connect(InetSocketAddress(host, port), CONNECT_MS) }
    }.isSuccess

    private suspend fun roku(host: String): FoundTv? {
        val (_, xml) = runCatching { LocalHttp.get("http://$host:$rokuPort/query/device-info") }.getOrNull() ?: return null
        if ("<device-info" !in xml) return null
        fun tag(name: String) = Regex("<$name>([^<]+)</$name>").find(xml)?.groupValues?.get(1)?.trim()
            ?.replace("&quot;", "\"")?.replace("&apos;", "'")?.replace("&lt;", "<")?.replace("&gt;", ">")?.replace("&amp;", "&")
        return FoundTv(TvKind.ROKU, host, tag("user-device-name") ?: tag("friendly-device-name") ?: tag("model-name") ?: "Roku", tag("serial-number"))
    }

    private suspend fun samsung(host: String): FoundTv? {
        val device = runCatching { JSONObject(LocalHttp.get("http://$host:$samsungPort/api/v2/").second) }.getOrNull()
            ?.optJSONObject("device") ?: return null
        val name = device.optString("name").ifBlank { device.optString("modelName") }.removePrefix("[TV] ")
        return FoundTv(TvKind.SAMSUNG, host, name.ifBlank { "Samsung" }, device.optString("duid").ifBlank { device.optString("id") }.ifBlank { null })
    }

    private suspend fun lg(host: String, url: String): FoundTv? {
        val socket = runCatching { Socket.open(url) }.getOrNull() ?: return null
        return try {
            socket.send("""{"id":"hello","type":"hello","payload":{}}""")
            val answer = withTimeoutOrNull(3_000) { socket.incoming.receiveCatching().getOrNull() } ?: return null
            val payload = JSONObject(answer).optJSONObject("payload") ?: return null
            if (payload.optString("deviceOS").equals("webOS", true) || payload.optString("deviceType").equals("tv", true)) {
                FoundTv(TvKind.LG, host, "LG webOS", payload.optString("deviceUUID").ifBlank { null })
            } else null
        } catch (e: java.io.IOException) {
            null
        } catch (e: org.json.JSONException) {
            null
        } finally {
            socket.close()
        }
    }

    /** Google Cast suele decir el nombre que la persona le puso a su tele ("Sala"). */
    private suspend fun castName(host: String): String? = runCatching {
        JSONObject(LocalHttp.get("http://$host:$castPort/setup/eureka_info?params=name").second).optString("name")
    }.getOrNull()?.takeIf { it.isNotBlank() }

    companion object {
        private const val CONNECT_MS = 800
        private const val SCAN_THREADS = 48

        /** Solo Wi‑Fi, cable o la zona Wi‑Fi del propio teléfono; nunca los datos móviles. */
        private val LAN_INTERFACE = Regex("(wlan|swlan|ap|softap|eth)[0-9_a-z]*")

        /** Prefijos "192.168.1" de las redes locales a las que está conectado el teléfono. */
        suspend fun localPrefixes(): List<String> = withContext(Dispatchers.IO) {
            runCatching {
                NetworkInterface.getNetworkInterfaces().asSequence()
                    .filter { it.isUp && !it.isLoopback && LAN_INTERFACE.matches(it.name) }
                    .flatMap { it.inetAddresses.asSequence() }
                    .filterIsInstance<Inet4Address>()
                    .filter { it.isSiteLocalAddress }
                    .mapNotNull { it.hostAddress?.substringBeforeLast('.') }
                    .distinct().toList()
            }.getOrDefault(emptyList())
        }
    }
}
