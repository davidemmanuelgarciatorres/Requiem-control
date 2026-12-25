package booths.android

import android.app.Activity
import android.app.Application
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import booths.Action
import booths.Address
import booths.ApiException
import booths.BoothsClient
import booths.LiveRun
import booths.Message
import booths.Meta
import booths.Run
import booths.RunEvent
import booths.Speech
import booths.Status
import java.io.ByteArrayOutputStream
import java.util.TimeZone
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

sealed interface Item {
    data class Said(val message: Message) : Item
    data class Steps(val actions: List<Action>) : Item
}
data class Photo(val name: String, val bitmap: Bitmap)
enum class Mood { IDLE, LISTENING, THINKING, SPEAKING, WAITING, ERROR }

class Assistant(app: Application) : AndroidViewModel(app), Voice.Listener {
    val store = Store(app)
    var session by mutableStateOf(store.session); private set
    var client by mutableStateOf(session?.let { BoothsClient(it.url, it.token) }); private set

    val items = mutableStateListOf<Item>()
    var title by mutableStateOf(NEW); private set
    var conversation by mutableStateOf(store.conversation); private set
    var live by mutableStateOf<LiveRun?>(null); private set
    var draft by mutableStateOf("")
    val photos = mutableStateListOf<Photo>()
    var status by mutableStateOf<Status?>(null); private set
    var offline by mutableStateOf(false); private set
    /** Apagado con «booths parar»: nada funciona hasta que el servidor vuelva. */
    var asleep by mutableStateOf(store.asleep); private set
    var notice by mutableStateOf<String?>(null)
    var sending by mutableStateOf(false); private set
    private var failed by mutableStateOf(false)

    val voice = Voice(app, this) { text -> client?.speech(text) ?: throw java.io.IOException("Sin servidor.") }
    private var voiceState by mutableStateOf(VoiceState.IDLE)
    var level by mutableFloatStateOf(0f); private set
    var handsFree by mutableStateOf(false); private set
    var speak by mutableStateOf(store.speak); private set
    private var silences = 0
    private var spoken = false

    /** Solo hay actividad mientras la app está en pantalla: Android no deja abrir otras apps desde el fondo. */
    private var activity: Activity? = null
    private var following: Job? = null
    private var polling: Job? = null
    private val asked = mutableSetOf<String>()

    val mood get() = when {
        voiceState == VoiceState.LISTENING -> Mood.LISTENING
        voiceState == VoiceState.SPEAKING -> Mood.SPEAKING
        live?.run?.status == "esperando" -> Mood.WAITING
        live != null || sending -> Mood.THINKING
        failed -> Mood.ERROR
        else -> Mood.IDLE
    }

    init { voice.rate = store.rate; if (client != null) conversation?.let(::open) }
    override fun onCleared() = voice.release()

    /** Lanza una petición y cuenta el error si falla; con 401 vuelve a la pantalla de emparejar. */
    fun attempt(block: suspend BoothsClient.() -> Unit): Job = viewModelScope.launch {
        val c = client ?: return@launch
        try { c.block() } catch (e: CancellationException) { throw e } catch (e: Exception) { report(e) }
    }
    fun report(e: Exception) {
        android.util.Log.w("booths", "Fallo", e)
        if (e is ApiException && e.unpaired) { forget(); notice = "Este teléfono ya no está emparejado." } else notice = e.message ?: "Algo falló."
    }

    // --- emparejado ---
    fun pair(address: String, code: String, done: (String?) -> Unit) = viewModelScope.launch {
        val a = when (val r = Address.parse(address)) { is Address.Bad -> return@launch done(r.reason); is Address.Ok -> r }
        try {
            val p = BoothsClient(a.url, null).pair(code.trim(), "${Build.MANUFACTURER} ${Build.MODEL}".take(60), TimeZone.getDefault().id)
            val s = Session(a.url, p.id, p.name, p.token)
            store.session = s
            store.asleep = false; asleep = false
            session = s
            client = BoothsClient(s.url, s.token)
            SyncWorker.schedule(getApplication())
            activity?.let(::resume)
            done(null)
        } catch (e: CancellationException) { throw e } catch (e: Exception) { done(e.message ?: "No pude emparejar.") }
    }
    fun unpair() = attempt { try { session?.let { unpair(it.id) } } finally { forget() } }
    private fun forget() {
        fresh()
        polling?.cancel()
        session = null
        client = null
        status = null
        Reminders.clear(getApplication(), store)
        store.session = null
        SyncWorker.stop(getApplication())
        store.wake = false; WakeService.stop(getApplication())
        store.asleep = false; asleep = false
    }

