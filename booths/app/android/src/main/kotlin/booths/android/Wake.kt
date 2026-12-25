package booths.android

import android.Manifest
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.media.AudioFocusRequest
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.ToneGenerator
import android.os.Build
import android.os.PowerManager
import android.os.SystemClock
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import booths.Action
import booths.ApiException
import booths.BoothsClient
import booths.Endpointer
import booths.LiveRun
import booths.NoiseGate
import booths.Orders
import booths.Run
import booths.RunEvent
import booths.Sound
import booths.Speech
import booths.Talk
import booths.TalkEvent
import booths.boothsJson
import booths.describe
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.security.MessageDigest
import java.util.concurrent.atomic.AtomicBoolean
import java.util.zip.ZipInputStream
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.cancelChildren
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.consumeAsFlow
import kotlinx.coroutines.flow.takeWhile
import kotlinx.coroutines.isActive
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.vosk.Model
import org.vosk.Recognizer

/** Modelo de voz en español (Vosk, Apache 2.0). Se descarga una vez, se comprueba su huella y desde ahí todo ocurre en el teléfono. */
object WakeModel {
    const val NAME = "vosk-model-small-es-0.42"
    private const val URL = "https://alphacephei.com/vosk/models/$NAME.zip"
    private const val SHA256 = "09b239888f633ef2f0b4e09736e3d9936acfd810bc65d53fad45261762c6511f"

    fun dir(c: Context) = File(c.noBackupFilesDir, NAME)
    fun ready(c: Context) = File(dir(c), "listo").exists()

    suspend fun download(c: Context, progress: (Float) -> Unit) = withContext(Dispatchers.IO) {
        val zip = File(c.cacheDir, "$NAME.zip")
        try {
            val link = URI(URL).toURL().openConnection() as HttpURLConnection
            link.connectTimeout = 15_000; link.readTimeout = 30_000
            val hash = MessageDigest.getInstance("SHA-256")
            try {
                if (link.responseCode != 200) throw IOException("El sitio del modelo respondió ${link.responseCode}.")
                val total = link.contentLengthLong.coerceAtLeast(1); var got = 0L
                link.inputStream.use { from -> zip.outputStream().use { to ->
                    val b = ByteArray(1 shl 16)
                    while (true) { ensureActive(); val n = from.read(b); if (n < 0) break; to.write(b, 0, n); hash.update(b, 0, n); got += n; progress((got.toFloat() / total).coerceIn(0f, 1f)) }
                } }
            } finally { link.disconnect() }
            if (hash.digest().joinToString("") { "%02x".format(it) } != SHA256) throw IOException("La descarga no coincide con la esperada. No la instalo.")
            unzip(zip, c.noBackupFilesDir)
            File(dir(c), "listo").createNewFile()
            Unit
        } finally { zip.delete() }
    }
    internal fun unzip(zip: File, into: File) {
        val root = into.canonicalPath + File.separator
        ZipInputStream(zip.inputStream().buffered()).use { z ->
            while (true) {
                val e = z.nextEntry ?: break
                val out = File(into, e.name)
                if (!out.canonicalPath.startsWith(root)) throw IOException("El archivo descargado no es de fiar.")
                if (e.isDirectory) out.mkdirs() else { out.parentFile?.mkdirs(); out.outputStream().use(z::copyTo) }
            }
        }
    }
}

interface Mic {
    /** El siguiente trozo de Sound.FRAME muestras; null si se cortó. Espera a tenerlo. */
    fun frame(): ShortArray?
    fun release()
}
@SuppressLint("MissingPermission") // se mira en WakeService.can()
private fun phoneMic(): Mic? {
    val size = maxOf(AudioRecord.getMinBufferSize(Sound.RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), Sound.RATE * 4)
    val r = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, Sound.RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, size)
    if (r.state == AudioRecord.STATE_INITIALIZED) r.startRecording()
    if (r.recordingState != AudioRecord.RECORDSTATE_RECORDING) { r.release(); return null }
    return object : Mic {
        override fun frame(): ShortArray? { val b = ShortArray(Sound.FRAME); return if (r.read(b, 0, b.size) == b.size) b else null }
        override fun release() = r.release()
    }
}

/** Reconoce el nombre, trozo a trozo. En silencio no analiza nada. */
class Ear(private val spotter: Recognizer) {
    val gate = NoiseGate()
    /** Los últimos segundos: el nombre y lo que ya se haya dicho de la orden. */
    val recent = ArrayDeque<ShortArray>()
    private var open = false
    private var seen = 0

