package booths.android

import android.Manifest
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import booths.AppRules
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/** Lo que BOOTHS puede hacer con la app cerrada. Todo viene apagado y cada permiso dice qué implica antes de pedirlo. */
@Composable fun PhoneSkills(a: Assistant) {
    val c = LocalContext.current
    var turn by remember { mutableIntStateOf(0) }
    androidx.lifecycle.compose.LifecycleResumeEffect(Unit) { turn++; onPauseOrDispose { } }
    fun go(vararg options: Intent) { for (i in options) try { c.startActivity(i); return } catch (_: ActivityNotFoundException) { } catch (_: SecurityException) { }; a.notice = "Este teléfono no abre esa pantalla. Búscala en Ajustes." }
    val details = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${c.packageName}"))

    // --- 1. escuchar ---
    Title("1. Escuchar «Booths» con la app cerrada")
    Soft("Di «Booths, pon tal canción» aunque la pantalla esté apagada. Hasta oír su nombre, nada sale del teléfono; después, esa frase se manda a Gemini para entenderla. Gasta algo más de batería.")
    var wake by remember(turn) { mutableStateOf(a.store.wake) }
    var progress by remember { mutableStateOf<Float?>(null) }
    var job by remember { mutableStateOf<Job?>(null) }
    val scope = rememberCoroutineScope()
    fun set(on: Boolean) { a.store.wake = on; wake = on; if (on) WakeService.start(c) else if (!WakeService.talking.value) WakeService.stop(c) }
    fun turnOn() {
        if (WakeModel.ready(c)) return set(true)
        job = scope.launch {
            progress = 0f
            try { WakeModel.download(c.applicationContext) { progress = it }; set(true) } catch (e: CancellationException) { throw e } catch (e: Exception) { a.notice = "No pude bajar el oído: ${e.message}" } finally { progress = null }
        }
    }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r ->
        if (r[Manifest.permission.RECORD_AUDIO] == true || granted(c)) turnOn() else a.notice = "Sin el micrófono no puedo escucharte."
    }
    val p = progress
    if (p != null) {
        LinearProgressIndicator({ p }, Modifier.fillMaxWidth())
        Row(verticalAlignment = Alignment.CenterVertically) { Soft("Descargando el oído (39 MB, una sola vez): ${(p * 100).toInt()} %", Modifier.weight(1f)); TextButton({ job?.cancel() }) { Text("Cancelar") } }
    } else Toggle("Escuchar siempre", wake) { on ->
        if (!on) set(false) else if (granted(c) && Notices.allowed(c)) turnOn()
        else ask.launch(listOfNotNull(Manifest.permission.RECORD_AUDIO, if (Build.VERSION.SDK_INT >= 33) Manifest.permission.POST_NOTIFICATIONS else null).toTypedArray())
    }
    if (wake) {
        Soft("Tras reiniciar el teléfono hay que abrir BOOTHS una vez: Android no deja encender el micrófono solo.")
        val free = remember(turn) { c.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(c.packageName) }
        if (!free) {
            Text("El ahorro de batería puede apagarme el oído.", color = C.amber)
            @SuppressLint("BatteryLife") // app personal, fuera de Play: el usuario lo decide aquí
            val exempt = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:${c.packageName}"))
            OutlinedButton({ go(exempt, details) }) { Text("Quitar el ahorro de batería") }
        }
    }

    // --- 2. música ---
    Title("2. Música sin abrir apps")
    val media = remember(turn) { Media.allowed(c) }
    if (!Media.included(c)) Soft("En la versión ligera no hace falta permiso: pide la canción y dime en qué app. No todas lo aceptan. No puedo ver qué está sonando.")
    else if (media) Good("Activado.") else {
        Soft("Android llama a este permiso «acceso a notificaciones». BOOTHS lo usa solo para manejar la música: no lee tus notificaciones.")
        OutlinedButton({ go(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS), details) }) { Text("Activar música") }
    }

    // --- 3. usar apps ---
    Title("3. Usar apps por ti")
    val hands = remember(turn) { Hands.enabled(c) }
    if (!Hands.included(c)) Soft("No viene en la versión ligera. Es la que lleva los permisos que Play Protect no deja instalar.")
    else UseApps(a, hands, turn, { go(*it) }) { go(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS), details) }

    if (Media.included(c) && !media || Hands.included(c) && !hands) {
        Soft("¿Sale en gris o dice «configuración restringida»? Abre la ficha de BOOTHS, toca los tres puntos de arriba, «Permitir ajustes restringidos», y vuelve aquí.")
        OutlinedButton({ go(details) }) { Text("Abrir la ficha de BOOTHS") }
    }
    if (Build.MANUFACTURER.lowercase() in setOf("xiaomi", "redmi", "poco")) {
        Soft("En Xiaomi, además: permite «Abrir ventanas nuevas en segundo plano» y «Mostrar en pantalla de bloqueo».")
        OutlinedButton({ go(Intent("miui.intent.action.APP_PERM_EDITOR").putExtra("extra_pkgname", c.packageName), details) }) { Text("Permisos de Xiaomi") }
    }
}

