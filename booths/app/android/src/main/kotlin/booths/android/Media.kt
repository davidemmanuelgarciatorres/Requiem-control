package booths.android

import android.app.SearchManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioManager
import android.media.MediaMetadata
import android.media.browse.MediaBrowser
import android.media.session.MediaController
import android.media.session.MediaSessionManager
import android.media.session.PlaybackState
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.service.media.MediaBrowserService
import android.service.notification.NotificationListenerService
import android.view.KeyEvent
import androidx.core.app.NotificationManagerCompat
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.delay
import kotlinx.coroutines.withTimeoutOrNull

/** Android exige este permiso para ver y manejar lo que suena en otras apps. BOOTHS no lee las notificaciones: la clase está vacía. */
class MediaAccess : NotificationListenerService()

/** Pone y controla música como lo hace un coche con Android Auto: hablando con la app, sin abrirla en pantalla. */
object Media {
    /** La versión ligera no trae este servicio: pone música igual, pero no ve lo que suena en otras apps. */
    fun included(c: Context) = Apps.hasService(c, MediaAccess::class.java)
    fun allowed(c: Context) = included(c) && c.packageName in NotificationManagerCompat.getEnabledListenerPackages(c)

    private fun services(c: Context): Map<String, ComponentName> =
        c.packageManager.queryIntentServices(Intent(MediaBrowserService.SERVICE_INTERFACE), 0).filter { it.serviceInfo.exported }
            .associate { it.serviceInfo.packageName to ComponentName(it.serviceInfo.packageName, it.serviceInfo.name) }

    private fun sessions(c: Context): List<MediaController> = if (!allowed(c)) emptyList() else
        try { c.getSystemService(MediaSessionManager::class.java).getActiveSessions(ComponentName(c, MediaAccess::class.java)) } catch (_: SecurityException) { emptyList() }

    private fun target(c: Context, store: Store, app: String): String {
        val apps = Apps.installed(c)
        if (app.isNotBlank()) return apps.getValue(DeviceTools.pickApp(app, apps.keys))
        sessions(c).firstOrNull { it.packageName != c.packageName }?.let { return it.packageName }
        store.musicApp?.takeIf { it in apps.values }?.let { return it }
        return services(c).keys.filter { it in apps.values }.singleOrNull() ?: throw DeviceError("¿En qué app de música?")
    }

