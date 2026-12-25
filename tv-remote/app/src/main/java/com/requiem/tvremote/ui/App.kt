package com.requiem.tvremote.ui

import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.IconButton
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.requiem.tvremote.MainViewModel
import com.requiem.tvremote.PairingState
import com.requiem.tvremote.R
import com.requiem.tvremote.Screen
import com.requiem.tvremote.UiState
import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.data.TvDevice

private enum class Sheet { TVS, KEYBOARD, NUMBERS, INPUTS }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun App(vm: MainViewModel) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    val link by vm.link.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    var sheet by rememberSaveable { mutableStateOf<Sheet?>(null) }
    val activity = LocalActivity.current

    LaunchedEffect(vm) { vm.messages.collect { snackbar.showSnackbar(it) } }
    BackHandler(enabled = ui.screen != Screen.REMOTE) { if (!vm.back()) activity?.finish() }

    Box(Modifier.fillMaxSize().background(Ink.background)) {
        val current = ui.current
        val client = vm.client
        when (ui.screen) {
            Screen.REMOTE -> if (current != null && client != null) RemoteScreen(
                current, link, ui.searching, client,
                remember(vm) {
                    RemoteActions(
                        press = vm::press, launch = vm::launchApp, reconnect = vm::reconnect,
                        chooseTv = { sheet = Sheet.TVS }, openKeyboard = { sheet = Sheet.KEYBOARD },
                        openNumbers = { sheet = Sheet.NUMBERS }, openInputs = { sheet = Sheet.INPUTS },
                    )
                },
            )
            Screen.ADD -> AddScreen(
                ui.scan, vm.hasInfrared, onBack = if (ui.devices.isEmpty()) null else ({ vm.back() }),
                onScan = vm::scan, onPick = vm::add, onAddress = vm::addByAddress, onInfrared = { vm.open(Screen.IR_BRANDS) },
            )
            Screen.IR_BRANDS -> IrBrandScreen(ui.brands, { vm.back() }, vm::startIrTest)
            Screen.IR_TEST -> ui.irTest?.let {
                IrTestScreen(it, { vm.back() }, vm::sendIrTest, vm::answerIrTest, vm::toggleAuto)
            }
        }

        if (ui.screen == Screen.REMOTE) sheet?.let { open ->
            ModalBottomSheet({ sheet = null }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
                Column(Modifier.navigationBarsPadding().padding(horizontal = 20.dp).padding(bottom = 16.dp)) {
                    when (open) {
                        Sheet.TVS -> TvList(ui, vm, onClose = { sheet = null })
                        Sheet.KEYBOARD -> TypeText(vm)
                        Sheet.NUMBERS -> Numbers(vm)
                        Sheet.INPUTS -> Inputs(vm.client?.inputs.orEmpty()) { vm.press(it); sheet = null }
                    }
                }
            }
        }
        ui.pairing?.let { PairingDialog(it, vm::submitPairingCode, vm::startPairing, vm::cancelPairing) }
        SnackbarHost(snackbar, Modifier.align(Alignment.BottomCenter).safeDrawingPadding())
    }
}

@Composable
private fun SheetTitle(text: String) =
    Text(text, Modifier.padding(bottom = 12.dp), color = Ink.text, fontSize = 19.sp, fontWeight = FontWeight.SemiBold)

@Composable
private fun TvList(ui: UiState, vm: MainViewModel, onClose: () -> Unit) {
    var editing by remember { mutableStateOf<TvDevice?>(null) }
    SheetTitle("Mis teles")
    Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (d in ui.devices) Row(
            Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(Ink.key)
                .clickable { vm.select(d.id); onClose() }.padding(start = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f).padding(vertical = 12.dp)) {
                Text(d.name, color = if (d.id == ui.currentId) Ink.accent else Ink.text, fontSize = 16.sp, fontWeight = FontWeight.Medium)
                Text(d.kind.label, color = Ink.muted, fontSize = 13.sp)
            }
            IconButton({ editing = d }, Modifier.semantics { contentDescription = "Editar ${d.name}" }) {
                KeyIcon(R.drawable.ic_edit, Ink.muted, 20.dp)
            }
        }
        OutlinedButton({ onClose(); vm.open(Screen.ADD) }, Modifier.fillMaxWidth().height(52.dp)) { Text("Agregar otra tele") }
    }
    editing?.let { d ->
        var name by remember(d.id) { mutableStateOf(d.name) }
        AlertDialog(
            onDismissRequest = { editing = null },
            title = { Text("Editar tele") },
            text = { OutlinedTextField(name, { name = it }, singleLine = true, label = { Text("Nombre") }) },
            confirmButton = { TextButton({ vm.rename(d.id, name); editing = null }) { Text("Guardar") } },
            dismissButton = {
                TextButton({ editing = null; onClose(); vm.delete(d.id) }) { Text("Quitar esta tele", color = Ink.power) }
            },
        )
    }
}

