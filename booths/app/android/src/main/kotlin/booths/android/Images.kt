package booths.android

import android.content.Context
import android.graphics.Bitmap
import android.graphics.ImageDecoder
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import androidx.core.content.FileProvider
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import java.io.File
import kotlin.math.max
import kotlin.math.roundToInt

object Images {
    private const val MAX = 1568 // más grande no mejora lo que ve el modelo y sí encarece la petición

    /** Reducida y orientada. Al volver a comprimirla se pierden también los datos de ubicación de la foto. */
    fun load(c: Context, uri: Uri): Bitmap {
        if (Build.VERSION.SDK_INT >= 28) return ImageDecoder.decodeBitmap(ImageDecoder.createSource(c.contentResolver, uri)) { d, info, _ ->
            val scale = MAX.toFloat() / max(info.size.width, info.size.height)
            if (scale < 1) d.setTargetSize((info.size.width * scale).roundToInt().coerceAtLeast(1), (info.size.height * scale).roundToInt().coerceAtLeast(1))
            d.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
        }
        val size = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        c.contentResolver.openInputStream(uri).use { BitmapFactory.decodeStream(it, null, size) }
        var sample = 1
        while (max(size.outWidth, size.outHeight) / (sample * 2) >= MAX) sample *= 2
        return c.contentResolver.openInputStream(uri).use { BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = sample }) }
            ?: throw IllegalArgumentException("No pude abrir esa imagen.")
    }

    /** OCR dentro del teléfono, gratis y sin red. */
    fun readText(b: Bitmap, done: (String, String?) -> Unit) {
        val r = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS)
        r.process(InputImage.fromBitmap(b, 0)).addOnSuccessListener { done(it.text, null) }.addOnFailureListener { done("", "No pude leer el texto de la imagen.") }
            .addOnCompleteListener { r.close() }
    }

    fun newPhoto(c: Context): Uri {
        val dir = File(c.cacheDir, "fotos").apply { mkdirs() }
        dir.listFiles()?.forEach { it.delete() }
        return FileProvider.getUriForFile(c, "${c.packageName}.files", File(dir, "foto-${System.currentTimeMillis()}.jpg"))
    }
}
