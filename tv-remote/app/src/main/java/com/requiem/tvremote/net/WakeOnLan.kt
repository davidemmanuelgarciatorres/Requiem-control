package com.requiem.tvremote.net

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress

/** "Paquete mágico" que prende una tele apagada pero conectada a la corriente, si lo tiene habilitado. */
object WakeOnLan {
    fun packet(mac: String): ByteArray? {
        val bytes = mac.split(':', '-').map { it.toIntOrNull(16) ?: return null }
        if (bytes.size != 6 || bytes.any { it !in 0..255 } || bytes.all { it == 0 }) return null
        return ByteArray(6 + 16 * 6) { i -> if (i < 6) -1 else bytes[(i - 6) % 6].toByte() }
    }

    suspend fun wake(macs: List<String>, host: String) = withContext(Dispatchers.IO) {
        val subnet = host.substringBeforeLast('.') + ".255"
        runCatching {
            DatagramSocket().use { socket ->
                socket.broadcast = true
                repeat(3) {
                    for (data in macs.mapNotNull(::packet)) for (target in listOf(subnet, "255.255.255.255")) {
                        runCatching { socket.send(DatagramPacket(data, data.size, InetAddress.getByName(target), 9)) }
                    }
                }
            }
        }
        Unit
    }
}
