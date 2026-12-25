package booths.android

import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.os.Handler
import android.os.Looper
import android.util.Log
import booths.Speech
import java.io.IOException
import java.util.Locale
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.launch

enum class VoiceState { IDLE, LISTENING, SPEAKING }

/**
 * Oído con los servicios gratuitos de Android (dentro del teléfono cuando existe) y voz propia si `own` la da: una función
 * que convierte texto en sonido. Si falla o tarda, habla la voz del teléfono. Solo en el hilo principal.
 */
class Voice(private val context: Context, private val listener: Listener, private val own: ((String) -> Flow<ByteArray>)? = null) {
    interface Listener {
        fun onState(state: VoiceState)
        fun onPartial(text: String)
        fun onHeard(text: String)
        fun onSilence()
        fun onLevel(level: Float)
        fun onSpoken()
        fun onVoiceError(message: String)
        /** La voz propia falló y habla la del teléfono. */
        fun onPlainVoice(reason: String) = Unit
    }

    private val main = Handler(Looper.getMainLooper())
    private var recognizer: SpeechRecognizer? = null
    private var tts: TextToSpeech? = null
    private var ttsReady = false
    private var queued: String? = null
    private var turn = 0
    private var cloudOnly = false
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var playing: Job? = null
    var rate = 1f
    var onDevice = false; private set
    var state = VoiceState.IDLE
        private set(v) { if (field != v) { field = v; listener.onState(v) } }

    val canListen get() = SpeechRecognizer.isRecognitionAvailable(context) || localAvailable()
    private fun localAvailable() = Build.VERSION.SDK_INT >= 31 && SpeechRecognizer.isOnDeviceRecognitionAvailable(context)

    fun listen() {
        shutUp()
        stopListening()
        if (!canListen) return listener.onVoiceError("Este teléfono no tiene reconocimiento de voz.")
        onDevice = localAvailable() && !cloudOnly
        val r = if (onDevice && Build.VERSION.SDK_INT >= 31) SpeechRecognizer.createOnDeviceSpeechRecognizer(context) else SpeechRecognizer.createSpeechRecognizer(context)
        recognizer = r
        r.setRecognitionListener(object : RecognitionListener {
            private fun mine() = recognizer === r
            private fun end() { stopListening() }
            override fun onReadyForSpeech(p: Bundle?) { if (mine()) state = VoiceState.LISTENING }
            override fun onRmsChanged(db: Float) { if (mine()) listener.onLevel(((db + 2f) / 12f).coerceIn(0f, 1f)) }
            override fun onPartialResults(b: Bundle?) { if (mine()) best(b)?.let(listener::onPartial) }
            override fun onResults(b: Bundle?) { if (!mine()) return; val t = best(b); end(); if (t.isNullOrBlank()) listener.onSilence() else listener.onHeard(t) }
            override fun onError(code: Int) {
                if (!mine()) return
                end()
                when (code) {
                    SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> listener.onSilence()
                    // El modelo local no tiene este idioma: se usa el servicio de voz del sistema.
                    SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED, SpeechRecognizer.ERROR_LANGUAGE_UNAVAILABLE -> if (onDevice && SpeechRecognizer.isRecognitionAvailable(context)) { cloudOnly = true; listen() }
                        else listener.onVoiceError("Falta el idioma en el reconocimiento de voz del teléfono.")
                    SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> listener.onVoiceError("Falta el permiso del micrófono.")
                    SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT -> listener.onVoiceError("El reconocimiento de voz necesita internet en este teléfono.")
                    SpeechRecognizer.ERROR_AUDIO -> listener.onVoiceError("El micrófono está ocupado.")
                    else -> listener.onVoiceError("El reconocimiento de voz falló (código $code).")
                }
            }
            override fun onBeginningOfSpeech() = Unit
            override fun onBufferReceived(b: ByteArray?) = Unit
            override fun onEndOfSpeech() = Unit
            override fun onEvent(t: Int, b: Bundle?) = Unit
        })
        r.startListening(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE, Locale.getDefault().toLanguageTag()).putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            .putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true))
        state = VoiceState.LISTENING
    }
    private fun best(b: Bundle?) = b?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()

    fun stopListening() {
        recognizer?.let { recognizer = null; it.destroy() }
        if (state == VoiceState.LISTENING) state = VoiceState.IDLE
    }

    fun speak(text: String) {
        stopListening(); quiet()
        val pages = Speech.pages(text)
        if (pages.isEmpty()) { state = VoiceState.IDLE; return listener.onSpoken() }
        state = VoiceState.SPEAKING
        if (own == null) return speakLocal(text)
        playing = scope.launch {
            pages.forEachIndexed { i, page ->
                try { Player.play(own(page), rate) } catch (e: IOException) {
                    Log.i("booths", "Voz del teléfono: ${e.message}")
                    playing = null
                    if (e !is NoSound) listener.onPlainVoice(e.message.orEmpty())
                    return@launch speakLocal(pages.drop(i).joinToString("\n"))
                }
            }
            playing = null; state = VoiceState.IDLE; listener.onSpoken()
        }
    }

    private fun speakLocal(text: String) {
        val engine = tts
        if (engine == null) {
            queued = text
            tts = TextToSpeech(context) { status -> main.post {
                ttsReady = status == TextToSpeech.SUCCESS
                val t = queued; queued = null
                if (!ttsReady) { tts = null; state = VoiceState.IDLE; listener.onVoiceError("Este teléfono no tiene voz sintética instalada.") } else if (t != null) speakLocal(t)
            } }
            return
        }
        if (!ttsReady) { queued = text; return }
        val chunks = Speech.chunks(text)
        val lang = engine.setLanguage(Locale.getDefault())
        if (lang == TextToSpeech.LANG_MISSING_DATA || lang == TextToSpeech.LANG_NOT_SUPPORTED) engine.setLanguage(Locale.forLanguageTag("es-ES"))
        engine.setSpeechRate(rate)
        val mine = ++turn
        engine.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            private fun finish(id: String?, error: Boolean) { main.post { if (id == "$mine:${chunks.lastIndex}" && mine == turn) { state = VoiceState.IDLE; if (error) listener.onVoiceError("No pude leer la respuesta.") else listener.onSpoken() } } }
            override fun onStart(id: String?) = Unit
            override fun onDone(id: String?) = finish(id, false)
            @Deprecated("Lo exige la clase base") override fun onError(id: String?) = finish(id, true)
            override fun onError(id: String?, code: Int) = finish(id, true)
        })
        chunks.forEachIndexed { i, c -> engine.speak(c, if (i == 0) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD, null, "$mine:$i") }
    }

    private fun quiet() {
        turn++; queued = null
        playing?.cancel(); playing = null
        if (ttsReady) tts?.stop()
    }
    fun shutUp() {
        quiet()
        if (state == VoiceState.SPEAKING) state = VoiceState.IDLE
    }
    fun release() { stopListening(); shutUp(); scope.cancel(); tts?.shutdown(); tts = null; ttsReady = false }
}
