package booths.android

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.media.PlaybackParams
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.produceIn
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/** El servidor no mandó sonido porque el usuario prefiere la voz del teléfono. */
class NoSound : IOException("Se usa la voz del teléfono.")

/** Reproduce la voz de BOOTHS según llega: PCM de 24 kHz, mono, 16 bits. Al cancelarlo se calla. */
object Player {
    const val RATE = 24_000
    private const val PIECE = RATE / 10 * 2 // 100 ms
    val SPEECH: AudioAttributes = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()

    /** Vuelve cuando se ha oído todo. Falla si el primer sonido tarda más de `patience` ms o si algo se corta.
     *  El margen da tiempo a que el servidor pruebe sus voces de reserva antes de pasar a la del teléfono. */
    suspend fun play(pcm: Flow<ByteArray>, speed: Float = 1f, patience: Long = 15_000) = withContext(Dispatchers.IO) { coroutineScope {
        val pieces = pcm.produceIn(this)
        var piece: ByteArray? = (withTimeoutOrNull(patience) { pieces.receiveCatching() } ?: throw IOException("La voz tardó demasiado.")).getOrNull() ?: throw NoSound()
        val format = AudioFormat.Builder().setSampleRate(RATE).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).setEncoding(AudioFormat.ENCODING_PCM_16BIT).build()
        val size = maxOf(AudioTrack.getMinBufferSize(RATE, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT), PIECE * 2)
        val track = AudioTrack.Builder().setAudioAttributes(SPEECH).setAudioFormat(format).setBufferSizeInBytes(size).setTransferMode(AudioTrack.MODE_STREAM).build()
        try {
            if (track.state != AudioTrack.STATE_INITIALIZED) throw IOException("El altavoz no está disponible.")
            if (speed != 1f) track.playbackParams = PlaybackParams().setSpeed(speed).setPitch(1f)
            track.play()
            var frames = 0L
            while (piece != null) {
                for (at in piece.indices step PIECE) { // a trozos, para poder callarse enseguida
                    ensureActive()
                    val n = minOf(PIECE, piece.size - at)
                    if (track.write(piece, at, n, AudioTrack.WRITE_BLOCKING) < 0) throw IOException("El altavoz falló.")
                    frames += n / 2
                }
                piece = pieces.receiveCatching().run { exceptionOrNull()?.let { throw it }; getOrNull() }
            }
            val left = (frames - track.playbackHeadPosition).coerceIn(0, frames)
            track.stop() // suena lo que queda en el búfer
            delay((left * 1000 / RATE / speed).toLong() + 200)
        } finally { runCatching { track.pause(); track.flush() }; track.release() }
    } }
}
