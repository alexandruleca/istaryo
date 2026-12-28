package com.istaryo.satellite

import com.istaryo.satellite.Gadget.Act
import com.istaryo.satellite.Gadget.Kind

/** Something in the person's Google home that is neither a light, a thermostat nor a speaker (ADR 0671). What it does not tell is null. */
internal data class Gadget(
    val id: String,
    override val name: String,
    override val room: String?,
    val kind: Kind,
    /** What it can be told. */
    val takes: Set<Act> = emptySet(),
    /** Whether it is on; of a sensor, whether it notices what it is there for: movement, smoke, water, something open. */
    val on: Boolean? = null,
    /** How fast it blows, how far it is open, or how humid the air is. */
    val percent: Int? = null,
    val doing: Doing? = null,
    /** Minutes until it is done. */
    val left: Int? = null,
    /** What it cools to, in hundredths of a degree Celsius. */
    val cools: Int? = null,
    /** How good the air is: "good", "very poor". */
    val air: String? = null,
) : Placed {
    /** [names] are what a person calls one, each in the singular; the first is Echo's. */
    enum class Kind(vararg val names: String) {
        PLUG("plug", "outlet", "socket"),
        FAN("fan"),
        PURIFIER("air purifier", "purifier"),
        HOOD("extractor hood", "cooker hood", "extractor", "hood"),
        CONDITIONER("air conditioner", "air conditioning", "aircon", "ac", "conditioner"),
        TV("TV", "television", "telly"),
        COVER("blind", "curtain", "shade", "shutter", "drape", "awning"),
        VACUUM("vacuum", "robot vacuum", "vacuum cleaner", "hoover", "robot"),
        WASHER("washing machine", "washer"),
        DRYER("dryer", "tumble dryer", "drier"),
        DISHWASHER("dishwasher"),
        OVEN("oven"),
        /** A soundbar, a coffee maker: only its own name tells. */
        OTHER("other device"),
        HUMIDITY("humidity sensor", "humidity"),
        AIR("air quality sensor", "air quality"),
        MOTION("motion sensor"),
        CONTACT("contact sensor"),
        SMOKE("smoke alarm", "smoke detector"),
        LEAK("leak sensor", "leak detector", "water sensor");

        val words = names.flatMap(Spoken::words).toSet().let { words -> words + words.map { it + "s" } }
        /** One that only tells something. */
        val senses get() = this in HUMIDITY..LEAK
        /** One whose work a person starts at the machine itself, with the laundry or the food in it. */
        val works get() = this in WASHER..OVEN
    }

    enum class Act { ON, OFF, LEVEL, COOL, OPEN, CLOSE, START, PAUSE, DOCK }

    enum class Doing(val said: String) {
        RUNNING("running"), PAUSED("paused"), STOPPED("not running"), TROUBLED("reporting a problem"),
        RETURNING("on its way to its dock"), CHARGING("charging"), DOCKED("on its dock"),
    }

    /** Many homes call each of them "Fan". Of a washing machine or a vacuum there is mostly one. */
    override val called get() = if (room != null && !kind.works && kind !in setOf(Kind.TV, Kind.VACUUM) && bare(name, kind.words).isEmpty()) "$room ${name.lowercase()}" else name

    /** A plug or a blind that may open a way in, by its name or because it is in a garage: Ranyar leaves it alone. */
    val guards get() = kind in setOf(Kind.PLUG, Kind.COVER, Kind.OTHER) &&
        (LightOrder.key(name).any { it in GUARDS || it in GARAGE } || LightOrder.key(room.orEmpty()).any { it in GARAGE })

    /** What it tells about itself. */
    fun said(): String = when {
        kind == Kind.HUMIDITY -> percent?.let { "$called measures $it percent humidity." }
        kind == Kind.AIR -> air?.let { "$called says the air is $it." }
        kind == Kind.MOTION -> on?.let { if (it) "$called notices movement." else "$called notices no movement." }
        kind == Kind.CONTACT -> on?.let { if (it) "$called is open." else "$called is closed." }
        kind == Kind.SMOKE -> on?.let { if (it) "$called has found smoke or carbon monoxide. Check it now." else "$called has found nothing." }
        kind == Kind.LEAK -> on?.let { if (it) "$called has found water. Check it now." else "$called has found no water." }
        kind == Kind.COVER -> percent?.let { "$called is ${when (it) { 0 -> "closed"; 100 -> "open"; else -> "$it percent open" }}." }
        doing != null -> "$called is ${doing.said}${left?.takeIf { it > 0 && doing == Doing.RUNNING }?.let { ", with ${minutes(it)} left" }.orEmpty()}."
        on == true -> "$called is on${percent?.let { ", at $it percent" }.orEmpty()}${cools?.let { ", set to ${degrees(it)}" }.orEmpty()}."
        on == false -> "$called is off."
        else -> null
    } ?: "$called does not tell."

    companion object {
        private val GUARDS = setOf("door", "doors", "doorway", "gate", "gates", "gateway", "lock", "locks", "alarm", "alarms", "siren", "opener", "entrance", "entry", "hatch")
        private val GARAGE = setOf("garage", "garages", "carport")
        private fun minutes(count: Int): String = when {
            count == 1 -> "one minute"
            count < 60 -> "$count minutes"
            else -> "${if (count < 120) "one hour" else "${count / 60} hours"}${(count % 60).let { if (it == 0) "" else " and ${minutes(it)}" }}"
        }
        fun degrees(hundredths: Int) = "${if (hundredths % 100 == 0) (hundredths / 100).toString() else (hundredths / 100.0).toString()} degrees"
    }
}

