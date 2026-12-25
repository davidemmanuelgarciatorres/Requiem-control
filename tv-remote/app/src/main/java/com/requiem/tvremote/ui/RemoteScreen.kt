package com.requiem.tvremote.ui

import androidx.annotation.DrawableRes
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.coerceIn
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.requiem.tvremote.Link
import com.requiem.tvremote.R
import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.TvApp
import com.requiem.tvremote.core.TvClient
import com.requiem.tvremote.data.TvDevice

class RemoteActions(
    val press: (RemoteKey) -> Unit,
    val launch: (TvApp) -> Unit,
    val chooseTv: () -> Unit,
    val reconnect: () -> Unit,
    val openKeyboard: () -> Unit,
    val openNumbers: () -> Unit,
    val openInputs: () -> Unit,
)

@Composable
fun RemoteScreen(device: TvDevice, link: Link, searching: Boolean, client: TvClient, actions: RemoteActions) {
    @Composable
    fun IconKey(key: RemoteKey, label: String, @DrawableRes icon: Int, modifier: Modifier, repeats: Boolean = false) =
        Key(label, modifier, client.supports(key), repeats, onPress = { actions.press(key) }) { KeyIcon(icon) }

    BoxWithConstraints(Modifier.fillMaxSize().safeDrawingPadding(), contentAlignment = Alignment.TopCenter) {
        // En teléfonos altos las filas se separan más, para que lo de abajo quede cerca del pulgar.
        val gap = (14.dp + (maxHeight - 690.dp) / 8).coerceIn(14.dp, 30.dp)
        Column(
            Modifier.verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).widthIn(max = 420.dp),
            verticalArrangement = Arrangement.spacedBy(gap),
        ) {
            Header(device, link, client, actions)
            if (link is Link.Failed) {
                FailureCard(if (searching) "No contestó donde siempre. La estoy buscando en tu Wi‑Fi…" else link.message, actions.reconnect)
            }

            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                val hasInputs = client.inputs.isNotEmpty()
                Key("Entrada", Modifier.weight(1f).height(52.dp), hasInputs || client.supports(RemoteKey.INPUT),
                    onPress = { if (hasInputs) actions.openInputs() else actions.press(RemoteKey.INPUT) }) { KeyIcon(R.drawable.ic_input) }
                IconKey(RemoteKey.MENU, "Menú", R.drawable.ic_menu, Modifier.weight(1f).height(52.dp))
                Key("Números", Modifier.weight(1f).height(52.dp), client.supports(RemoteKey.N1), onPress = actions.openNumbers) {
                    KeyIcon(R.drawable.ic_dialpad)
                }
                Key("Escribir", Modifier.weight(1f).height(52.dp), client.canType, onPress = actions.openKeyboard) {
                    KeyIcon(R.drawable.ic_keyboard)
                }
            }

            DirectionPad(client, actions.press, Modifier.align(Alignment.CenterHorizontally))

            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                IconKey(RemoteKey.BACK, "Atrás", R.drawable.ic_arrow_back, Modifier.weight(1f).height(56.dp))
                IconKey(RemoteKey.HOME, "Inicio", R.drawable.ic_home, Modifier.weight(1f).height(56.dp))
                IconKey(RemoteKey.MUTE, "Silencio", R.drawable.ic_volume_off, Modifier.weight(1f).height(56.dp))
            }

            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Rocker("Vol", "Volumen", RemoteKey.VOL_DOWN, RemoteKey.VOL_UP, R.drawable.ic_remove, R.drawable.ic_add,
                    client, actions.press, Modifier.weight(1f))
                Rocker("Canal", "Canal", RemoteKey.CH_DOWN, RemoteKey.CH_UP, R.drawable.ic_keyboard_arrow_down,
                    R.drawable.ic_keyboard_arrow_up, client, actions.press, Modifier.weight(1f))
            }

            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                IconKey(RemoteKey.REWIND, "Regresar", R.drawable.ic_fast_rewind, Modifier.weight(1f).height(48.dp), true)
                IconKey(RemoteKey.PLAY, "Reproducir", R.drawable.ic_play_arrow, Modifier.weight(1f).height(48.dp))
                IconKey(RemoteKey.PAUSE, "Pausa", R.drawable.ic_pause, Modifier.weight(1f).height(48.dp))
                IconKey(RemoteKey.FORWARD, "Adelantar", R.drawable.ic_fast_forward, Modifier.weight(1f).height(48.dp), true)
            }

            if (client.apps.isNotEmpty()) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for (app in client.apps) Key(
                    "Abrir ${app.label}", Modifier.weight(1f).height(44.dp), color = Ink.panel, onPress = { actions.launch(app) }
                ) { Text(app.label, color = Ink.text, fontSize = 12.sp, fontWeight = FontWeight.Medium, maxLines = 1) }
            }
            Spacer(Modifier.height(1.dp))
        }
    }
}

