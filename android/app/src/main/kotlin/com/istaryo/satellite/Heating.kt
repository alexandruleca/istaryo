package com.istaryo.satellite

import kotlin.math.roundToInt

/** A thermostat in the person's Google home. Temperatures are in hundredths of a degree Celsius, as Google's library has them. */
internal data class Heater(
    val id: String,
    override val name: String,
    override val room: String?,
    val mode: Mode,
    /** What it heats to, or cools to while it cools. */
    val target: Int?,
    /** What it measures. */
    val now: Int? = null,
    val least: Int = HeatOrder.LEAST,
    val most: Int = HeatOrder.MOST,
    /** Whether it can be turned on and off. */
    val switches: Boolean = true,
    /** The unit it shows. */
    val fahrenheit: Boolean = false,
) : Placed {
    enum class Mode { HEATS, COOLS, OFF, OTHER }

    /** Many homes call each of them "Thermostat". */
    override val called get() = if (room != null && HeatOrder.bare(name).isEmpty()) "$room ${name.lowercase()}" else name

    fun number(hundredths: Int, inFahrenheit: Boolean = fahrenheit): String {
        val value = (if (inFahrenheit) hundredths * 9 / 500.0 + 32 else hundredths / 100.0).let { (it * 10).roundToInt() / 10.0 }
        return if (value % 1 == 0.0) value.toInt().toString() else value.toString()
    }

    fun degrees(hundredths: Int, inFahrenheit: Boolean = fahrenheit) = "${number(hundredths, inFahrenheit)} degrees${if (inFahrenheit) " Fahrenheit" else ""}"
}

/** What one thermostat is told: a temperature, and [on] to turn it on or off first. */
internal data class Warmth(val heater: Heater, val to: Int? = null, val on: Boolean? = null, private val fahrenheit: Boolean = heater.fahrenheit) {
    fun said() = when {
        to == null -> if (on == false) "off" else "on"
        on == true -> "on and set to ${heater.degrees(to, fahrenheit)}"
        else -> "set to ${heater.degrees(to, fahrenheit)}"
    }
}

/** One spoken command about the heating, or a question what a thermostat measures (ADR 0652). Taken only in the form of
 * one, by the rules of [LightOrder]: with a word for the heating, or with a temperature that says its degrees. */