/** Por qué se apaga solo y qué lo evita. Los pasos los da el usuario: BOOTHS no puede cambiar esos ajustes. */
@Composable private fun StayOn(go: (Array<Intent>) -> Unit) {
    val c = LocalContext.current
    val details = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${c.packageName}"))
    if (Hands.shielded(c)) Text("Tienes encendida la Protección avanzada de Android. Desde Android 17 apaga este permiso en todas las apps que no son de accesibilidad, y mientras siga encendida no durará. Protege más que esta función: decide tú cuál prefieres.", color = C.amber)
    val xiaomi = Build.MANUFACTURER.lowercase() in setOf("xiaomi", "redmi", "poco")
    Soft("Para que no se apague solo:\n" + (if (xiaomi) "1. En la ficha de BOOTHS: «Ahorro de batería», «Sin restricciones».\n2. Enciende su «Inicio automático».\n3. En recientes, deja pulsado BOOTHS y ponle el candado. No lo cierres con «Limpiar» ni deslizándolo.\n"
        else "1. En la ficha de BOOTHS: «Batería», «Sin restricciones».\n2. No lo cierres desde recientes.\n") + "${if (xiaomi) 4 else 3}. No uses «Forzar detención»: siempre lo apaga.")
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton({ go(arrayOf(details)) }) { Text("Batería") }
        if (xiaomi) OutlinedButton({ go(arrayOf(Intent("miui.intent.action.OP_AUTO_START").addCategory(Intent.CATEGORY_DEFAULT), details)) }) { Text("Inicio automático") }
    }
}

@Composable private fun UseApps(a: Assistant, hands: Boolean, turn: Int, go: (Array<Intent>) -> Unit, settings: () -> Unit) {
    val c = LocalContext.current
    val lost = remember(turn) { Hands.lost(c) }
    if (lost) Text("Estaba activado y se apagó. Cuando el ahorro de batería o «Limpiar» cierran BOOTHS a la fuerza, Android le quita este permiso.", color = C.amber)
    if (hands) Good("Activado.") else {
        Soft("Permiso de accesibilidad: deja a BOOTHS leer la pantalla, tocar y escribir. Solo lo hace en las apps que marques y cuando se lo pides. Lo que lea ahí se manda a Gemini, que en su plan gratis puede usarlo para mejorar sus productos: no marques apps con cosas privadas.")
        OutlinedButton({ settings() }) { Text("Activar uso de apps") }
    }
    if (remember(turn) { Hands.shortcut(c) }) Text("BOOTHS tiene puesto el acceso directo de accesibilidad (la burbuja). No le hace falta, y al tocarlo Android apaga este permiso. Quítalo en Ajustes, Accesibilidad, Apps descargadas, BOOTHS: apaga solo «Acceso directo».", color = C.amber)
    if (hands || lost) StayOn(go)
    var choosing by remember { mutableStateOf(false) }
    val chosen = remember(turn, choosing) { a.store.handsApps }
    val names = remember(chosen) { Apps.installed(c).filterValues { it in chosen }.keys.sorted() }
    Soft(if (names.isEmpty()) "Ninguna app marcada todavía." else "Puedo usar: ${names.joinToString()}.")
    OutlinedButton({ choosing = true }) { Text("Elegir apps") }
    if (choosing) AppChooser(a.store) { choosing = false }
}

private fun granted(c: Context) = ContextCompat.checkSelfPermission(c, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
@Composable private fun Title(t: String) = Text(t, Modifier.padding(top = 6.dp), fontWeight = FontWeight.SemiBold)
@Composable private fun Soft(t: String, m: Modifier = Modifier) = Text(t, m, color = C.soft, fontSize = 14.sp)
@Composable private fun Good(t: String) = Text(t, color = C.green, fontSize = 14.sp)
@Composable private fun Toggle(label: String, on: Boolean, change: (Boolean) -> Unit) = Row(Modifier.fillMaxWidth().toggleable(on, role = Role.Switch, onValueChange = change), verticalAlignment = Alignment.CenterVertically) {
    Text(label, Modifier.weight(1f)); Switch(on, null)
}

@Composable private fun AppChooser(store: Store, close: () -> Unit) {
    val c = LocalContext.current
    // Bancos, claves y ajustes ni siquiera salen en la lista.
    val apps = remember { Apps.installed(c).filterValues { !AppRules.isBlocked(it) }.toList().sortedBy { it.first.lowercase() } }
    var chosen by remember { mutableStateOf(store.handsApps) }
    AlertDialog(close, confirmButton = { TextButton({ store.handsApps = chosen; close() }) { Text("Guardar") } }, dismissButton = { TextButton(close) { Text("Cancelar") } },
        title = { Text("Apps que puedo usar") }, text = {
            LazyColumn(Modifier.heightIn(max = 420.dp)) { items(apps, { it.second }) { (name, pkg) ->
                Row(Modifier.fillMaxWidth().toggleable(pkg in chosen, role = Role.Checkbox) { on -> chosen = if (on) chosen + pkg else chosen - pkg }.padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(pkg in chosen, null); Text(name, Modifier.padding(start = 10.dp))
                }
            } }
        })
}
