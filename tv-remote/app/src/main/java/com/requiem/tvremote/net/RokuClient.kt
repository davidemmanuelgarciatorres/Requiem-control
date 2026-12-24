package com.requiem.tvremote.net

import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.RemoteKey.*
import com.requiem.tvremote.core.TvApp
import com.requiem.tvremote.core.TvClient
import com.requiem.tvremote.core.TvException
import java.net.URLEncoder

/** Roku External Control Protocol: HTTP simple en el puerto 8060, sin emparejar. */
class RokuClient(host: String, port: Int = PORT) : TvClient {
    private val base = "http://$host:$port"

    @Volatile
    override var isConnected = false
        private set

    override val apps = TvApp.entries.toSet()
    override val canType = true
    override val inputs = listOf(HDMI1, HDMI2, HDMI3, HDMI4, ANTENNA)
    override fun supports(key: RemoteKey) = key.digit != null || key in KEYS

    override suspend fun connect() {
        val (code, _) = reaching { LocalHttp.get("$base/query/device-info") }
        check(code)
        isConnected = true
    }

    override suspend fun press(key: RemoteKey) {
        val name = key.digit?.let { "Lit_$it" } ?: KEYS[key]
            ?: throw TvException.NotSupported("Roku no tiene ese botón.")
        post("keypress/$name")
    }

    override suspend fun type(text: String) {
        // Roku recibe una letra por petición.
        var i = 0
        while (i < text.length) {
            val cp = text.codePointAt(i)
            val char = String(Character.toChars(cp))
            post("keypress/Lit_" + URLEncoder.encode(char, "UTF-8").replace("+", "%20"))
            i += Character.charCount(cp)
        }
    }

    override suspend fun launch(app: TvApp) = post("launch/${APPS.getValue(app)}")

    private suspend fun post(path: String) {
        val code = try {
            reaching { LocalHttp.post("$base/$path") }
        } catch (e: TvException) {
            isConnected = false
            throw e
        }
        if (code == 404 && path.startsWith("launch/")) throw TvException.NotSupported("Esa app no está instalada en la tele.")
        check(code)
    }

    private fun check(code: Int) {
        if (code == 401 || code == 403) throw TvException.Denied(
            "La Roku no acepta controles por Wi‑Fi. En la tele: Configuración → Sistema → Configuración avanzada " +
                "del sistema → Control por aplicaciones móviles → Acceso a la red → Predeterminado."
        )
        if (code !in 200..299) throw TvException.NotSupported("La Roku rechazó la orden (código $code).")
    }

    override fun close() {
        isConnected = false
    }

    companion object {
        const val PORT = 8060
        private val KEYS = mapOf(
            POWER to "Power", VOL_UP to "VolumeUp", VOL_DOWN to "VolumeDown", MUTE to "VolumeMute",
            CH_UP to "ChannelUp", CH_DOWN to "ChannelDown",
            UP to "Up", DOWN to "Down", LEFT to "Left", RIGHT to "Right", OK to "Select",
            BACK to "Back", HOME to "Home", MENU to "Info",
            PLAY to "Play", PAUSE to "Play", REWIND to "Rev", FORWARD to "Fwd",
            HDMI1 to "InputHDMI1", HDMI2 to "InputHDMI2", HDMI3 to "InputHDMI3", HDMI4 to "InputHDMI4",
            ANTENNA to "InputTuner", TEXT_ENTER to "Enter", TEXT_BACKSPACE to "Backspace",
        )
        private val APPS = mapOf(
            TvApp.NETFLIX to "12", TvApp.YOUTUBE to "837", TvApp.PRIME to "13", TvApp.DISNEY to "291097",
        )
    }
}