    suspend fun play(c: Context, store: Store, query: String, app: String, mayOpen: Boolean): String {
        val pkg = target(c, store, app)
        val label = Apps.label(c, pkg)
        val current = sessions(c).firstOrNull { it.packageName == pkg }
        val before = current?.metadata?.let(::title)
        // Android congela los reproductores que llevan rato en pausa: conectarse a ellos los despierta; pedírselo a su sesión, no.
        val session: suspend () -> MediaController? = { current?.let { ask(it, query) } }
        val browser: suspend () -> MediaController? = { services(c)[pkg]?.let { viaBrowser(c, it, query) } }
        for (way in if (current?.isPlaying() == true) listOf(session, browser) else listOf(browser, session)) way()?.let { return done(store, pkg, it, label, query, before) }
        if (!mayOpen) throw DeviceError(
            if (query.isEmpty()) "$label no responde sin abrirla." else "$label no deja que otra app le ponga una canción concreta sin abrirla. Con permiso del usuario se puede abrir y manejar.")
        Unlock.ensure(c)
        val i = Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH).setPackage(pkg).putExtra(MediaStore.EXTRA_MEDIA_FOCUS, "vnd.android.cursor.item/*").putExtra(SearchManager.QUERY, query)
        if (i.resolveActivity(c.packageManager) == null) throw DeviceError("$label no acepta que le pidan canciones." + if (Hands.included(c)) " Hay que manejarla con device_screen." else "")
        Apps.launch(c, i, "$label no se pudo abrir.")
        val playing = withTimeoutOrNull(12_000) { while (true) { sessions(c).firstOrNull { it.packageName == pkg && it.isPlaying() }?.let { return@withTimeoutOrNull it }; delay(400) }; @Suppress("UNREACHABLE_CODE") null }
        return playing?.let { done(store, pkg, it, label, query, before) } ?: "$label abierta con la búsqueda «$query», pero no consta que esté sonando."
    }

    /** Pide la canción y espera a que suene de verdad; null si la app no quiso. */
    private suspend fun ask(m: MediaController, query: String): MediaController? {
        val before = m.metadata?.let(::title); val was = m.isPlaying(); val since = m.playbackState?.lastPositionUpdateTime
        if (query.isEmpty()) m.transportControls.play() else {
            if (((m.playbackState?.actions ?: 0L) and PlaybackState.ACTION_PLAY_FROM_SEARCH) == 0L) return null
            m.transportControls.playFromSearch(query, null)
        }
        return withTimeoutOrNull(12_000) {
            while (true) {
                delay(300)
                if (m.playbackState?.state == PlaybackState.STATE_ERROR) return@withTimeoutOrNull null
                val changed = !was || m.metadata?.let(::title) != before || query.isNotEmpty() && m.playbackState?.lastPositionUpdateTime != since
                if (m.isPlaying() && (changed || query.isEmpty())) { delay(700); return@withTimeoutOrNull m }
            }
            @Suppress("UNREACHABLE_CODE") null
        }
    }

    private suspend fun viaBrowser(c: Context, service: ComponentName, query: String): MediaController? {
        val connected = CompletableDeferred<Boolean>()
        val browser = MediaBrowser(c, service, object : MediaBrowser.ConnectionCallback() {
            override fun onConnected() { connected.complete(true) }
            override fun onConnectionFailed() { connected.complete(false) }
            override fun onConnectionSuspended() { connected.complete(false) }
        }, null)
        return try {
            browser.connect()
            if (withTimeoutOrNull(8_000) { connected.await() } != true) return null
            ask(MediaController(c, browser.sessionToken), query)
        } catch (_: SecurityException) { null } finally {
            // Se suelta con margen: al desconectar de golpe, algunas apps se apagan antes de empezar a sonar.
            Handler(Looper.getMainLooper()).postDelayed({ browser.disconnect() }, 30_000)
        }
    }

    private fun done(store: Store, pkg: String, m: MediaController, label: String, query: String, before: String?): String {
        store.musicApp = pkg
        val now = m.metadata?.let(::title)
        return when {
            now == null -> "$label está sonando, pero no dice qué."
            query.isNotEmpty() && now == before -> "$label aceptó la petición, pero sigue sonando $now."
            else -> "Suena $now en $label."
        }
    }
    private fun MediaController.isPlaying() = playbackState?.state in setOf(PlaybackState.STATE_PLAYING, PlaybackState.STATE_BUFFERING)
    private fun title(m: MediaMetadata): String? {
        val t = m.getString(MediaMetadata.METADATA_KEY_TITLE) ?: m.getString(MediaMetadata.METADATA_KEY_DISPLAY_TITLE) ?: return null
        val by = m.getString(MediaMetadata.METADATA_KEY_ARTIST) ?: m.getString(MediaMetadata.METADATA_KEY_DISPLAY_SUBTITLE)
        return "«$t»" + if (by.isNullOrBlank()) "" else " de $by"
    }

    fun control(c: Context, action: String): String {
        val audio = c.getSystemService(AudioManager::class.java)
        val m = sessions(c).let { all -> all.firstOrNull { it.isPlaying() } ?: all.firstOrNull() }
        fun key(code: Int) { audio.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, code)); audio.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_UP, code)) }
        when (action) {
            "louder", "quieter" -> {
                repeat(2) { audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, if (action == "louder") AudioManager.ADJUST_RAISE else AudioManager.ADJUST_LOWER, 0) }
                return "Volumen al ${100 * audio.getStreamVolume(AudioManager.STREAM_MUSIC) / audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)} %."
            }
            "what" -> {
                if (!included(c)) throw DeviceError("La versión ligera de BOOTHS no puede ver qué suena.")
                if (!allowed(c)) throw DeviceError("Falta activar «Música sin abrir apps» en Sistemas.")
                if (m == null || !m.isPlaying()) return "No suena nada."
                return m.metadata?.let(::title)?.let { "Suena $it en ${Apps.label(c, m.packageName)}." } ?: "Suena algo en ${Apps.label(c, m.packageName)}, pero no dice qué."
            }
            "play" -> m?.transportControls?.play() ?: key(KeyEvent.KEYCODE_MEDIA_PLAY)
            "pause" -> m?.transportControls?.pause() ?: key(KeyEvent.KEYCODE_MEDIA_PAUSE)
            "next" -> m?.transportControls?.skipToNext() ?: key(KeyEvent.KEYCODE_MEDIA_NEXT)
            "previous" -> m?.transportControls?.skipToPrevious() ?: key(KeyEvent.KEYCODE_MEDIA_PREVIOUS)
            else -> throw DeviceError("No sé hacer «$action» con la música.")
        }
        return "Pedido a ${m?.let { Apps.label(c, it.packageName) } ?: "la app que estuviera sonando"}."
    }
}

object Apps {
    fun hasService(c: Context, service: Class<*>) = try { c.packageManager.getServiceInfo(ComponentName(c, service), 0); true } catch (_: PackageManager.NameNotFoundException) { false }

    /** Nombre visible → paquete. */
    fun installed(c: Context): Map<String, String> {
        val pm = c.packageManager
        return pm.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0).associateBy({ it.loadLabel(pm).toString() }, { it.activityInfo.packageName })
    }
    fun label(c: Context, pkg: String): String = try { c.packageManager.getApplicationInfo(pkg, 0).loadLabel(c.packageManager).toString() } catch (_: PackageManager.NameNotFoundException) { pkg }

    /** Android solo deja abrir pantallas desde el fondo a quien tiene el permiso de accesibilidad activado. */
    fun launch(c: Context, i: Intent, missing: String) {
        val from: Context = c as? android.app.Activity ?: Hands.active ?: throw DeviceError(
            if (Hands.included(c)) "Con BOOTHS cerrado, Android no me deja abrir nada si no activas «Usar apps por ti» en Sistemas." else "Con BOOTHS cerrado, la versión ligera no puede abrir nada.")
        try { from.startActivity(if (from is android.app.Activity) i else i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } catch (_: android.content.ActivityNotFoundException) { throw DeviceError(missing) }
    }
}
