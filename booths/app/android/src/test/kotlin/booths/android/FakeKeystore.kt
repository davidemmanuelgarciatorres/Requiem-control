package booths.android

import java.io.InputStream
import java.io.OutputStream
import java.security.Key
import java.security.KeyStoreSpi
import java.security.Provider
import java.security.SecureRandom
import java.security.Security
import java.security.cert.Certificate
import java.security.spec.AlgorithmParameterSpec
import java.util.Collections
import java.util.Date
import javax.crypto.KeyGenerator
import javax.crypto.KeyGeneratorSpi
import javax.crypto.SecretKey

/** El Keystore es hardware del teléfono y no existe en la JVM: aquí basta con guardar la clave en memoria. */
object FakeKeystore {
    private val keys = mutableMapOf<String, Key>()
    fun install() { if (Security.getProvider("AndroidKeyStore") == null) Security.addProvider(P()) }
    fun lose() = keys.clear()

    class P : Provider("AndroidKeyStore", 1.0, "pruebas") { init { put("KeyStore.AndroidKeyStore", Store::class.java.name); put("KeyGenerator.AES", Gen::class.java.name) } }
    class Gen : KeyGeneratorSpi() {
        override fun engineInit(r: SecureRandom?) = Unit
        override fun engineInit(p: AlgorithmParameterSpec?, r: SecureRandom?) = Unit
        override fun engineInit(size: Int, r: SecureRandom?) = Unit
        override fun engineGenerateKey(): SecretKey = KeyGenerator.getInstance("AES", Security.getProviders("KeyGenerator.AES").first { it.name != "AndroidKeyStore" }).apply { init(256) }.generateKey().also { keys["booths-token"] = it }
    }
    class Store : KeyStoreSpi() {
        override fun engineGetKey(a: String?, p: CharArray?) = keys[a]
        override fun engineContainsAlias(a: String?) = a in keys
        override fun engineIsKeyEntry(a: String?) = a in keys
        override fun engineAliases() = Collections.enumeration(keys.keys)!!
        override fun engineSize() = keys.size
        override fun engineLoad(s: InputStream?, p: CharArray?) = Unit
        override fun engineStore(s: OutputStream?, p: CharArray?) = Unit
        override fun engineDeleteEntry(a: String?) { keys.remove(a) }
        override fun engineGetCertificateChain(a: String?): Array<Certificate>? = null
        override fun engineGetCertificate(a: String?): Certificate? = null
        override fun engineGetCreationDate(a: String?): Date? = null
        override fun engineSetKeyEntry(a: String?, k: Key?, p: CharArray?, c: Array<out Certificate>?) = Unit
        override fun engineSetKeyEntry(a: String?, k: ByteArray?, c: Array<out Certificate>?) = Unit
        override fun engineSetCertificateEntry(a: String?, c: Certificate?) = Unit
        override fun engineIsCertificateEntry(a: String?) = false
        override fun engineGetCertificateAlias(c: Certificate?): String? = null
    }
}
