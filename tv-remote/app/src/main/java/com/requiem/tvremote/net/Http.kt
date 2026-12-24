package com.requiem.tvremote.net

import android.annotation.SuppressLint
import com.requiem.tvremote.core.TvException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import okhttp3.ConnectionSpec
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.io.IOException
import java.net.InetAddress
import java.security.SecureRandom
import java.security.cert.X509Certificate
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager

/** Direcciones IPv4 de red local: las únicas con las que esta app acepta hablar. */
fun isLocalAddress(host: String): Boolean {
    val parts = host.split('.').map { it.toIntOrNull() ?: return false }
    if (parts.size != 4 || parts.any { it !in 0..255 }) return false
    val address = InetAddress.getByAddress(ByteArray(4) { parts[it].toByte() })
    return address.isSiteLocalAddress || address.isLinkLocalAddress || address.isLoopbackAddress
}

/**
 * Las teles usan certificados hechos por ellas mismas, así que no hay autoridad con la cual comprobarlos.
 * Por eso se aceptan, pero solo para direcciones de la red local (ver [LocalHttp.client]).
 */
@SuppressLint("CustomX509TrustManager", "TrustAllX509TrustManager")
internal object TrustTv : X509TrustManager {
    override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) = Unit
    override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) = Unit
    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
}

object LocalHttp {
    @SuppressLint("BadHostnameVerifier")
    val client: OkHttpClient = run {
        val ssl = SSLContext.getInstance("TLS").apply { init(null, arrayOf(TrustTv), SecureRandom()) }
        OkHttpClient.Builder()
            .sslSocketFactory(ssl.socketFactory, TrustTv)
            .hostnameVerifier { host, _ -> isLocalAddress(host) }
            .connectionSpecs(listOf(ConnectionSpec.MODERN_TLS, ConnectionSpec.COMPATIBLE_TLS, ConnectionSpec.CLEARTEXT))
            .followRedirects(false)
            .followSslRedirects(false)
            .connectTimeout(4, TimeUnit.SECONDS)
            .readTimeout(5, TimeUnit.SECONDS)
            .writeTimeout(5, TimeUnit.SECONDS)
            .addInterceptor { chain ->
                val host = chain.request().url.host
                if (!isLocalAddress(host)) throw IOException("Dirección fuera de la red local: $host")
                chain.proceed(chain.request())
            }
            .build()
    }

    /** Código HTTP y cuerpo; lanza IOException si no hubo respuesta. */
    suspend fun get(url: String): Pair<Int, String> = call(Request.Builder().url(url).build())

    suspend fun post(url: String): Int =
        call(Request.Builder().url(url).post(ByteArray(0).toRequestBody()).build()).first

    private suspend fun call(request: Request): Pair<Int, String> = withContext(Dispatchers.IO) {
        client.newCall(request).execute().use { it.code to (it.body?.string() ?: "") }
    }
}

/** WebSocket con los mensajes entrantes en un canal, para leerlos en orden desde una corrutina. */
class Socket private constructor() {
    val incoming = Channel<String>(Channel.UNLIMITED)
    private lateinit var ws: WebSocket
    private val opened = CompletableDeferred<Unit>()

    @Volatile
    var isOpen = false
        private set

    fun send(text: String) {
        if (!isOpen || !ws.send(text)) throw IOException("La conexión con la tele se cerró")
    }

    fun close() {
        isOpen = false
        incoming.close()
        if (!ws.close(1000, null)) ws.cancel()
    }

    private inner class Listener : WebSocketListener() {
        override fun onOpen(webSocket: WebSocket, response: Response) {
            isOpen = true
            opened.complete(Unit)
        }

        override fun onMessage(webSocket: WebSocket, text: String) {
            incoming.trySend(text)
        }

        override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
            webSocket.close(1000, null)
            end(IOException("La tele cerró la conexión"))
        }

        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
            end(if (t is IOException) t else IOException(t))
        }

        private fun end(error: IOException) {
            isOpen = false
            opened.completeExceptionally(error)
            incoming.close()
        }
    }

    companion object {
        private val wsClient by lazy {
            // El ping detecta cuando apagan la tele o se cae el Wi‑Fi.
            LocalHttp.client.newBuilder().readTimeout(0, TimeUnit.SECONDS).pingInterval(15, TimeUnit.SECONDS).build()
        }

        suspend fun open(url: String): Socket {
            val socket = Socket()
            socket.ws = wsClient.newWebSocket(Request.Builder().url(url).build(), socket.Listener())
            try {
                withTimeout(8_000) { socket.opened.await() }
            } catch (e: TimeoutCancellationException) {
                socket.ws.cancel()
                throw IOException("La tele no contestó a tiempo", e)
            } catch (e: Throwable) {
                socket.ws.cancel()
                throw e
            }
            return socket
        }
    }
}

/** Traduce fallas de red a un mensaje entendible. */
internal suspend fun <T> reaching(block: suspend () -> T): T = try {
    block()
} catch (e: IOException) {
    throw TvException.Unreachable(e)
}
