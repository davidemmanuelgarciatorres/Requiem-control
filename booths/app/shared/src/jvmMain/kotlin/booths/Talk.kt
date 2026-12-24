package booths

import java.util.concurrent.TimeUnit
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.channels.ReceiveChannel
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString

sealed interface TalkEvent {
    /** BOOTHS ya oye. */
    data object Ready : TalkEvent
    /** Un trozo de su voz: PCM de 24 kHz, mono, 16 bits. */
    class Audio(val pcm: ByteArray) : TalkEvent
    data class Said(val text: String) : TalkEvent
    /** Lo interrumpieron: hay que callarlo ya. */
    data object Hush : TalkEvent
    /** Terminó de hablar. */
    data object Turn : TalkEvent
    /** Siempre es el último. Con motivo vacío, salió quien llamó. */
    data class End(val reason: String) : TalkEvent
}

/** Una plática en vivo a través del servidor de BOOTHS, que es quien habla con Gemini. */
class Talk internal constructor(base: String, token: String?, locked: Boolean) : AutoCloseable {
    private val inbox = Channel<TalkEvent>(Channel.UNLIMITED)
    val events: ReceiveChannel<TalkEvent> get() = inbox

    private fun end(reason: String) { inbox.trySend(TalkEvent.End(reason)); inbox.close() }

    private val socket = http.newWebSocket(
        Request.Builder().url("$base/api/live?locked=$locked").apply { token?.let { header("Authorization", "Bearer $it") } }.build(),
        object : WebSocketListener() {
            override fun onMessage(webSocket: WebSocket, bytes: ByteString) { inbox.trySend(TalkEvent.Audio(bytes.toByteArray())) }
            override fun onMessage(webSocket: WebSocket, text: String) {
                val m = boothsJson.parseToJsonElement(text).jsonObject
                fun field(name: String) = m[name]?.jsonPrimitive?.contentOrNull.orEmpty()
                when (field("type")) {
                    "listo" -> inbox.trySend(TalkEvent.Ready)
                    "dijo" -> inbox.trySend(TalkEvent.Said(field("text")))
                    "calla" -> inbox.trySend(TalkEvent.Hush)
                    "turno" -> inbox.trySend(TalkEvent.Turn)
                    "fin" -> end(field("reason"))
                }
            }
            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { webSocket.close(1000, null); end("") }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) = end(when (response?.code) {
                null -> Address.unreachable(base)
                403 -> "Este teléfono ya no está emparejado. Abre BOOTHS."
                404 -> "El servidor no conoce las pláticas. Actualízalo."
                else -> "El servidor respondió con un error (${response.code})."
            })
        },
    )

    /** PCM de 16 kHz. Si la red va atrasada más de diez segundos, se descarta en vez de acumularse. */
    fun send(pcm: ByteArray) { if (socket.queueSize() < 320_000) socket.send(pcm.toByteString()) }
    override fun close() { if (!socket.close(1000, null)) socket.cancel(); inbox.close() }

    private companion object {
        val http by lazy {
            OkHttpClient.Builder().connectTimeout(8, TimeUnit.SECONDS).readTimeout(0, TimeUnit.SECONDS).pingInterval(20, TimeUnit.SECONDS)
                .followRedirects(false).build() // el token no debe acabar en otro sitio
        }
    }
}