@Composable
private fun Header(device: TvDevice, link: Link, client: TvClient, actions: RemoteActions) {
    Row(Modifier.fillMaxWidth().padding(top = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(
            Modifier.weight(1f).clip(RoundedCornerShape(14.dp))
                .clickable(onClickLabel = "Cambiar o agregar tele", onClick = actions.chooseTv).padding(8.dp)
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(device.name, Modifier.weight(1f, fill = false), color = Ink.text, fontSize = 21.sp,
                    fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                KeyIcon(R.drawable.ic_expand_more, Ink.muted)
            }
            val (text, dot) = when (link) {
                Link.Idle -> device.kind.label to Ink.muted
                is Link.Connecting -> (link.hint ?: "Conectando…") to Ink.accent
                Link.Ready -> device.kind.label to Ink.ok
                is Link.Failed -> "Sin conexión" to Ink.power
                Link.NeedsPairing -> "Falta emparejar" to Ink.accent
            }
            Row(Modifier.semantics { liveRegion = LiveRegionMode.Polite }, verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(8.dp).clip(CircleShape).background(dot))
                Spacer(Modifier.width(7.dp))
                Text(text, color = Ink.muted, fontSize = 13.sp, maxLines = 2)
            }
        }
        Spacer(Modifier.width(12.dp))
        Key("Encender o apagar", Modifier.size(60.dp), client.supports(RemoteKey.POWER), shape = CircleShape,
            onPress = { actions.press(RemoteKey.POWER) }) { KeyIcon(R.drawable.ic_power_settings_new, Ink.power, 28.dp) }
    }
}

@Composable
private fun FailureCard(message: String, onRetry: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(Ink.panel).clickable(onClick = onRetry).padding(14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(message, Modifier.weight(1f), color = Ink.text, fontSize = 14.sp, lineHeight = 19.sp)
        Spacer(Modifier.width(12.dp))
        Text("Reintentar", color = Ink.accent, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun DirectionPad(client: TvClient, press: (RemoteKey) -> Unit, modifier: Modifier) {
    val shape = RoundedCornerShape(26.dp)
    Box(modifier.size(236.dp).clip(CircleShape).background(Ink.key)) {
        @Composable
        fun Arrow(key: RemoteKey, label: String, icon: Int, at: Alignment, w: Int, h: Int) = Key(
            label, Modifier.align(at).size(w.dp, h.dp), client.supports(key), true, shape, onPress = { press(key) }
        ) { KeyIcon(icon, size = 34.dp) }
        Arrow(RemoteKey.UP, "Arriba", R.drawable.ic_keyboard_arrow_up, Alignment.TopCenter, 116, 70)
        Arrow(RemoteKey.DOWN, "Abajo", R.drawable.ic_keyboard_arrow_down, Alignment.BottomCenter, 116, 70)
        Arrow(RemoteKey.LEFT, "Izquierda", R.drawable.ic_keyboard_arrow_left, Alignment.CenterStart, 70, 116)
        Arrow(RemoteKey.RIGHT, "Derecha", R.drawable.ic_keyboard_arrow_right, Alignment.CenterEnd, 70, 116)
        Key("Aceptar", Modifier.align(Alignment.Center).size(88.dp), client.supports(RemoteKey.OK), shape = CircleShape,
            color = Ink.text, onPress = { press(RemoteKey.OK) }) {
            Text("OK", color = Ink.background, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        }
    }
}

@Composable
private fun Rocker(
    title: String, spoken: String, down: RemoteKey, up: RemoteKey, downIcon: Int, upIcon: Int,
    client: TvClient, press: (RemoteKey) -> Unit, modifier: Modifier,
) {
    Row(modifier.height(64.dp).clip(RoundedCornerShape(32.dp)).background(Ink.key), verticalAlignment = Alignment.CenterVertically) {
        Key("$spoken abajo", Modifier.weight(1f).fillMaxHeight(), client.supports(down), true, onPress = { press(down) }) { KeyIcon(downIcon) }
        Text(title, color = Ink.muted, fontSize = 13.sp)
        Key("$spoken arriba", Modifier.weight(1f).fillMaxHeight(), client.supports(up), true, onPress = { press(up) }) { KeyIcon(upIcon) }
    }
}