    init { spotter.reset() }

    fun feed(f: ShortArray): Boolean {
        recent += f; while (recent.size > 25) recent.removeFirst()
        val was = open
        open = gate.feed(Sound.rms(f), Sound.MS)
        if (!open) { if (was) spotter.reset(); seen = 0; return false }
        if (!was) recent.toList().dropLast(1).takeLast(3).forEach { spotter.acceptWaveForm(it, it.size) }
        val ended = spotter.acceptWaveForm(f, f.size)
        val text = boothsJson.parseToJsonElement(if (ended) spotter.result else spotter.partialResult).jsonObject.values.firstOrNull()?.let { runCatching { it.jsonPrimitive.contentOrNull }.getOrNull() }.orEmpty()
        // Dos trozos seguidos con el nombre al principio: «busco» pasa un instante por «bus» y no debe despertarlo.
        seen = if (Orders.isCall(text)) seen + 1 else 0
        return seen >= 2 || seen == 1 && ended
    }
}

/**
 * Escucha «Booths» con la app cerrada o la pantalla apagada. Solo existe si el usuario lo activó, y mientras escucha hay una
 * notificación fija con el botón de parar. Hasta oír el nombre, el sonido no se guarda ni sale del teléfono.
 */
class WakeService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var job: Job? = null
    private var lock: PowerManager.WakeLock? = null
    private lateinit var store: Store
    private var conversation: String? = null
    private var talked = 0L
    private var spoken: CompletableDeferred<Unit>? = null
    private var excused = false
    private val voice by lazy {
        Voice(this, object : Voice.Listener {
            override fun onState(state: VoiceState) = Unit
            override fun onPartial(text: String) = Unit
            override fun onHeard(text: String) = Unit
            override fun onSilence() = Unit
            override fun onLevel(level: Float) = Unit
            override fun onSpoken() { spoken?.complete(Unit) }
            override fun onPlainVoice(reason: String) { if (!excused) { excused = true; Notices.show(this@WakeService, Notices.GENERAL, VOICE, "Hablo con la voz del teléfono", reason) } }
            override fun onVoiceError(message: String) { Log.w("booths", message); spoken?.complete(Unit) }
        }) { text -> client()?.speech(text) ?: throw IOException("Sin servidor.") }.also { it.rate = store.rate }
    }
    private var model: Model? = null
    private var spotter: Recognizer? = null
    /** Se pidió entrar en una plática: hay que soltar lo que se esté escuchando. */
    @Volatile private var wanted = false
    @Volatile private var mouth: Mouth? = null
    @Volatile private var visit: Job? = null
    @Volatile private var lastStart = 0

    override fun onBind(intent: Intent?) = null
    override fun onCreate() { super.onCreate(); store = Store(this) }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        lastStart = startId
        when (intent?.action) {
            STOP -> { store.wake = false; stopSelf(); return START_NOT_STICKY }
            HUSH -> { mouth?.cut(); voice.shutUp(); spoken?.complete(Unit); return START_STICKY }
            LEAVE -> { visit?.cancel(); return START_STICKY }
            TALK -> wanted = !talking.value
        }
        try {
            ServiceCompat.startForeground(this, ID, if (talking.value) talkNote() else note(if (wanted) "Entrando en la plática…" else CALL_ME), if (Build.VERSION.SDK_INT >= 30) ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE else 0)
        } catch (e: RuntimeException) {
            // Desde Android 14 el micrófono solo se puede reactivar tocando algo: se le pide al usuario en vez de insistir.
            Log.w("booths", "Sin permiso para escuchar desde el fondo", e)
            askToResume(this); stopSelf(); return START_NOT_STICKY
        }
        if (!can(this) && !(canTalk(this) && (wanted || talking.value))) { stopSelf(); return START_NOT_STICKY }
        getSystemService(NotificationManager::class.java).cancel(RESUME)
        if (job?.isActive != true) job = scope.launch {
            try { listen() } catch (e: CancellationException) { throw e } catch (e: Throwable) { // incluye los fallos de la librería nativa
                Log.e("booths", "La escucha se paró", e)
                Notices.show(this@WakeService, Notices.GENERAL, RESUME, "BOOTHS dejó de escuchar", "Falló el oído: ${e.message ?: e.javaClass.simpleName}. Abre BOOTHS para volver a intentarlo.")
                stopSelf()
            }
        }
        return START_STICKY
    }
    override fun onDestroy() {
        scope.cancel(); voice.release()
        lock?.let { if (it.isHeld) it.release() }
        super.onDestroy()
    }

    private fun note(text: String) = NotificationCompat.Builder(this, Notices.LISTENING).setSmallIcon(R.drawable.ic_notice).setColor(0xFF4FD8EB.toInt())
        .setContentTitle("BOOTHS está escuchando").setContentText(text).setOngoing(true).setSilent(true).setPriority(NotificationCompat.PRIORITY_LOW)
        .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
        .setContentIntent(PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE))
        .addAction(0, "Dejar de escuchar", PendingIntent.getService(this, 1, Intent(this, WakeService::class.java).setAction(STOP), PendingIntent.FLAG_IMMUTABLE)).build()
    private fun talkNote(): Notification {
        fun button(name: String, action: String, code: Int) = NotificationCompat.Action(0, name, PendingIntent.getService(this, code, Intent(this, WakeService::class.java).setAction(action), PendingIntent.FLAG_IMMUTABLE))
        return NotificationCompat.Builder(this, Notices.LISTENING).setSmallIcon(R.drawable.ic_notice).setColor(0xFF4FD8EB.toInt())
            .setContentTitle("BOOTHS está en la plática").setContentText("Oye a todos y habla cuando aporta. El sonido pasa por Google.").setOngoing(true).setSilent(true)
            .setPriority(NotificationCompat.PRIORITY_LOW).setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
            .setContentIntent(PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE))
            .addAction(button("Callar", HUSH, 2)).addAction(button("Salir", LEAVE, 3)).build()
    }
    private fun show(n: Notification) { if (Notices.allowed(this)) getSystemService(NotificationManager::class.java).notify(ID, n) }
    private fun tell(text: String) = show(note(text))

    // --- oído ---
    @SuppressLint("MissingPermission", "WakelockTimeout") // el permiso se mira en can(); el bloqueo dura lo que el servicio
    private suspend fun listen() = withContext(Dispatchers.IO) {
        if (lock == null) lock = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "booths:oido").apply { acquire() }
        try {
            while (isActive) {
                if (model == null && WakeModel.ready(this@WakeService)) model = Model(WakeModel.dir(this@WakeService).path).also { spotter = Recognizer(it, Sound.RATE.toFloat(), Orders.GRAMMAR) }
                if (wanted) { wanted = false; visitTalk(); continue }
                val m = model; val s = spotter
                if (!store.wake || m == null || s == null) { if (stopSelfResult(lastStart)) break else continue } // o acaba de llegar otra petición
                if (hold) { delay(300); continue }
                val mic = microphone()
                if (mic == null) { delay(3000); continue } // ocupado por otra app o por una llamada
                val before = try { waitForName(mic, s) } finally { mic.release() }
                if (before != null) attend(m, before)
            }
        } finally { spotter?.close(); model?.close(); spotter = null; model = null }
    }

    // --- pláticas ---
    /** Lo que BOOTHS dice en una plática. Mientras habla no se escucha a sí mismo. */
    private inner class Mouth(private val scope: CoroutineScope) {
        private val speech = SupervisorJob(scope.coroutineContext[Job])
        private var pieces: Channel<ByteArray>? = null
        private var skip = false
        @Volatile private var until = 0L
        val busy get() = speech.children.any() || SystemClock.elapsedRealtime() < until

        @Synchronized fun add(pcm: ByteArray) {
            if (skip) return
            val p = pieces ?: Channel<ByteArray>(Channel.UNLIMITED).also { new ->
                pieces = new
                val before = speech.children.toList()
                scope.launch(speech) {
                    before.joinAll()
                    try { focused { Player.play(new.consumeAsFlow()) } } catch (e: IOException) { Log.w("booths", "No pude hablar en la plática", e) } finally { until = SystemClock.elapsedRealtime() + 300 }
                }
            }
            p.trySend(pcm)
        }
        /** Fin del turno: lo siguiente que llegue es otra intervención. */
        @Synchronized fun end() { pieces?.close(); pieces = null; skip = false }
        /** Se calla ya, y también lo que quede por llegar de este turno. */
        @Synchronized fun cut() { skip = pieces != null; pieces = null; speech.cancelChildren() }
        suspend fun finish() { end(); speech.children.toList().joinAll(); speech.complete() }
    }

    /** Una plática de principio a fin. Avisa en voz alta al entrar: los demás tienen que saber que hay alguien más oyendo. */
    private suspend fun visitTalk() {
        val c = client() ?: return say("Este teléfono ya no está emparejado. Abre BOOTHS.")
        var goodbye = ""
        talking.value = true
        show(talkNote())
        try {
            coroutineScope { visit = launch { c.talk(locked = Unlock.secured(this@WakeService)).use { goodbye = converse(it) } } }
        } finally { talking.value = false; visit = null; mouth = null; if (store.wake) tell(CALL_ME) }
        say(goodbye)
    }
    private suspend fun converse(t: Talk): String = coroutineScope {
        val m = Mouth(this).also { mouth = it }
        var ears: Job? = null
        var goodbye = ""
        for (e in t.events) when (e) {
            is TalkEvent.Ready -> if (ears == null) { say(HELLO); ears = launch { hear(t, m) } }
            is TalkEvent.Audio -> m.add(e.pcm)
            is TalkEvent.Turn -> m.end()
            is TalkEvent.Hush -> m.cut()
            is TalkEvent.Said -> Unit
            is TalkEvent.End -> goodbye = e.reason
        }
        ears?.cancel(); m.finish()
        goodbye
    }
    private suspend fun hear(t: Talk, m: Mouth) = withContext(Dispatchers.IO) {
        val silence = ByteArray(Sound.FRAME * 2)
        while (isActive) {
            val mic = if (hold) null else microphone()
            if (mic == null) { delay(500); continue } // lo usa la app, otra app o una llamada
            var ear: Ear? = null
            try {
                while (isActive && !hold) {
                    val f = mic.frame() ?: break
                    if (m.busy) {
                        t.send(silence)
                        ear = ear ?: spotter?.let(::Ear)
                        if (ear?.feed(f) == true) { m.cut(); ear = null } // «Booths» lo calla, y se escucha lo que sigue
                    } else { ear = null; t.send(Sound.bytes(f)) }
                }
            } finally { mic.release() }
        }
    }

    /** Devuelve lo grabado desde que empezó a oírse el nombre, orden incluida; null si hay que soltar el micrófono. */
    private suspend fun waitForName(mic: Mic, spotter: Recognizer): ShortArray? = withContext(Dispatchers.IO) {
        val ear = Ear(spotter)
        while (isActive && !hold && !wanted) {
            if (ear.feed(mic.frame() ?: return@withContext null)) return@withContext record(mic, ear.recent.toList(), ear.gate)
        }
        null
    }
    /** Graba la orden hasta que hay silencio. null si nadie dijo nada. */
    private suspend fun record(mic: Mic, before: List<ShortArray>, gate: NoiseGate): ShortArray? = withContext(Dispatchers.IO) {
        beep(ToneGenerator.TONE_PROP_BEEP)
        // «Booths, pausa» puede haber terminado antes de reconocer el nombre: entonces ya está grabado y no hay que esperar más.
        val whole = before.count { gate.isLoud(Sound.rms(it)) } * Sound.MS >= 900
        val all = before.toMutableList(); val end = Endpointer(patience = if (whole) 1500 else 5000)
        while (isActive && !hold && !wanted) {
            val f = mic.frame() ?: return@withContext null
            all += f
            val state = end.feed(gate.isLoud(Sound.rms(f)), Sound.MS)
            if (state == Endpointer.State.DONE || state == Endpointer.State.NOTHING && whole) return@withContext all.fold(ShortArray(0)) { a, b -> a + b }
            if (state == Endpointer.State.NOTHING) { beep(ToneGenerator.TONE_PROP_NACK); return@withContext null }
        }
        null
    }
    private suspend fun ask(model: Model): String {
        val mic = microphone() ?: return ""
        val gate = NoiseGate()
        val pcm = try { record(mic, emptyList(), gate) } finally { mic.release() }
        return pcm?.let { understand(model, it) }.orEmpty()
    }

    /** Gemini acierta mucho mejor los nombres de canciones. Sin él, o sin internet, se entiende en el propio teléfono. */
    private suspend fun understand(model: Model, pcm: ShortArray): String {
        val heard = try { client()?.transcribe(Sound.wav(pcm)) } catch (e: ApiException) { Log.i("booths", "Transcripción local: ${e.message}"); null }
        if (heard != null) return Orders.withoutName(heard)
        return withContext(Dispatchers.Default) {
            Recognizer(model, Sound.RATE.toFloat()).use { r -> r.acceptWaveForm(pcm, pcm.size); boothsJson.parseToJsonElement(r.finalResult).jsonObject["text"]?.jsonPrimitive?.contentOrNull.orEmpty() }
        }.let(Orders::fromPhone)
    }
    private fun beep(tone: Int) { try { ToneGenerator(AudioManager.STREAM_MUSIC, 55).run { startTone(tone, 120); scope.launch { delay(300); release() } } } catch (_: RuntimeException) { } }

    // --- órdenes ---
    private fun client() = store.session?.let { BoothsClient(it.url, it.token) }

    private suspend fun attend(model: Model, recorded: ShortArray) {
        try {
            tell("Un momento…")
            var text = understand(model, recorded)
            if (text.isEmpty()) { say("¿Sí?"); text = ask(model) }
            for (turn in 1..4) {
                if (text.isEmpty() || Speech.isStop(text)) return
                if (Orders.isTalk(text)) return inviteTalk()
                tell("«${text.take(80)}»")
                val answer = carryOut(model, text)
                say(answer)
                if (!answer.trimEnd().endsWith("?")) return
                text = ask(model)
            }
        } finally { tell(CALL_ME) }
    }

    private suspend fun inviteTalk() {
        if (store.talkExplained) wanted = true
        else say("La primera vez entra desde la app, con el botón Plática. Ahí te explico adónde va el sonido.")
    }

    private suspend fun carryOut(model: Model, text: String): String {
        val c = client() ?: return "Este teléfono ya no está emparejado. Abre BOOTHS."
        if (SystemClock.elapsedRealtime() - talked > 600_000) conversation = null
        return try {
            val run = c.chat(text, conversation, emptyList(), DeviceTools.offered(this), voice = true, locked = Unlock.secured(this))
            conversation = run.conversationId
            var live = LiveRun(Run(run.id, status = "en_marcha"))
            val asked = mutableSetOf<String>()
            coroutineScope {
                val free = AtomicBoolean(true)
                val filler = launch { delay(FILLER); if (free.compareAndSet(true, false)) say("Dame un momento.") }
                // Antes de hacer o preguntar algo: ya no hace falta decirlo, y si se está diciendo, que termine.
                suspend fun settle() { if (free.compareAndSet(true, false)) filler.cancel(); filler.join() }
                c.events(run.id).takeWhile { e ->
                    live = live.apply(e)
                    for (a in live.run.actions) {
                        if (a.isFor(store.session?.id) && DeviceTools.claim(a.id)) { settle(); DeviceTools.carryOut(this@WakeService, c, a) }
                        if (a.needsApproval && asked.add(a.id)) { settle(); confirm(model, c, a) }
                    }
                    live.run.active && e !is RunEvent.Done
                }.collect { }
                settle()
            }
            talked = SystemClock.elapsedRealtime()
            live.run.message?.text ?: if (live.run.status == "cancelada") "Cancelado." else "No pude terminar."
        } catch (e: ApiException) { e.message ?: "Algo falló." }
    }
    /** De viva voz solo se confirma con el teléfono desbloqueado, y nunca un borrado. */
    private suspend fun confirm(model: Model, c: BoothsClient, a: Action) {
        if (a.destructive || Unlock.secured(this)) { Approvals.show(this, a); say("Eso tienes que confirmarlo en la pantalla."); return }
        say(Approvals.question(a))
        when (Orders.yesNo(ask(model))) {
            true -> c.decide(a.id, true)
            false -> c.decide(a.id, false)
            null -> { Approvals.show(this, a); say("No te entendí. Te lo dejo en una notificación.") }
        }
    }

    private suspend fun say(text: String) = withContext(Dispatchers.Main) {
        if (text.isBlank()) return@withContext
        val end = CompletableDeferred<Unit>().also { spoken = it }
        try { focused { voice.speak(text); withTimeoutOrNull(90_000) { end.await() } } } finally { voice.shutUp() }
        Unit
    }
    /** Baja la música mientras habla. */
    private suspend fun focused(block: suspend () -> Unit) {
        val audio = getSystemService(AudioManager::class.java)
        val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK).setAudioAttributes(Player.SPEECH).build()
        audio.requestAudioFocus(focus)
        try { block() } finally { audio.abandonAudioFocusRequest(focus) }
    }

    companion object {
        private const val STOP = "booths.PARAR"
        private const val TALK = "booths.PLATICA"
        private const val HUSH = "booths.CALLAR"
        private const val LEAVE = "booths.SALIR"
        private const val CALL_ME = "Di «Booths» y lo que quieras."
        private const val HELLO = "Qué tal. Soy Booths, una inteligencia artificial. Voy a escuchar la plática y me meto si puedo aportar. Si alguien prefiere que no, díganlo y me voy."
        private const val ID = 7001
        private const val RESUME = 7002
        private const val VOICE = 7004
        /** Si tarda, se dice algo: en silencio no se sabe si oyó. */
        private const val FILLER = 5_000L
        /** La propia app está usando el micrófono o hablando: el servicio se aparta. */
        @Volatile var hold = false
        /** Se cambia en las pruebas del emulador, que no tiene a nadie que le hable. */
        internal var microphone: () -> Mic? = ::phoneMic

        /** Está dentro de una plática ahora mismo. */
        val talking = MutableStateFlow(false)

        fun canTalk(c: Context) = Store(c).run { session != null && !asleep } && ContextCompat.checkSelfPermission(c, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        fun can(c: Context) = Store(c).wake && WakeModel.ready(c) && canTalk(c)
        /** Entra en la plática que haya alrededor. Solo desde la app abierta: Android no deja encender el micrófono desde el fondo. */
        fun talk(c: Context) { if (canTalk(c)) ContextCompat.startForegroundService(c, Intent(c, WakeService::class.java).setAction(TALK)) }
        fun leave(c: Context) { if (talking.value) c.startService(Intent(c, WakeService::class.java).setAction(LEAVE)) }
        fun start(c: Context) {
            if (!can(c)) return
            try { ContextCompat.startForegroundService(c, Intent(c, WakeService::class.java)) } catch (e: IllegalStateException) { Log.w("booths", "No puedo escuchar desde aquí", e); askToResume(c) }
        }
        fun stop(c: Context) { c.stopService(Intent(c, WakeService::class.java)); c.getSystemService(NotificationManager::class.java).cancel(RESUME) }
        fun askToResume(c: Context) { if (can(c)) Notices.show(c, Notices.GENERAL, RESUME, "BOOTHS no está escuchando", "Android exige que lo despiertes tú tras reiniciar. Toca aquí.") }
    }
}

