package booths.android

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.app.Activity
import android.app.KeyguardManager
import android.app.SearchManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.graphics.Path
import android.graphics.Rect
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.security.advancedprotection.AdvancedProtectionManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import booths.AppRules
import kotlinx.coroutines.delay
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Maneja otras apps con el servicio de accesibilidad, que el usuario activa a mano en Android.
 * Solo actúa cuando BOOTHS recibe una orden, y solo en las apps marcadas en Sistemas: del resto no lee ni una palabra.
 */
open class Hands : AccessibilityService() {
    /** La ventana que hay delante. Aparte para poder probarlo sin un teléfono. */
    internal open fun view(): AccessibilityNodeInfo? = rootInActiveWindow
    private class Item(val node: AccessibilityNodeInfo, val label: String, val hint: String)
    private var items = listOf<Item>()
    @Volatile private var lastChange = 0L

    override fun onServiceConnected() { active = this; remember(this); doze(Store(this).asleep) }
    /** Dormida, conserva el permiso pero no recibe ni un aviso de lo que pasa en pantalla. */
    fun doze(on: Boolean) { serviceInfo = (serviceInfo ?: return).apply { eventTypes = if (on) 0 else AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED or AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED } }
    override fun onUnbind(intent: Intent?): Boolean { active = null; checkLost(this); return super.onUnbind(intent) }
    override fun onAccessibilityEvent(e: AccessibilityEvent?) { lastChange = System.nanoTime() }
    override fun onInterrupt() = Unit

