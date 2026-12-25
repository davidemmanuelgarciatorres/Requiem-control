package booths.android

import android.provider.Settings
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.addPathNodes
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

object C {
    val bg = Color(0xFF060D18); val panel = Color(0xFF0C1727); val raised = Color(0xFF12213A); val line = Color(0xFF1E3350)
    val text = Color(0xFFDFEAF5); val soft = Color(0xFF92A8C0); val cyan = Color(0xFF4FD8EB); val onCyan = Color(0xFF04222A)
    val amber = Color(0xFFFFBE5C); val red = Color(0xFFFF8A80); val green = Color(0xFF7EF0BE)
}

@Composable fun BoothsTheme(content: @Composable () -> Unit) = MaterialTheme(
    darkColorScheme(
        primary = C.cyan, onPrimary = C.onCyan, secondary = C.cyan, onSecondary = C.onCyan, background = C.bg, onBackground = C.text, surface = C.bg, onSurface = C.text,
        surfaceVariant = C.raised, onSurfaceVariant = C.soft, surfaceContainer = C.panel, surfaceContainerHigh = C.raised, surfaceContainerHighest = C.raised,
        surfaceContainerLow = C.panel, secondaryContainer = C.raised, onSecondaryContainer = C.text, primaryContainer = C.raised, onPrimaryContainer = C.text,
        outline = C.line, outlineVariant = C.line, error = C.red, onError = C.bg,
    ), content = content,
)

/** Mismos trazos que la versión web. */
enum class Glyph(path: String) {
    Mic("M12 15a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3Zm6-3a6 6 0 0 1-12 0M12 18v3"), Send("M5 12h14M13 6l6 6-6 6"),
    Image("M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15 9h.01"), Camera("M4 8h4l2-3h4l2 3h4v11H4zM12 10a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7Z"),
    Chat("M4 5h16v11H9l-5 4z"), Missions("M12 3v4M12 17v4M3 12h4M17 12h4M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z"), Projects("M4 6h7v5H4zM13 13h7v5h-7zM7.500 11v4.500H13"),
    Memory("M12 4a5 5 0 0 0-5 5c-2 1-2 5 0 6a5 5 0 0 0 10 0c2-1 2-5 0-6a5 5 0 0 0-5-5Zm0 0v16"), Systems("M3 12h4l2-6 4 12 3-9 1 3h4");

    val vector: ImageVector by lazy {
        ImageVector.Builder(name, 24.dp, 24.dp, 24f, 24f).addPath(addPathNodes(path), stroke = SolidColor(Color.White), strokeLineWidth = 1.6f, strokeLineCap = StrokeCap.Round, strokeLineJoin = StrokeJoin.Round).build()
    }
}
@Composable fun GlyphIcon(g: Glyph, label: String?, tint: Color = LocalContentColor.current) = Icon(g.vector, label, Modifier.size(24.dp), tint)

/** El núcleo: su ritmo y color dicen qué está haciendo BOOTHS. Quieto si el usuario desactivó las animaciones. */
@Composable fun Core(mood: Mood, level: Float, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val still = remember { Settings.Global.getFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }
    val speed by animateFloatAsState(when (mood) { Mood.IDLE -> .12f; Mood.LISTENING -> .3f; Mood.SPEAKING -> .5f; Mood.THINKING -> 1.3f; Mood.WAITING -> .08f; Mood.ERROR -> 0f }, label = "ritmo")
    val color by animateColorAsState(when (mood) { Mood.WAITING -> C.amber; Mood.ERROR -> C.red; else -> C.cyan }, label = "color")
    var t by remember { mutableFloatStateOf(0f) }
    if (!still) LaunchedEffect(Unit) {
        var last = withFrameNanos { it }
        while (true) withFrameNanos { now -> t += (now - last) / 1e9f * speed; last = now }
    }
    Canvas(modifier) {
        val r = size.minDimension / 2
        val pulse = when (mood) { Mood.LISTENING -> level; Mood.SPEAKING -> .3f + .3f * sin(t * 12f); else -> .1f + .1f * sin(t * 6f) }
        drawCircle(Brush.radialGradient(listOf(color.copy(alpha = .28f + pulse * .3f), Color.Transparent), center, r * .75f), r * .75f)
        for (i in 0 until 72) {
            val a = i / 72f * 2 * PI.toFloat()
            val d = Offset(cos(a), sin(a))
            drawLine(color.copy(alpha = .3f), center + d * (r * .95f), center + d * (r * .985f), 1.dp.toPx())
        }
        fun arcs(radius: Float, width: Float, alpha: Float, spin: Float, vararg spans: Pair<Float, Float>) {
            for ((start, sweep) in spans) drawArc(color.copy(alpha = alpha), start + spin, sweep, false, center - Offset(radius, radius), Size(radius * 2, radius * 2), style = Stroke(width, cap = StrokeCap.Round))
        }
        val turn = t * 60f
        arcs(r * .82f, 1.dp.toPx(), .5f, -turn * .5f, 10f to 60f, 100f to 70f, 200f to 50f, 280f to 60f)
        arcs(r * (.62f + pulse * .05f), 3.dp.toPx(), 1f, turn, 180f to 120f, 0f to 125f)
        arcs(r * .43f, 2.dp.toPx(), .75f, -turn * 1.4f, 250f to 70f, 10f to 75f, 140f to 70f)
        drawCircle(color, r * (.15f + pulse * .06f))
    }
}
