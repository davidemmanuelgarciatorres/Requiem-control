package booths

import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.net.URLEncoder
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.buffer
import kotlinx.coroutines.flow.channelFlow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.encodeToJsonElement
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put

class ApiException(val status: Int, message: String) : IOException(message) {
    val unpaired get() = status == 401
}

/** Cliente de la API de BOOTHS. Sin dependencias de red externas: vale en Android y en escritorio. */
class BoothsClient(val base: String, private val token: String?) {
    private fun open(method: String, path: String, read: Int = 60_000): HttpURLConnection =
        (URI("$base/api$path").toURL().openConnection() as HttpURLConnection).apply {
            connectTimeout = 8_000
            readTimeout = read
            instanceFollowRedirects = false // el token no debe acabar en otro sitio
            // PATCH no existe en HttpURLConnection de escritorio; el servidor acepta esta cabecera equivalente.
            if (method == "PATCH") { requestMethod = "POST"; setRequestProperty("X-HTTP-Method-Override", "PATCH") } else requestMethod = method
            token?.let { setRequestProperty("Authorization", "Bearer $it") }
        }

    private fun HttpURLConnection.check() {
        val code = responseCode
        if (code in 200..299) return
        val body = errorStream?.use { it.readBytes().decodeToString() }.orEmpty()
        val detail = runCatching { boothsJson.parseToJsonElement(body).jsonObject["detail"]?.jsonPrimitive?.contentOrNull }.getOrNull()
        throw ApiException(code, detail ?: "El servidor respondió con un error ($code).")
    }

    private suspend fun raw(method: String, path: String, type: String? = null, body: ByteArray? = null): ByteArray = withContext(Dispatchers.IO) {
        val c = try { open(method, path) } catch (e: IllegalArgumentException) { throw ApiException(0, "La dirección del servidor no es válida.") }
        try {
            if (body != null || method != "GET") {
                c.doOutput = true
                c.setRequestProperty("Content-Type", type ?: "application/json")
                c.outputStream.use { it.write(body ?: ByteArray(0)) }
            }
            c.check()
            c.inputStream.use { it.readBytes() }
        } catch (e: ApiException) { throw e } catch (e: IOException) { throw ApiException(0, Address.unreachable(base)) } finally { c.disconnect() }
    }

    private suspend inline fun <reified T> get(path: String): T = boothsJson.decodeFromString(raw("GET", path).decodeToString())
    private suspend inline fun <reified T> send(method: String, path: String, body: JsonObject = JsonObject(emptyMap())): T =
        boothsJson.decodeFromString(raw(method, path, body = body.toString().encodeToByteArray()).decodeToString())

    suspend fun pair(code: String, name: String, timezone: String): Paired = send("POST", "/pair", buildJsonObject { put("code", code); put("name", name); put("timezone", timezone) })
    suspend fun me(): Me = get("/me")
    suspend fun unpair(session: String) { raw("DELETE", "/sessions/$session") }

    suspend fun chat(text: String, conversation: String?, images: List<String>, capabilities: List<String>, key: String = UUID.randomUUID().toString(), voice: Boolean = false, locked: Boolean = false): Run =
        send("POST", "/chat", boothsJson.encodeToJsonElement(ChatRequest(text, conversation, images, capabilities, key, voice, locked)).jsonObject)
    suspend fun run(id: String): Run = get("/runs/$id")
    suspend fun cancel(id: String): Run = send("POST", "/runs/$id/cancel")
    suspend fun decide(action: String, approve: Boolean): Run = send("POST", "/actions/$action/decision", buildJsonObject { put("approve", approve) })
    suspend fun deviceResult(action: String, ok: Boolean, detail: String): Run =
        send("POST", "/actions/$action/result", buildJsonObject { put("ok", ok); put("detail", detail.take(8000)) })

    suspend fun conversations(): List<Conversation> = get("/conversations")
    suspend fun conversation(id: String): ConversationDetail = get("/conversations/$id")
    suspend fun deleteConversation(id: String) { raw("DELETE", "/conversations/$id") }

    private suspend fun upload(path: String, name: String, type: String, bytes: ByteArray, answer: String): String {
        val boundary = "booths-${UUID.randomUUID()}"
        val head = "--$boundary\r\nContent-Disposition: form-data; name=\"file\"; filename=\"$name\"\r\nContent-Type: $type\r\n\r\n"
        val r = raw("POST", path, "multipart/form-data; boundary=$boundary", head.encodeToByteArray() + bytes + "\r\n--$boundary--\r\n".encodeToByteArray())
        return boothsJson.parseToJsonElement(r.decodeToString()).jsonObject.getValue(answer).jsonPrimitive.content
    }
    suspend fun uploadImage(jpeg: ByteArray): String = upload("/images", "foto.jpg", "image/jpeg", jpeg, "image")
    suspend fun transcribe(wav: ByteArray): String = upload("/voice", "orden.wav", "audio/wav", wav, "text")
    suspend fun image(name: String): ByteArray = raw("GET", "/images/" + URLEncoder.encode(name, "UTF-8"))