/** What one device is told. [value] is a percentage, or hundredths of a degree Celsius. */
internal data class Job(val gadget: Gadget, val act: Act, val value: Int? = null) {
    /** How it then is: "on", "opening". */
    fun said() = when (act) {
        Act.ON -> "on"
        Act.OFF -> "off"
        Act.LEVEL -> if (gadget.kind == Kind.COVER) "going to $value percent open" else "at $value percent"
        Act.COOL -> "set to ${Gadget.degrees(value!!)}"
        Act.OPEN -> "opening"
        Act.CLOSE -> "closing"
        Act.START -> if (gadget.kind == Kind.TV) "playing" else "starting"
        Act.PAUSE -> "paused"
        Act.DOCK -> "going back to its dock"
    }
}

/** One spoken command about another device of the home, or a question how it is (ADR 0671). By the rules of [LightOrder]:
 * only in the form of one, with a word for the kind of device or with a device's own name. */
internal class GadgetOrder private constructor(
    /** Null for a question. */
    private val act: Act?,
    private val value: Int?,
    private val target: List<String>,
    /** The kind the words name; null when only a name can tell. */
    val kind: Kind?,
    private val guess: Boolean = false,
) : HomeOrder {
    private val every = target.any { it in EVERY }
    /** A question or a start with more words than the device: "how long does a turkey take in the oven". */
    private val loose = (act == null || act == Act.START || act == Act.PAUSE) && kind != null && bare(target, kind.words + PLACE).isNotEmpty()
    override val sure get() = kind != null && !guess && !loose && !(act == null && kind.senses)

    override fun with(text: String): HomeOrder? {
        val words = LightOrder.plain(text)
        // "The bedroom one".
        val name = if (words.size > 1 && words.last() in setOf("one", "ones")) words.dropLast(1) else words
        return if (name.isEmpty()) null else GadgetOrder(act, value, target + name, kind, guess = true)
    }

    override fun plan(home: HomeLights, then: (Result<LightPlan?>) -> Unit) = home.gadgets { then(it.map(::plan)) }

    /** What to do with these [gadgets]; null when the words name none of them and may be about something else. */
    fun plan(gadgets: List<Gadget>): LightPlan? {
        val (meant, together) = if (kind == null) byName(gadgets) to false else {
            // A TV on a plug that is called "TV" is as good as one.
            val among = gadgets.filter { it.kind == kind }.ifEmpty { gadgets.filter { !it.kind.senses && kindOf(Spoken.words(it.name)) == kind } }
            if (among.isEmpty()) return lost("Google Home shared no ${kind.names[0]} with Ranyar.")
            // "The curtains" are not the blinds, where there are both.
            val said = target.map(::single).filter { word -> kind == Kind.COVER && word in kind.names }
            val fit = among.filter { gadget -> said.any { it in Spoken.words(gadget.name).map(::single) } }.ifEmpty { among }
            val words = bare(target, kind.words + PLACE)
            val (named, room) = named(fit, target, kind.words + PLACE)
            if (words.isNotEmpty() && named.isEmpty()) return lost("I found no ${kind.names[0]} called ${words.joinToString(" ")}.")
            named.ifEmpty { fit } to (room && target.any { it in kind.words && it.endsWith("s") })
        }
        if (meant.isEmpty()) return null
        if (act == null) return LightPlan.Say(meant.joinToString(" ", transform = Gadget::said))
        if (meant.size > 1 && !every && !together) return LightPlan.Ask("I found ${LightPlan.names(meant)}. Say which one, or say all of them.")
        val told = meant.map(::tell)
        val jobs = told.filterIsInstance<Job>()
        val left = told.filterIsInstance<String>().joinToString(" ")
        return if (jobs.isEmpty()) LightPlan.Say(left) else LightPlan.Work(jobs, left)
    }

    private fun lost(text: String) = if (guess || loose || (act == null && kind!!.senses)) null else LightPlan.Lost(text)

    /** Without a word for its kind, only a device's own name means it, never its room. */
    private fun byName(gadgets: List<Gadget>): List<Gadget> {
        val asked = LightOrder.key(target)
        val able = gadgets.filter { if (act == null) !it.kind.senses || it.kind == Kind.CONTACT else act in it.takes }
        able.filter { LightOrder.key(it.name) == asked }.ifEmpty { null }?.let { return it }
        // "The living room" is not the living room TV.
        if (gadgets.any { LightOrder.key(it.room.orEmpty()).containsAll(asked) }) return emptyList()
        return able.filter { LightOrder.key(it.name).containsAll(asked) }
    }

    /** What to tell [gadget], or why it stays as it is. */
    private fun tell(gadget: Gadget): Any {
        val name = gadget.called
        return when {
            gadget.guards -> "$name may open or guard a way in, so I leave it alone."
            gadget.kind.works -> "I can say what $name is doing, but not start or stop it."
            act!! !in gadget.takes -> when (act) {
                Act.ON, Act.OFF -> "$name cannot be turned on or off from here."
                Act.LEVEL -> "$name takes no percentage."
                Act.COOL -> "$name is not set to cooling, so I have not changed it."
                Act.OPEN, Act.CLOSE -> "$name cannot be opened or closed from here."
                else -> "$name cannot do that from here."
            }
            act == Act.LEVEL && value !in 0..100 -> "Choose a percentage from 0 to 100."
            act == Act.COOL && value !in COOLEST..WARMEST -> "Choose a temperature from ${COOLEST / 100} to ${Gadget.degrees(WARMEST)}."
            else -> Job(gadget, act, value)
        }
    }

    companion object {
        /** What Echo sets an air conditioner to, in hundredths of a degree Celsius. */
        const val COOLEST = 1600
        const val WARMEST = 3000

        private val EVERY = setOf("all", "every", "both", "everywhere", "everything")
        private val PLACE = setOf("it", "them", "room", "rooms", "house", "home", "flat", "apartment", "everywhere", "everything", "whole", "here", "there")
        private val TURN = setOf("turn", "switch", "put")
        private val OPEN = setOf("open", "raise")
        private val CLOSE = setOf("close", "shut", "lower")
        private val SET = TURN + OPEN + CLOSE + setOf("set", "change", "adjust", "make")
        private val START = setOf("start", "run", "resume", "continue", "unpause", "play", "launch")
        private val PAUSE = setOf("pause", "stop")
        // More words than this are a sentence, not a name.
        private const val NAMES = 7
        private val ENTRY = setOf("door", "doors", "garage", "gate", "gates", "lock", "locks", "alarm", "alarms", "camera", "cameras")

        private fun single(word: String) = if (word.length > 3) word.removeSuffix("s") else word
        private val PHRASES = Kind.entries.flatMap { kind -> kind.names.map { Spoken.words(it) to kind } }.sortedByDescending { it.first.size }

        /** The kind of device that [words] are about: where a command names one, so not in "the TV lamp". */
        private fun kindOf(words: List<String>): Kind? {
            val singles = words.map(::single)
            return PHRASES.firstOrNull { (phrase, _) ->
                singles.windowed(phrase.size).withIndex().any { (i, at) ->
                    at == phrase.map(::single) && (i + phrase.size == words.size || words[i + phrase.size] in LightOrder.JOINS)
                }
            }?.second
        }

        // Questions. The words left over name a device or a place, and the home decides whether there is one.
        private const val WHERE = "(?: (?:in|at|on|inside|of|is|it|like))*((?: \\w+){0,6}?)(?: (?:right now|now|at the moment))?$"
        private val SENSES = listOf(
            Regex("^(?:(?:what is|whats|how is|tell me|say|check) (?:the )?)?((?:\\w+ ){0,3}?)humidity$WHERE") to Kind.HUMIDITY,
            Regex("^how (humid|damp) is$WHERE") to Kind.HUMIDITY,
            Regex("^(?:what is|whats|how is|how good is|tell me|check) (?:the )?((?:\\w+ ){0,3}?)air(?: quality)?$WHERE") to Kind.AIR,
            Regex("^is there (any |some )?(?:motion|movement)$WHERE") to Kind.MOTION,
            Regex("^is (there )?(?:anyone|anybody|someone|somebody)$WHERE") to Kind.MOTION,
            Regex("^is there (any |some )?(?:smoke|carbon monoxide)$WHERE") to Kind.SMOKE,
            Regex("^is there (a |any |some )?(?:water leak|leak|water)$WHERE") to Kind.LEAK,
        )
        private val STATES = listOf(
            Regex("^(?:is|are) (.+?)(?: still| already)? (?:on|off|open|opened|closed|shut)$"),
            Regex("^(?:is|are) (.+?)(?: still| already)? (?:running|done|finished|ready|cleaning|paused|charging|docked)$"),
            Regex("^(?:what is|whats) (.+?) (?:doing|up to|set to)$"),
            Regex("^(?:where is|wheres|how is|hows|check|(?:what is|whats) the (?:status|state) of) (.+)$"),
            Regex("^how (?:long|much longer|much time)(?: (?:is left|left|does|is|until|till|for|on|will|has|before))* (.+?)(?: (?:is|be|need|needs|take|takes|have|left|got|done|finished|ready|running|to go))*$"),
            Regex("^when (?:is|will) (.+?) (?:be )?(?:done|finished|ready)$"),
        )
        private val LITTLE = setOf("the", "a", "any", "some", "there", "humid", "damp")

        private fun question(words: List<String>): GadgetOrder? {
            val sentence = words.joinToString(" ")
            for ((form, kind) in SENSES) form.find(sentence)?.let { found ->
                return GadgetOrder(null, null, found.groupValues.drop(1).flatMap(Spoken::words).filter { it !in LITTLE }, kind)
            }
            for ((i, form) in STATES.withIndex()) form.find(sentence)?.let { found ->
                val target = Spoken.words(found.groupValues[1])
                val kind = kindOf(target)
                // Whether something is on or open can be asked of a device by its name alone: "is the kitchen window open".
                return if (target.size > NAMES || (kind == null && i > 0)) null else GadgetOrder(null, null, target, kind)
            }
            return null
        }

        fun of(text: String): GadgetOrder? {
            val words = LightOrder.plain(text)
            return if (words.size < 2) null else question(words) ?: command(words)
        }

        private fun command(words: List<String>): GadgetOrder? {
            val verb = words[0]
            fun order(act: Act, target: List<String>, value: Int? = null): GadgetOrder? {
                val named = target.dropWhile { it == "of" }
                val kind = kindOf(named)
                return when {
                    LightOrder.key(named).isEmpty() || named.size > NAMES -> null
                    // "Open the note about the TV".
                    kind != null && kind != Kind.COVER && act in setOf(Act.OPEN, Act.CLOSE) -> null
                    // "Open the garage", which only a word for a blind makes one.
                    kind == null && act in setOf(Act.OPEN, Act.CLOSE) && named.any { it in ENTRY } -> null
                    else -> GadgetOrder(act, value, named, kind)
                }
            }
            // "Vacuum the house": which rooms it does, only its maker's app can say.
            if (verb in setOf("vacuum", "hoover") && words.drop(1).all { it in PLACE + setOf("the", "floor", "floors", "whole", "up") }) return order(Act.START, listOf("vacuum"))
            val bare = if (words.last() in setOf("degrees", "degree")) words.dropLast(1) else words
            val half = listOf(listOf("half", "way"), listOf("halfway"), listOf("half")).firstOrNull { bare.takeLast(it.size) == it }
                ?.takeIf { verb in OPEN + CLOSE }?.let { bare.dropLast(it.size).let { rest -> if (rest.last() == "to") rest.dropLast(1) else rest } to 50 }
            (half ?: LightOrder.level(bare))?.takeIf { verb in SET }?.let { (head, number) ->
                val target = head.drop(1).filterIndexed { i, word -> !(word in setOf("on", "up", "down") && (i == 0 || i == head.size - 2)) }
                return when (kindOf(target)) {
                    null -> null
                    Kind.CONDITIONER -> if (words.last() == "percent") order(Act.LEVEL, target, number) else order(Act.COOL, target, number * 100)
                    else -> if (bare.size < words.size) null else order(Act.LEVEL, target, number)
                }
            }
            val rest = words.drop(1)
            return when {
                verb in TURN && rest[0] in setOf("on", "off") -> order(if (rest[0] == "on") Act.ON else Act.OFF, rest.drop(1))
                verb in TURN && rest.last() in setOf("on", "off") -> order(if (rest.last() == "on") Act.ON else Act.OFF, rest.dropLast(1))
                verb in OPEN -> order(Act.OPEN, rest)
                verb in CLOSE -> order(Act.CLOSE, rest)
                verb == "pull" && rest.last() in setOf("up", "down") -> order(if (rest.last() == "up") Act.OPEN else Act.CLOSE, rest.dropLast(1))
                verb == "pull" && rest[0] in setOf("up", "down") -> order(if (rest[0] == "up") Act.OPEN else Act.CLOSE, rest.drop(1))
                verb == "dock" -> order(Act.DOCK, rest)
                verb in setOf("send", "bring") && DOCKS.any { rest.takeLast(it.size) == it } -> order(Act.DOCK, rest.dropLast(DOCKS.first { rest.takeLast(it.size) == it }.size))
                verb in START -> order(Act.START, rest)
                verb in PAUSE -> order(Act.PAUSE, rest)
                // "TV off": only right after the word for the device.
                words.last() in setOf("on", "off") && words.size <= 4 && kindOf(words.dropLast(1)) != null && kindOf(words.takeLast(3).dropLast(1)) != null ->
                    order(if (words.last() == "on") Act.ON else Act.OFF, words.dropLast(1))
                else -> null
            }?.takeIf { it.kind != null || it.act in setOf(Act.ON, Act.OFF, Act.OPEN, Act.CLOSE) || verb in setOf("dock", "send", "bring") }
        }
        private val DOCKS = listOf("back to its dock", "back to the dock", "to its dock", "to the dock", "back to its base", "to its base", "back home", "home", "back").map { it.split(" ") }
    }
}
