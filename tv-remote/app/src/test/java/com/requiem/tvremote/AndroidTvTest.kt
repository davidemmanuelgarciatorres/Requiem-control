package com.requiem.tvremote

import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.TvApp
import com.requiem.tvremote.core.TvException
import com.requiem.tvremote.net.AndroidTvClient
import com.requiem.tvremote.net.AndroidTvPairing
import com.requiem.tvremote.net.Identity
import com.requiem.tvremote.net.certificateId
import kotlinx.coroutines.runBlocking
import okhttp3.tls.HeldCertificate
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.io.ByteArrayInputStream
import java.io.DataInputStream
import java.net.InetAddress
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import java.security.interfaces.RSAPublicKey
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLServerSocket
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509TrustManager
import kotlin.concurrent.thread

private const val HOST = "127.0.0.1"

@RunWith(RobolectricTestRunner::class)
class AndroidTvTest {
    @get:Rule
    val dir = TemporaryFolder()
    private val identity by lazy { Identity.loadOrCreate(dir.root) }
    private val tvCert = HeldCertificate.Builder().commonName("atvremote").rsa2048().build()
    private val open = mutableListOf<AutoCloseable>()

    @After
    fun stop() = open.forEach { runCatching { it.close() } }

    /** Servidor TLS que exige certificado de cliente, como la tele. El guion corre en otro hilo. */
    private fun <T> tv(accepts: (X509Certificate) -> Boolean = { true }, script: (SSLSocket, DataInputStream) -> T): Pair<Int, CompletableFuture<T>> {
        val store = KeyStore.getInstance(KeyStore.getDefaultType()).apply {
            load(null, null)
            setKeyEntry("tv", tvCert.keyPair.private, CharArray(0), arrayOf(tvCert.certificate))
        }
        val keys = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm()).apply { init(store, CharArray(0)) }
        val trust = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<out X509Certificate>, type: String?) {
                if (!accepts(chain[0])) throw CertificateException("desconocido")
            }
            override fun checkServerTrusted(chain: Array<out X509Certificate>?, type: String?) = Unit
            override fun getAcceptedIssuers() = emptyArray<X509Certificate>()
        }
        val ssl = SSLContext.getInstance("TLS").apply { init(keys.keyManagers, arrayOf(trust), null) }
        val server = ssl.serverSocketFactory.createServerSocket(0, 5, InetAddress.getByName(HOST)) as SSLServerSocket
        server.needClientAuth = true
        open += server
        val result = CompletableFuture<T>()
        thread(isDaemon = true) {
            try {
                val s = server.accept() as SSLSocket
                open += s
                s.soTimeout = 8_000
                s.startHandshake()
                result.complete(script(s, DataInputStream(s.inputStream)))
            } catch (e: Throwable) {
                result.completeExceptionally(e)
            }
        }
        return server.localPort to result
    }

    private fun DataInputStream.expect(name: String) {
        val expected = Reference.atv(name)
        val actual = ByteArray(expected.size).also(::readFully)
        assertArrayEquals(name, expected, actual)
    }

    private fun SSLSocket.say(name: String) {
        outputStream.write(Reference.atv(name))
        outputStream.flush()
    }

    private fun expectedSecret(client: X509Certificate, tail: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").run {
        for (c in listOf(client, tvCert.certificate)) {
            val k = c.publicKey as RSAPublicKey
            update(k.modulus.toByteArray().dropWhile { it == 0.toByte() }.toByteArray())
            update(k.publicExponent.toByteArray())
        }
        digest(tail)
    }

    @Test
    fun `el codigo de emparejamiento coincide con la biblioteca de referencia`() {
        val p = Reference.json.getJSONObject("pairing")
        val x509 = CertificateFactory.getInstance("X.509")
        fun cert(name: String) = x509.generateCertificate(ByteArrayInputStream(Reference.hex(p.getString(name)))) as X509Certificate
        val code = p.getString("code")
        assertArrayEquals(Reference.hex(p.getString("secret")), AndroidTvPairing.secret(cert("client"), cert("server"), code))
        assertArrayEquals(Reference.hex(p.getString("secret")), AndroidTvPairing.secret(cert("client"), cert("server"), code.lowercase()))
        val wrong = "%02X".format(code.take(2).toInt(16) xor 1) + code.drop(2)
        for (bad in listOf(wrong, "", "12345", "ZZZZZZ")) assertNull(bad, AndroidTvPairing.secret(cert("client"), cert("server"), bad))
    }

    @Test
    fun `el certificado propio es valido y se conserva`() {
        identity.certificate.verify(identity.certificate.publicKey)
        identity.certificate.checkValidity()
        assertEquals(3, identity.certificate.version)
        assertEquals(identity.certificate, Identity.loadOrCreate(dir.root).certificate)
        dir.root.resolve("androidtv.crt").writeText("dañado")
        Identity.loadOrCreate(dir.root).certificate.checkValidity() // se rehace en lugar de tronar
    }

    @Test
    fun `se empareja con el codigo que muestra la tele`() = runBlocking {
        val shown = CompletableFuture<String>()
        val (port, tv) = tv { s, input ->
            input.expect("pairing_request"); s.say("pairing_request_ack")
            input.expect("options"); s.say("options")
            input.expect("configuration"); s.say("configuration_ack")
            val secret = expectedSecret(s.session.peerCertificates[0] as X509Certificate, byteArrayOf(0x3C, 0x4D))
            shown.complete("%02X3C4D".format(secret[0]))
            val msg = ByteArray(input.read()).also(input::readFully)
            assertArrayEquals(secret, msg.copyOfRange(msg.size - 32, msg.size))
            s.say("secret_ack")
            Thread.sleep(300)
        }
        val pairing = AndroidTvPairing(identity, HOST, port)
        pairing.start()
        val code = shown.get(5, TimeUnit.SECONDS)
        val wrong = "%02X".format(code.take(2).toInt(16) xor 1) + code.drop(2)
        assertThrows(TvException.WrongCode::class.java) { runBlocking { pairing.finish(wrong) } }
        pairing.finish(code) // el error anterior no gastó el intento
        tv.get(5, TimeUnit.SECONDS)
        Unit
    }

    @Test
    fun `manda teclas, texto y apps, y contesta los pings`() = runBlocking {
        val (port, tv) = tv({ it == identity.certificate }) { s, input ->
            s.say("tv_configure"); input.expect("configure")
            s.say("tv_set_active"); input.expect("set_active")
            s.say("tv_ime")
            s.say("tv_start")
            s.say("tv_ping"); input.expect("pong")
            input.expect("volume_up")
            input.expect("text")
            input.expect("youtube")
            s.close()
        }
        val client = AndroidTvClient(identity, HOST, port)
        client.connect()
        assertTrue(client.isConnected)
        Thread.sleep(300)
        client.press(RemoteKey.VOL_UP)
        client.type("niño")
        client.launch(TvApp.YOUTUBE)
        tv.get(8, TimeUnit.SECONDS)
        eventually("detecta que la tele cerró") { !client.isConnected }
        assertThrows(TvException.Unreachable::class.java) { runBlocking { client.press(RemoteKey.OK) } }
        Unit
    }

    @Test
    fun `una tele que no nos conoce pide emparejar`() {
        var asked = false
        val (port, _) = tv({ asked = true; false }) { s, i -> s.say("tv_configure"); i.read() }
        val client = AndroidTvClient(identity, HOST, port)
        assertThrows(TvException.NeedsPairing::class.java) { runBlocking { client.connect() } }
        assertTrue("la tele debe haber visto nuestro certificado", asked)
        assertFalse(client.isConnected)
    }

    @Test
    fun `una tele que cuelga sin explicar pide emparejar, pero no si ya habia saludado`() {
        val (rejects, _) = tv { s, _ -> s.close() }
        assertThrows(TvException.NeedsPairing::class.java) { runBlocking { AndroidTvClient(identity, HOST, rejects).connect() } }
        val (drops, _) = tv { s, input -> s.say("tv_configure"); input.expect("configure"); s.close() }
        assertThrows(TvException.Unreachable::class.java) { runBlocking { AndroidTvClient(identity, HOST, drops).connect() } }
    }

    @Test
    fun `reconoce a la tele por su certificado aunque todavia no este emparejada`() = runBlocking {
        val expected = MessageDigest.getInstance("SHA-256").digest(tvCert.certificate.encoded).joinToString("") { "%02x".format(it) }
        val (port, _) = tv({ false }) { _, _ -> }
        assertEquals(expected, certificateId(HOST, port))
        assertNull(certificateId(HOST, java.net.ServerSocket(0).use { it.localPort }))
    }

    @Test
    fun `una tele apagada no se confunde con falta de emparejamiento`() {
        val port = java.net.ServerSocket(0).use { it.localPort }
        assertThrows(TvException.Unreachable::class.java) { runBlocking { AndroidTvClient(identity, HOST, port).connect() } }
        assertThrows(TvException.Unreachable::class.java) { runBlocking { AndroidTvPairing(identity, HOST, port).start() } }
    }
}