    // --- ciclo de vida ---
    fun resume(a: Activity) {
        activity = a
        asleep = store.asleep
        Hands.checkLost(a)
        if (!asleep && Hands.lost(a) && !store.handsTold) { store.handsTold = true; notice = "Se apagó «Usar apps por ti». En Sistemas te digo por qué y cómo evitarlo." }
        WakeService.start(a)
        runLocal()
        polling?.cancel()
        polling = viewModelScope.launch {
            while (client != null) { refresh(); delay(20_000) }
        }
    }
    fun pause() {
        activity = null
        polling?.cancel()
        handsFree = false // nunca se escucha con la app fuera de la pantalla
        voice.stopListening()
    }
    private suspend fun refresh() {
        val c = client ?: return
        try {
            status = c.status()
            offline = false
            if (store.asleep) { Sleep.off(getApplication()); asleep = false }
            Reminders.sync(getApplication(), store, c.agenda().reminders)
            Reminders.pullNotices(getApplication(), store, c) { t, b -> if (!Notices.show(getApplication(), Notices.GENERAL, (t + b).hashCode(), t, b)) notice = listOf(t, b).filter { it.isNotEmpty() }.joinToString(": ") }
        } catch (e: ApiException) { if (e.unpaired) report(e) else offline = true }
    }

    // --- conversación ---
    fun fresh() {
        following?.cancel(); live = null; failed = false; items.clear(); photos.clear(); title = NEW; voice.shutUp()
        conversation = null; store.conversation = null
    }
    fun open(id: String) = viewModelScope.launch {
        val c = client ?: return@launch
        try {
            val d = c.conversation(id)
            following?.cancel(); live = null; failed = false
            conversation = id; store.conversation = id; title = d.title
            items.clear(); items.addAll(d.messages.map { Item.Said(it) })
            d.activeRun?.let(::follow)
        } catch (e: ApiException) { if (e.status == 404) fresh() else report(e) }
    }

    fun send(text: String = draft.trim(), byVoice: Boolean = false) {
        if (text.isEmpty() && photos.isEmpty() || sending) return
        val names = photos.map { it.name }
        val key = java.util.UUID.randomUUID().toString()
        voice.shutUp()
        failed = false; sending = true
        viewModelScope.launch {
            try {
                val c = client ?: return@launch
                val run = c.chat(text, conversation, names, DeviceTools.offered(getApplication()), key)
                spoken = byVoice
                draft = ""; photos.clear()
                items += Item.Said(Message(role = "user", text = text, meta = Meta(images = names)))
                if (conversation == null) title = run.title
                conversation = run.conversationId; store.conversation = conversation
                if (live?.run?.id != run.id) follow(run.id)
            } catch (e: ApiException) { if (byVoice) draft = text; handsFree = false; report(e) } finally { sending = false }
        }
    }
    fun cancel() { live?.run?.id?.let { id -> attempt { cancel(id) } } }
    fun decide(action: String, approve: Boolean, after: () -> Unit = {}) = attempt { decide(action, approve); after() }

