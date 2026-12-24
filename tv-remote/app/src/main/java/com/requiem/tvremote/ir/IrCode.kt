package com.requiem.tvremote.ir

/** Señal lista para el emisor: frecuencia y microsegundos alternando encendido/apagado. */
class IrSignal(val frequency: Int, val pattern: IntArray)

/**
 * Un código infrarrojo tal como viene en ir_db.json: `PROTOCOLO:direccion:comando` (hexadecimal, con la
 * misma convención que Flipper Zero) o `raw:frecuencia:us,us,us…`.
 */
sealed interface IrCode {
    fun signal(toggle: Boolean = false): IrSignal

    data class Raw(val frequency: Int, val data: List<Int>) : IrCode {
        override fun signal(toggle: Boolean) =
            IrSignal(frequency, (if (data.size % 2 == 0) data else data + GAP).toIntArray())
    }

    data class Parsed(val protocol: String, val address: Int, val command: Int) : IrCode {
        override fun signal(toggle: Boolean): IrSignal = IrProtocols.encode(protocol, address, command, toggle)
    }

    companion object {
        internal const val GAP = 40_000

        fun parse(text: String): IrCode {
            val (kind, a, b) = text.split(':', limit = 3)
            return if (kind == "raw") Raw(a.toInt(), b.split(',').map(String::toInt))
            else Parsed(kind, a.toInt(16), b.toInt(16))
        }
    }
}

/** Convierte dirección + comando en pulsos. Tiempos según la especificación de cada protocolo. */
object IrProtocols {

    fun encode(protocol: String, address: Int, command: Int, toggle: Boolean): IrSignal = when (protocol) {
        "NEC" -> nec(byteWithInverse(address) or (byteWithInverse(command) shl 16), 32)
        "NECext" -> nec((address.toLong() and 0xFFFF) or ((command.toLong() and 0xFFFF) shl 16), 32)
        "NEC42" -> nec(
            withInverse(address.toLong(), 13) or (withInverse(command.toLong(), 8) shl 26), 42
        )
        "Samsung32" -> {
            val a = address.toLong() and 0xFF
            pulseDistance(38_000, 4500, 4500, 560, 560, 1690, a or (a shl 8) or (byteWithInverse(command) shl 16), 32)
        }
        "Pioneer" -> pioneer(address, command)
        "RCA" -> {
            val data = (address.toLong() and 0xF) or ((command.toLong() and 0xFF) shl 4)
            pulseDistance(38_000, 4000, 4000, 500, 1000, 2000, withInverse(data, 12), 24)
        }
        "Kaseikyo" -> kaseikyo(address, command)
        "SIRC" -> sirc(address, command, 5)
        "SIRC15" -> sirc(address, command, 8)
        "SIRC20" -> sirc(address, command, 13)
        "RC5" -> rc5(address, command, secondStart = true, toggle)
        "RC5X" -> rc5(address, command, secondStart = false, toggle)
        "RC6" -> rc6(address, command, toggle)
        else -> error("Protocolo infrarrojo desconocido: $protocol")
    }

    private fun withInverse(value: Long, bits: Int): Long {
        val mask = (1L shl bits) - 1
        return (value and mask) or ((value.inv() and mask) shl bits)
    }

    private fun byteWithInverse(value: Int) = withInverse(value.toLong(), 8)

    private fun nec(data: Long, bits: Int) = pulseDistance(38_000, 9000, 4500, 560, 560, 1690, data, bits)

    /** Bits de menor a mayor; el valor va en la duración del silencio. */
    private fun pulseDistance(
        freq: Int, leadOn: Int, leadOff: Int, mark: Int, zero: Int, one: Int, data: Long, bits: Int,
    ): IrSignal {
        val p = Pulses()
        p.on(leadOn).off(leadOff)
        for (i in 0 until bits) p.on(mark).off(if ((data shr i) and 1L == 1L) one else zero)
        p.on(mark).off(IrCode.GAP)
        return IrSignal(freq, p.build())
    }