/** Permisos pendientes cuando BOOTHS no está en pantalla: se responden desde la notificación, con el teléfono desbloqueado. */
object Approvals {
    fun question(a: Action): String {
        val what = describe(a.input).filter { it.first in setOf("purpose", "label", "url", "text", "title") }.joinToString(". ") { it.second }
        return listOf(a.reason.orEmpty(), what).filter { it.isNotBlank() }.joinToString(" ").take(400) + " ¿Lo hago?"
    }
    fun show(c: Context, a: Action): Boolean {
        if (!Notices.allowed(c)) return false
        fun answer(yes: Boolean) = PendingIntent.getBroadcast(c, (a.id + yes).hashCode(), Intent(c, DecisionReceiver::class.java).putExtra("id", a.id).putExtra("yes", yes), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        fun button(name: String, yes: Boolean) = NotificationCompat.Action.Builder(0, name, answer(yes)).setAuthenticationRequired(true).build()
        val b = NotificationCompat.Builder(c, Notices.REMINDERS).setSmallIcon(R.drawable.ic_notice).setColor(0xFF4FD8EB.toInt()).setContentTitle("BOOTHS necesita tu permiso")
            .setContentText(question(a)).setStyle(NotificationCompat.BigTextStyle().bigText(question(a))).setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setContentIntent(PendingIntent.getActivity(c, 0, Intent(c, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)).setAutoCancel(true)
        // Borrar exige abrir BOOTHS. Antes de Android 12 los botones funcionarían con el teléfono bloqueado: tampoco se ponen.
        if (!a.destructive && Build.VERSION.SDK_INT >= 31) b.addAction(button("Hazlo", true)).addAction(button("No", false))
        return try { c.getSystemService(NotificationManager::class.java).notify(a.id.hashCode(), b.build()); true } catch (_: SecurityException) { false }
    }
}
class DecisionReceiver : BroadcastReceiver() {
    override fun onReceive(c: Context, i: Intent) {
        val id = i.getStringExtra("id") ?: return
        val s = Store(c).session ?: return
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try { BoothsClient(s.url, s.token).decide(id, i.getBooleanExtra("yes", false)) } catch (e: ApiException) { Notices.show(c, Notices.GENERAL, id.hashCode() + 1, "BOOTHS", e.message.orEmpty()) }
            finally { c.getSystemService(NotificationManager::class.java).cancel(id.hashCode()); pending.finish() }
        }
    }
}
