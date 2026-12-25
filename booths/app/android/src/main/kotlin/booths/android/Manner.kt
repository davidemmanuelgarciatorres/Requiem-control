package booths.android

import android.Manifest
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonPrimitive

private const val LONGEST = 20_000 // el mismo tope que el servidor
private val VOICES = listOf("Algenib" to "Rasposa", "Charon" to "Serena", "Umbriel" to "Relajada", "Zubenelgenubi" to "Informal", "Gacrux" to "Madura", "Sulafat" to "Cálida", "telefono" to "La del teléfono")
private val LEVELS = listOf("llamado" to "Solo si me nombran", "justo" to "Cuando aporte algo", "activo" to "Como uno más")

/** Quién es el usuario, cómo suena BOOTHS y cuánto se mete en una plática. */
@Composable fun Manner(a: Assistant, s: booths.Settings, reload: () -> Unit) {
    val c = LocalContext.current
    fun change(key: String, value: String, after: () -> Unit = {}) = a.attempt { changeSettings(mapOf(key to JsonPrimitive(value))); reload(); after() }

    Section("Sobre ti")
    Muted("Lo que BOOTHS tiene en cuenta al hablar contigo. Se guarda en tu servidor y viaja con cada mensaje al modelo que uses, salvo con el teléfono bloqueado. No le da permisos nuevos.")
    var profile by remember(s.profile) { mutableStateOf(s.profile) }
    OutlinedTextField(profile, { profile = it.take(LONGEST) }, Modifier.fillMaxWidth(), label = { Text("Tu perfil") }, placeholder = { Text("Quién eres, en qué andas, cómo quieres que te trate") }, minLines = 3, maxLines = 10,
        keyboardOptions = KeyboardOptions(KeyboardCapitalization.Sentences))
    val open = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) a.attempt {
            val text = withContext(Dispatchers.IO) { c.contentResolver.openInputStream(uri)?.use(::beginning) } ?: throw java.io.IOException("No pude abrir ese archivo.")
            if ('\u0000' in text) throw java.io.IOException("Eso no es un archivo de texto.")
            if (text.length > LONGEST) a.notice = "Es muy largo: me quedo con las primeras $LONGEST letras."
            profile = text.take(LONGEST).trim()
        }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Button({ change("profile", profile.trim()) { a.notice = if (profile.isBlank()) "Perfil borrado." else "Listo, ya sé con quién hablo." } }, enabled = profile.trim() != s.profile) { Text("Guardar perfil") }
        OutlinedButton({ open.launch(arrayOf("text/*")) }) { Text("Abrir archivo") }
    }

    Section("Mi voz")
    Choices(VOICES, s.voice) { change("voice", it) }
    Muted("Son voces de Gemini, gratis con tu clave: mis respuestas pasan por Google para convertirse en voz. Si se acaba la cuota o no hay internet, uso la del teléfono.")
    var rate by remember { mutableFloatStateOf(a.store.rate) }
    Text("Velocidad")
    Slider(rate, { rate = it }, onValueChangeFinished = { a.setRate(rate) }, valueRange = .6f..1.6f)
    OutlinedButton({ a.voice.speak("Aquí Booths. Se me oye bien, supongo.") }) { Text("Probar la voz") }

    Section("Pláticas")
    Muted("Entro en una plática en persona, escucho a todos y hablo sin que me llames. Al entrar aviso en voz alta, porque los demás tienen que saberlo.")
    Text("¿Cuánto me meto?")
    Choices(LEVELS, s.talkLevel) { change("talk_level", it) }
    val enter = rememberTalk(a)
    val inside by WakeService.talking.collectAsState()
    Button({ if (inside) WakeService.leave(c) else enter() }) { Text(if (inside) "Salir de la plática" else "Entrar en la plática") }
    if (a.store.wake) Muted("También puedes decir «Booths, únete a la plática». Para que me vaya, díganmelo o toca «Salir» en la notificación.")
}

/** Una letra más del tope basta para saber que no cabe. */
private fun beginning(s: java.io.InputStream): String {
    val b = CharArray(LONGEST + 1); var n = 0
    val r = s.reader()
    while (n < b.size) { val k = r.read(b, n, b.size - n); if (k < 0) break; n += k }
    return b.concatToString(0, n)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable private fun Choices(options: List<Pair<String, String>>, chosen: String, pick: (String) -> Unit) = FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
    options.forEach { (k, name) -> FilterChip(chosen == k, { pick(k) }, { Text(name) }) }
}

/** Explica la primera vez adónde va el sonido, pide el micrófono y entra en la plática. */
@Composable fun rememberTalk(a: Assistant): () -> Unit {
    val c = LocalContext.current
    var explain by remember { mutableStateOf(false) }
    fun go() { a.voice.stopListening(); a.voice.shutUp(); WakeService.talk(c) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { if (WakeService.canTalk(c)) go() else a.notice = "Sin el micrófono no puedo escuchar la plática." }
    fun enter() { if (WakeService.canTalk(c)) go() else ask.launch(listOfNotNull(Manifest.permission.RECORD_AUDIO, if (Build.VERSION.SDK_INT >= 33) Manifest.permission.POST_NOTIFICATIONS else null).toTypedArray()) }
    if (explain) AlertDialog({ explain = false }, title = { Text("Antes de entrar") },
        text = { Text("Mientras dure, lo que digan todos pasa por Google para entenderlo. En su plan gratis puede usarlo para mejorar sus productos y puede oírlo una persona, así que no me metas en temas privados o confidenciales. Yo no guardo la grabación ni lo que se dijo.\n\nPregunta a los demás si están de acuerdo. Yo también aviso al entrar.") },
        confirmButton = { TextButton({ explain = false; a.store.talkExplained = true; enter() }) { Text("Entrar") } }, dismissButton = { TextButton({ explain = false }) { Text("Cancelar") } })
    return { if (a.store.talkExplained) enter() else explain = true }
}
