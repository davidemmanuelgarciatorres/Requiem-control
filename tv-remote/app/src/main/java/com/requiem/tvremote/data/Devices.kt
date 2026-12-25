package com.requiem.tvremote.data

import android.content.Context
import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.TvKind
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

/**
 * Una tele guardada. [token] es la clave que ella misma nos dio; en Android TV, "ok" si ya se emparejó.
 * [uid] la identifica aunque el módem le cambie la dirección; null si todavía no se conoce.
 */
data class TvDevice(
    val kind: TvKind,
    val name: String,
    val host: String = "",
    val token: String? = null,
    val macs: List<String> = emptyList(),
    val irCodes: Map<RemoteKey, String> = emptyMap(),
    val id: String = UUID.randomUUID().toString(),
    val uid: String? = null,
) {
    fun toJson(): JSONObject = JSONObject()
        .put("id", id).put("kind", kind.name).put("name", name).put("host", host)
        .put("token", token).put("uid", uid).put("macs", JSONArray(macs))
        .put("ir", JSONObject().also { o -> irCodes.forEach { (k, v) -> o.put(k.name, v) } })

    companion object {
        fun fromJson(o: JSONObject): TvDevice {
            val macs = o.getJSONArray("macs")
            val ir = o.getJSONObject("ir")
            return TvDevice(
                kind = TvKind.valueOf(o.getString("kind")),
                name = o.getString("name"),
                host = o.getString("host"),
                token = if (o.isNull("token")) null else o.getString("token"),
                macs = List(macs.length()) { macs.getString(it) },
                irCodes = ir.keys().asSequence().associate { RemoteKey.valueOf(it) to ir.getString(it) },
                id = o.getString("id"),
                uid = if (o.isNull("uid")) null else o.getString("uid"), // la versión 1.0 no lo guardaba
            )
        }
    }
}

/** Teles guardadas, en el almacenamiento privado de la app. */
class DeviceStore(context: Context) {
    private val prefs = context.getSharedPreferences("teles", Context.MODE_PRIVATE)

    fun load(): List<TvDevice> {
        val array = runCatching { JSONArray(prefs.getString("lista", "[]")) }.getOrNull() ?: return emptyList()
        // Si una entrada se dañó, se pierde esa y no todas.
        return (0 until array.length()).mapNotNull { i -> runCatching { TvDevice.fromJson(array.getJSONObject(i)) }.getOrNull() }
    }

    fun save(devices: List<TvDevice>) {
        prefs.edit().putString("lista", JSONArray(devices.map { it.toJson() }).toString()).apply()
    }

    var lastId: String?
        get() = prefs.getString("ultima", null)
        set(value) = prefs.edit().putString("ultima", value).apply()
}
