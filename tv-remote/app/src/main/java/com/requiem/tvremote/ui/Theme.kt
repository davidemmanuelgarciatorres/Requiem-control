package com.requiem.tvremote.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

/** Oscuro siempre: un control se usa de noche, frente a la tele. */
object Ink {
    val background = Color(0xFF101113)
    val panel = Color(0xFF17181B)
    val key = Color(0xFF22242A)
    val keyPressed = Color(0xFF363A43)
    val text = Color(0xFFF3EFE6)
    val muted = Color(0xFFA6A7AD)
    val accent = Color(0xFFFFB454)
    val power = Color(0xFFFF6B5B)
    val ok = Color(0xFF7BD88F)
}

@Composable
fun AppTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Ink.accent, onPrimary = Color(0xFF2A1B00),
            secondary = Ink.accent, onSecondary = Color(0xFF2A1B00),
            background = Ink.background, onBackground = Ink.text,
            surface = Ink.panel, onSurface = Ink.text, onSurfaceVariant = Ink.muted,
            surfaceContainer = Ink.panel, surfaceContainerLow = Ink.panel, surfaceContainerHigh = Ink.key,
            surfaceContainerHighest = Ink.key, surfaceVariant = Ink.key,
            outline = Color(0xFF5A5D66), outlineVariant = Color(0xFF33363D), error = Ink.power,
        ),
        content = content,
    )
}
