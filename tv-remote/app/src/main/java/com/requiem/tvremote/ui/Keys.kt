package com.requiem.tvremote.ui

import androidx.annotation.DrawableRes
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.waitForUpOrCancellation
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.hapticfeedback.HapticFeedback
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.PointerEventTimeoutCancellationException
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.disabled
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

private const val HOLD_MS = 400L
private const val REPEAT_MS = 170L

/**
 * Tecla del control. Con [repeats], dejarla apretada repite la orden. Se dispara al soltar (o al sostener)
 * para que deslizar la pantalla no mande órdenes por accidente.
 */
@Composable
fun Key(
    label: String,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    repeats: Boolean = false,
    shape: Shape = RoundedCornerShape(18.dp),
    color: Color = Ink.key,
    onPress: () -> Unit,
    content: @Composable BoxScope.() -> Unit,
) {
    var pressed by remember { mutableStateOf(false) }
    val haptics = LocalHapticFeedback.current
    val action by rememberUpdatedState(onPress)
    Box(
        modifier
            .alpha(if (enabled) 1f else 0.28f)
            .clip(shape)
            .background(if (pressed) Ink.keyPressed else color)
            .pressable(enabled, repeats, haptics, { pressed = it }) { action() }
            .clearAndSetSemantics {
                contentDescription = label
                role = Role.Button
                if (enabled) onClick { action(); true } else disabled()
            },
        contentAlignment = Alignment.Center,
        content = content,
    )
}

private fun Modifier.pressable(
    enabled: Boolean, repeats: Boolean, haptics: HapticFeedback, onPressed: (Boolean) -> Unit, action: () -> Unit,
): Modifier = if (!enabled) this else pointerInput(repeats) {
    awaitEachGesture {
        awaitFirstDown()
        onPressed(true)
        fun fire() {
            haptics.performHapticFeedback(HapticFeedbackType.LongPress)
            action()
        }
        try {
            if (!repeats) {
                if (waitForUpOrCancellation() != null) fire()
            } else {
                var wait = HOLD_MS
                var held = false
                while (true) {
                    try {
                        val up = withTimeout(wait) { waitForUpOrCancellation() }
                        if (up != null && !held) fire()
                        break
                    } catch (_: PointerEventTimeoutCancellationException) {
                        held = true
                        wait = REPEAT_MS
                        fire()
                    }
                }
            }
        } finally {
            onPressed(false)
        }
    }
}

@Composable
fun KeyIcon(@DrawableRes icon: Int, tint: Color = Ink.text, size: Dp = 26.dp) =
    Icon(painterResource(icon), contentDescription = null, tint = tint, modifier = Modifier.size(size))