    private fun pioneer(address: Int, command: Int): IrSignal {
        val data = byteWithInverse(address) or (byteWithInverse(command) shl 16)
        val one = pulseDistance(40_000, 8500, 4225, 500, 500, 1500, data, 32)
        // Pioneer solo hace caso si la trama llega dos veces.
        return IrSignal(one.frequency, one.pattern + one.pattern)
    }

    /** Panasonic y otras japonesas: 48 bits con fabricante, dos paridades y 10 bits de comando. */
    private fun kaseikyo(address: Int, command: Int): IrSignal {
        val id = (address shr 24) and 0x3
        val vendor = (address shr 8) and 0xFFFF
        val genre1 = (address shr 4) and 0xF
        val genre2 = address and 0xF
        var parity = vendor xor (vendor shr 8)
        parity = (parity xor (parity shr 4)) and 0xF
        val b2 = parity or (genre1 shl 4)
        val b3 = genre2 or ((command and 0xF) shl 4)
        val b4 = (id shl 6) or ((command shr 4) and 0x3F)
        val bytes = intArrayOf(vendor and 0xFF, vendor shr 8, b2, b3, b4, b2 xor b3 xor b4)
        var data = 0L
        bytes.forEachIndexed { i, b -> data = data or (b.toLong() shl (8 * i)) }
        return pulseDistance(37_000, 3456, 1728, 432, 432, 1296, data, 48)
    }

    /** Sony: el valor va en la duración del pulso, y la tele exige ver la trama tres veces. */
    private fun sirc(address: Int, command: Int, addressBits: Int): IrSignal {
        val data = (command and 0x7F) or (address shl 7)
        val p = Pulses()
        repeat(3) {
            val start = p.total
            p.on(2400)
            for (i in 0 until 7 + addressBits) p.off(600).on(if ((data shr i) and 1 == 1) 1200 else 600)
            p.off((45_000 - (p.total - start)).coerceAtLeast(10_000))
        }
        return IrSignal(40_000, p.build())
    }

    private fun rc5(address: Int, command: Int, secondStart: Boolean, toggle: Boolean): IrSignal {
        val p = Pulses()
        fun bit(b: Boolean) { if (b) p.off(889).on(889) else p.on(889).off(889) }
        bit(true)
        bit(secondStart)
        bit(toggle)
        for (i in 4 downTo 0) bit((address shr i) and 1 == 1)
        for (i in 5 downTo 0) bit((command shr i) and 1 == 1)
        p.off(IrCode.GAP)
        return IrSignal(36_000, p.build())
    }

    private fun rc6(address: Int, command: Int, toggle: Boolean): IrSignal {
        val t = 444
        val p = Pulses()
        fun bit(b: Boolean, width: Int = t) { if (b) p.on(width).off(width) else p.off(width).on(width) }
        p.on(6 * t).off(2 * t)
        bit(true)
        repeat(3) { bit(false) }
        bit(toggle, 2 * t)
        for (i in 7 downTo 0) bit((address shr i) and 1 == 1)
        for (i in 7 downTo 0) bit((command shr i) and 1 == 1)
        p.off(IrCode.GAP)
        return IrSignal(36_000, p.build())
    }

    /** Junta tramos seguidos iguales y garantiza que la señal empiece encendida y termine apagada. */
    private class Pulses {
        private val out = ArrayList<Int>()
        var total = 0
            private set

        fun on(us: Int) = add(us, true)
        fun off(us: Int) = add(us, false)

        private fun add(us: Int, on: Boolean): Pulses {
            if (out.isEmpty() && !on) return this // silencio inicial: no significa nada
            val lastIsOn = out.size % 2 == 1
            if (out.isNotEmpty() && lastIsOn == on) out[out.size - 1] += us else out += us
            total += us
            return this
        }

        fun build(): IntArray = out.toIntArray()
    }
}
