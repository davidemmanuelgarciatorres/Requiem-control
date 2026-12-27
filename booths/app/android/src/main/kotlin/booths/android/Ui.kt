package booths.android

import android.content.ActivityNotFoundException
import android.Manifest
import android.net.Uri
import android.os.Build
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import booths.Action
import booths.Conversation
import booths.Message
import booths.actionStatus
import booths.describe
import booths.toolName
import java.util.Locale

enum class Tab(val label: String, val glyph: Glyph) {
    Chat("Hablar", Glyph.Chat), Missions("Misiones", Glyph.Missions), Projects("Proyectos", Glyph.Projects), Memory("Memoria", Glyph.Memory), Systems("Sistemas", Glyph.Systems)
}

@Composable fun Root(a: Assistant) {
    val bar = remember { SnackbarHostState() }
    LaunchedEffect(a.notice) { a.notice?.let { bar.showSnackbar(it, withDismissAction = true); if (a.notice == it) a.notice = null } }
    if (a.session == null) { Scaffold(snackbarHost = { SnackbarHost(bar) }) { Pairing(a, Modifier.padding(it)) }; return }
    var tab by rememberSaveable { mutableStateOf(Tab.Chat) }
    if (Build.VERSION.SDK_INT >= 33) {
        // Una vez al emparejar. Si dice que no, Sistemas explica qué deja de funcionar y cómo activarlo.
        var asked by rememberSaveable { mutableStateOf(false) }
        val context = LocalContext.current
        val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
        LaunchedEffect(Unit) { if (!asked && !Notices.allowed(context)) { asked = true; ask.launch(Manifest.permission.POST_NOTIFICATIONS) } }
    }
    BackHandler(tab != Tab.Chat) { tab = Tab.Chat }
    BoxWithConstraints {
        val wide = maxWidth >= 600.dp
        Scaffold(
            snackbarHost = { SnackbarHost(bar) },
            bottomBar = {
                if (!wide) NavigationBar(containerColor = C.panel) {
                    Tab.entries.forEach { t -> NavigationBarItem(tab == t, { tab = t }, { TabIcon(t, a) }, label = { Text(t.label, maxLines = 1, softWrap = false) }) }
                }
            },
        ) { pad ->
            Row(Modifier.padding(pad).consumeWindowInsets(pad).imePadding()) {
                if (wide) NavigationRail(containerColor = C.panel) { Tab.entries.forEach { t -> NavigationRailItem(tab == t, { tab = t }, { TabIcon(t, a) }, label = { Text(t.label) }) } }
                Box(Modifier.weight(1f), Alignment.TopCenter) {
                    Column(Modifier.widthIn(max = 760.dp).fillMaxSize()) {
                        if (a.asleep || a.offline) Text(if (a.asleep) "BOOTHS está dormido: no escucha ni suenan los recordatorios. Para encenderlo, en Termux escribe: booths" else "Sin conexión con tu servidor. Los recordatorios ya guardados sonarán igual.", Modifier.fillMaxWidth().background(C.raised).padding(16.dp, 8.dp), C.amber, fontSize = 14.sp)
                        when (tab) {
                            Tab.Chat -> ChatScreen(a)
                            Tab.Missions -> MissionsScreen(a) { a.open(it); tab = Tab.Chat }
                            Tab.Projects -> ProjectsScreen(a)
                            Tab.Memory -> MemoryScreen(a)
                            Tab.Systems -> SystemsScreen(a)
                        }
                    }
                }
            }
        }
    }
}
@Composable private fun TabIcon(t: Tab, a: Assistant) {
    val n = a.status?.approvals ?: 0
    BadgedBox({ if (t == Tab.Missions && n > 0) Badge { Text("$n") } }) { GlyphIcon(t.glyph, null) }
}

