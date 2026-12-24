package com.requiem.tvremote.net

import com.requiem.tvremote.core.Learned
import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.RemoteKey.*
import com.requiem.tvremote.core.TvApp
import com.requiem.tvremote.core.TvClient
import com.requiem.tvremote.core.TvException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicInteger

/**
 * LG webOS (2014 en adelante): WebSocket "SSAP". La tele muestra un aviso para aceptar el teléfono y entrega
 * una clave. Los botones van por un segundo socket que la propia tele indica.
 */
class LgClient(
    private val host: String,
    private var clientKey: String?,
    private val securePort: Int = 3001,
    private val plainPort: Int = 3000,
    private var macs: List<String> = emptyList(),
    private val onLearned: (Learned) -> Unit = {},
) : TvClient {
    private var main: Socket? = null
    private var buttons: Socket? = null
    private var scope: CoroutineScope? = null
    private val nextId = AtomicInteger()
    private val pending = ConcurrentHashMap<String, CompletableDeferred<JSONObject>>()

    override val isConnected get() = main?.isOpen == true
    override val apps = TvApp.entries.toSet()
    override val canType = true
    override fun supports(key: RemoteKey) = key == POWER || key == TEXT_ENTER || key == TEXT_BACKSPACE ||
        key.digit != null || key in BUTTONS

    override suspend fun connect() {
        close()
        // Las nuevas exigen cifrado; las viejas solo conocen el puerto sin cifrar.
        val s = reaching {
            try {
                Socket.open("wss://$host:$securePort")
            } catch (e: IOException) {
                Socket.open("ws://$host:$plainPort")
            }
        }
        try {
            reaching { register(s) }
            main = s
            startReading(s)
            openButtons()
            learnDetails()
        } catch (e: Throwable) {
            s.close()
            close()
            throw e
        }
    }

    private suspend fun register(s: Socket) {
        s.send(JSONObject().put("id", "hello").put("type", "hello").put("payload", JSONObject()).toString())
        awaitAnswer(s, "hello")
        // Los modelos nuevos quieren ver esta consulta antes del registro.
        s.send(request("sys_info", "system/getSystemInfo", JSONObject()))
        awaitAnswer(s, "sys_info")?.optJSONObject("payload")?.optString("modelName")?.takeIf { it.isNotBlank() }
            ?.let { onLearned(Learned(name = "LG $it")) }
        s.send(registration(signed = true))
        var signed = true
        val done = withTimeoutOrNull(APPROVAL_MS) {
            for (text in s.incoming) {
                val msg = runCatching { JSONObject(text) }.getOrNull() ?: continue
                if (msg.optString("id") != REGISTER_ID) continue
                when (msg.optString("type")) {
                    "registered" -> {
                        val key = msg.optJSONObject("payload")?.optString("client-key").orEmpty()
                        if (key.isNotEmpty() && key != clientKey) {
                            clientKey = key
                            onLearned(Learned(token = key))
                        }
                        return@withTimeoutOrNull true
                    }
                    "error" -> {
                        val error = msg.optString("error")
                        val userSaidNo = error.contains("403") && error.contains("denied", ignoreCase = true)
                        // El firmware reciente rechaza la firma: se repite sin ella una sola vez.
                        if (signed && !userSaidNo) {
                            signed = false
                            s.send(registration(signed = false))
                        } else throw TvException.Denied("La tele rechazó el permiso. Intenta otra vez y elige «Aceptar» en la tele.")
                    }
                }
            }
            throw TvException.Unreachable()
        }
        if (done != true) throw TvException.Denied("Nadie aceptó el permiso en la tele. Intenta otra vez y elige «Aceptar».")
    }

    /** Saludos previos al registro: si el modelo no los contesta, se sigue adelante. */
    private suspend fun awaitAnswer(s: Socket, id: String): JSONObject? = withTimeoutOrNull(3_000) {
        for (text in s.incoming) {
            val msg = runCatching { JSONObject(text) }.getOrNull() ?: continue
            if (msg.optString("id") == id) return@withTimeoutOrNull msg
        }
        throw TvException.Unreachable()
    }

    private fun registration(signed: Boolean): String {
        val manifest = JSONObject().put("manifestVersion", 1).put("appVersion", "1.1")
        if (signed) {
            manifest.put("permissions", JSONArray(PERMISSIONS))
                .put("signatures", JSONArray().put(JSONObject().put("signatureVersion", 1).put("signature", LgManifest.SIGNATURE)))
                .put("signed", JSONObject(LgManifest.SIGNED))
        } else {
            val extra = JSONObject(LgManifest.SIGNED).getJSONArray("permissions")
            val all = PERMISSIONS + List(extra.length()) { extra.getString(it) }
            manifest.put("permissions", JSONArray(all.toSortedSet().toList()))
        }
        val payload = JSONObject().put("forcePairing", false).put("pairingType", "PROMPT").put("manifest", manifest)
        clientKey?.let { payload.put("client-key", it) }
        return JSONObject().put("type", "register").put("id", REGISTER_ID).put("payload", payload).toString()
    }

    private fun startReading(s: Socket) {
        scope = CoroutineScope(SupervisorJob() + Dispatchers.IO).also {
            it.launch {
                for (text in s.incoming) {
                    val msg = runCatching { JSONObject(text) }.getOrNull() ?: continue
                    pending.remove(msg.optString("id"))?.complete(msg)
                }
                pending.values.forEach { p -> p.completeExceptionally(TvException.Unreachable()) }
                pending.clear()
            }
        }
    }

    private suspend fun openButtons() {
        val path = call("com.webos.service.networkinput/getPointerInputSocket").optString("socketPath")
        if (path.isEmpty()) throw TvException.NotSupported("La LG no abrió el control de botones. Vuelve a intentar.")
        buttons = reaching { Socket.open(path) }
    }

    /** Direcciones de red, para poder prenderla después. No es indispensable: si falla, se ignora. */
    private fun learnDetails(): Job? = scope?.launch {
        runCatching {
            val info = call("com.webos.service.connectionmanager/getinfo")
            val found = listOf("wiredInfo", "wifiInfo")
                .mapNotNull { info.optJSONObject(it)?.optString("macAddress") }
                .filter { WakeOnLan.packet(it) != null }
            if (found.isNotEmpty()) {
                macs = found
                onLearned(Learned(macs = found))
            }
        }
    }

    private suspend fun call(uri: String, payload: JSONObject = JSONObject()): JSONObject {
        val s = main ?: throw TvException.Unreachable()
        val id = "r${nextId.incrementAndGet()}"
        val answer = CompletableDeferred<JSONObject>()
        pending[id] = answer
        reaching { s.send(request(id, uri, payload)) }
        val msg = withTimeoutOrNull(5_000) { answer.await() }
        pending.remove(id)
        if (msg == null) throw TvException.Unreachable()
        val body = msg.optJSONObject("payload") ?: JSONObject()
        if (msg.optString("type") == "error" || !body.optBoolean("returnValue", true)) {
            throw TvException.NotSupported("La LG no pudo hacer eso.")
        }
        return body
    }

    private fun request(id: String, uri: String, payload: JSONObject) =
        JSONObject().put("id", id).put("type", "request").put("uri", "ssap://$uri").put("payload", payload).toString()

    override suspend fun press(key: RemoteKey) {
        when (key) {
            POWER -> power()
            TEXT_ENTER -> call("com.webos.service.ime/sendEnterKey")
            TEXT_BACKSPACE -> call("com.webos.service.ime/deleteCharacters", JSONObject().put("count", 1))
            else -> {
                val name = key.digit?.toString() ?: BUTTONS[key] ?: throw TvException.NotSupported("LG no tiene ese botón.")
                if (buttons?.isOpen != true) openButtons()
                reaching { buttons?.send("type:button\nname:$name\n\n") }
            }
        }
    }

    /** Las LG nuevas siguen conectadas "dormidas"; en ese estado hay que despertarlas, no apagarlas. */
    private suspend fun power() {
        val state = try {
            call("com.webos.service.tvpower/power/getPowerState").optString("state")
        } catch (e: TvException.NotSupported) {
            "Active"
        }
        when (state) {
            "Active Standby", "Suspend" -> {
                if (macs.isEmpty()) throw TvException.CannotWake()
                WakeOnLan.wake(macs, host)
            }
            "Screen Off" -> call("com.webos.service.tvpower/power/turnOnScreen", JSONObject().put("standbyMode", "active"))
            else -> call("system/turnOff")
        }
    }

    override suspend fun type(text: String) {
        call("com.webos.service.ime/insertText", JSONObject().put("text", text).put("replace", 0))
    }

    override suspend fun launch(app: TvApp) {
        try {
            call("system.launcher/launch", JSONObject().put("id", APPS.getValue(app)))
        } catch (e: TvException.NotSupported) {
            throw TvException.NotSupported("No pude abrir ${app.label}. Revisa que esté instalada en la tele.")
        }
    }

    override fun close() {
        buttons?.close()
        main?.close()
        buttons = null
        main = null
        scope?.cancel()
        scope = null
        pending.clear()
    }

    companion object {
        private const val REGISTER_ID = "register_0"
        private const val APPROVAL_MS = 60_000L
        private val BUTTONS = mapOf(
            VOL_UP to "VOLUMEUP", VOL_DOWN to "VOLUMEDOWN", MUTE to "MUTE", CH_UP to "CHANNELUP", CH_DOWN to "CHANNELDOWN",
            UP to "UP", DOWN to "DOWN", LEFT to "LEFT", RIGHT to "RIGHT", OK to "ENTER",
            BACK to "BACK", HOME to "HOME", MENU to "MENU", INPUT to "INPUT_HUB", INFO to "INFO", EXIT to "EXIT",
            PLAY to "PLAY", PAUSE to "PAUSE", STOP to "STOP", REWIND to "REWIND", FORWARD to "FASTFORWARD",
        )
        private val APPS = mapOf(
            TvApp.NETFLIX to "netflix", TvApp.YOUTUBE to "youtube.leanback.v4",
            TvApp.PRIME to "amazon", TvApp.DISNEY to "com.disney.disneyplus-prod",
        )
        private val PERMISSIONS = listOf(
            "LAUNCH", "LAUNCH_WEBAPP", "APP_TO_APP", "CLOSE", "TEST_OPEN", "TEST_PROTECTED", "CONTROL_AUDIO",
            "CONTROL_DISPLAY", "CONTROL_INPUT_JOYSTICK", "CONTROL_INPUT_MEDIA_RECORDING", "CONTROL_INPUT_MEDIA_PLAYBACK",
            "CONTROL_INPUT_TV", "CONTROL_POWER", "CONTROL_TV_SCREEN", "READ_APP_STATUS", "READ_CURRENT_CHANNEL",
            "READ_INPUT_DEVICE_LIST", "READ_NETWORK_STATE", "READ_RUNNING_APPS", "READ_TV_CHANNEL_LIST",
            "WRITE_NOTIFICATION_TOAST", "READ_POWER_STATE", "READ_COUNTRY_INFO", "CONTROL_INPUT_TEXT",
            "CONTROL_MOUSE_AND_KEYBOARD", "READ_INSTALLED_APPS", "READ_SETTINGS",
        )
    }
}
