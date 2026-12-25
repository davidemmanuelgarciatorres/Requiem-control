package com.requiem.tvremote.net

import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.RemoteKey.*
import com.requiem.tvremote.core.TvApp
import com.requiem.tvremote.core.TvClient
import com.requiem.tvremote.core.TvException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.EOFException
import java.io.IOException
import java.math.BigInteger
import java.net.InetSocketAddress
import java.net.Socket
import java.net.SocketException
import java.security.MessageDigest
import java.security.cert.X509Certificate
import java.security.interfaces.RSAPublicKey
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLException
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509TrustManager
import kotlin.concurrent.thread

private fun openTls(identity: Identity, host: String, port: Int, readTimeoutMs: Int): SSLSocket {
    val plain = Socket()
    try {
        plain.connect(InetSocketAddress(host, port), 4_000)
        plain.tcpNoDelay = true
        plain.soTimeout = readTimeoutMs
        val tls = identity.socketFactory.createSocket(plain, host, port, true) as SSLSocket
        tls.startHandshake()
        return tls
    } catch (e: Throwable) {
        runCatching { plain.close() }
        throw e
    }
}

/**
 * Huella del certificado de la tele. No hace falta estar emparejado: la tele lo muestra antes de revisar el nuestro.
 */
internal suspend fun certificateId(host: String, port: Int): String? = withContext(Dispatchers.IO) {
    var seen: X509Certificate? = null
    val spy = object : X509TrustManager {
        override fun checkClientTrusted(chain: Array<out X509Certificate>?, type: String?) = Unit
        override fun checkServerTrusted(chain: Array<out X509Certificate>?, type: String?) { seen = chain?.firstOrNull() }
        override fun getAcceptedIssuers() = emptyArray<X509Certificate>()
    }
    runCatching {
        val factory = SSLContext.getInstance("TLS").apply { init(null, arrayOf(spy), null) }.socketFactory
        Socket().use { plain ->
            plain.connect(InetSocketAddress(host, port), 2_000)
            plain.soTimeout = 3_000
            (factory.createSocket(plain, host, port, true) as SSLSocket).startHandshake()
        }
    } // que la tele nos rechace al final es lo normal: para entonces ya se vio su certificado
    seen?.let { cert -> MessageDigest.getInstance("SHA-256").digest(cert.encoded).joinToString("") { "%02x".format(it) } }
}

/**
 * Android TV Remote v2: el mismo protocolo de la app Google TV (Sony, TCL, Hisense, Xiaomi, Chromecast con
 * Google TV…). Mensajes protobuf sobre TLS con certificado de cliente ya emparejado.
 */
class AndroidTvClient(private val identity: Identity, private val host: String, private val port: Int = PORT) : TvClient {
    private var socket: SSLSocket? = null

    @Volatile
    private var ready = false

    @Volatile
    private var imeCounter = 0

    @Volatile
    private var fieldCounter = 0

    override val isConnected get() = ready
    override val apps = TvApp.entries.toSet()
    override val canType = true
    override fun supports(key: RemoteKey) = Companion.supports(key)

    override suspend fun connect() = withContext(Dispatchers.IO) {
        close()
        val tls = try {
            openTls(identity, host, port, READ_TIMEOUT_MS)
        } catch (e: SSLException) {
            throw TvException.NeedsPairing()
        } catch (e: IOException) {
            throw TvException.Unreachable(e)
        }
        socket = tls
        val started = CompletableDeferred<Unit>()
        thread(name = "android-tv", isDaemon = true) { readLoop(tls, started) }
        val ok = try {
            withTimeoutOrNull(10_000) { started.await(); true }
        } catch (e: SSLException) {
            // Con TLS 1.3 el rechazo de un certificado desconocido llega hasta la primera lectura.
            close()
            throw TvException.NeedsPairing()
        } catch (e: IOException) {
            close()
            // Colgar justo después del saludo TLS, sin decir nada, también es rechazo: la alerta se puede perder.
            throw if (e is HungUpSilently) TvException.NeedsPairing() else TvException.Unreachable(e)
        }
        if (ok != true) {
            close()
            throw TvException.Unreachable()
        }
    }

    private class HungUpSilently(cause: IOException) : IOException(cause)

