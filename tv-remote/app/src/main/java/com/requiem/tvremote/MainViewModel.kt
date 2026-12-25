package com.requiem.tvremote

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.requiem.tvremote.core.Learned
import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.TvApp
import com.requiem.tvremote.core.TvClient
import com.requiem.tvremote.core.TvException
import com.requiem.tvremote.core.TvKind
import com.requiem.tvremote.data.DeviceStore
import com.requiem.tvremote.data.TvDevice
import com.requiem.tvremote.ir.AndroidIrBlaster
import com.requiem.tvremote.ir.IrBlaster
import com.requiem.tvremote.ir.IrClient
import com.requiem.tvremote.ir.IrCode
import com.requiem.tvremote.ir.IrDatabase
import com.requiem.tvremote.ir.IrFinder
import com.requiem.tvremote.net.AndroidTvClient
import com.requiem.tvremote.net.AndroidTvPairing
import com.requiem.tvremote.net.Discovery
import com.requiem.tvremote.net.FoundTv
import com.requiem.tvremote.net.Identity
import com.requiem.tvremote.net.LgClient
import com.requiem.tvremote.net.RokuClient
import com.requiem.tvremote.net.SamsungClient
import com.requiem.tvremote.net.isLocalAddress
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

enum class Screen { REMOTE, ADD, IR_BRANDS, IR_TEST }

data class ScanState(
    val running: Boolean = false,
    val progress: Float = 0f,
    val found: List<FoundTv> = emptyList(),
    val message: String? = null,
)

data class PairingState(val waitingForTv: Boolean = true, val checking: Boolean = false, val error: String? = null)

data class IrTestState(
    val brand: String?,
    val step: IrFinder.Step,
    val position: Int,
    val total: Int,
    val auto: Boolean = false,
    val sent: Boolean = false,
)

data class UiState(
    val screen: Screen = Screen.REMOTE,
    val devices: List<TvDevice> = emptyList(),
    val currentId: String? = null,
    val scan: ScanState = ScanState(),
    val pairing: PairingState? = null,
    val irTest: IrTestState? = null,
    val brands: List<String> = emptyList(),
    /** La tele no contestó en su dirección de siempre y se está buscando sola en la red. */
    val searching: Boolean = false,
) {
    val current: TvDevice? get() = devices.find { it.id == currentId }
}

