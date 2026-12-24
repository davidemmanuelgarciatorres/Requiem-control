package com.requiem.tvremote.ir

import com.requiem.tvremote.core.RemoteKey
import org.json.JSONObject

/** Los códigos de un control remoto concreto. [popularity]: cuántos controles capturados lo usan. */
data class IrSet(val brand: String, val index: Int, val popularity: Int, val codes: Map<RemoteKey, String>) {
    val id: String get() = "$brand#$index"
}

class IrDatabase(json: String) {
    private val byBrand: Map<String, List<IrSet>>

    init {
        val root = JSONObject(json)
        byBrand = root.keys().asSequence().associateWith { brand ->
            val sets = root.getJSONArray(brand)
            List(sets.length()) { i ->
                val set = sets.getJSONObject(i)
                val keys = set.getJSONObject("k")
                IrSet(brand, i, set.getInt("c"), keys.keys().asSequence().associate { RemoteKey.valueOf(it) to keys.getString(it) })
            }
        }
    }

    val brands: List<String> = byBrand.keys.sortedBy { it.lowercase() }

    fun candidates(brand: String): List<IrSet> = byBrand[brand].orEmpty()

    /** Para cuando no se sabe la marca: todos los juegos, los más usados primero. */
    fun allCandidates(): List<IrSet> = byBrand.values.flatten()
        .groupBy { it.codes[RemoteKey.POWER] to it.codes[RemoteKey.VOL_UP] }
        .map { (_, same) -> same.maxBy { it.codes.size } to same.sumOf { it.popularity } }
        .sortedByDescending { it.second }
        .map { it.first }

    companion object {
        /** Marcas que más se ven en México y Latinoamérica: van arriba de la lista. */
        val COMMON = listOf("Samsung", "LG", "Hisense", "TCL", "Sony", "Philips", "Panasonic", "Sharp", "Roku TV")
    }
}

/**
 * Prueba guiada: primero se busca un código que prenda/apague la tele y luego se confirma el volumen,
 * porque hay controles distintos que comparten el código de encendido.
 */
class IrFinder(candidates: List<IrSet>) {
    private val groups: List<List<IrSet>> =
        candidates.groupBy { it.codes[RemoteKey.POWER] }.values.toList()
    private var group = 0
    private var variant = 0

    enum class Step { POWER, VOLUME, FOUND, EXHAUSTED }

    var step = if (groups.isEmpty()) Step.EXHAUSTED else Step.POWER
        private set

    val total: Int get() = groups.size
    val position: Int get() = group + 1
    val current: IrSet? get() = groups.getOrNull(group)?.getOrNull(variant)
    val testKey: RemoteKey
        get() = if (step == Step.VOLUME) volumeKey(current) else RemoteKey.POWER

    private fun volumeKey(set: IrSet?) = if (set?.codes?.containsKey(RemoteKey.VOL_UP) == true) RemoteKey.VOL_UP else RemoteKey.MUTE

    fun yes() {
        step = when (step) {
            Step.POWER -> if (groups[group].size > 1) Step.VOLUME else Step.FOUND
            Step.VOLUME -> Step.FOUND
            else -> step
        }
    }

    fun no() {
        when (step) {
            Step.POWER -> if (group + 1 < groups.size) group++ else step = Step.EXHAUSTED
            // Si ninguna variante mueve el volumen, nos quedamos con la más común: al menos prende y apaga.
            Step.VOLUME -> if (variant + 1 < groups[group].size) variant++ else {
                variant = 0
                step = Step.FOUND
            }
            else -> Unit
        }
    }

    /** En la búsqueda automática la persona reacciona tarde: se regresa un par de códigos. */
    fun rewind(steps: Int) {
        group = (group - steps).coerceAtLeast(0)
        variant = 0
        if (groups.isNotEmpty()) step = Step.POWER
    }
}
