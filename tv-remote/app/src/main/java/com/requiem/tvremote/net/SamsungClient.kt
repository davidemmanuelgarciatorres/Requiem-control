package com.requiem.tvremote.net

import com.requiem.tvremote.core.Learned
import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.RemoteKey.*
import com.requiem.tvremote.core.TvApp
import com.requiem.tvremote.core.TvClient
import com.requiem.tvremote.core.TvException
import kotlinx.coroutines.withTimeoutOrNull
import okio.ByteString.Companion.encodeUtf8
import org.json.JSONObject
import java.io.IOException

/**
 * Samsung Tizen (2016 en adelante): WebSocket. La primera vez la tele pregunta si permite el control y,
 * al aceptar, entrega una clave que se guarda para no volver a preguntar.
 */
class SamsungClient(
    private val host: String,
    private var token: String?,
    private val securePort: Int = 8002,
    private val plainPort: Int = 8001,
    private val onLearned: (Learned) -> Unit = {},
) : TvClient {
    private var socket: Socket? = null

    override val isConnected get() = socket?.isOpen == true
    override val apps = TvApp.entries.toSet()
    override val canType = true
    override fun supports(key: RemoteKey) = key.digit != null || key in KEYS

    override suspend fun connect() {
        close()
        val info = runCatching { JSONObject(LocalHttp.get("http://$host:$plainPort/api/v2/").second) }.getOrNull()
        val device = info?.optJSONObject("device")
        device?.optString("wifiMac")?.takeIf { WakeOnLan.packet(it) != null }?.let { onLearned(Learned(macs = listOf(it))) }

        // Los modelos de 2016 no usan clave y solo escuchan sin cifrar.
        val noToken = device?.optString("TokenAuthSupport") == "false"
        val opened = reaching {
            if (noToken) open(secure = false)
            else try {
                open(secure = true)
            } catch (e: IOException) {
                open(secure = false)
            }
        }
        try {
            handshake(opened)
        } catch (e: Throwable) {
            opened.close()
            throw e
        }
        socket = opened
    }

    private suspend fun open(secure: Boolean): Socket {
        val name = APP_NAME.encodeUtf8().base64Url()
        val query = "/api/v2/channels/samsung.remote.control?name=$name"
        return if (secure) Socket.open("wss://$host:$securePort$query" + (token?.let { "&token=$it" } ?: ""))
        else Socket.open("ws://$host:$plainPort$query")
    }

    private suspend fun handshake(s: Socket) {
        val granted = withTimeoutOrNull(APPROVAL_MS) {
            for (text in s.incoming) {
                val msg = runCatching { JSONObject(text) }.getOrNull() ?: continue
                when (msg.optString("event")) {
                    "ms.channel.connect" -> {
                        val fresh = msg.optJSONObject("data")?.optString("token").orEmpty()
                        if (fresh.isNotEmpty() && fresh != token) {
                            token = fresh
                            onLearned(Learned(token = fresh))
                        }
                        return@withTimeoutOrNull true
                    }
                    "ms.channel.unauthorized" -> throw TvException.Denied(
                        "La tele rechazó el permiso. En la tele: Configuración → General → Administrador de dispositivos " +
                            "externos → Administrador de conexión de dispositivos, y permite «$APP_NAME»."
                    )
                    "ms.channel.timeOut" -> return@withTimeoutOrNull false
                }
            }
            throw TvException.Unreachable() // cerró sin contestar
        }
        if (granted != true) throw TvException.Denied("Nadie aceptó el permiso en la tele. Intenta otra vez y elige «Permitir».")
    }

    override suspend fun press(key: RemoteKey) {
        if (key == TEXT_ENTER) return remote(JSONObject().put("TypeOfRemote", "SendInputEnd"))
        val name = key.digit?.let { "KEY_$it" } ?: KEYS[key] ?: throw TvException.NotSupported("Samsung no tiene ese botón.")
        remote(
            JSONObject().put("Cmd", "Click").put("DataOfCmd", name).put("Option", "false").put("TypeOfRemote", "SendRemoteKey")
        )
    }

    override suspend fun type(text: String) {
        send(
            JSONObject().put("method", "ms.channel.emit")
                .put("params", JSONObject().put("event", "custom.remote.textReceived").put("to", "broadcast"))
        )
        remote(
            JSONObject().put("Cmd", text.encodeUtf8().base64())
                .put("DataOfCmd", "base64").put("TypeOfRemote", "SendInputString")
        )
    }

    override suspend fun launch(app: TvApp) {
        // El identificador cambió con los años: se prueba el nuevo y luego el anterior.
        val ok = APPS.getValue(app).any { id ->
            reaching { LocalHttp.post("http://$host:$plainPort/api/v2/applications/$id") } in 200..299
        }
        if (!ok) throw TvException.NotSupported("No pude abrir ${app.label}. Revisa que esté instalada en la tele.")
    }

    private fun remote(params: JSONObject) = send(JSONObject().put("method", "ms.remote.control").put("params", params))

    private fun send(message: JSONObject) {
        val s = socket ?: throw TvException.Unreachable()
        try {
            s.send(message.toString())
        } catch (e: IOException) {
            throw TvException.Unreachable(e)
        }
    }

    override fun close() {
        socket?.close()
        socket = null
    }

    companion object {
        const val APP_NAME = "Control TV"
        private const val APPROVAL_MS = 45_000L
        private val KEYS = mapOf(
            POWER to "KEY_POWER", VOL_UP to "KEY_VOLUP", VOL_DOWN to "KEY_VOLDOWN", MUTE to "KEY_MUTE",
            CH_UP to "KEY_CHUP", CH_DOWN to "KEY_CHDOWN",
            UP to "KEY_UP", DOWN to "KEY_DOWN", LEFT to "KEY_LEFT", RIGHT to "KEY_RIGHT", OK to "KEY_ENTER",
            BACK to "KEY_RETURN", HOME to "KEY_HOME", MENU to "KEY_MENU", INPUT to "KEY_SOURCE",
            INFO to "KEY_INFO", EXIT to "KEY_EXIT",
            PLAY to "KEY_PLAY", PAUSE to "KEY_PAUSE", STOP to "KEY_STOP", REWIND to "KEY_REWIND", FORWARD to "KEY_FF",
            TEXT_ENTER to "",
        )
        private val APPS = mapOf(
            TvApp.NETFLIX to listOf("3201907018807", "11101200001"),
            TvApp.YOUTUBE to listOf("111299001912"),
            TvApp.PRIME to listOf("3201910019365", "3201512006785"),
            TvApp.DISNEY to listOf("3201901017640"),
        )
    }
}
