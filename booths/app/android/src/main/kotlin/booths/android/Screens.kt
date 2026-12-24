package booths.android

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import booths.Agenda
import booths.BoothsClient
import booths.Costs
import booths.Diagnosis
import booths.Memory
import booths.Missions
import booths.Project
import booths.Task
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import kotlinx.coroutines.CancellationException
import kotlinx.serialization.json.JsonPrimitive

fun whenText(iso: String?): String = runCatching {
    DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.SHORT).withZone(ZoneId.systemDefault()).format(Instant.parse(iso))
}.getOrDefault(iso.orEmpty())

/** Carga datos al entrar y tras cada cambio; si falla lo dice y deja reintentar. */
@Composable private fun <T> Page(a: Assistant, title: String, load: suspend BoothsClient.() -> T, body: @Composable ColumnScope.(T, () -> Unit) -> Unit) {
    var data by remember { mutableStateOf<T?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var turn by remember { mutableIntStateOf(0) }
    LaunchedEffect(turn) {
        try { data = a.client?.load(); error = null } catch (e: CancellationException) { throw e } catch (e: Exception) { error = e.message; if (e is booths.ApiException && e.unpaired) a.report(e) }
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp), Arrangement.spacedBy(10.dp)) {
        Text(title, fontSize = 26.sp, fontWeight = FontWeight.SemiBold)
        error?.let { Text(it, color = C.amber); OutlinedButton({ turn++ }) { Text("Reintentar") } }
        val d = data
        if (d != null) body(d) { turn++ } else if (error == null) CircularProgressIndicator(Modifier.size(28.dp))
    }
}
@Composable internal fun Section(title: String) { HorizontalDivider(Modifier.padding(top = 10.dp)); Text(title, fontWeight = FontWeight.SemiBold, fontSize = 17.sp) }
@Composable internal fun Muted(text: String) = Text(text, color = C.soft, fontSize = 14.sp)

@Composable fun MissionsScreen(a: Assistant, open: (String) -> Unit) = Page(a, "Misiones", { missions() to agenda() }) { (m, g): Pair<Missions, Agenda>, reload ->
    Section("Permisos pendientes")
    val asks = m.approvals.filter { it.needsApproval }
    if (asks.isEmpty()) Muted("Nadie espera nada de ti.")
    asks.forEach { ActionCard(a, it, reload) }
    if (m.active.isNotEmpty()) Section("En marcha")
    m.active.forEach { r -> Row(verticalAlignment = Alignment.CenterVertically) {
        Text(r.title, Modifier.weight(1f).clickable { r.conversationId?.let(open) })
        TextButton({ a.attempt { cancel(r.id); reload() } }) { Text("Detener") }
    } }
    Section("Agenda")
    if (g.events.isEmpty() && g.reminders.isEmpty()) Muted("Nada apuntado.")
    g.events.forEach { Text(it.title); Muted(listOf(whenText(it.startsAt), it.location).filter(String::isNotEmpty).joinToString(" · ")) }
    g.reminders.forEach { r -> Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) { Text(r.text); Muted("Aviso: ${whenText(r.dueAt)}") }
        SureButton("Cancelar") { a.attempt { deleteReminder(r.id); reload() } }
    } }
    if (m.jobs.isNotEmpty()) Section("Trabajos programados")
    m.jobs.forEach { Text(it.title); Muted("${whenText(it.nextRun)}, máximo ${money(it.maxCost)}") }
    Section("Resultados recientes")
    if (m.recent.isEmpty()) Muted("Todavía nada.")
    m.recent.take(15).forEach { r -> Column(Modifier.fillMaxWidth().clickable { r.conversationId?.let(open) }.padding(vertical = 4.dp)) {
        Text(r.title); Text(listOfNotNull(r.status, r.cost.takeIf { it > 0 }?.let(::money), r.error).joinToString(" · "), color = if (r.status == "fallida") C.red else C.soft, fontSize = 14.sp)
    } }
}

