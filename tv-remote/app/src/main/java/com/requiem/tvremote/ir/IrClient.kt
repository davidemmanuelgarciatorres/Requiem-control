package com.requiem.tvremote.ir

import android.content.Context
import android.hardware.ConsumerIrManager
import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.TvClient
import com.requiem.tvremote.core.TvException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** El emisor infrarrojo del teléfono, si tiene. */
interface IrBlaster {
    val available: Boolean
    fun send(signal: IrSignal)
}

class AndroidIrBlaster(context: Context) : IrBlaster {
    private val manager = context.getSystemService(Context.CONSUMER_IR_SERVICE) as? ConsumerIrManager
    override val available: Boolean = runCatching { manager?.hasIrEmitter() == true }.getOrDefault(false)
    override fun send(signal: IrSignal) {
        manager?.transmit(signal.frequency, signal.pattern)
    }
}

class IrClient(private val blaster: IrBlaster, private val codes: Map<RemoteKey, String>) : TvClient {
    private var toggle = false

    override val isConnected: Boolean get() = blaster.available
    override fun supports(key: RemoteKey) = key in codes

    override suspend fun connect() {
        if (!blaster.available) throw TvException.NotSupported("Este teléfono no tiene emisor infrarrojo.")
    }

    override suspend fun press(key: RemoteKey) {
        val code = codes[key] ?: throw TvException.NotSupported("Este control no trae ese botón.")
        toggle = !toggle // RC5/RC6: cambia en cada toque para que la tele no lo tome como tecla sostenida
        withContext(Dispatchers.IO) {
            try {
                blaster.send(IrCode.parse(code).signal(toggle))
            } catch (e: RuntimeException) {
                throw TvException.NotSupported("El emisor infrarrojo no respondió. Intenta de nuevo.")
            }
        }
    }

    override fun close() = Unit
}
