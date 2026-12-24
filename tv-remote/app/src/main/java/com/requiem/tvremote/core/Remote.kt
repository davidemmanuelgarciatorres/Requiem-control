package com.requiem.tvremote.core

/** Botones que la interfaz conoce. Cada tipo de tele los traduce a su propio idioma. */
enum class RemoteKey {
    POWER, VOL_UP, VOL_DOWN, MUTE, CH_UP, CH_DOWN,
    UP, DOWN, LEFT, RIGHT, OK, BACK, HOME, MENU, INPUT, INFO, EXIT,
    PLAY, PAUSE, STOP, REWIND, FORWARD,
    N0, N1, N2, N3, N4, N5, N6, N7, N8, N9,
    HDMI1, HDMI2, HDMI3, HDMI4, ANTENNA,
    TEXT_ENTER, TEXT_BACKSPACE;

    /** 0..9 si es un número, o null. */
    val digit: Int? get() = if (this in N0..N9) ordinal - N0.ordinal else null

    companion object {
        fun digit(n: Int): RemoteKey = entries[N0.ordinal + n]
    }
}

enum class TvApp(val label: String) {
    NETFLIX("Netflix"), YOUTUBE("YouTube"), PRIME("Prime Video"), DISNEY("Disney+")
}

enum class TvKind(val label: String) {
    ROKU("Roku"), SAMSUNG("Samsung"), LG("LG webOS"), ANDROID_TV("Android TV / Google TV"), INFRARED("Infrarrojo")
}

/** Errores que se le muestran tal cual a la persona. */
sealed class TvException(message: String, cause: Throwable? = null) : Exception(message, cause) {
    class Unreachable(cause: Throwable? = null) :
        TvException("No encuentro la tele. Revisa que esté prendida y en el mismo Wi‑Fi que tu teléfono.", cause)

    class Denied(message: String) : TvException(message)
    class NeedsPairing : TvException("Hay que emparejar la tele con un código.")
    class WrongCode : TvException("El código no coincide. Escríbelo tal como sale en la tele.")
    class CannotWake : TvException(
        "La tele está apagada y no se dejó prender por Wi‑Fi. Préndela con su botón y activa en sus ajustes el " +
            "encendido desde el celular («Encender con dispositivo móvil» o parecido)."
    )
    class NotSupported(message: String) : TvException(message)
}

/** Una tele con la que se puede hablar. Las funciones suspend lanzan [TvException] si algo falla. */
interface TvClient {
    val isConnected: Boolean
    val apps: Set<TvApp> get() = emptySet()
    val canType: Boolean get() = false

    /** Entradas (HDMI…) que se eligen de una lista. Vacío: el botón de entrada manda [RemoteKey.INPUT]. */
    val inputs: List<RemoteKey> get() = emptyList()

    fun supports(key: RemoteKey): Boolean
    suspend fun connect()
    suspend fun press(key: RemoteKey)
    suspend fun type(text: String): Unit = throw TvException.NotSupported("Esta tele no acepta texto desde el teléfono.")
    suspend fun launch(app: TvApp): Unit = throw TvException.NotSupported("Esta tele no permite abrir apps desde aquí.")
    fun close()
}

/** Lo que la tele nos da al emparejar o conectar, y conviene guardar. */
data class Learned(val token: String? = null, val macs: List<String> = emptyList(), val name: String? = null)