    suspend fun missions(): Missions = get("/missions")
    suspend fun projects(): List<Project> = get("/projects")
    suspend fun project(id: String): Project = get("/projects/$id")
    suspend fun createProject(title: String, goal: String): Project = send("POST", "/projects", buildJsonObject { put("title", title); put("goal", goal) })
    suspend fun createTask(project: String, title: String): Task = send("POST", "/tasks", buildJsonObject { put("project_id", project); put("title", title) })
    suspend fun setTask(id: String, status: String): Task = send("PATCH", "/tasks/$id", buildJsonObject { put("status", status) })
    suspend fun memories(): List<Memory> = get("/memories")
    suspend fun createMemory(subject: String, content: String): Memory = send("POST", "/memories", buildJsonObject { put("subject", subject); put("content", content) })
    suspend fun approveMemory(id: String): Memory = send("PATCH", "/memories/$id", buildJsonObject { put("status", "activa") })
    suspend fun deleteMemory(id: String) { raw("DELETE", "/memories/$id") }
    suspend fun agenda(): Agenda = get("/agenda")
    suspend fun deleteReminder(id: String) { raw("DELETE", "/reminders/$id") }
    suspend fun status(): Status = get("/status")
    suspend fun notifications(after: Long): List<Notice> = get<List<Notice>>("/notifications?after=$after&unread=false").sortedBy { it.id }
    suspend fun costs(): Costs = get("/costs")
    suspend fun diagnostics(): List<Diagnosis> = send("POST", "/diagnostics")
    suspend fun settings(): Settings = get("/settings")
    suspend fun changeSettings(changes: Map<String, JsonPrimitive>): Settings = send("PATCH", "/settings", JsonObject(changes))
    suspend fun saveSecret(name: String, value: String) { raw("PUT", "/secrets/$name", body = buildJsonObject { put("value", value) }.toString().encodeToByteArray()) }

    /** BOOTHS lee el texto con su voz: PCM de 24 kHz, mono y 16 bits, en trozos de 100 ms según llega. */
    fun speech(text: String): Flow<ByteArray> = channelFlow {
        val c = open("POST", "/speech", read = 25_000)
        val reader = launch(Dispatchers.IO) {
            c.doOutput = true
            c.setRequestProperty("Content-Type", "application/json")
            c.outputStream.use { it.write(buildJsonObject { put("text", text) }.toString().encodeToByteArray()) }
            c.check()
            c.inputStream.use { s ->
                while (true) {
                    val b = ByteArray(4800); var n = 0
                    while (n < b.size) { val r = s.read(b, n, b.size - n); if (r < 0) break; n += r }
                    if (n > 1) send(b.copyOf(n / 2 * 2))
                    if (n < b.size) break
                }
            }
            close()
        }
        awaitClose { c.disconnect(); reader.cancel() }
    }.buffer(Channel.UNLIMITED).flowOn(Dispatchers.IO)

    /** Entra en una plática en vivo. Hay que cerrarla al salir. */
    fun talk(locked: Boolean) = Talk(base, token, locked)

    /** Sigue una tarea hasta que acaba. Si se corta la red, reconecta y vuelve a empezar por una foto completa del estado. */
    fun events(run: String): Flow<RunEvent> = flow {
        var wait = 500L
        while (true) {
            var finished = false
            try {
                connection(run).collect { e ->
                    wait = 500
                    emit(e)
                    if (e is RunEvent.Done || e is RunEvent.Snapshot && !e.run.active) finished = true
                }
            } catch (e: ApiException) { throw e } catch (_: IOException) { /* se reintenta abajo */ }
            if (finished) return@flow
            delay(wait)
            wait = (wait * 2).coerceAtMost(10_000)
        }
    }

    private fun connection(run: String): Flow<RunEvent> = channelFlow {
        val c = open("GET", "/runs/$run/events", read = 45_000) // hay un latido cada 15 s
        val reader = launch(Dispatchers.IO) {
            c.check()
            val parser = SseParser()
            c.inputStream.bufferedReader().use { r -> while (true) { val line = r.readLine() ?: break; parser.line(line)?.let { send(RunEvent.parse(it)) } } }
            close()
        }
        awaitClose { c.disconnect(); reader.cancel() }
    }.flowOn(Dispatchers.IO)
}