    private fun follow(id: String) {
        following?.cancel()
        live = LiveRun(Run(id, status = "en_marcha"))
        following = attempt {
            events(id).collect { e ->
                val now = (live ?: return@collect).apply(e)
                live = now
                runLocal()
                if (activity == null) now.run.actions.filter { it.needsApproval && asked.add(it.id) }.forEach { Approvals.show(getApplication(), it) }
                if (e is RunEvent.Done || e is RunEvent.Snapshot && !e.run.active) finish(now.run)
            }
        }
    }
    private fun finish(run: Run) {
        live = null
        failed = run.status == "fallida"
        if (run.actions.isNotEmpty()) items += Item.Steps(run.actions)
        val m = run.message
        if (m != null) items += Item.Said(m) else if (run.status == "cancelada") notice = "Cancelado."
        if (m != null && (speak || spoken || handsFree)) voice.speak(m.text)
        spoken = false
    }

    private fun runLocal() {
        val a = activity ?: (getApplication<Application>().takeIf { Hands.active != null } ?: return)
        for (action in live?.run?.actions.orEmpty()) {
            if (!action.isFor(session?.id) || !DeviceTools.claim(action.id)) continue
            val c = client ?: return
            // Fuera del ViewModel: usar otra app manda esta al fondo y la tarea tiene que seguir.
            background.launch { try { DeviceTools.carryOut(a, c, action) } catch (e: ApiException) { report(e) } }
        }
    }

    // --- imágenes ---
    fun attach(uri: Uri) {
        if (photos.size >= 4) { notice = "Máximo cuatro imágenes."; return }
        attempt {
            val bitmap = withContext(Dispatchers.IO) { Images.load(getApplication(), uri) }
            val jpeg = withContext(Dispatchers.Default) { ByteArrayOutputStream().also { bitmap.compress(Bitmap.CompressFormat.JPEG, 85, it) }.toByteArray() }
            photos += Photo(uploadImage(jpeg), bitmap)
        }
    }
    fun readText(p: Photo) {
        Images.readText(p.bitmap) { text, error ->
            if (error != null) notice = error
            else if (text.isBlank()) notice = "No veo texto en esa imagen."
            else { draft = listOf(draft, text).filter { it.isNotBlank() }.joinToString("\n"); photos.remove(p) }
        }
    }
    private val cache = object : LinkedHashMap<String, Bitmap>(16, .75f, true) { override fun removeEldestEntry(e: Map.Entry<String, Bitmap>) = size > 20 }
    suspend fun picture(name: String): Bitmap? = cache[name] ?: try {
        client?.image(name)?.let { withContext(Dispatchers.Default) { BitmapFactory.decodeByteArray(it, 0, it.size) } }?.also { cache[name] = it }
    } catch (_: ApiException) { null }

    // --- voz ---
    fun toggleMic() {
        when (voiceState) {
            VoiceState.LISTENING -> { handsFree = false; voice.stopListening() }
            VoiceState.SPEAKING -> { handsFree = false; voice.shutUp() }
            VoiceState.IDLE -> voice.listen()
        }
    }
    fun toggleHandsFree() { handsFree = !handsFree; silences = 0; if (handsFree) voice.listen() else voice.stopListening() }
    fun toggleSpeak() { speak = !speak; store.speak = speak; if (!speak) voice.shutUp() }
    fun setRate(r: Float) { store.rate = r; voice.rate = r }

    override fun onState(state: VoiceState) { voiceState = state; WakeService.hold = state != VoiceState.IDLE; if (state != VoiceState.LISTENING) level = 0f }
    override fun onLevel(level: Float) { this.level = level }
    override fun onPartial(text: String) { draft = text }
    override fun onHeard(text: String) {
        silences = 0; draft = ""
        if (Speech.isStop(text)) { handsFree = false; return }
        send(text, byVoice = true)
    }
    override fun onSilence() {
        draft = ""
        if (handsFree && ++silences < 2) voice.listen() else handsFree = false
    }
    override fun onSpoken() { if (handsFree && activity != null) voice.listen() }
    private var excused = false
    override fun onPlainVoice(reason: String) { if (!excused) { excused = true; notice = "Hablo con la voz del teléfono. $reason" } }
    override fun onVoiceError(message: String) { handsFree = false; notice = message }

    private val background = kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.SupervisorJob() + Dispatchers.Main)

    companion object { const val NEW = "Conversación nueva" }
}
