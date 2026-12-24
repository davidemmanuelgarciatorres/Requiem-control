package booths.android

import android.content.Context
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.lifecycle.lifecycleScope
import booths.Address
import java.io.IOException
import java.net.ConnectException
import java.net.HttpURLConnection
import java.net.URI
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Dormida, la app no escucha, no avisa y no consulta nada; los permisos se conservan, sin usarse. La duerme «booths parar» y
 * solo la despierta ver que el servidor vuelve a contestar: abrirla con el servidor apagado no enciende nada.
 */
object Sleep {
    fun on(c: Context) {
        val store = Store(c)
        store.asleep = true
        WakeService.stop(c)
        SyncWorker.stop(c)
        Reminders.clear(c, store)
        Hands.active?.doze(true)
    }
    /** Con la app en pantalla: desde el fondo Android no deja abrir el micrófono. */
    fun off(c: Context) {
        val store = Store(c)
        store.asleep = false
        SyncWorker.schedule(c)
        Reminders.arm(c, store)
        Hands.active?.doze(false)
        Hands.checkLost(c)
        WakeService.start(c)
    }
}

/**
 * La abre «booths parar» desde Termux cuando el servidor ya está apagado. Como cualquier app podría abrirla, no hace caso si
 * el servidor contesta o si vive en otro equipo: así nadie puede dejar a BOOTHS sordo mientras funciona.
 */
class Power : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        lifecycleScope.launch {
            val url = Store(this@Power).session?.url
            if (url != null && Address.isHere(url) && !answers(url)) {
                Sleep.on(applicationContext)
                Toast.makeText(applicationContext, "BOOTHS duerme. Para despertarlo, en Termux: booths", Toast.LENGTH_LONG).show()
            }
            finish()
        }
    }
    private suspend fun answers(url: String) = withContext(Dispatchers.IO) {
        try {
            val link = URI("$url/api/health").toURL().openConnection() as HttpURLConnection
            link.connectTimeout = 1_500; link.readTimeout = 1_500
            try { link.responseCode > 0 } finally { link.disconnect() }
        } catch (_: ConnectException) { false } catch (_: IOException) { true } // si tarda o contesta mal, apagado no está
    }
}
