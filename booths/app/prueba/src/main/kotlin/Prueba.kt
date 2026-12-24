package org.ejemplo.musica

import android.app.Activity
import android.media.MediaMetadata
import android.media.browse.MediaBrowser
import android.media.session.MediaSession
import android.media.session.PlaybackState
import android.os.Bundle
import android.service.media.MediaBrowserService
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

class Reproductor : MediaBrowserService() {
    private lateinit var session: MediaSession
    private fun state(s: Int) = session.setPlaybackState(PlaybackState.Builder().setActions(PlaybackState.ACTION_PLAY or PlaybackState.ACTION_PAUSE or PlaybackState.ACTION_PLAY_FROM_SEARCH).setState(s, 0, 1f).build())
    override fun onCreate() {
        super.onCreate()
        session = MediaSession(this, "prueba")
        session.setCallback(object : MediaSession.Callback() {
            override fun onPlay() = state(PlaybackState.STATE_PLAYING)
            override fun onPause() = state(PlaybackState.STATE_PAUSED)
            override fun onPlayFromSearch(query: String, extras: Bundle?) {
                session.setMetadata(MediaMetadata.Builder().putString(MediaMetadata.METADATA_KEY_TITLE, query).putString(MediaMetadata.METADATA_KEY_ARTIST, "Artista").build())
                session.isActive = true
                state(PlaybackState.STATE_PLAYING)
            }
        })
        state(PlaybackState.STATE_NONE)
        sessionToken = session.sessionToken
    }
    override fun onGetRoot(pkg: String, uid: Int, hints: Bundle?) = BrowserRoot("raiz", null)
    override fun onLoadChildren(id: String, result: Result<MutableList<MediaBrowser.MediaItem>>) = result.sendResult(mutableListOf())
}

class Pantalla : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val said = TextView(this).apply { text = "Nada todavía" }
        fun button(name: String, action: () -> Unit) = Button(this).apply { text = name; isAllCaps = false; setOnClickListener { action() } }
        val field = EditText(this).apply {
            hint = "Buscar"; imeOptions = EditorInfo.IME_ACTION_SEARCH; setSingleLine()
            setOnEditorActionListener { v, _, _ -> list.removeAllViews(); (1..40).forEach { n -> list.addView(button("${v.text} $n") { said.text = "Suena ${v.text} $n" }) }; true }
        }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; fitsSystemWindows = true
            addView(said); addView(field); addView(button("Enviar") { said.text = "Enviado" }); addView(ScrollView(this@Pantalla).apply { addView(list) })
        })
    }
}