@Composable fun ProjectsScreen(a: Assistant) {
    var id by rememberSaveable { mutableStateOf<String?>(null) }
    BackHandler(id != null) { id = null }
    val current = id
    key(current) { if (current == null) ProjectList(a) { id = it } else ProjectDetail(a, current) }
}
@Composable private fun ProjectList(a: Assistant, open: (String) -> Unit) = Page(a, "Proyectos", { projects() }) { list: List<Project>, reload ->
    if (list.isEmpty()) Muted("Ninguno todavía. Dime «quiero construir…» y lo divido en tareas.")
    list.forEach { p -> Column(Modifier.fillMaxWidth().background(C.panel, RoundedCornerShape(14.dp)).clickable { open(p.id) }.padding(16.dp), Arrangement.spacedBy(6.dp)) {
        Text(p.title, fontWeight = FontWeight.SemiBold); if (p.goal.isNotEmpty()) Muted(p.goal)
        LinearProgressIndicator({ p.progress / 100f }, Modifier.fillMaxWidth()); Muted("${p.done} de ${p.total} tareas, ${p.status}")
    } }
    Add("Nuevo proyecto") { a.attempt { createProject(it, ""); reload() } }
}
@Composable private fun ProjectDetail(a: Assistant, id: String) = Page(a, "Proyecto", { project(id) }) { p: Project, reload ->
    Text(p.title, fontSize = 20.sp, fontWeight = FontWeight.SemiBold); if (p.goal.isNotEmpty()) Muted(p.goal)
    LinearProgressIndicator({ p.progress / 100f }, Modifier.fillMaxWidth()); Muted("${p.done} de ${p.total} tareas, ${p.progress} %")
    @Composable fun level(parent: String?, depth: Int) {
        p.tasks.filter { it.parentId == parent }.forEach { t: Task ->
            Row(Modifier.padding(start = (depth * 20).dp), verticalAlignment = Alignment.CenterVertically) {
                Checkbox(t.status == "hecha", { on -> a.attempt { try { setTask(t.id, if (on) "hecha" else "pendiente") } finally { reload() } } })
                Column { Text(t.title); val info = listOfNotNull(t.waitingFor.takeIf { it.isNotEmpty() }?.let { "espera a: ${it.joinToString()}" }, t.due?.let { "para ${whenText(it)}" }, "bloqueada".takeIf { t.status == "bloqueada" })
                    if (info.isNotEmpty()) Text(info.joinToString(" · "), color = if (t.overdue) C.red else C.soft, fontSize = 14.sp) }
            }
            if (depth < 8) level(t.id, depth + 1)
        }
    }
    level(null, 0)
    Add("Nueva tarea") { a.attempt { createTask(id, it); reload() } }
}
@Composable private fun Add(label: String, action: (String) -> Unit) {
    var text by rememberSaveable { mutableStateOf("") }
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedTextField(text, { text = it.take(300) }, Modifier.weight(1f), label = { Text(label) }, singleLine = true)
        Button({ action(text.trim()); text = "" }, enabled = text.isNotBlank()) { Text("Añadir") }
    }
}

@Composable fun MemoryScreen(a: Assistant) = Page(a, "Memoria", { memories() }) { list: List<Memory>, reload ->
    Muted("Solo guardo lo que me pides. Lo demás lo propongo aquí y tú decides.")
    @Composable fun row(m: Memory) = Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(m.subject, fontWeight = FontWeight.SemiBold); if (m.content != m.subject) Text(m.content); Muted(m.kind)
            val against = m.conflicts.mapNotNull { c -> list.firstOrNull { it.id == c }?.content }
            if (against.isNotEmpty()) Text("Puede contradecir: ${against.joinToString("; ")}", color = C.amber, fontSize = 14.sp)
        }
        if (m.status == "pendiente") TextButton({ a.attempt { approveMemory(m.id); reload() } }) { Text("Conservar") }
        SureButton("Borrar") { a.attempt { deleteMemory(m.id); reload() } }
    }
    val pending = list.filter { it.status == "pendiente" }
    if (pending.isNotEmpty()) { Section("Por aprobar"); pending.forEach { row(it) } }
    Section("Lo que recuerdo")
    val active = list.filter { it.status == "activa" }
    if (active.isEmpty()) Muted("Nada todavía. Dime «recuerda que…».")
    active.forEach { row(it) }
    Add("Recordar") { a.attempt { createMemory(it, it); reload() } }
}

