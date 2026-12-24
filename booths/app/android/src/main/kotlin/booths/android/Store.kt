package booths.android

import android.content.Context
import android.content.SharedPreferences
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.core.content.edit
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

data class Session(val url: String, val id: String, val name: String, val token: String)

/** Preferencias locales. El token se cifra con una clave del Android Keystore, que no sale del teléfono. */
class Store(context: Context) {
    val prefs: SharedPreferences = context.getSharedPreferences("booths", Context.MODE_PRIVATE)

    var session: Session?
        get() {
            val token = prefs.getString("token", null)?.let(::decrypt) ?: return null
            return Session(prefs.getString("url", null) ?: return null, prefs.getString("session", "").orEmpty(), prefs.getString("name", "").orEmpty(), token)
        }
        set(s) = prefs.edit {
            if (s == null) { listOf("token", "session", "conversation", "seen", "alarms", "fired").forEach(::remove) }
            else { putString("url", s.url); putString("session", s.id); putString("name", s.name); putString("token", encrypt(s.token)) }
        }
    val lastUrl get() = prefs.getString("url", "").orEmpty()
    var conversation: String?
        get() = prefs.getString("conversation", null)
        set(v) = prefs.edit { putString("conversation", v) }
    var speak: Boolean
        get() = prefs.getBoolean("speak", false)
        set(v) = prefs.edit { putBoolean("speak", v) }
    var rate: Float
        get() = prefs.getFloat("rate", 1f)
        set(v) = prefs.edit { putFloat("rate", v) }

    var musicApp: String?
        get() = prefs.getString("music", null)
        set(v) = prefs.edit { putString("music", v) }
    /** Apps que el usuario deja manejar a BOOTHS. Ninguna de entrada. */
    var handsApps: Set<String>
        get() = prefs.getStringSet("hands", emptySet()).orEmpty().toSet()
        set(v) = prefs.edit { putStringSet("hands", v) }
    /** El permiso «Usar apps por ti» llegó a estar activo. Si deja de estarlo, alguien lo apagó. */
    var handsOn: Boolean
        get() = prefs.getBoolean("hands_on", false)
        set(v) = prefs.edit { putBoolean("hands_on", v) }
    /** De ese apagón ya se avisó: una vez basta. */
    var handsTold: Boolean
        get() = prefs.getBoolean("hands_told", false)
        set(v) = prefs.edit { putBoolean("hands_told", v) }
    /** Apagado desde Termux con «booths parar». */
    var asleep: Boolean
        get() = prefs.getBoolean("asleep", false)
        set(v) = prefs.edit { putBoolean("asleep", v) }
    var wake: Boolean
        get() = prefs.getBoolean("wake", false)
        set(v) = prefs.edit { putBoolean("wake", v) }

    /** Ya leyó adónde va el sonido de una plática. */
    var talkExplained: Boolean
        get() = prefs.getBoolean("talk", false)
        set(v) = prefs.edit { putBoolean("talk", v) }

    private fun key(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        }.generateKey()
    }
    private fun encrypt(text: String): String {
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key()) }
        return Base64.encodeToString(c.iv + c.doFinal(text.encodeToByteArray()), Base64.NO_WRAP)
    }
    /** null si la clave se perdió (p. ej. al restaurar el teléfono): toca volver a emparejar. */
    private fun decrypt(text: String): String? = runCatching {
        val raw = Base64.decode(text, Base64.NO_WRAP)
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, raw, 0, 12)) }
        c.doFinal(raw, 12, raw.size - 12).decodeToString()
    }.getOrNull()

    private companion object { const val ALIAS = "booths-token" }
}