@Composable private fun Pairing(a: Assistant, modifier: Modifier) {
    var url by rememberSaveable { mutableStateOf(a.store.lastUrl) }
    var code by rememberSaveable { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    Column(modifier.fillMaxSize().verticalScroll(rememberScrollState()).imePadding().padding(24.dp), Arrangement.spacedBy(16.dp, Alignment.CenterVertically), Alignment.CenterHorizontally) {
        Core(if (busy) Mood.THINKING else Mood.IDLE, 0f, Modifier.size(140.dp))
        Text("BOOTHS", fontSize = 28.sp, fontWeight = FontWeight.SemiBold)
        Text("Conecta este teléfono con tu servidor. La dirección y el código aparecen en su terminal, o en Termux si lo tienes aquí mismo.", color = C.soft, textAlign = TextAlign.Center)
        OutlinedTextField(url, { url = it; error = null }, Modifier.fillMaxWidth().widthIn(max = 420.dp), label = { Text("Dirección del servidor") }, placeholder = { Text("192.168.1.20:8765") }, singleLine = true,
            keyboardOptions = KeyboardOptions(KeyboardCapitalization.None, autoCorrectEnabled = false, imeAction = ImeAction.Next))
        if (url.isBlank()) TextButton({ url = "127.0.0.1:8765" }) { Text("El servidor está en este teléfono") }
        OutlinedTextField(code, { code = it.uppercase(Locale.ROOT).take(12); error = null }, Modifier.fillMaxWidth().widthIn(max = 420.dp), label = { Text("Código") }, singleLine = true,
            keyboardOptions = KeyboardOptions(KeyboardCapitalization.Characters, autoCorrectEnabled = false, imeAction = ImeAction.Done))
        error?.let { Text(it, color = C.red) }
        Button({ busy = true; error = null; a.pair(url, code) { busy = false; error = it } }, enabled = !busy && url.isNotBlank() && code.isNotBlank()) { Text("Emparejar") }
    }
}

// --- conversación ---
@Composable private fun ChatScreen(a: Assistant) {
    var list by remember { mutableStateOf<List<Conversation>?>(null) }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(16.dp, 4.dp), verticalAlignment = Alignment.CenterVertically) {
            TextButton({ a.attempt { list = conversations() } }, Modifier.weight(1f)) { Text(a.title, Modifier.fillMaxWidth(), C.soft, maxLines = 1, overflow = TextOverflow.Ellipsis) }
            TextButton({ a.fresh() }) { Text("Nueva") }
        }
        val empty = a.items.isEmpty() && a.live == null
        val state = when (a.mood) {
            Mood.LISTENING -> "Te escucho"; Mood.SPEAKING -> "Hablando. Toca para callarme"; Mood.WAITING -> "Necesito tu respuesta"
            Mood.THINKING -> a.live?.progress ?: "En ello"; Mood.ERROR -> "Algo falló"; Mood.IDLE -> ""
        }
        val listen = rememberMic(a)
        @Composable fun core(size: Int) = Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
            Core(a.mood, a.level, Modifier.size(size.dp).clip(CircleShape).clickable(onClickLabel = "Hablar o callar") { listen { a.toggleMic() } })
            Text(state, Modifier.padding(top = 8.dp).semantics { liveRegion = LiveRegionMode.Polite }, C.soft)
        }
        if (empty) Box(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()), Alignment.Center) { core(260) }
        else {
            core(84)
            Messages(a, Modifier.weight(1f))
        }
        Composer(a, listen)
    }
    list?.let { all ->
        AlertDialog({ list = null }, { TextButton({ list = null }) { Text("Cerrar") } }, title = { Text("Conversaciones") }, text = {
            if (all.isEmpty()) Text("Todavía no hay ninguna.") else LazyColumn { items(all, { it.id }) { c ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    TextButton({ list = null; a.open(c.id) }, Modifier.weight(1f)) { Text(c.title, Modifier.fillMaxWidth(), C.text, maxLines = 2, overflow = TextOverflow.Ellipsis) }
                    SureButton("Borrar") { a.attempt { deleteConversation(c.id); list = all - c; if (c.id == a.conversation) a.fresh() } }
                }
            } }
        })
    }
}

/** Pide el permiso del micrófono justo cuando hace falta. */
@Composable private fun rememberMic(a: Assistant): (() -> Unit) -> Unit {
    val context = LocalContext.current
    var then by remember { mutableStateOf<(() -> Unit)?>(null) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) then?.invoke() else a.notice = "Sin permiso de micrófono no puedo escucharte. Actívalo en los ajustes de Android."
        then = null
    }
    return { action ->
        if (androidx.core.content.ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == android.content.pm.PackageManager.PERMISSION_GRANTED) action()
        else { then = action; ask.launch(Manifest.permission.RECORD_AUDIO) }
    }
}