class MainViewModel(
    app: Application,
    private val blaster: IrBlaster,
    private val discovery: Discovery,
    private val localPrefixes: suspend () -> List<String>,
    clientFactory: ((TvDevice) -> TvClient)?,
) : AndroidViewModel(app) {

    @Suppress("unused") // el que usa Android
    constructor(app: Application) : this(app, AndroidIrBlaster(app), Discovery(), Discovery::localPrefixes, null)

    private val store = DeviceStore(app)
    private val identity by lazy { Identity.loadOrCreate(app.filesDir) }
    private val controller = RemoteController(viewModelScope, createClient = clientFactory ?: ::createClient)

    private val _ui = MutableStateFlow(UiState())
    val ui: StateFlow<UiState> = _ui
    val link: StateFlow<Link> = controller.link

    private val notices = Channel<String>(Channel.BUFFERED)
    val messages = notices.receiveAsFlow()

    val hasInfrared: Boolean get() = blaster.available
    val client: TvClient? get() = controller.client

    private var scanJob: Job? = null
    private var pairing: AndroidTvPairing? = null
    private var pairingJob: Job? = null
    private var irDb: IrDatabase? = null
    private var finder: IrFinder? = null
    private var autoJob: Job? = null
    private var searchJob: Job? = null
    private var searchedFor: String? = null

    init {
        val devices = store.load()
        val current = devices.find { it.id == store.lastId } ?: devices.firstOrNull()
        _ui.value = UiState(
            screen = if (devices.isEmpty()) Screen.ADD else Screen.REMOTE, devices = devices, currentId = current?.id
        )
        viewModelScope.launch { for (n in controller.notices) notices.send(n) }
        viewModelScope.launch {
            controller.link.collect {
                when {
                    it is Link.NeedsPairing -> startPairing()
                    it is Link.Ready -> learnUid()
                    it is Link.Failed && it.unreachable -> findAgain()
                }
            }
        }
        controller.select(current)
    }

    private fun createClient(d: TvDevice): TvClient = when (d.kind) {
        TvKind.ROKU -> RokuClient(d.host)
        TvKind.SAMSUNG -> SamsungClient(d.host, d.token) { learn(d.id, it) }
        TvKind.LG -> LgClient(d.host, d.token, macs = d.macs) { learn(d.id, it) }
        TvKind.ANDROID_TV -> LazyAndroidTv(d.host)
        TvKind.INFRARED -> IrClient(blaster, d.irCodes)
    }

    /** Crear la identidad tarda (llave RSA): se hace fuera del hilo principal, en la primera conexión. */
    private inner class LazyAndroidTv(private val host: String) : TvClient {
        private var real: AndroidTvClient? = null
        override val isConnected get() = real?.isConnected == true
        override val apps = TvApp.entries.toSet()
        override val canType = true
        override fun supports(key: RemoteKey) = AndroidTvClient.supports(key)
        override suspend fun connect() {
            val c = real ?: AndroidTvClient(withContext(Dispatchers.IO) { identity }, host).also { real = it }
            c.connect()
        }

        private fun ready() = real ?: throw TvException.Unreachable()
        override suspend fun press(key: RemoteKey) = ready().press(key)
        override suspend fun type(text: String) = ready().type(text)
        override suspend fun launch(app: TvApp) = ready().launch(app)
        override fun close() { real?.close() }
    }

    private fun learn(id: String, news: Learned) {
        viewModelScope.launch {
            editDevice(id) { d ->
                d.copy(
                    token = news.token ?: d.token,
                    macs = news.macs.ifEmpty { d.macs },
                    // El nombre de la tele solo reemplaza al genérico, nunca a uno que puso la persona.
                    name = if (news.name != null && d.name == GENERIC_LG) news.name else d.name,
                )
            }
        }
    }

    private fun editDevice(id: String, change: (TvDevice) -> TvDevice) {
        _ui.update { s -> s.copy(devices = s.devices.map { if (it.id == id) change(it) else it }) }
        store.save(_ui.value.devices)
        _ui.value.devices.find { it.id == id }?.let(controller::refresh)
    }

    /** Las teles guardadas con la versión 1.0 no traen identificador: se les pregunta al conectar. */
    private fun learnUid() {
        val d = _ui.value.current?.takeIf { it.uid == null && it.kind != TvKind.INFRARED } ?: return
        viewModelScope.launch {
            val uid = discovery.identify(d.host)?.takeIf { it.kind == d.kind }?.uid ?: return@launch
            editDevice(d.id) { it.copy(uid = uid) }
        }
    }

    /**
     * La tele guardada no contestó: puede que el módem le haya cambiado la dirección. Se busca una vez por intento
     * y solo se acepta la misma tele, nunca otra parecida.
     */
    private fun findAgain() {
        val d = _ui.value.current ?: return
        val uid = d.uid ?: return
        if (searchedFor == d.id) return
        searchedFor = d.id
        searchJob = viewModelScope.launch {
            val prefixes = localPrefixes()
            if (prefixes.isEmpty()) {
                searchedFor = null // sin Wi‑Fi no contó como intento
                return@launch
            }
            _ui.update { it.copy(searching = true) }
            val found = try {
                discovery.find(prefixes, d.kind, uid)
            } finally {
                _ui.update { it.copy(searching = false) }
            }
            if (found == null || link.value == Link.Ready) return@launch
            if (found.host != d.host) editDevice(d.id) { it.copy(host = found.host) }
            controller.select(_ui.value.current)
        }
    }

    private fun stopSearch() {
        searchJob?.cancel()
        searchedFor = null
    }

    // --- Teles guardadas ---

    fun select(id: String) {
        stopSearch()
        store.lastId = id
        _ui.update { it.copy(currentId = id, screen = Screen.REMOTE) }
        controller.select(_ui.value.current)
    }

    fun rename(id: String, name: String) {
        if (name.isNotBlank()) editDevice(id) { it.copy(name = name.trim()) }
    }

    fun delete(id: String) {
        _ui.update { s ->
            val left = s.devices.filter { it.id != id }
            s.copy(devices = left, screen = if (left.isEmpty()) Screen.ADD else Screen.REMOTE)
        }
        store.save(_ui.value.devices)
        val next = _ui.value.devices.firstOrNull()
        if (next != null) select(next.id) else {
            stopSearch()
            _ui.update { it.copy(currentId = null) }
            controller.select(null)
        }
    }

    private fun addDevice(d: TvDevice) {
        _ui.update { it.copy(devices = it.devices + d) }
        store.save(_ui.value.devices)
        select(d.id)
    }

    // --- Control ---

    fun press(key: RemoteKey) = controller.press(key)
    fun launchApp(app: TvApp) = controller.submit { it.launch(app) }
    fun type(text: String) { if (text.isNotEmpty()) controller.submit { it.type(text) } }
    fun reconnect() {
        stopSearch()
        controller.disconnect()
        controller.start()
    }

    /** Los botones de volumen del teléfono mueven el de la tele mientras se ve el control. */
    fun volumeButton(up: Boolean): Boolean {
        if (!controlsVolume) return false
        press(if (up) RemoteKey.VOL_UP else RemoteKey.VOL_DOWN)
        return true
    }

    val controlsVolume: Boolean
        get() = _ui.value.screen == Screen.REMOTE && client?.supports(RemoteKey.VOL_UP) == true

    fun onForeground() = controller.start()

    /** El teléfono se acaba de unir al Wi‑Fi. [rerouted]: hasta ahora la app salía por otra red (datos móviles). */
    fun onWifi(rerouted: Boolean) {
        val l = link.value
        if (l is Link.Failed && l.unreachable || l is Link.Connecting && rerouted) reconnect()
    }

    fun onBackground() {
        stopAuto()
        stopSearch()
        // Durante el emparejamiento no se corta nada: la persona puede salir un momento.
        if (_ui.value.pairing == null) controller.disconnect()
    }

    // --- Navegación ---

    fun open(screen: Screen) {
        if (screen == Screen.IR_BRANDS) loadBrands()
        _ui.update { it.copy(screen = screen) }
    }

    /** Devuelve false si ya no hay a dónde regresar (y la app debe cerrarse). */
    fun back(): Boolean {
        val s = _ui.value
        val target = when (s.screen) {
            Screen.REMOTE -> return false
            Screen.ADD -> if (s.devices.isEmpty()) return false else Screen.REMOTE
            Screen.IR_BRANDS -> Screen.ADD
            Screen.IR_TEST -> Screen.IR_BRANDS
        }
        stopAuto()
        if (s.screen == Screen.ADD) stopScan()
        _ui.update { it.copy(screen = target) }
        return true
    }

    // --- Búsqueda por Wi‑Fi ---

    fun scan() {
        scanJob?.cancel()
        _ui.update { it.copy(scan = ScanState(running = true)) }
        scanJob = viewModelScope.launch {
            val prefixes = localPrefixes()
            if (prefixes.isEmpty()) {
                _ui.update { it.copy(scan = ScanState(message = "Conéctate al mismo Wi‑Fi que la tele y vuelve a buscar.")) }
                return@launch
            }
            discovery.scan(
                prefixes,
                onProgress = { p -> _ui.update { it.copy(scan = it.scan.copy(progress = maxOf(p, it.scan.progress))) } },
                onFound = { tv -> _ui.update { it.copy(scan = it.scan.copy(found = it.scan.found + tv)) } },
            )
            _ui.update {
                it.copy(scan = it.scan.copy(running = false, progress = 1f, message = if (it.scan.found.isEmpty()) NOTHING_FOUND else null))
            }
        }
    }

    private fun stopScan() {
        scanJob?.cancel()
        _ui.update { it.copy(scan = it.scan.copy(running = false)) }
    }

    fun addByAddress(host: String) {
        val address = host.trim()
        if (!isLocalAddress(address)) {
            _ui.update { it.copy(scan = it.scan.copy(message = "Esa no es una dirección de red local. Se ve así: 192.168.1.50")) }
            return
        }
        scanJob?.cancel()
        _ui.update { it.copy(scan = ScanState(running = true)) }
        scanJob = viewModelScope.launch {
            val tv = discovery.identify(address)
            _ui.update {
                it.copy(scan = ScanState(message = if (tv == null) "En $address no contestó ninguna tele compatible." else null))
            }
            if (tv != null) add(tv)
        }
    }

    fun add(tv: FoundTv) {
        stopScan()
        val s = _ui.value
        fun couldBe(d: TvDevice) = d.kind == tv.kind && (d.uid == null || tv.uid == null || d.uid == tv.uid)
        val known = s.devices.find { it.kind == tv.kind && it.uid != null && it.uid == tv.uid }
            ?: s.devices.find { couldBe(it) && it.host == tv.host }
            // El módem a veces cambia la dirección: misma marca y nombre propio, y la dirección vieja ya no contesta.
            ?: s.devices.find { d ->
                couldBe(d) && d.name == tv.name && tv.name != GENERIC_LG && s.scan.found.none { it.host == d.host }
            }
        if (known != null) {
            editDevice(known.id) { it.copy(host = tv.host, uid = tv.uid ?: it.uid) }
            select(known.id)
        } else addDevice(TvDevice(tv.kind, tv.name, tv.host, uid = tv.uid))
    }

    // --- Emparejar Android TV ---

    fun startPairing() {
        val d = _ui.value.current?.takeIf { it.kind == TvKind.ANDROID_TV } ?: return
        pairingJob?.cancel()
        pairing?.close()
        _ui.update { it.copy(pairing = PairingState()) }
        pairingJob = viewModelScope.launch {
            val p = AndroidTvPairing(withContext(Dispatchers.IO) { identity }, d.host)
            pairing = p
            try {
                p.start()
                _ui.update { it.copy(pairing = PairingState(waitingForTv = false)) }
            } catch (e: TvException) {
                _ui.update { it.copy(pairing = PairingState(waitingForTv = false, error = e.message)) }
            }
        }
    }

    fun submitPairingCode(code: String) {
        val p = pairing ?: return
        _ui.update { it.copy(pairing = it.pairing?.copy(checking = true, error = null)) }
        pairingJob = viewModelScope.launch {
            try {
                p.finish(code)
                _ui.value.currentId?.let { id -> editDevice(id) { it.copy(token = "ok") } }
                _ui.update { it.copy(pairing = null) }
                reconnect()
            } catch (e: TvException) {
                _ui.update { it.copy(pairing = PairingState(waitingForTv = false, error = e.message)) }
            }
        }
    }

    fun cancelPairing() {
        pairingJob?.cancel()
        pairing?.close()
        pairing = null
        _ui.update { it.copy(pairing = null) }
    }

    // --- Infrarrojo ---

    private suspend fun database(): IrDatabase = irDb ?: withContext(Dispatchers.IO) {
        IrDatabase(getApplication<Application>().assets.open("ir_db.json").bufferedReader().use { it.readText() })
    }.also { irDb = it }

    private fun loadBrands() {
        viewModelScope.launch {
            val all = database().brands
            _ui.update { it.copy(brands = IrDatabase.COMMON.filter(all::contains) + (all - IrDatabase.COMMON.toSet())) }
        }
    }

    /** [brand] null: no sabe la marca, se prueban todas. */
    fun startIrTest(brand: String?) {
        viewModelScope.launch {
            val db = database()
            finder = IrFinder(if (brand == null) db.allCandidates() else db.candidates(brand))
            publishFinder(brand)
            _ui.update { it.copy(screen = Screen.IR_TEST) }
        }
    }

    private fun publishFinder(brand: String?, auto: Boolean = false, sent: Boolean = false) {
        val f = finder ?: return
        _ui.update { it.copy(irTest = IrTestState(brand, f.step, f.position, f.total, auto, sent)) }
    }

    fun sendIrTest() {
        val f = finder ?: return
        val code = f.current?.codes?.get(f.testKey) ?: return
        viewModelScope.launch {
            transmit(code)
            publishFinder(_ui.value.irTest?.brand, _ui.value.irTest?.auto == true, sent = true)
        }
    }

    private suspend fun transmit(code: String) = withContext(Dispatchers.IO) {
        try {
            blaster.send(IrCode.parse(code).signal())
        } catch (e: RuntimeException) {
            notices.trySend("El emisor infrarrojo no respondió.")
        }
        Unit
    }

    fun answerIrTest(worked: Boolean) {
        val f = finder ?: return
        val brand = _ui.value.irTest?.brand
        if (worked) f.yes() else f.no()
        if (f.step == IrFinder.Step.FOUND) {
            val set = f.current ?: return
            addDevice(TvDevice(TvKind.INFRARED, "Tele ${brand ?: set.brand}", irCodes = set.codes))
        } else publishFinder(brand)
    }

    /** Va mandando códigos solo, para no tener que tocar la pantalla cien veces. */
    fun toggleAuto() {
        val f = finder ?: return
        val brand = _ui.value.irTest?.brand
        if (autoJob?.isActive == true) {
            autoJob?.cancel()
            f.rewind(AUTO_REWIND)
            publishFinder(brand)
            return
        }
        autoJob = viewModelScope.launch {
            publishFinder(brand, auto = true)
            while (f.step == IrFinder.Step.POWER) {
                f.current?.codes?.get(RemoteKey.POWER)?.let { transmit(it) }
                delay(AUTO_INTERVAL_MS)
                f.no()
                publishFinder(brand, auto = f.step == IrFinder.Step.POWER)
            }
        }
    }

    private fun stopAuto() {
        if (autoJob?.isActive == true) toggleAuto()
    }

    override fun onCleared() {
        controller.disconnect()
        pairing?.close()
    }

    companion object {
        const val GENERIC_LG = "LG webOS"
        private const val AUTO_INTERVAL_MS = 1_500L
        private const val AUTO_REWIND = 2
        private const val NOTHING_FOUND =
            "No encontré teles. Revisa que la tele esté prendida y en el mismo Wi‑Fi que tu teléfono. Si no es smart TV, usa el modo infrarrojo."
    }
}
