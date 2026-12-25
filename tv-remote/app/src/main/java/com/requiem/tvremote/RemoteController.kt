package com.requiem.tvremote

import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.TvClient
import com.requiem.tvremote.core.TvException
import com.requiem.tvremote.core.TvKind
import com.requiem.tvremote.data.TvDevice
import com.requiem.tvremote.net.WakeOnLan
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

sealed interface Link {
    data object Idle : Link
    data class Connecting(val hint: String?) : Link
    data object Ready : Link
    /** [unreachable]: no contestó nadie en su dirección (apagada, otra red, o el módem se la cambió). */
    data class Failed(val message: String, val unreachable: Boolean = false) : Link

    /** Android TV pide código; la interfaz abre el emparejamiento. */
    data object NeedsPairing : Link
}

/**
 * Mantiene la conexión con la tele elegida y manda las órdenes en fila, una por una. Si la conexión se cayó
 * (la tele se durmió, cambió el Wi‑Fi), la siguiente orden reconecta sola.
 */
class RemoteController(
    private val scope: CoroutineScope,
    private val wakeAttempts: Int = 8,
    private val wake: suspend (List<String>, String) -> Unit = WakeOnLan::wake,
    private val createClient: (TvDevice) -> TvClient,
) {
    private val _link = MutableStateFlow<Link>(Link.Idle)
    val link: StateFlow<Link> = _link

    /** Avisos sueltos ("esa app no está instalada") que no cambian el estado de la conexión. */
    val notices = Channel<String>(4, BufferOverflow.DROP_OLDEST)

    private var device: TvDevice? = null
    var client: TvClient? = null
        private set
    private var worker: Job? = null
    private var queue = newQueue()

    // Si alguien deja apretado el volumen y la tele va lenta, se descartan las órdenes viejas.
    private fun newQueue() = Channel<suspend (TvClient) -> Unit>(12, BufferOverflow.DROP_OLDEST)

    fun select(target: TvDevice?) {
        disconnect()
        device = target
        client = target?.let(createClient)
        if (target != null) start()
    }

    /** Datos nuevos (nombre, clave) de la misma tele: no hace falta reconectar. */
    fun refresh(updated: TvDevice) {
        if (device?.id == updated.id) device = updated
    }

    /** Se llama al volver a la app. */
    fun start() {
        val c = client ?: return
        if (worker?.isActive == true) return
        queue = newQueue()
        val q = queue
        worker = scope.launch {
            guarded { ensureConnected(c) }
            for (order in q) guarded { run(c, order) }
        }
    }

    fun disconnect() {
        worker?.cancel()
        worker = null
        client?.close()
        _link.value = Link.Idle
    }

    fun press(key: RemoteKey) {
        if (key == RemoteKey.POWER) return power()
        submit { it.press(key) }
    }

    fun submit(order: suspend (TvClient) -> Unit) {
        if (worker?.isActive != true) start()
        queue.trySend(order)
    }

    private fun power() = submit { c ->
        val wasConnected = c.isConnected
        try {
            if (!wasConnected) c.connect()
            c.press(RemoteKey.POWER)
        } catch (e: TvException.Unreachable) {
            // Si la conexión solo estaba vencida, la tele sigue prendida: reconectar y mandar el botón.
            if (wasConnected && reconnects(c)) {
                c.press(RemoteKey.POWER)
                return@submit
            }
            // Apagada del todo: si conocemos su dirección de red, se le manda la señal de encendido.
            val d = device
            if (d == null || d.macs.isEmpty()) throw if (d?.kind == TvKind.SAMSUNG || d?.kind == TvKind.LG) TvException.CannotWake() else e
            wakeUp(c, d)
        }
    }

    private suspend fun reconnects(c: TvClient): Boolean = try {
        c.connect()
        true
    } catch (_: TvException.Unreachable) {
        false
    }

    private suspend fun wakeUp(c: TvClient, d: TvDevice) {
        _link.value = Link.Connecting("Prendiendo la tele…")
        repeat(wakeAttempts) {
            wake(d.macs, d.host)
            delay(1_500)
            try {
                c.connect()
                return
            } catch (_: TvException.Unreachable) {
                // sigue arrancando
            }
        }
        throw TvException.CannotWake()
    }

    private suspend fun run(c: TvClient, order: suspend (TvClient) -> Unit) {
        try {
            order(c)
        } catch (e: TvException.Unreachable) {
            if (device?.kind == TvKind.INFRARED) throw e
            // La conexión pudo haberse caído sin avisar: un intento más con una nueva.
            ensureConnected(c)
            order(c)
        }
    }

    private suspend fun ensureConnected(c: TvClient) {
        if (c.isConnected) return
        val d = device
        val askFirst = d != null && d.token == null && (d.kind == TvKind.SAMSUNG || d.kind == TvKind.LG)
        if (d?.kind != TvKind.INFRARED) {
            _link.value = Link.Connecting(if (askFirst) "Mira la tele y acepta el permiso" else null)
        }
        c.connect()
    }

    private suspend fun guarded(block: suspend () -> Unit) {
        try {
            block()
            _link.value = Link.Ready
        } catch (e: CancellationException) {
            throw e
        } catch (e: TvException.NeedsPairing) {
            _link.value = Link.NeedsPairing
        } catch (e: TvException.NotSupported) {
            notices.trySend(e.message.orEmpty())
            _link.value = if (client?.isConnected == true) Link.Ready else Link.Failed(e.message.orEmpty())
        } catch (e: TvException) {
            _link.value = Link.Failed(e.message.orEmpty(), unreachable = e is TvException.Unreachable)
        } catch (e: Exception) {
            // Una respuesta rara de la tele no debe cerrar la app.
            client?.close()
            _link.value = Link.Failed("La tele contestó algo inesperado. Toca para reconectar.")
        }
    }
}
