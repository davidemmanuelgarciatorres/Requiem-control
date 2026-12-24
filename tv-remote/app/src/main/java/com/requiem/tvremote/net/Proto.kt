package com.requiem.tvremote.net

import java.io.ByteArrayOutputStream
import java.io.EOFException
import java.io.IOException
import java.io.InputStream

/** Lo mínimo de Protocol Buffers que usa Android TV; evita cargar la biblioteca completa. */
class ProtoWriter {
    private val out = ByteArrayOutputStream()

    fun int(field: Int, value: Long): ProtoWriter {
        varint(field.toLong() shl 3)
        varint(value)
        return this
    }

    fun int(field: Int, value: Int) = int(field, value.toLong())

    fun bytes(field: Int, value: ByteArray): ProtoWriter {
        varint((field.toLong() shl 3) or 2)
        varint(value.size.toLong())
        out.write(value)
        return this
    }

    fun string(field: Int, value: String) = bytes(field, value.toByteArray())
    fun message(field: Int, build: ProtoWriter.() -> Unit) = bytes(field, ProtoWriter().apply(build).toByteArray())

    private fun varint(value: Long) {
        var v = value
        while (v and 0x7F.inv() != 0L) {
            out.write(((v and 0x7F) or 0x80).toInt())
            v = v ushr 7
        }
        out.write(v.toInt())
    }

    fun toByteArray(): ByteArray = out.toByteArray()

    /** El mensaje precedido de su tamaño, como viaja por el cable. */
    fun framed(): ByteArray {
        val body = toByteArray()
        return ProtoWriter().apply { varint(body.size.toLong()) }.toByteArray() + body
    }
}

/** Campos de un mensaje: enteros como Long; textos, bytes y mensajes anidados como ByteArray. */
class ProtoMessage(data: ByteArray) {
    private val fields = HashMap<Int, Any>()

    init {
        var pos = 0
        fun varint(): Long {
            var result = 0L
            var shift = 0
            while (true) {
                if (pos >= data.size || shift > 63) throw IOException("Mensaje dañado")
                val b = data[pos++].toInt()
                result = result or ((b and 0x7F).toLong() shl shift)
                if (b and 0x80 == 0) return result
                shift += 7
            }
        }
        while (pos < data.size) {
            val tag = varint()
            val field = (tag ushr 3).toInt()
            when ((tag and 7).toInt()) {
                0 -> fields[field] = varint()
                1 -> pos += 8
                2 -> {
                    val size = varint()
                    if (size < 0 || size > data.size - pos) throw IOException("Mensaje dañado")
                    fields[field] = data.copyOfRange(pos, pos + size.toInt())
                    pos += size.toInt()
                }
                5 -> pos += 4
                else -> throw IOException("Mensaje dañado")
            }
        }
    }

    operator fun contains(field: Int) = field in fields
    fun int(field: Int): Int = (fields[field] as? Long)?.toInt() ?: 0
    fun message(field: Int): ProtoMessage? = (fields[field] as? ByteArray)?.let(::ProtoMessage)

    companion object {
        private const val MAX_SIZE = 1 shl 20

        fun readFramed(input: InputStream): ProtoMessage {
            var size = 0
            var shift = 0
            while (true) {
                val b = input.read()
                if (b < 0) throw EOFException("La tele cerró la conexión")
                size = size or ((b and 0x7F) shl shift)
                if (b and 0x80 == 0) break
                shift += 7
                if (shift > 28) throw IOException("Mensaje dañado")
            }
            if (size !in 0..MAX_SIZE) throw IOException("Mensaje demasiado grande")
            val data = ByteArray(size)
            var read = 0
            while (read < size) {
                val n = input.read(data, read, size - read)
                if (n < 0) throw EOFException("La tele cerró la conexión")
                read += n
            }
            return ProtoMessage(data)
        }
    }
}
