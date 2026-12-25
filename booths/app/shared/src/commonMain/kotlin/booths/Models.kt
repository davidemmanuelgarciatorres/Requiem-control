package booths

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

/** El servidor puede añadir campos sin romper apps ya instaladas. */
val boothsJson = Json { ignoreUnknownKeys = true; coerceInputValues = true; encodeDefaults = true; explicitNulls = false }

@Serializable data class Paired(val id: String, val name: String, val token: String = "")
@Serializable data class Me(val id: String, val name: String, val version: String)

@Serializable data class Meta(
    val images: List<String> = emptyList(), val provider: String? = null, val model: String? = null, val cost: Double = 0.0,
    val tools: List<String> = emptyList(), val error: Boolean = false, val notices: List<String> = emptyList(),
)
@Serializable data class Message(val id: Long = 0, val role: String, val text: String, val meta: Meta = Meta())
@Serializable data class Conversation(val id: String, val title: String, @SerialName("updated_at") val updatedAt: String = "")
@Serializable data class ConversationDetail(
    val id: String, val title: String, val messages: List<Message> = emptyList(), @SerialName("active_run") val activeRun: String? = null,
)

@Serializable data class Action(
    val id: String, @SerialName("run_id") val runId: String, val tool: String, val status: String, val risk: String = "",
    val reason: String? = null, val input: JsonObject = JsonObject(emptyMap()), val result: JsonElement? = null,
    val device: String? = null, @SerialName("run_title") val runTitle: String? = null,
) {
    val needsApproval get() = status == "pendiente"
    val destructive get() = risk == "destructiva"
    val failed get() = status in setOf("fallida", "caducada", "interrumpida")

    /** Solo el dispositivo que lo pidió ejecuta una acción local. */
    fun isFor(session: String?) = status == "dispositivo" && (device == null || device == session)
}

@Serializable data class Run(
    val id: String, @SerialName("conversation_id") val conversationId: String? = null, val title: String = "", val status: String,
    val error: String? = null, val cost: Double = 0.0, val actions: List<Action> = emptyList(), val message: Message? = null,
) {
    val active get() = status == "en_marcha" || status == "esperando"
}

@Serializable data class ChatRequest(
    val text: String, @SerialName("conversation_id") val conversationId: String? = null, val images: List<String> = emptyList(),
    val capabilities: List<String> = emptyList(), @SerialName("client_key") val clientKey: String, val voice: Boolean = false, val locked: Boolean = false,
)

@Serializable data class Status(
    val provider: String, val limited: Boolean, val active: Int = 0, val approvals: Int = 0,
    @SerialName("last_notification") val lastNotification: Long = 0, @SerialName("spent_today") val spentToday: Double = 0.0,
    @SerialName("daily_budget") val dailyBudget: Double = 0.0, @SerialName("pending_memories") val pendingMemories: Int = 0,
)
@Serializable data class Notice(val id: Long, val kind: String = "", val title: String, val body: String = "", val ref: String? = null, @SerialName("created_at") val createdAt: String = "")

@Serializable data class Job(val id: String, val title: String, @SerialName("next_run") val nextRun: String? = null, @SerialName("max_cost") val maxCost: Double = 0.0)
@Serializable data class Missions(val active: List<Run> = emptyList(), val recent: List<Run> = emptyList(), val approvals: List<Action> = emptyList(), val jobs: List<Job> = emptyList())

@Serializable data class Project(
    val id: String, val title: String, val goal: String = "", val status: String, val total: Int = 0, val done: Int = 0, val progress: Int = 0,
    val tasks: List<Task> = emptyList(),
)
@Serializable data class Task(
    val id: String, val title: String, val notes: String = "", val status: String, val priority: Int = 2, val due: String? = null,
    @SerialName("parent_id") val parentId: String? = null, @SerialName("waiting_for") val waitingFor: List<String> = emptyList(), val overdue: Boolean = false,
)

@Serializable data class Memory(val id: String, val kind: String, val subject: String, val content: String, val status: String, val conflicts: List<String> = emptyList())

@Serializable data class Event(val id: String, val title: String, @SerialName("starts_at") val startsAt: String, val location: String = "")
@Serializable data class Reminder(val id: String, val text: String, @SerialName("due_at") val dueAt: String, val repeat: String? = null, val status: String = "activo")
@Serializable data class Agenda(val events: List<Event> = emptyList(), val reminders: List<Reminder> = emptyList())

@Serializable data class Spend(val requests: Int = 0, @SerialName("input_tokens") val inputTokens: Long = 0, @SerialName("output_tokens") val outputTokens: Long = 0, val cost: Double = 0.0)
@Serializable data class Budget(val daily: Double = 0.0, val monthly: Double = 0.0, val run: Double = 0.0)
@Serializable data class Costs(val day: Spend = Spend(), val month: Spend = Spend(), val budget: Budget = Budget(), @SerialName("prices_date") val pricesDate: String = "")
@Serializable data class Diagnosis(val name: String, val level: String, val detail: String = "")

@Serializable data class Settings(
    @SerialName("user_name") val userName: String = "", val timezone: String = "UTC", val humor: String = "normal", val mode: String = "economico",
    val profile: String = "", val voice: String = "Algenib", @SerialName("talk_level") val talkLevel: String = "justo",
    @SerialName("daily_budget") val dailyBudget: Double = 0.0, @SerialName("monthly_budget") val monthlyBudget: Double = 0.0,
    @SerialName("run_budget") val runBudget: Double = 0.0, val secrets: List<String> = emptyList(),
)
