package com.requiem.tvremote.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.requiem.tvremote.IrTestState
import com.requiem.tvremote.R
import com.requiem.tvremote.ScanState
import com.requiem.tvremote.ir.IrFinder
import com.requiem.tvremote.net.FoundTv

@Composable
private fun TitleBar(title: String, onBack: (() -> Unit)?) {
    Row(Modifier.fillMaxWidth().heightIn(min = 64.dp), verticalAlignment = Alignment.CenterVertically) {
        if (onBack != null) IconButton(onBack, Modifier.semantics { contentDescription = "Atrás" }) { KeyIcon(R.drawable.ic_arrow_back) }
        else Spacer(Modifier.width(8.dp))
        Text(title, Modifier.semantics { heading() }, color = Ink.text, fontSize = 23.sp, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun Body(text: String, modifier: Modifier = Modifier) =
    Text(text, modifier, color = Ink.muted, fontSize = 15.sp, lineHeight = 21.sp)

@Composable
fun AddScreen(
    scan: ScanState, hasInfrared: Boolean, onBack: (() -> Unit)?, onScan: () -> Unit,
    onPick: (FoundTv) -> Unit, onAddress: (String) -> Unit, onInfrared: () -> Unit,
) {
    var typing by rememberSaveable { mutableStateOf(false) }
    var address by rememberSaveable { mutableStateOf("") }
    Column(Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 16.dp).verticalScroll(rememberScrollState())) {
        TitleBar("Agregar tele", onBack)
        Column(Modifier.padding(horizontal = 8.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Text("Por Wi‑Fi", color = Ink.text, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
            Body("Para smart TVs: Samsung, LG, Roku y Android TV o Google TV (Sony, TCL, Hisense, Xiaomi…). Préndela y conéctala al mismo Wi‑Fi que tu teléfono.")
            Button(onScan, Modifier.fillMaxWidth().height(52.dp), enabled = !scan.running) {
                Text(if (scan.running) "Buscando…" else "Buscar mi tele", fontSize = 16.sp)
            }
            if (scan.running) LinearProgressIndicator(progress = { scan.progress }, modifier = Modifier.fillMaxWidth())
            for (tv in scan.found) {
                Row(
                    Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(Ink.key).clickable { onPick(tv) }.padding(16.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    KeyIcon(R.drawable.ic_tv, Ink.accent)
                    Spacer(Modifier.width(14.dp))
                    Column(Modifier.weight(1f)) {
                        Text(tv.name, color = Ink.text, fontSize = 16.sp, fontWeight = FontWeight.Medium)
                        Text("${tv.kind.label} · ${tv.host}", color = Ink.muted, fontSize = 13.sp)
                    }
                    KeyIcon(R.drawable.ic_keyboard_arrow_right, Ink.muted)
                }
            }
            scan.message?.let { Text(it, color = Ink.accent, fontSize = 14.sp, lineHeight = 20.sp) }
            if (!typing) TextButton({ typing = true }) { Text("Escribir la dirección IP a mano") }
            else Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(
                    address, { address = it }, Modifier.weight(1f), singleLine = true, label = { Text("IP de la tele") },
                    placeholder = { Text("192.168.1.50") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                )
                Spacer(Modifier.width(10.dp))
                Button({ onAddress(address) }, enabled = address.isNotBlank() && !scan.running) { Text("Conectar") }
            }
            Spacer(Modifier.height(10.dp))
            Text("Por infrarrojo", color = Ink.text, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
            if (hasInfrared) {
                Body("Para cualquier tele con control normal, aunque no tenga internet. Tu teléfono sí tiene emisor infrarrojo.")
                OutlinedButton(onInfrared, Modifier.fillMaxWidth().height(52.dp)) { Text("Usar infrarrojo", fontSize = 16.sp) }
            } else {
                Body("Tu teléfono no tiene emisor infrarrojo, así que las teles que no son smart no se pueden controlar desde él. Los traen muchos Xiaomi, Redmi y Poco.")
            }
            Spacer(Modifier.height(16.dp))
        }
    }
}

@Composable
fun IrBrandScreen(brands: List<String>, onBack: () -> Unit, onPick: (String?) -> Unit) {
    var query by rememberSaveable { mutableStateOf("") }
    Column(Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 16.dp)) {
        TitleBar("¿Qué marca es?", onBack)
        OutlinedTextField(query, { query = it }, Modifier.fillMaxWidth(), singleLine = true, label = { Text("Buscar marca") })
        Spacer(Modifier.height(8.dp))
        LazyColumn {
            item { BrandRow("No sé, o no está en la lista", accent = true) { onPick(null) } }
            items(brands.filter { it.contains(query.trim(), ignoreCase = true) }, key = { it }) { b -> BrandRow(b) { onPick(b) } }
        }
    }
}

@Composable
private fun BrandRow(name: String, accent: Boolean = false, onClick: () -> Unit) = Text(
    name, Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).clickable(onClick = onClick).padding(horizontal = 8.dp, vertical = 15.dp),
    color = if (accent) Ink.accent else Ink.text, fontSize = 17.sp,
)

@Composable
fun IrTestScreen(
    state: IrTestState, onBack: () -> Unit, onSend: () -> Unit, onAnswer: (Boolean) -> Unit, onAuto: () -> Unit,
) {
    Column(
        Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 16.dp).verticalScroll(rememberScrollState()),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        TitleBar(state.brand ?: "Buscar mi tele", onBack)
        if (state.step == IrFinder.Step.EXHAUSTED) {
            Spacer(Modifier.height(24.dp))
            Body(
                "Ya probé todos los códigos" + (state.brand?.let { " de $it" } ?: "") + " y ninguno funcionó. Acércate a unos 2 metros, " +
                    "apunta la parte de arriba del teléfono a la tele e intenta otra vez.", Modifier.padding(8.dp)
            )
            Button(onBack, Modifier.fillMaxWidth().height(52.dp)) { Text("Elegir otra marca", fontSize = 16.sp) }
            return@Column
        }
        val volume = state.step == IrFinder.Step.VOLUME
        Body(
            if (volume) "Ya casi. Con la tele prendida, toca el botón y fíjate si se mueve el volumen."
            else "Apunta la parte de arriba del teléfono a la tele y toca el botón. ¿Se prendió o se apagó?",
            Modifier.fillMaxWidth().padding(8.dp),
        )
        Spacer(Modifier.height(24.dp))
        Key(if (volume) "Probar volumen" else "Probar encendido", Modifier.size(150.dp), !state.auto, shape = CircleShape, onPress = onSend) {
            KeyIcon(if (volume) R.drawable.ic_add else R.drawable.ic_power_settings_new, if (volume) Ink.text else Ink.power, 60.dp)
        }
        Spacer(Modifier.height(16.dp))
        Text("Código ${state.position} de ${state.total}", color = Ink.muted, fontSize = 14.sp)
        Spacer(Modifier.height(24.dp))
        if (state.auto) {
            Button(onAuto, Modifier.fillMaxWidth().height(60.dp)) { Text("¡Respondió! Detener", fontSize = 17.sp) }
            Body("Mandando un código cada segundo y medio…", Modifier.padding(12.dp))
        } else {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                OutlinedButton({ onAnswer(false) }, Modifier.weight(1f).height(56.dp), enabled = state.sent) { Text("No, otro", fontSize = 16.sp) }
                Button({ onAnswer(true) }, Modifier.weight(1f).height(56.dp), enabled = state.sent) { Text("Sí funcionó", fontSize = 16.sp) }
            }
            if (!volume && state.total > 3) {
                Spacer(Modifier.height(20.dp))
                TextButton(onAuto) { Text("Probar todos en automático", fontSize = 16.sp) }
                Text(
                    "Toca «Detener» en cuanto la tele reaccione; regreso unos códigos para confirmar cuál fue.",
                    color = Ink.muted, fontSize = 13.sp, lineHeight = 18.sp, textAlign = TextAlign.Center,
                )
            }
        }
        Spacer(Modifier.height(16.dp))
    }
}