    private fun readLoop(tls: SSLSocket, started: CompletableDeferred<Unit>) {
        var greeted = false
        try {
            val input = tls.inputStream.buffered()
            var features = FEATURES
            while (true) {
                val msg = ProtoMessage.readFramed(input)
                greeted = true
                when {
                    CONFIGURE in msg -> {
                        val supported = msg.message(CONFIGURE)!!.int(1)
                        if (supported != 0) features = features and supported
                        write(tls) {
                            message(CONFIGURE) {
                                int(1, features)
                                message(2) {
                                    int(3, 1)
                                    string(4, "1")
                                    string(5, "atvremote")
                                    string(6, "1.0.0")
                                }
                            }
                        }
                    }
                    SET_ACTIVE in msg -> write(tls) { message(SET_ACTIVE) { int(1, features) } }
                    PING in msg -> {
                        val n = msg.message(PING)!!.int(1)
                        write(tls) { message(PONG) { int(1, n) } }
                    }
                    START in msg -> {
                        ready = socket === tls
                        started.complete(Unit)
                    }
                    IME_KEY in msg -> msg.message(IME_KEY)!!.let { ime ->
                        ime.message(1)?.let { imeCounter = it.int(1) }
                        ime.message(2)?.let { fieldCounter = it.int(1) }
                    }
                    IME_SHOW in msg -> msg.message(IME_SHOW)!!.message(2)?.let { fieldCounter = it.int(1) }
                    IME_BATCH in msg -> msg.message(IME_BATCH)!!.let {
                        if (imeCounter == 0) imeCounter = it.int(1)
                        if (fieldCounter == 0) fieldCounter = it.int(2)
                    }
                }
            }
        } catch (e: Exception) {
            started.completeExceptionally(
                when {
                    e is SSLException -> e
                    !greeted && (e is EOFException || e is SocketException) -> HungUpSilently(e as IOException)
                    e is IOException -> e
                    else -> IOException(e)
                },
            )
        } finally {
            if (socket === tls) ready = false
            runCatching { tls.close() }
        }
    }

    private fun write(tls: SSLSocket, build: ProtoWriter.() -> Unit) {
        val data = ProtoWriter().apply(build).framed()
        synchronized(this) {
            tls.outputStream.write(data)
            tls.outputStream.flush()
        }
    }

    private suspend fun send(build: ProtoWriter.() -> Unit) = withContext(Dispatchers.IO) {
        val tls = socket?.takeIf { ready } ?: throw TvException.Unreachable()
        try {
            write(tls, build)
        } catch (e: IOException) {
            close()
            throw TvException.Unreachable(e)
        }
    }

    override suspend fun press(key: RemoteKey) {
        val code = key.digit?.let { 7 + it } ?: KEYS[key] ?: throw TvException.NotSupported("Android TV no tiene ese botón.")
        send { message(KEY_INJECT) { int(1, code); int(2, 3) } } // 3 = toque corto
    }

    override suspend fun type(text: String) = send {
        message(IME_BATCH) {
            int(1, imeCounter)
            int(2, fieldCounter)
            message(3) {
                int(1, 1)
                message(2) {
                    int(1, text.length)
                    int(2, text.length)
                    string(3, text)
                }
            }
        }
    }

    override suspend fun launch(app: TvApp) = send { message(APP_LINK) { string(1, LINKS.getValue(app)) } }

    override fun close() {
        ready = false
        val old = socket
        socket = null
        if (old != null) thread(isDaemon = true) { runCatching { old.close() } } // cerrar TLS toca la red
    }

    companion object {
        const val PORT = 6466
        fun supports(key: RemoteKey) = key.digit != null || key in KEYS
        private const val READ_TIMEOUT_MS = 20_000 // la tele manda un ping cada 5 s
        private const val FEATURES = 1 or 2 or 4 or 32 or 64 or 512 // ping, teclas, texto, encendido, volumen, apps

        private const val CONFIGURE = 1
        private const val SET_ACTIVE = 2
        private const val PING = 8
        private const val PONG = 9
        private const val KEY_INJECT = 10
        private const val IME_KEY = 20
        private const val IME_BATCH = 21
        private const val IME_SHOW = 22
        private const val START = 40
        private const val APP_LINK = 90

        /** Códigos KEYCODE_* de Android. */
        private val KEYS = mapOf(
            POWER to 26, VOL_UP to 24, VOL_DOWN to 25, MUTE to 164, CH_UP to 166, CH_DOWN to 167,
            UP to 19, DOWN to 20, LEFT to 21, RIGHT to 22, OK to 23, BACK to 4, HOME to 3, MENU to 82,
            INPUT to 178, INFO to 165, PLAY to 126, PAUSE to 127, STOP to 86, REWIND to 89, FORWARD to 90,
            TEXT_ENTER to 66, TEXT_BACKSPACE to 67,
        )
        private val LINKS = mapOf(
            TvApp.NETFLIX to "https://www.netflix.com/title",
            TvApp.YOUTUBE to "https://www.youtube.com",
            TvApp.PRIME to "https://app.primevideo.com",
            TvApp.DISNEY to "https://www.disneyplus.com",
        )
    }
}

