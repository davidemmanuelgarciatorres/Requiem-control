package com.requiem.tvremote

import org.json.JSONObject

/** Datos generados por bibliotecas independientes (ver tools/build_test_fixtures.py). */
object Reference {
    val json: JSONObject by lazy {
        JSONObject(Reference::class.java.classLoader!!.getResource("reference.json")!!.readText())
    }

    fun atv(name: String): ByteArray = hex(json.getJSONObject("atv").getString(name))
    fun hex(text: String) = ByteArray(text.length / 2) { text.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
}

suspend fun eventually(what: String, timeoutMs: Long = 8_000, check: () -> Boolean) {
    val end = System.currentTimeMillis() + timeoutMs
    while (!check()) {
        if (System.currentTimeMillis() > end) throw AssertionError("No pasó a tiempo: $what")
        kotlinx.coroutines.delay(20)
    }
}
