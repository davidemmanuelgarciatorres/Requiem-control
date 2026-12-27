package booths

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

sealed interface RunEvent {
    data class Snapshot(val run: Run, val text: String) : RunEvent
    data class Text(val delta: String) : RunEvent
    data object Reset : RunEvent
    data class Progress(val text: String) : RunEvent
    data class ActionChanged(val action: Action) : RunEvent
    data class StatusChanged(val status: String) : RunEvent
    data class Done(val run: Run) : RunEvent
    /** Latido, o un tipo que esta versión de la app aún no conoce. */
    data object Ignored : RunEvent

    companion object {
        fun parse(json: String): RunEvent {
            val o = boothsJson.parseToJsonElement(json).jsonObject
            fun text(key: String) = o[key]?.jsonPrimitive?.contentOrNull.orEmpty()
            fun run() = boothsJson.decodeFromJsonElement<Run>(o.getValue("run"))
            return when (text("type")) {
                "snapshot" -> Snapshot(run(), text("text"))
                "text" -> Text(text("delta"))
                "reset" -> Reset
                "progress", "notice" -> Progress(text("text"))
                "action" -> ActionChanged(boothsJson.decodeFromJsonElement(o.getValue("action")))
                "status" -> StatusChanged(text("status"))
                "done" -> Done(run())
                else -> Ignored
            }
        }
    }
}

/** Une las líneas de un flujo SSE; devuelve el contenido cuando un evento está completo. */
class SseParser {
    private val data = StringBuilder()
    fun line(line: String): String? {
        if (line.isEmpty()) return data.toString().also { data.clear() }.ifEmpty { null }
        if (line.startsWith("data:")) {
            if (data.isNotEmpty()) data.append('\n')
            data.append(line.substring(5).removePrefix(" "))
        }
        return null
    }
}

/** Una tarea en curso vista desde el cliente. Función pura: mismo estado y evento, mismo resultado. */
data class LiveRun(val run: Run, val text: String = "", val progress: String? = null) {
    fun apply(e: RunEvent): LiveRun = when (e) {
        is RunEvent.Snapshot -> LiveRun(e.run, e.text)
        is RunEvent.Text -> copy(text = text + e.delta, progress = null)
        RunEvent.Reset -> copy(text = "")
        is RunEvent.Progress -> copy(progress = e.text)
        is RunEvent.ActionChanged -> {
            val known = run.actions.any { it.id == e.action.id }
            copy(run = run.copy(actions = if (known) run.actions.map { if (it.id == e.action.id) e.action else it } else run.actions + e.action))
        }
        is RunEvent.StatusChanged -> copy(run = run.copy(status = e.status))
        is RunEvent.Done -> copy(run = e.run, progress = null)
        RunEvent.Ignored -> this
    }
}

private val toolNames = mapOf(
    "calculate" to "Calcular", "weather" to "Ver el tiempo", "daily_briefing" to "Revisar el día", "memory_save" to "Guardar recuerdo", "memory_search" to "Buscar en memoria",
    "chat_search" to "Buscar en lo que hablamos", "memory_suggestions" to "Proponer recuerdos",
    "memory_update" to "Corregir recuerdo", "memory_delete" to "Borrar recuerdo", "calendar_add" to "Añadir evento", "calendar_list" to "Ver agenda",
    "calendar_delete" to "Borrar evento", "reminder_add" to "Crear recordatorio", "reminder_list" to "Ver recordatorios",
    "reminder_cancel" to "Cancelar recordatorio", "project_create" to "Crear proyecto", "project_list" to "Ver proyectos",
    "project_report" to "Informe de proyecto", "project_schedule" to "Calcular calendario", "project_status" to "Cambiar proyecto",
    "project_delete" to "Borrar proyecto", "task_create" to "Crear tarea", "task_update" to "Actualizar tarea", "task_list" to "Ver tareas",
    "task_delete" to "Borrar tarea", "knowledge_search" to "Buscar en biblioteca", "document_list" to "Ver documentos",
    "document_read" to "Leer documento", "note_create" to "Crear nota", "document_link" to "Relacionar documentos",
    "document_delete" to "Borrar documento", "research_search" to "Buscar fuentes", "research_open" to "Abrir investigación",
    "web_read" to "Leer página", "research_report" to "Guardar informe", "file_list" to "Ver archivos", "file_read" to "Leer archivo",
    "file_write" to "Escribir archivo", "file_delete" to "Borrar archivo", "job_schedule" to "Programar trabajo", "device_alarm" to "Poner alarma",
    "device_timer" to "Temporizador", "device_calendar" to "Evento en el teléfono", "device_map" to "Mapa", "device_open_url" to "Abrir enlace",
    "device_open_app" to "Abrir app", "device_media_play" to "Poner música",
    "device_media_control" to "Controlar la música", "device_screen" to "Usar una app", "device_screen_confirm" to "Pulsar un botón con consecuencias",
    "device_share" to "Compartir", "device_notify" to "Notificación",
)
fun toolName(tool: String) = toolNames[tool] ?: tool

private val statusNames = mapOf(
    "pendiente" to "espera tu permiso", "dispositivo" to "en el dispositivo", "aprobada" to "en cola", "ejecutando" to "en marcha", "hecha" to "hecho",
    "fallida" to "falló", "rechazada" to "rechazado", "caducada" to "caducó", "cancelada" to "cancelado", "interrumpida" to "interrumpido",
)
fun actionStatus(status: String) = statusNames[status] ?: status

/** Lo que se va a hacer, legible, para que nadie autorice a ciegas. */
fun describe(input: JsonObject): List<Pair<String, String>> = input.entries.mapNotNull { (k, v) ->
    val text = runCatching { v.jsonPrimitive.contentOrNull }.getOrElse { v.toString() }
    if (k == "id" || text.isNullOrEmpty() || text == "[]") null else k.replace('_', ' ') to text
}