/** Emparejamiento: la tele muestra 6 caracteres que prueban que ambos vieron los mismos certificados. */
class AndroidTvPairing(private val identity: Identity, private val host: String, private val port: Int = PORT) {
    private var socket: SSLSocket? = null

    /** Al terminar, la tele está mostrando el código. */
    suspend fun start() = talk { tls ->
        send(tls) { message(PAIRING_REQUEST) { string(1, "atvremote"); string(2, SamsungClient.APP_NAME) } }
        expect(tls, PAIRING_REQUEST_ACK)
        send(tls) { message(OPTIONS) { message(1) { int(1, HEX); int(2, 6) }; int(3, ROLE_INPUT) } }
        expect(tls, OPTIONS)
        send(tls) { message(CONFIGURATION) { message(1) { int(1, HEX); int(2, 6) }; int(2, ROLE_INPUT) } }
        expect(tls, CONFIGURATION_ACK)
    }

    /** Lanza [TvException.WrongCode] sin gastar el intento cuando el error se puede detectar aquí mismo. */
    suspend fun finish(code: String) {
        val tls = socket ?: throw TvException.Unreachable()
        val secret = secret(identity.certificate, tls.session.peerCertificates[0] as X509Certificate, code)
            ?: throw TvException.WrongCode()
        talk {
            send(it) { message(SECRET) { bytes(1, secret) } }
            expect(it, SECRET_ACK)
        }
        close()
    }

    private suspend fun talk(block: (SSLSocket) -> Unit) = withContext(Dispatchers.IO) {
        try {
            val tls = socket ?: openTls(identity, host, port, READ_TIMEOUT_MS).also { socket = it }
            block(tls)
        } catch (e: IOException) {
            close()
            throw TvException.Unreachable(e)
        } catch (e: TvException) {
            close()
            throw e
        }
    }

    private fun send(tls: SSLSocket, build: ProtoWriter.() -> Unit) {
        tls.outputStream.write(ProtoWriter().int(1, 2).int(2, STATUS_OK).apply(build).framed())
        tls.outputStream.flush()
    }

    private fun expect(tls: SSLSocket, field: Int) {
        val msg = ProtoMessage.readFramed(tls.inputStream)
        val status = msg.int(2)
        if (status == STATUS_BAD_SECRET) throw TvException.WrongCode()
        if (status != STATUS_OK || field !in msg) throw TvException.Denied("La tele canceló el emparejamiento. Intenta de nuevo.")
    }

    fun close() {
        val old = socket ?: return
        socket = null
        thread(isDaemon = true) { runCatching { old.close() } }
    }

    companion object {
        const val PORT = 6467
        private const val READ_TIMEOUT_MS = 15_000
        private const val STATUS_OK = 200
        private const val STATUS_BAD_SECRET = 402
        private const val HEX = 3
        private const val ROLE_INPUT = 1
        private const val PAIRING_REQUEST = 10
        private const val PAIRING_REQUEST_ACK = 11
        private const val OPTIONS = 20
        private const val CONFIGURATION = 30
        private const val CONFIGURATION_ACK = 31
        private const val SECRET = 40
        private const val SECRET_ACK = 41

        /** Los primeros 2 caracteres del código comprueban a los otros 4; null si no cuadran. */
        internal fun secret(client: X509Certificate, server: X509Certificate, code: String): ByteArray? {
            val bytes = code.trim().takeIf { it.length == 6 }?.chunked(2)?.map { it.toIntOrNull(16) ?: return null } ?: return null
            val hash = MessageDigest.getInstance("SHA-256").run {
                for (cert in listOf(client, server)) {
                    val key = cert.publicKey as RSAPublicKey
                    update(key.modulus.unsigned())
                    update(key.publicExponent.unsigned())
                }
                update(bytes[1].toByte())
                update(bytes[2].toByte())
                digest()
            }
            return hash.takeIf { (it[0].toInt() and 0xFF) == bytes[0] }
        }

        private fun BigInteger.unsigned() = toByteArray().let { if (it[0] == 0.toByte()) it.copyOfRange(1, it.size) else it }
    }
}