@Composable
private fun TypeText(vm: MainViewModel) {
    var text by rememberSaveable { mutableStateOf("") }
    val send = { vm.type(text); text = "" }
    SheetTitle("Escribir en la tele")
    Text("Primero abre un buscador en la tele, para que haya dónde escribir.", color = Ink.muted, fontSize = 14.sp, lineHeight = 19.sp)
    OutlinedTextField(
        text, { text = it }, Modifier.fillMaxWidth().padding(vertical = 12.dp), singleLine = true, label = { Text("Texto") },
        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send), keyboardActions = KeyboardActions(onSend = { send() }),
    )
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Button(send, Modifier.weight(1f).height(50.dp), enabled = text.isNotEmpty()) { Text("Enviar") }
        if (vm.client?.supports(RemoteKey.TEXT_BACKSPACE) == true) {
            OutlinedButton({ vm.press(RemoteKey.TEXT_BACKSPACE) }, Modifier.height(50.dp).semantics { contentDescription = "Borrar una letra" }) {
                KeyIcon(R.drawable.ic_backspace)
            }
        }
        if (vm.client?.supports(RemoteKey.TEXT_ENTER) == true) {
            OutlinedButton({ vm.press(RemoteKey.TEXT_ENTER) }, Modifier.height(50.dp)) { Text("Listo") }
        }
    }
}

@Composable
private fun Numbers(vm: MainViewModel) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        for (row in listOf(listOf(1, 2, 3), listOf(4, 5, 6), listOf(7, 8, 9), listOf(null, 0, null))) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                for (n in row) if (n == null) Box(Modifier.weight(1f)) else {
                    val key = RemoteKey.digit(n)
                    Key("$n", Modifier.weight(1f).height(62.dp), vm.client?.supports(key) == true, onPress = { vm.press(key) }) {
                        Text("$n", color = Ink.text, fontSize = 24.sp, fontWeight = FontWeight.Medium)
                    }
                }
            }
        }
    }
}

@Composable
private fun Inputs(inputs: List<RemoteKey>, onPick: (RemoteKey) -> Unit) {
    SheetTitle("Cambiar entrada")
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (key in inputs) {
            val label = if (key == RemoteKey.ANTENNA) "Antena / TV" else "HDMI ${key.name.last()}"
            Key(label, Modifier.fillMaxWidth().height(52.dp), onPress = { onPick(key) }) { Text(label, color = Ink.text, fontSize = 16.sp) }
        }
    }
}

@Composable
private fun PairingDialog(state: PairingState, onCode: (String) -> Unit, onRestart: () -> Unit, onCancel: () -> Unit) {
    var code by rememberSaveable { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = {}, // no se cierra por tocar afuera: se perdería el código que muestra la tele
        title = { Text("Emparejar con la tele") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                if (state.waitingForTv) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                        CircularProgressIndicator()
                        Text("Pidiéndole un código a la tele…")
                    }
                } else {
                    Text("Escribe el código de 6 caracteres que aparece en la tele.")
                    OutlinedTextField(
                        code, { new -> code = new.uppercase().filter { it in '0'..'9' || it in 'A'..'F' }.take(6) },
                        singleLine = true, label = { Text("Código") }, enabled = !state.checking,
                        textStyle = TextStyle(fontSize = 26.sp, letterSpacing = 6.sp, fontFamily = FontFamily.Monospace),
                        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters, autoCorrectEnabled = false),
                    )
                }
                state.error?.let { Text(it, color = Ink.power) }
                if (!state.waitingForTv) TextButton({ code = ""; onRestart() }) { Text("Pedir otro código") }
            }
        },
        confirmButton = {
            TextButton({ onCode(code) }, enabled = code.length == 6 && !state.checking && !state.waitingForTv) { Text("Emparejar") }
        },
        dismissButton = { TextButton(onCancel) { Text("Cancelar") } },
    )
}