@Composable private fun Messages(a: Assistant, modifier: Modifier) {
    val scroll = rememberLazyListState()
    val live = a.live
    val count = a.items.size + if (live == null) 0 else live.run.actions.size + 1
    LaunchedEffect(a.items.size, live?.run?.actions, live?.text?.length) { if (count > 0) scroll.scrollToItem(count - 1, Int.MAX_VALUE / 2) }
    LazyColumn(modifier.fillMaxWidth(), scroll, PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        items(a.items) { when (it) { is Item.Said -> Bubble(a, it.message); is Item.Steps -> Column { it.actions.forEach { x -> ActionCard(a, x) } } } }
        if (live != null) {
            items(live.run.actions, { it.id }) { ActionCard(a, it) }
            item { if (live.text.isNotEmpty()) Text(markdown(live.text)) }
        }
    }
}

@Composable private fun Bubble(a: Assistant, m: Message) {
    val mine = m.role == "user"
    Column(Modifier.fillMaxWidth(), horizontalAlignment = if (mine) Alignment.End else Alignment.Start) {
        Column(if (mine) Modifier.widthIn(max = 480.dp).padding(start = 48.dp).background(C.raised, RoundedCornerShape(16.dp, 16.dp, 4.dp, 16.dp)).padding(14.dp, 10.dp) else Modifier) {
            m.meta.images.forEach { name ->
                val b by produceState<android.graphics.Bitmap?>(null, name) { value = a.picture(name) }
                b?.let { Image(it.asImageBitmap(), "Imagen enviada", Modifier.widthIn(max = 280.dp).padding(bottom = 6.dp).clip(RoundedCornerShape(10.dp))) }
            }
            if (m.text.isNotEmpty()) SelectionContainer { Text(if (mine) AnnotatedString(m.text) else markdown(m.text), color = if (m.meta.error) C.red else C.text) }
        }
        m.meta.notices.forEach { Text(it, color = C.amber, fontSize = 14.sp) }
        if (!mine) {
            val info = listOfNotNull(m.meta.model, m.meta.cost.takeIf { it > 0 }?.let(::money)) + m.meta.tools.distinct().map(::toolName)
            if (info.isNotEmpty()) Text(info.joinToString(" · "), Modifier.padding(top = 4.dp), C.soft, fontSize = 13.sp)
        }
    }
}

fun money(n: Double) = if (n == 0.0) "$0" else if (n < .01) "$%.5f".format(Locale.US, n) else "$%.2f".format(Locale.US, n)

/** Lo mínimo de Markdown que usa BOOTHS: negrita, código, títulos y listas. */
fun markdown(s: String): AnnotatedString = buildAnnotatedString {
    s.trim().lines().forEachIndexed { i, raw ->
        if (i > 0) append('\n')
        val title = Regex("^#{1,6}\\s+(.*)").find(raw)?.groupValues?.get(1)
        val line = title?.let { "**${it.replace("**", "")}**" } ?: raw.replace(Regex("^(\\s*)[-*+]\\s+"), "$1•  ")
        var at = 0
        for (m in Regex("\\*\\*(.+?)\\*\\*|`([^`]+)`").findAll(line)) {
            append(line.substring(at, m.range.first))
            if (m.groupValues[1].isNotEmpty()) withStyle(SpanStyle(fontWeight = FontWeight.SemiBold)) { append(m.groupValues[1]) }
            else withStyle(SpanStyle(fontFamily = FontFamily.Monospace, color = C.cyan)) { append(m.groupValues[2]) }
            at = m.range.last + 1
        }
        append(line.substring(at))
    }
}

@Composable fun ActionCard(a: Assistant, x: Action, after: () -> Unit = {}) {
    var open by rememberSaveable(x.id) { mutableStateOf(false) }
    if (x.needsApproval) {
        Column(Modifier.fillMaxWidth().padding(vertical = 4.dp).border(1.dp, C.amber, RoundedCornerShape(14.dp)).background(C.panel, RoundedCornerShape(14.dp)).padding(16.dp), Arrangement.spacedBy(8.dp)) {
            Text(toolName(x.tool), fontWeight = FontWeight.SemiBold)
            x.runTitle?.let { Text(it, color = C.soft) }
            x.reason?.let { Text(it) }
            Details(x)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button({ a.decide(x.id, true, after) }, colors = if (x.destructive) ButtonDefaults.buttonColors(C.red, C.bg) else ButtonDefaults.buttonColors()) { Text(if (x.destructive) "Sí, borrar" else "Autorizar") }
                OutlinedButton({ a.decide(x.id, false, after) }) { Text("Rechazar") }
            }
        }
        return
    }
    Column(Modifier.fillMaxWidth().clickable { open = !open }.padding(vertical = 6.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(toolName(x.tool), color = C.soft, fontSize = 14.sp)
            Text(if (x.status == "dispositivo" && !x.isFor(a.session?.id)) "en otro dispositivo" else actionStatus(x.status), color = if (x.failed) C.red else if (x.status == "hecha") C.green else C.cyan, fontSize = 14.sp)
        }
        if (open) { Details(x); x.result?.let { Text(it.toString().take(3000), color = C.soft, fontSize = 13.sp, fontFamily = FontFamily.Monospace) } }
    }
}
@Composable private fun Details(x: Action) = describe(x.input).forEach { (k, v) ->
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) { Text(k, Modifier.width(96.dp), C.soft, fontSize = 14.sp); Text(v, fontSize = 14.sp) }
}