    suspend fun act(action: String, app: String, ref: Int?, text: String, submit: Boolean): String {
        Unlock.ensure(this)
        when (action) {
            "open" -> open(app, text)
            "read" -> Unit
            "tap" -> {
                val item = item(ref)
                if (AppRules.isSensitive(item.label.ifEmpty { item.hint })) throw DeviceError("«${item.label.ifEmpty { "Ese botón sin nombre" }}» puede tener consecuencias: usa device_screen_confirm.")
                tap(item)
            }
            "type" -> type(item(ref), text, submit)
            "scroll_down", "scroll_up" -> scroll(action == "scroll_down")
            "back" -> { root(); performGlobalAction(GLOBAL_ACTION_BACK) }
            "home" -> { performGlobalAction(GLOBAL_ACTION_HOME); return "Pantalla de inicio." }
            else -> throw DeviceError("No sé hacer «$action».")
        }
        settle()
        return read()
    }
    /** Ya con permiso del usuario. El texto tiene que coincidir con el que se le enseñó. */
    suspend fun confirmed(ref: Int, label: String): String {
        Unlock.ensure(this)
        // Mientras el usuario daba permiso pudo quedar otra cosa delante: se vuelve a la app antes de tocar.
        val pkg = items.getOrNull(ref - 1)?.node?.packageName?.toString() ?: throw DeviceError("No hay elemento $ref. Vuelve a leer la pantalla.")
        if (view()?.packageName != pkg) {
            check(pkg)
            packageManager.getLaunchIntentForPackage(pkg)?.let { startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
            withTimeoutOrNull(5_000) { while (view()?.packageName != pkg) delay(200) }
            delay(500)
        }
        val item = item(ref)
        val real = AppRules.plain(item.label.ifEmpty { "sin nombre (${item.hint})" }).trim()
        if (real != AppRules.plain(label).trim()) throw DeviceError("Ese elemento no es «$label». Vuelve a leer la pantalla.")
        tap(item); settle()
        return read()
    }

    private suspend fun open(name: String, search: String) {
        val apps = Apps.installed(this)
        val label = DeviceTools.pickApp(name, apps.keys)
        val pkg = apps.getValue(label)
        check(pkg)
        val query = Intent(Intent.ACTION_SEARCH).setPackage(pkg).putExtra(SearchManager.QUERY, search)
        val i = if (search.isNotEmpty() && query.resolveActivity(packageManager) != null) query
            else packageManager.getLaunchIntentForPackage(pkg) ?: throw DeviceError("$label no se puede abrir.")
        startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        withTimeoutOrNull(10_000) { while (view()?.packageName != pkg) delay(200); true } ?: throw DeviceError("$label no llegó a abrirse. En Xiaomi revisa el permiso «Abrir ventanas nuevas en segundo plano».")
        delay(1200)
    }

    private fun check(pkg: String) {
        if (AppRules.isBlocked(pkg)) throw DeviceError("${Apps.label(this, pkg)} no la manejo: es una app de dinero, claves o ajustes.")
        if (pkg !in Store(this).handsApps) throw DeviceError("El usuario no me ha dado permiso para manejar ${Apps.label(this, pkg)}. Se activa en Sistemas, «Apps que puedo usar».")
    }
    private fun root(): AccessibilityNodeInfo {
        val r = view() ?: throw DeviceError("No veo la pantalla de la app.")
        check(r.packageName?.toString().orEmpty())
        return r
    }
    private fun item(ref: Int?): Item {
        root()
        val i = items.getOrNull((ref ?: throw DeviceError("Falta el número del elemento.")) - 1) ?: throw DeviceError("No hay elemento $ref. Vuelve a leer la pantalla.")
        if (!i.node.refresh()) throw DeviceError("La pantalla cambió. Vuelve a leerla.")
        check(i.node.packageName?.toString().orEmpty())
        return i
    }

    private suspend fun settle() {
        delay(500)
        withTimeoutOrNull(3500) { while (System.nanoTime() - lastChange < 500_000_000) delay(100) }
    }

    private fun read(): String {
        val root = root()
        val found = mutableListOf<Item>()
        val lines = mutableListOf<String>()
        fun own(n: AccessibilityNodeInfo) = (n.text?.takeIf { it.isNotBlank() } ?: n.contentDescription)?.toString()?.replace(Regex("\\s+"), " ")?.trim().orEmpty()
        fun inside(n: AccessibilityNodeInfo, out: MutableList<String>, depth: Int) {
            if (depth > 12 || out.size > 6 || !n.isVisibleToUser) return
            own(n).let { if (it.isNotEmpty() && it !in out) out += it }
            for (k in 0 until n.childCount) n.getChild(k)?.let { if (!it.isClickable) inside(it, out, depth + 1) }
        }
        fun walk(n: AccessibilityNodeInfo, depth: Int, covered: Boolean) {
            if (depth > 60 || lines.size >= MAX_LINES || !n.isVisibleToUser) return
            val act = n.isClickable || n.isEditable
            if (act) {
                val label = if (n.isPassword) "contraseña" else own(n).ifEmpty { mutableListOf<String>().also { inside(n, it, 0) }.joinToString(" · ") }.take(160)
                val hint = listOfNotNull(n.hintText, n.viewIdResourceName?.substringAfterLast('/')).joinToString(" ")
                found += Item(n, label, hint)
                val kind = when { n.isPassword -> "campo secreto"; n.isEditable -> "campo"; n.isCheckable -> if (n.isChecked) "marcado" else "sin marcar"; else -> "botón" }
                lines += "[${found.size}] $kind: ${label.ifEmpty { "sin nombre ($hint)" }}"
            } else if (!covered) own(n).let { if (it.isNotEmpty()) lines += "· ${it.take(200)}" }
            for (k in 0 until n.childCount) n.getChild(k)?.let { walk(it, depth + 1, covered || act) }
        }
        walk(root, 0, false)
        items = found
        val body = lines.joinToString("\n")
        return "App: ${Apps.label(this, root.packageName.toString())}\n" + if (lines.isEmpty()) "La app no deja ver el contenido de esta pantalla." else body.take(MAX_TEXT) + if (body.length > MAX_TEXT || lines.size >= MAX_LINES) "\n(hay más; desplázate)" else ""
    }

    private suspend fun tap(i: Item) {
        if (i.node.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return
        val r = Rect().also(i.node::getBoundsInScreen)
        if (r.isEmpty) throw DeviceError("No pude tocar «${i.label}».")
        val path = Path().apply { moveTo(r.exactCenterX(), r.exactCenterY()) }
        if (!dispatchGesture(GestureDescription.Builder().addStroke(GestureDescription.StrokeDescription(path, 0, 60)).build(), null, null)) throw DeviceError("No pude tocar «${i.label}».")
        delay(100)
    }
    private suspend fun type(i: Item, text: String, submit: Boolean) {
        if (i.node.isPassword) throw DeviceError("No escribo contraseñas. Eso lo hace el usuario.")
        if (!i.node.isEditable) throw DeviceError("Ahí no se puede escribir. Toca antes el campo y vuelve a leer.")
        val search = AppRules.isSearchField("${i.label} ${i.hint}")
        i.node.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
        if (!i.node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text) })) throw DeviceError("La app no dejó escribir.")
        if (!submit) return
        // En un chat, Intro envía el mensaje: solo se pulsa en buscadores.
        if (!search) throw DeviceError("Texto escrito, sin enviar: no es un buscador. Para enviarlo, usa device_screen_confirm con el botón.")
        delay(300)
        if (Build.VERSION.SDK_INT < 30 || !i.node.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)) throw DeviceError("Texto escrito. Falta tocar el botón de buscar o una sugerencia.")
    }
    private fun scroll(down: Boolean) {
        fun find(n: AccessibilityNodeInfo): AccessibilityNodeInfo? {
            var best: AccessibilityNodeInfo? = null; var size = 0
            fun go(x: AccessibilityNodeInfo) {
                if (x.isScrollable && x.isVisibleToUser) { val r = Rect().also(x::getBoundsInScreen); if (r.width() * r.height() > size) { size = r.width() * r.height(); best = x } }
                for (k in 0 until x.childCount) x.getChild(k)?.let(::go)
            }
            go(n); return best
        }
        val n = find(root()) ?: throw DeviceError("Esta pantalla no se desplaza.")
        if (!n.performAction(if (down) AccessibilityNodeInfo.ACTION_SCROLL_FORWARD else AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD)) throw DeviceError("No hay más hacia ese lado.")
    }

    companion object {
        private const val MAX_LINES = 110
        private const val MAX_TEXT = 6500
        @Volatile var active: Hands? = null; private set
        fun enabled(c: Context) = active != null || Settings.Secure.getString(c.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES).orEmpty()
            .split(':').any { ComponentName.unflattenFromString(it) == ComponentName(c, Hands::class.java) }
        /** La versión ligera no trae este servicio. */
        fun included(c: Context) = Apps.hasService(c, Hands::class.java)
        /** Tiene puesto el acceso directo de Android (la burbuja o las teclas de volumen), que al usarse enciende o apaga el permiso. */
        fun shortcut(c: Context) = listOf("accessibility_button_targets", "accessibility_shortcut_target_service").any { key ->
            runCatching { Settings.Secure.getString(c.contentResolver, key) }.getOrNull().orEmpty().split(':').any { ComponentName.unflattenFromString(it) == ComponentName(c, Hands::class.java) }
        }
        fun require(c: Context) = active?.takeUnless { Store(c).asleep } ?: throw DeviceError(when {
            Store(c).asleep -> "BOOTHS está dormido. Se despierta con «booths» en Termux."
            lost(c) -> "Android apagó el permiso «Usar apps por ti». Solo el usuario puede volver a encenderlo: en BOOTHS, Sistemas, «Usar apps por ti»."
            enabled(c) -> "Android tiene activado «Usar apps por ti», pero no lo ha arrancado. Hay que apagarlo y encenderlo en Ajustes, Accesibilidad."
            else -> "Para usar apps falta activar «Usar apps por ti» en Sistemas."
        })

        /** Está activo: si un día deja de estarlo, se avisará. */
        fun remember(c: Context) = Store(c).run { if (!handsOn || handsTold) { handsOn = true; handsTold = false } }
        /** Estuvo activo y ya no. Lo apaga Android (ahorro de batería, cierre forzado, Protección avanzada) o el usuario; BOOTHS no puede saber cuál. */
        fun lost(c: Context) = Store(c).handsOn && included(c) && !enabled(c)
        /** Avisa una sola vez de cada apagón. Volver a encenderlo es cosa del usuario: ninguna app puede, ni debe, hacerlo sola. */
        fun checkLost(c: Context) {
            if (Store(c).asleep) return // ya se dirá al despertar
            if (enabled(c)) return remember(c)
            if (!lost(c) || Store(c).handsTold) return
            Store(c).handsTold = Notices.show(c, Notices.GENERAL, LOST, "Se apagó «Usar apps por ti»", "Sin ese permiso no puedo tocar otras apps. Toca aquí, entra en «Apps descargadas» y enciende BOOTHS. Si lo apagaste tú, no hagas caso.", Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        }
        /** Desde Android 17, la Protección avanzada quita la accesibilidad a las apps que no son de accesibilidad. */
        fun shielded(c: Context) = Build.VERSION.SDK_INT >= 36 && runCatching { c.getSystemService(AdvancedProtectionManager::class.java)?.isAdvancedProtectionEnabled == true }.getOrDefault(false)
        private const val LOST = 7003
    }
}

/** Enciende la pantalla y pide desbloquear. El bloqueo lo quita el usuario: BOOTHS no puede ni intenta saltárselo. */
class Unlock : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
        getSystemService(KeyguardManager::class.java).requestDismissKeyguard(this, object : KeyguardManager.KeyguardDismissCallback() {
            override fun onDismissSucceeded() = finish()
            override fun onDismissCancelled() = finish()
            override fun onDismissError() = finish()
        })
    }

    companion object {
        fun locked(c: Context) = c.getSystemService(KeyguardManager::class.java).isKeyguardLocked
        fun secured(c: Context) = c.getSystemService(KeyguardManager::class.java).isDeviceLocked
        private fun ready(c: Context) = c.getSystemService(PowerManager::class.java).isInteractive && !locked(c)
        suspend fun ensure(c: Context) {
            if (ready(c)) return
            Apps.launch(c, Intent(c, Unlock::class.java), "No pude encender la pantalla.")
            withTimeoutOrNull(25_000) { while (!ready(c)) delay(200); true } ?: throw DeviceError("El teléfono está bloqueado. Para usar apps en pantalla tiene que desbloquearlo el usuario.")
            delay(500)
        }
    }
}