@Composable fun SystemsScreen(a: Assistant) = Page(a, "Sistemas", { costs() to settings() }) { (c, s): Pair<Costs, booths.Settings>, reload ->
    Section("Gasto")
    Meter("Hoy", c.day.cost, c.budget.daily); Meter("Este mes", c.month.cost, c.budget.monthly)
    Muted("${c.month.requests} solicitudes este mes, ${c.month.inputTokens} tokens de entrada y ${c.month.outputTokens} de salida. Precios del ${c.pricesDate}; manda la factura de tu proveedor.")

    Section("Diagnóstico")
    var checks by remember { mutableStateOf<List<Diagnosis>?>(null) }
    var busy by remember { mutableStateOf(false) }
    checks?.forEach { d -> Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(Modifier.padding(top = 7.dp).size(10.dp).background(when (d.level) { "operativa" -> C.green; "conectada" -> C.amber; "error" -> C.red; else -> C.line }, CircleShape))
        Column { Text("${d.name}: ${mapOf("operativa" to "operativa", "conectada" to "conectada", "implementada" to "sin configurar", "error" to "con error")[d.level] ?: d.level}"); Muted(d.detail) }
    } }
    OutlinedButton({ busy = true; a.attempt { checks = diagnostics() }.invokeOnCompletion { busy = false } }, enabled = !busy) { Text(if (busy) "Comprobando…" else "Comprobar todo") }

    Manner(a, s, reload)

    Section("Con la app cerrada")
    PhoneSkills(a)

    Section("Este teléfono")
    PhonePermissions(a)

    Section("Cerebro")
    val context = LocalContext.current
    var secret by remember { mutableStateOf("") }
    Muted(if ("gemini_api_key" in s.secrets) "Hay una clave de Gemini guardada y cifrada en tu servidor." else "Sin clave de Gemini: BOOTHS funciona en modo limitado o con el modelo que pongas en la web. La clave es gratis y sin tarjeta.")
    Muted("En el nivel gratuito, Google puede usar lo que envías para mejorar sus productos, puede leerlo una persona, y pide no enviar información personal, confidencial ni delicada. BOOTHS envía tus mensajes y los recuerdos y documentos que hagan falta.")
    OutlinedButton({ context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://aistudio.google.com/apikey"))) }) { Text("Conseguir la clave") }
    OutlinedTextField(secret, { secret = it.trim() }, Modifier.fillMaxWidth(), label = { Text("Clave de la API de Gemini") }, singleLine = true, visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password))
    Button({ a.attempt { saveSecret("gemini_api_key", secret); secret = ""; reload() } }, enabled = secret.length >= 8) { Text("Guardar clave") }
    var search by remember { mutableStateOf("") }
    Muted(if ("tavily_api_key" in s.secrets) "Busco en internet con tu clave de Tavily." else "Busco en internet con Tavily. Sin clave, el límite es por conexión, y con datos móviles la compartes con más gente. Con una clave gratis y sin tarjeta tienes 1000 búsquedas al mes para ti. Tavily recibe lo que se busca.")
    OutlinedButton({ context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://app.tavily.com"))) }) { Text("Conseguir la clave de Tavily") }
    OutlinedTextField(search, { search = it.trim() }, Modifier.fillMaxWidth(), label = { Text("Clave de Tavily") }, singleLine = true, visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password))
    if (search.length >= 8) Button({ a.attempt { saveSecret("tavily_api_key", search); search = ""; reload() } }) { Text("Guardar clave de Tavily") }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        listOf("economico" to "Económico", "equilibrado" to "Equilibrado", "maximo" to "Máximo").forEach { (k, v) ->
            FilterChip(s.mode == k, { a.attempt { changeSettings(mapOf("mode" to JsonPrimitive(k))); reload() } }, { Text(v) })
        }
    }
    var daily by remember(s) { mutableStateOf("${s.dailyBudget}") }
    var monthly by remember(s) { mutableStateOf("${s.monthlyBudget}") }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedTextField(daily, { daily = it }, Modifier.weight(1f), label = { Text("Tope diario (USD)") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
        OutlinedTextField(monthly, { monthly = it }, Modifier.weight(1f), label = { Text("Tope mensual (USD)") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
    }
    val d = daily.replace(',', '.').toDoubleOrNull(); val m = monthly.replace(',', '.').toDoubleOrNull()
    Button({ a.attempt { changeSettings(mapOf("daily_budget" to JsonPrimitive(d), "monthly_budget" to JsonPrimitive(m))); reload(); a.notice = "Topes guardados." } }, enabled = d != null && m != null) { Text("Guardar topes") }

    Section("Conexión")
    Muted("${a.session?.url}${if (a.session?.url?.startsWith("http:") == true) ". Sin cifrar: válida solo dentro de tu red o por Tailscale, que ya cifra." else ", cifrada."}")
    SureButton("Desemparejar este teléfono") { a.unpair() }
}
@Composable private fun Meter(label: String, spent: Double, budget: Double) {
    Row { Text(label, Modifier.weight(1f)); Text("${money(spent)} de ${money(budget)}", fontWeight = FontWeight.SemiBold) }
    LinearProgressIndicator({ if (budget > 0) (spent / budget).toFloat().coerceIn(0f, 1f) else 1f }, Modifier.fillMaxWidth(), color = if (spent >= budget) C.red else C.cyan)
}
@Composable private fun PhonePermissions(a: Assistant) {
    val context = LocalContext.current
    var turn by remember { mutableIntStateOf(0) }
    androidx.lifecycle.compose.LifecycleResumeEffect(Unit) { turn++; onPauseOrDispose { } }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        turn++; if (!ok) context.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName))
    }
    val notices = remember(turn) { Notices.allowed(context) }
    val exact = remember(turn) { Reminders.exactAllowed(context) }
    if (notices) Muted("Notificaciones activadas.") else {
        Text("Las notificaciones están apagadas: los recordatorios no se verán.", color = C.amber)
        OutlinedButton({ if (Build.VERSION.SDK_INT >= 33) ask.launch(Manifest.permission.POST_NOTIFICATIONS) else context.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)) }) { Text("Activar notificaciones") }
    }
    if (exact) Muted("Recordatorios a la hora exacta.") else {
        Text("Sin el permiso de alarmas exactas, Android puede retrasar los recordatorios.", color = C.amber)
        if (Build.VERSION.SDK_INT >= 31) OutlinedButton({ context.startActivity(Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, Uri.parse("package:${context.packageName}"))) }) { Text("Permitir alarmas exactas") }
    }
    Muted(if (!a.voice.canListen) "Este teléfono no ofrece reconocimiento de voz." else if (a.voice.onDevice) "Voz reconocida dentro del teléfono." else "La voz la reconoce el servicio de Android de este teléfono; puede usar internet.")
}
