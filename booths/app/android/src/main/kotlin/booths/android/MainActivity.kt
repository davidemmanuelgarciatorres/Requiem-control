package booths.android

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.SystemBarStyle
import androidx.activity.viewModels

class MainActivity : ComponentActivity() {
    private val assistant: Assistant by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val dark = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT)
        enableEdgeToEdge(dark, dark)
        if (savedInstanceState == null) handle(intent)
        setContent { BoothsTheme { Root(assistant) } }
    }
    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); handle(intent) }
    override fun onResume() { super.onResume(); assistant.resume(this) }
    override fun onPause() { assistant.pause(); super.onPause() }

    /** Lo compartido desde otra app se deja escrito, sin enviarlo: puede contener cualquier cosa. */
    private fun handle(i: Intent?) {
        if (i?.action == Intent.ACTION_SEND) i.getStringExtra(Intent.EXTRA_TEXT)?.let { assistant.draft = it.take(20_000) }
    }
}
