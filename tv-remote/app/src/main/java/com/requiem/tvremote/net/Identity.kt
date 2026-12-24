package com.requiem.tvremote.net

import java.io.ByteArrayInputStream
import java.io.File
import java.math.BigInteger
import java.net.Socket
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.Principal
import java.security.PrivateKey
import java.security.SecureRandom
import java.security.Signature
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import java.security.spec.PKCS8EncodedKeySpec
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLEngine
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.X509ExtendedKeyManager

/**
 * Identidad de este teléfono ante Android TV: una llave y un certificado hechos aquí mismo, que la tele
 * memoriza al emparejar. Se guarda en el almacenamiento privado de la app.
 */
class Identity(val certificate: X509Certificate, private val key: PrivateKey) {

    /** TLS que siempre presenta nuestro certificado, pida lo que pida la tele. */
    val socketFactory: SSLSocketFactory by lazy {
        val keys = object : X509ExtendedKeyManager() {
            override fun getClientAliases(type: String?, issuers: Array<out Principal>?) = arrayOf(ALIAS)
            override fun chooseClientAlias(types: Array<out String>?, issuers: Array<out Principal>?, s: Socket?) = ALIAS
            override fun chooseEngineClientAlias(types: Array<out String>?, issuers: Array<out Principal>?, e: SSLEngine?) = ALIAS
            override fun getServerAliases(type: String?, issuers: Array<out Principal>?): Array<String>? = null
            override fun chooseServerAlias(type: String?, issuers: Array<out Principal>?, s: Socket?): String? = null
            override fun getCertificateChain(alias: String?) = arrayOf(certificate)
            override fun getPrivateKey(alias: String?) = key
        }
        SSLContext.getInstance("TLS").apply { init(arrayOf(keys), arrayOf(TrustTv), SecureRandom()) }.socketFactory
    }

    companion object {
        private const val ALIAS = "control-tv"

        fun loadOrCreate(dir: File): Identity {
            val keyFile = File(dir, "androidtv.key")
            val certFile = File(dir, "androidtv.crt")
            runCatching {
                if (keyFile.exists() && certFile.exists()) return of(certFile.readBytes(), keyFile.readBytes())
            }
            val (cert, key) = generate()
            keyFile.writeBytes(key)
            certFile.writeBytes(cert)
            return of(cert, key)
        }

        private fun of(cert: ByteArray, key: ByteArray) = Identity(
            CertificateFactory.getInstance("X.509").generateCertificate(ByteArrayInputStream(cert)) as X509Certificate,
            KeyFactory.getInstance("RSA").generatePrivate(PKCS8EncodedKeySpec(key)),
        )

        /** Certificado X.509 autofirmado. Android no trae una función pública para crearlo, así que se arma en DER. */
        private fun generate(): Pair<ByteArray, ByteArray> {
            val pair = KeyPairGenerator.getInstance("RSA").apply { initialize(2048) }.generateKeyPair()
            val sha256Rsa = seq(oid(0x2A, 0x86, 0x48, 0x86, 0xF7, 0x0D, 0x01, 0x01, 0x0B), der(0x05))
            val name = seq(der(0x31, seq(oid(0x55, 0x04, 0x03), der(0x0C, "Control TV".toByteArray()))))
            val validity = seq(der(0x17, "200101000000Z".toByteArray()), der(0x17, "491231235959Z".toByteArray()))
            val basicConstraints = seq(oid(0x55, 0x1D, 0x13), der(0x04, seq(der(0x01, byteArrayOf(-1)))))
            val body = seq(
                der(0xA0, der(0x02, byteArrayOf(2))), // versión 3
                der(0x02, BigInteger(64, SecureRandom()).add(BigInteger.ONE).toByteArray()),
                sha256Rsa, name, validity, name,
                pair.public.encoded,
                der(0xA3, seq(basicConstraints)),
            )
            val signature = Signature.getInstance("SHA256withRSA").run {
                initSign(pair.private)
                update(body)
                sign()
            }
            return seq(body, sha256Rsa, der(0x03, byteArrayOf(0) + signature)) to pair.private.encoded
        }

        private fun seq(vararg parts: ByteArray) = der(0x30, parts.fold(ByteArray(0)) { a, b -> a + b })
        private fun oid(vararg bytes: Int) = der(0x06, ByteArray(bytes.size) { bytes[it].toByte() })

        private fun der(tag: Int, content: ByteArray = ByteArray(0)): ByteArray {
            val n = content.size
            val length = when {
                n < 0x80 -> byteArrayOf(n.toByte())
                n < 0x100 -> byteArrayOf(0x81.toByte(), n.toByte())
                else -> byteArrayOf(0x82.toByte(), (n shr 8).toByte(), n.toByte())
            }
            return byteArrayOf(tag.toByte()) + length + content
        }
    }
}