internal class HeatOrder private constructor(
    private val wish: Wish,
    private val target: List<String>,
    /** The words may be about something else: when they name nothing, Chat gets them. */
    private val guess: Boolean = false,
) : HomeOrder {
    private sealed interface Wish {
        /** In the unit the person named, or in the thermostat's own. */
        data class To(val degrees: Double, val fahrenheit: Boolean?) : Wish
        data class By(val degrees: Double, val fahrenheit: Boolean?) : Wish
        data object On : Wish
        data object Off : Wish
        data object Read : Wish
        /** "Set the heating", without a temperature. */
        data object Open : Wish
    }

    private val every = target.any { it in EVERY }
    private val about = about(target)
    override val sure get() = !question && (about || !guess)
    val question get() = wish == Wish.Read

    override fun with(text: String): HeatOrder? {
        val words = words(text)
        if (wish == Wish.Open) {
            val value = words.dropWhile { it in ABOUT_IT }
            when (value) {
                listOf("on") -> return HeatOrder(Wish.On, target)
                listOf("off") -> return HeatOrder(Wish.Off, target)
            }
            temperature(value)?.takeIf { it.before.isEmpty() }?.let { return HeatOrder(Wish.To(it.degrees, it.fahrenheit), target) }
        }
        // "The bedroom one".
        val name = if (words.size > 1 && words.last() in setOf("one", "ones")) words.dropLast(1) else words
        return if (name.isEmpty()) null else HeatOrder(wish, target + name, guess = true)
    }

    override fun plan(home: HomeLights, then: (Result<LightPlan?>) -> Unit) = home.heaters { then(it.map(::plan)) }

    /** What to do with these [heaters]; null when the words name none of them and do not speak of the heating. */
    fun plan(heaters: List<Heater>): LightPlan? {
        val lost = !question && !guess && about
        if (heaters.isEmpty()) return if (lost) LightPlan.Say("Google Home shared no thermostat with Ranyar.") else null
        val words = LightOrder.key(target) - KIND
        if (wish == Wish.Open && !about && words.isEmpty()) return null
        val (named, together) = named(heaters, words)
        if (words.isNotEmpty() && named.isEmpty()) return if (lost) LightPlan.Say("I found no thermostat or room called ${words.joinToString(" ")}.") else null
        val meant = named.ifEmpty { heaters }
        if (wish is Wish.To && meant.none { wish.of(it) in LEAST..MOST }) return LightPlan.Say(range(wish.fahrenheit ?: meant.first().fahrenheit))
        if (meant.size > 1 && !every && !together) return LightPlan.Ask(if (named.isEmpty()) "Which room? Say its name, or say all of them."
            else "I found ${LightPlan.names(named)}. Say which one.")
        if (question) return LightPlan.Say(meant.joinToString(" ", transform = ::measured))
        if (wish == Wish.Open) return LightPlan.Ask("${LightPlan.names(meant)}: what temperature?")
        val told = meant.map(::tell)
        val changes = told.filterIsInstance<Warmth>()
        val left = told.filterIsInstance<String>().joinToString(" ")
        return if (changes.isEmpty()) LightPlan.Say(left) else LightPlan.Heat(changes, left)
    }

    /** The thermostat of that name, then those of that room, then the ones that all the words fit; and whether they belong together. */
    private fun named(heaters: List<Heater>, words: Set<String>): Pair<List<Heater>, Boolean> {
        if (words.isEmpty()) return (if (every) emptyList() else heaters.filter { LightOrder.key(it.name) == LightOrder.key(target) }) to false
        heaters.filter { bare(it.name) == words }.ifEmpty { null }?.let { return it to false }
        heaters.filter { bare(it.room.orEmpty()) == words }.ifEmpty { null }?.let { return it to true }
        return heaters.filter { (bare(it.name) + bare(it.room.orEmpty())).containsAll(words) } to false
    }

    /** What to tell [heater], or why it stays as it is. A thermostat that cools is never made to heat. */
    private fun tell(heater: Heater): Any {
        val name = heater.called
        val set = heater.target?.let { " to ${heater.degrees(it)}" }.orEmpty()
        val off = heater.mode == Heater.Mode.OFF
        return when {
            heater.mode == Heater.Mode.COOLS -> "$name is set to cooling${heater.target?.let { ", at ${heater.degrees(it)}" }.orEmpty()}, so I have not changed it."
            heater.mode == Heater.Mode.OTHER -> "$name is not set to heating, so I have not changed it."
            wish == Wish.Off && off -> "$name is already off."
            wish == Wish.On && !off -> if (set.isEmpty()) "$name is already on." else "$name is already on, set$set."
            (off || wish == Wish.Off) && !heater.switches -> "$name cannot be turned on or off from here, so I have not changed it."
            wish == Wish.Off -> Warmth(heater, on = false)
            wish == Wish.On -> Warmth(heater, on = true)
            wish is Wish.By && off -> "$name is off. Say a temperature to turn it on."
            wish is Wish.By && heater.target == null -> "$name does not say what it is set to. Say a temperature."
            else -> {
                val unit = (wish as? Wish.To)?.fahrenheit ?: (wish as? Wish.By)?.fahrenheit ?: heater.fahrenheit
                val to = wish.of(heater)
                val least = maxOf(LEAST, heater.least)
                val most = minOf(MOST, heater.most)
                if (to in least..most) Warmth(heater, to, if (off) true else null, unit)
                else "$name${if (set.isEmpty()) "" else " is set$set and"} takes ${heater.number(least, unit)} to ${heater.degrees(most, unit)}, so I have not changed it."
            }
        }
    }

    /** The temperature this asks of [heater], in hundredths of a degree Celsius. */
    private fun Wish.of(heater: Heater): Int = when (this) {
        is Wish.To -> (if (fahrenheit ?: heater.fahrenheit) (degrees - 32) * 500 / 9 else degrees * 100).roundToInt()
        is Wish.By -> (heater.target ?: 0) + (degrees * if (fahrenheit ?: heater.fahrenheit) 500 / 9.0 else 100.0).roundToInt()
        else -> error("$this is no temperature")
    }

    private fun measured(heater: Heater): String {
        val now = heater.now?.let { "${heater.called} measures ${heater.degrees(it)}" } ?: "${heater.called} does not say how warm it is"
        val set = heater.target?.let { heater.degrees(it) }
        return when {
            heater.mode == Heater.Mode.OFF -> "$now and is off."
            set == null || heater.mode == Heater.Mode.OTHER -> "$now."
            heater.mode == Heater.Mode.COOLS -> "$now and cools to $set."
            else -> "$now and is set to $set."
        }
    }

    /** A temperature at the end of [before]. [units]: the words say "degrees" or name the unit. */
    private class Said(val before: List<String>, val degrees: Double, val fahrenheit: Boolean?, val units: Boolean)

    companion object {
        /** What Echo sets, in hundredths of a degree Celsius. */
        const val LEAST = 500
        const val MOST = 3000

        private val HEAT = setOf("heating", "heat", "heater", "heaters", "thermostat", "thermostats", "temperature", "radiator", "radiators")
        private val EVERY = setOf("all", "every", "everywhere", "everything", "whole", "both")
        // Words that tell no thermostat from another.
        private val KIND = HEAT + setOf("it", "them", "room", "rooms", "house", "home", "flat", "apartment", "everywhere", "everything", "whole", "here")
        private val TURN = setOf("turn", "switch", "put", "bring")
        private val TURNED = setOf("on", "off", "up", "down")
        private val RAISE = setOf("raise", "increase")
        private val LOWER = setOf("lower", "reduce", "decrease")
        private val VERBS = TURN + RAISE + LOWER + setOf("set", "change", "adjust", "make", "heat", "warm", "keep")
        private val OPEN = setOf("set", "change", "adjust")
        private val ABOUT_IT = setOf("turn", "switch", "set", "put", "make", "it", "them", "to", "at")
        private val SET_TO = setOf("set", "to", "now", "right", "currently")
        private val UNITS = mapOf("c" to false, "celsius" to false, "centigrade" to false, "f" to true, "fahrenheit" to true)
        private val A_BIT = listOf(listOf("a", "little", "bit"), listOf("a", "bit"), listOf("a", "little"), listOf("slightly"))
        private val READ = Regex("^(?:what is|whats|tell me|check) (?:the|my)(?: current)?( .*?)?? (?:temperature|heating|thermostat)(?: (?:set|right|to|at|in|of|for|on|inside))*( .*)?$")
        private val WARM = Regex("^how (?:warm|hot|cold) is (?:it in )?(.+)$")
        // More words than this are a sentence, not a name.
        private const val NAMES = 7

        fun bare(name: String) = LightOrder.key(name) - KIND

        private fun range(fahrenheit: Boolean) = if (fahrenheit) "Choose a temperature from 41 to 86 degrees Fahrenheit." else "Choose a temperature from 5 to 30 degrees."

        /** The words say heating, thermostat or temperature where a command names one: not "the heat lamp". */
        private fun about(target: List<String>) = target.withIndex().any { (i, word) -> word in HEAT && (i == target.lastIndex || target[i + 1] in LightOrder.JOINS) }

        /** "24°", "21.5" and "-5" in words. */
        private fun words(text: String) = LightOrder.plain(text.replace(Regex("[°º]"), " degrees ").replace("½", " and a half ")
            .replace(Regex("(?<=\\d)[.,](?=\\d)"), " point ").replace(Regex("(?<!\\w)[-−–](?=\\d)"), " minus ")
            .replace(Regex("(?<=\\d)\\s?([CcFf])\\b"), " degrees $1").replace(Regex("\\ba degree\\b", RegexOption.IGNORE_CASE), "one degree"))

        /** "Set the heating": a command that names a thermostat or a room and says no temperature. */
        fun begun(text: String): HeatOrder? {
            val words = words(text)
            if (words.size !in 2..NAMES || words[0] !in OPEN || of(text) != null) return null
            return HeatOrder(Wish.Open, words.drop(1), guess = !about(words.drop(1)) || words.size > 4)
        }

        fun of(text: String): HeatOrder? {
            val words = words(text)
            val sentence = words.joinToString(" ")
            (READ.find(sentence) ?: WARM.find(sentence))?.let { read ->
                return HeatOrder(Wish.Read, read.groupValues.drop(1).flatMap { Spoken.words(it) }.filter { it !in SET_TO } + "temperature")
            }
            val verb = words.firstOrNull()?.takeIf { it in VERBS }
            val rest = A_BIT.firstOrNull { words.takeLast(it.size) == it }?.let { words.dropLast(it.size) } ?: words
            // "Heating to 21", "bedroom heating off": without a verb, only right after the word for it.
            fun order(wish: Wish, target: List<String>, units: Boolean = false) =
                if (target.size > NAMES || !(about(target) || (units && verb != null)) || (verb == null && target.last() !in HEAT)) null
                else HeatOrder(wish, target, guess = verb == null)
            val said = temperature(rest)
            val before = (said?.before ?: rest).drop(if (verb == null) 0 else 1)
            val join = before.lastOrNull()?.takeIf { said != null && it in setOf("to", "at", "by") }
            val named = if (join == null) before else before.dropLast(1)
            // "Turn up the heating", "turn the heating up", "turn the heating up in the bedroom".
            val at = if (verb != null && verb != "set" && verb !in TURN) null else named.indices.firstOrNull { i ->
                named[i] in TURNED && (i == 0 || i == named.lastIndex || (named[i - 1] in HEAT && named[i + 1] in LightOrder.JOINS))
            }
            val turned = at?.let(named::get)
            val target = named.filterIndexed { i, _ -> i != at }
                .let { if (it.lastOrNull() == "to") it.dropLast(1) else it }  // "Set the heating to off".
            val up = if (verb in RAISE || turned == "up") 1 else if (verb in LOWER || turned == "down") -1 else null
            return when {
                target.isEmpty() -> null
                said == null -> when {
                    turned == "on" -> order(Wish.On, target)
                    turned == "off" -> order(Wish.Off, target)
                    up != null -> order(Wish.By(up.toDouble(), null), target)
                    else -> null
                }
                // "Off at 10" and "on at 7" are times.
                turned == "off" || (turned == "on" && !said.units) -> null
                up != null && join != "to" && join != "at" -> order(Wish.By(up * said.degrees, said.fahrenheit), target)
                join == "by" || (join == null && !said.units) -> null
                else -> order(Wish.To(said.degrees, said.fahrenheit), target, said.units || verb in setOf("heat", "warm"))
            }
        }

        private fun temperature(words: List<String>): Said? {
            val unit = UNITS[words.lastOrNull()]
            val named = if (unit == null) words else words.dropLast(1)
            val degrees = named.lastOrNull() in setOf("degree", "degrees")
            val rest = if (degrees) named.dropLast(1) else named
            return (minOf(6, rest.size) downTo 1).firstNotNullOfOrNull { count ->
                number(rest.takeLast(count))?.let { Said(rest.dropLast(count), it, unit, degrees || unit != null) }
            }
        }

        /** "24", "twenty one and a half", "21 point 5", "minus 5". */
        private fun number(words: List<String>): Double? {
            if (words.firstOrNull() in setOf("minus", "negative")) return number(words.drop(1))?.let { -it }
            val (whole, used) = Spoken.number(words) ?: return null
            val rest = words.drop(used)
            return when {
                rest.isEmpty() -> whole.toDouble()
                rest == listOf("and", "a", "half") -> whole + .5
                rest.size == 2 && rest[0] == "point" -> Spoken.number(rest.drop(1))?.let { (tenths, _) -> "$whole.$tenths".toDouble() }
                else -> null
            }
        }
    }
}