/** Dos toques para borrar: el primero pregunta. */
@Composable fun SureButton(label: String, action: () -> Unit) {
    var sure by remember { mutableStateOf(false) }
    TextButton({ if (sure) { sure = false; action() } else sure = true }) { Text(if (sure) "¿Seguro?" else label, color = if (sure) C.red else C.soft) }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable private fun Composer(a: Assistant, listen: (() -> Unit) -> Unit) {
    val context = LocalContext.current
    val enter = rememberTalk(a)
    val inside by WakeService.talking.collectAsState()
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(4)) { it.forEach(a::attach) }
    var shot by rememberSaveable { mutableStateOf<Uri?>(null) }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok -> if (ok) shot?.let(a::attach) }
    Column(Modifier.fillMaxWidth().padding(12.dp, 4.dp, 12.dp, 12.dp), Arrangement.spacedBy(6.dp)) {
        if (a.photos.isNotEmpty()) LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) { items(a.photos.toList(), { it.name }) { p ->
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Image(p.bitmap.asImageBitmap(), "Imagen adjunta", Modifier.size(88.dp).clip(RoundedCornerShape(10.dp)), contentScale = ContentScale.Crop)
                TextButton({ a.readText(p) }) { Text("Sacar texto") }
                TextButton({ a.photos.remove(p) }) { Text("Quitar", color = C.soft) }
            }
        } }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(a.handsFree, { listen { a.toggleHandsFree() } }, { Text("Manos libres") })
            FilterChip(a.speak, a::toggleSpeak, { Text("Leer en voz alta") })
            FilterChip(inside, { if (inside) WakeService.leave(context) else enter() }, { Text(if (inside) "En la plática" else "Plática") })
            if (a.live != null) AssistChip(a::cancel, { Text("Detener") }, border = BorderStroke(1.dp, C.amber))
        }
        Row(Modifier.fillMaxWidth().background(C.panel, RoundedCornerShape(28.dp)).border(1.dp, C.line, RoundedCornerShape(28.dp)).padding(4.dp), verticalAlignment = Alignment.Bottom) {
            IconButton({ val u = Images.newPhoto(context); shot = u; try { camera.launch(u) } catch (_: ActivityNotFoundException) { a.notice = "Este teléfono no tiene app de cámara." } }) { GlyphIcon(Glyph.Camera, "Hacer una foto", C.soft) }
            IconButton({ pick.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) }) { GlyphIcon(Glyph.Image, "Adjuntar imagen", C.soft) }
            TextField(a.draft, { a.draft = it }, Modifier.weight(1f), placeholder = { Text("Dime") }, maxLines = 6,
                keyboardOptions = KeyboardOptions(KeyboardCapitalization.Sentences),
                colors = TextFieldDefaults.colors(focusedContainerColor = C.panel, unfocusedContainerColor = C.panel, focusedIndicatorColor = C.panel, unfocusedIndicatorColor = C.panel))
            if (a.draft.isBlank() && a.photos.isEmpty() || a.mood == Mood.LISTENING)
                FilledIconButton({ listen { a.toggleMic() } }, Modifier.size(48.dp)) { GlyphIcon(Glyph.Mic, if (a.mood == Mood.LISTENING) "Dejar de escuchar" else "Hablar") }
            else FilledIconButton({ a.send() }, Modifier.size(48.dp), enabled = !a.sending) { GlyphIcon(Glyph.Send, "Enviar") }
        }
    }
}
