package com.istaryo.satellite

import android.content.Context
import android.os.SystemClock
import androidx.activity.ComponentActivity
import org.json.JSONArray
import org.json.JSONObject

/** Something in the person's Google home that a command can name. */
internal interface Placed {
    val name: String
    val room: String?
    /** What Echo calls it. */
    val called: String get() = name
}

/** The words that tell one from another, without those in [kind], which say what it is. */
internal fun bare(words: List<String>, kind: Set<String>) = LightOrder.key(words) - kind
internal fun bare(name: String, kind: Set<String>) = LightOrder.key(name) - kind

/** What [words] name: the things of that name, then those of that room, then the ones that all the words fit; and whether
 * they are a whole room. Nothing when they only say the [kind], unless something is called just that. */
internal fun <T : Placed> named(things: List<T>, words: List<String>, kind: Set<String>): Pair<List<T>, Boolean> {
    val asked = bare(words, kind)
    if (asked.isEmpty()) return things.filter { it.name.isNotBlank() && LightOrder.key(it.name) == LightOrder.key(words) }.takeIf { "all" !in words }.orEmpty() to false
    things.filter { bare(it.name, kind) == asked }.ifEmpty { null }?.let { return it to false }
    things.filter { bare(it.room.orEmpty(), kind) == asked }.ifEmpty { null }?.let { return it to true }
    return things.filter { (bare(it.name, kind) + bare(it.room.orEmpty(), kind)).containsAll(asked) } to false
}

/** A light or a light switch in the person's Google home. [dims] is whether it takes a brightness. */
internal data class Light(val id: String, override val name: String, override val room: String?, val dims: Boolean) : Placed {
    /** A switch that may open a way in, by its name: "Garage door", "Gate opener". A "Gate lamp" is a lamp, what dims is one
     * too, and "Front door" is where many a lamp hangs. */
    val guards: Boolean get() {
        val words = Spoken.words(name)
        return !dims && words.none { it in LAMPS } && (words.any { it in OPENERS } || "garage" in words && ("door" in words || "doors" in words))
    }

    companion object {
        private val LAMPS = setOf("light", "lights", "lighting", "lamp", "lamps", "bulb", "bulbs", "spot", "spots", "lantern", "lanterns", "led", "leds")
        private val OPENERS = setOf("opener", "openers", "gate", "gates", "lock", "locks", "deadbolt", "latch", "strike")

        /** Whether a plug of this [name] feeds a lamp, and so is one of the lights (ADR 0674). Not where it may open a way in. */
        fun feeds(name: String, room: String?) = Spoken.words(name).any { it in LAMPS } && !Gadget("", name, room, Gadget.Kind.PLUG).guards
    }
}

/** The Google home the person connected (ADR 0645, ADR 0654, ADR 0655, ADR 0671, ADR 0673). The one implementation,
 * in src/home, is the only code that touches Google's library; a build without that library has none (src/nohome).
 * Every callback comes once, on the main thread. */
internal interface HomeLights {
    /** Google's own consent screen, over [activity], for the homes Ranyar may use. Call it while the activity
     * is created. False when the person said no; the error says what went wrong. */
    fun ask(activity: ComponentActivity, then: (Result<Boolean>) -> Unit)

    /** The lights Ranyar may use. */
    fun list(then: (Result<List<Light>>) -> Unit)

    /** Turn each light off at 0, on at null, or to a percentage. Answers with those that did not follow. */
    fun set(lights: List<Light>, percent: Int?, then: (List<Light>) -> Unit)

    /** The names of the home's rooms. */
    fun rooms(then: (Result<List<String>>) -> Unit)

    /** The thermostats Ranyar may use, and the sensors that measure a temperature. */
    fun heaters(then: (Result<List<Heater>>) -> Unit)

    /** Tell each thermostat what is asked of it. Answers with those that did not follow. */
    fun heat(changes: List<Warmth>, then: (List<Heater>) -> Unit)

    /** The speakers Ranyar may use. */
    fun speakers(then: (Result<List<Speaker>>) -> Unit)

    /** Ask the assistant of each speaker for something. Answers whether Google took it, not whether anything plays. */
    fun ask(speakers: List<Speaker>, request: SpeakerRequest, then: (Boolean) -> Unit)

    /** Set each speaker's volume in percent. Answers with those that did not follow. */
    fun volume(levels: List<Pair<Speaker, Int>>, then: (List<Speaker>) -> Unit)

    /** The other devices Ranyar may use, and how they are now. */
    fun gadgets(then: (Result<List<Gadget>>) -> Unit)

    /** Tell each device what is asked of it. Answers with those that did not follow. */
    fun work(jobs: List<Job>, then: (List<Gadget>) -> Unit)

    /** The locks, doors, garage doors, gates and alarm systems Ranyar may use, and how they are now. */
    fun guards(then: (Result<List<Guard>>) -> Unit)

    /** Lock, close or arm each. Answers how each then is by its own account, or null for one that did not take it. */
    fun secure(jobs: List<Safeguard>, then: (List<Guard?>) -> Unit)
}

/** One spoken command about the home. */
internal interface HomeOrder {
    /** The words can mean nothing else: when Google does not answer, Echo says so. */
    val sure: Boolean

    /** This command, completed by what the person said when Echo asked; null when that is no answer to it. */
    fun with(text: String): HomeOrder?

    /** What to do in this home. Null when the words name nothing in it. */
    fun plan(home: HomeLights, then: (Result<LightPlan?>) -> Unit)
}

/** Whether the person uses their Google home, what is known of it, and Echo's way to it. Main thread only. */
internal class Lights(private val home: HomeLights?, private val kept: Kept, private val now: () -> Long = SystemClock::elapsedRealtime) {
    /** Whether the person connected a home; off until they do. */
    interface Kept { var on: Boolean }

    /** What the card shows of a lock or an alarm system. How it is stays out of memory. */
    private data class Shown(override val name: String, override val room: String?) : Placed

    private var known: List<Placed> = emptyList()
    private var problem = ""
    private var reading = false
    // The command that Echo asked about, and when: the next words may answer it.
    private var asked: Pair<HomeOrder, Long>? = null
    val on get() = home != null && kept.on
    /** Echo waits for the rest of a command. */
    val asks get() = asked?.let { now() - it.second < ANSWER_MS } == true

    /** The page's Lights card. "connect" is [LightsActivity]'s, since Google asks over an activity. */
    fun card(action: String?): String {
        when (action) {
            "off" -> {
                kept.on = false
                known = emptyList()
                problem = ""
            }
            "read" -> if (on) read()
        }
        return JSONObject().put("available", home != null).put("on", on).put("reading", reading).put("problem", problem)
            .put("lights", JSONArray(known.map { JSONObject().put("name", it.name).put("room", it.room ?: "") })).toString()
    }

    /** Google asks the person over [activity] which home Ranyar may use; [then] once it has closed. */
    fun ask(activity: ComponentActivity, then: () -> Unit) {
        val home = home ?: return then()
        problem = ""
        home.ask(activity) { answer ->
            answer.onSuccess { if (it) kept.on = true }.onFailure { problem = SILENT }
            if (on) read()
            then()
        }
    }

    private fun read() {
        val home = home ?: return
        if (reading) return
        reading = true
        home.list { lights -> home.heaters { heaters -> home.speakers { speakers -> home.gadgets { gadgets -> home.guards { guards ->
            reading = false
            // Turned off meanwhile: what was read is not kept.
            if (!kept.on) return@guards
            lights.mapCatching { it + heaters.getOrThrow() + speakers.getOrThrow() + gadgets.getOrThrow() + guards.getOrThrow().map { guard -> Shown(guard.name, guard.room) } }.onSuccess {
                known = it.sortedWith(compareBy({ thing -> thing.room ?: "\uFFFF" }, Placed::name))
                problem = ""
            }.onFailure { problem = SILENT }
        } } } } }
    }

    /** Do what [text] says to a device of the home, and tell [then] what to say. Null when it is about none,
     * so it goes to Chat. Nothing reaches Google before the words have the form of such a command. Beyond the lights and
     * the heating that takes the [unlocked] app (ADR 0655, ADR 0671, ADR 0673). [begins] is asked right before something changes: false leaves
     * the home as it is, and [then] is not called. */
    fun hear(text: String, unlocked: Boolean = false, begins: () -> Boolean = { true }, then: (String?) -> Unit) {
        val home = home?.takeIf { on } ?: return then(null)
        val last = asked?.first.takeIf { asks }
        asked = null
        if (last != null && WakePhrase.nothing(text)) return then("All right.")
        val reply = last?.with(text).takeIf { unlocked || (it !is MusicOrder && it !is GadgetOrder && it !is GuardOrder) }
        val music = if (unlocked) MusicOrder.of(text) else null
        val gadget = if (unlocked) GadgetOrder.of(text) else null
        val guard = if (unlocked) GuardOrder.of(text) else null
        val orders = listOfNotNull(guard?.takeIf { !it.byName }, gadget?.takeIf { it.kind != null }, HeatOrder.of(text), music, LightOrder.of(text), guard?.takeIf { it.byName }, gadget?.takeIf { it.kind == null },
            reply, LightOrder.begun(text), HeatOrder.begun(text))
        follow(home, orders, sure = reply != null || orders.any { it.sure }, begins, then)
    }

    /** The first of [orders] that names something in the home. When none does, Echo says what the first one [lost]. */
    private fun follow(home: HomeLights, orders: List<HomeOrder>, sure: Boolean, begins: () -> Boolean, then: (String?) -> Unit, lost: String? = null) {
        val order = orders.firstOrNull() ?: return then(lost)
        order.plan(home) { answer ->
            val plan = answer.getOrElse { return@plan then(if (sure) SILENT else null) }
            if (plan != null && plan !is LightPlan.Words && !begins()) return@plan
            when (plan) {
                null -> follow(home, orders.drop(1), sure, begins, then, lost)
                is LightPlan.Lost -> follow(home, orders.drop(1), sure, begins, then, lost ?: plan.text)
                is LightPlan.Say -> then(plan.text)
                is LightPlan.Ask -> {
                    asked = order to now()
                    then(plan.text)
                }
                is LightPlan.Change -> home.set(plan.lights, plan.percent) { then(plan.said(it)) }
                is LightPlan.Heat -> home.heat(plan.changes) { then(plan.said(it)) }
                is LightPlan.Play -> home.ask(plan.speakers, plan.request) { then(plan.said(it)) }
                is LightPlan.Volume -> home.volume(plan.levels) { then(plan.said(it)) }
                is LightPlan.Work -> home.work(plan.jobs) { then(plan.said(it)) }
                is LightPlan.Secure -> home.secure(plan.jobs) { then(plan.said(it)) }
            }
        }
    }

    companion object {
        private const val SILENT = "Google Home did not answer. Check the network, then try again."
        const val ANSWER_MS = 30_000L

        fun of(context: Context): Lights {
            val prefs = context.applicationContext.getSharedPreferences("lights", Context.MODE_PRIVATE)
            return Lights(homeLights(context.applicationContext), object : Kept {
                override var on
                    get() = prefs.getBoolean("on", false)
                    set(value) = prefs.edit().putBoolean("on", value).apply()
            })
        }
    }
}

internal sealed interface LightPlan {
    /** Nothing changes. */
    sealed interface Words : LightPlan { val text: String }

    /** Echo says why, or how something is. */
    data class Say(override val text: String) : Words

    /** The words name nothing of this kind. Something of another kind may be called so. */
    data class Lost(override val text: String) : Words

    /** Nothing changes yet: the person's next words complete the command. */
    data class Ask(override val text: String) : Words

    /** [percent] is null for on, 0 for off. [plain] are lights in the same room that cannot be dimmed. */
    data class Change(val lights: List<Light>, val percent: Int?, val called: String, val plain: List<Light> = emptyList()) : LightPlan {
        fun said(failed: List<Light>): String {
            val done = lights - failed.toSet()
            val state = when (percent) { null -> "on"; 0 -> "off"; else -> "at $percent percent" }
            return listOfNotNull(
                if (done.isEmpty()) null
                else if (failed.isEmpty()) "$called ${if (done.size == 1) "is" else "are"} $state."
                else "${names(done)} ${if (done.size == 1) "is" else "are"} $state.",
                if (failed.isEmpty()) null else "${names(failed)} did not answer.",
                if (plain.isEmpty()) null else "${names(plain)} cannot be dimmed.",
            ).joinToString(" ")
        }
    }

    /** What each thermostat is told, and in [left] why others stay as they are. */
    data class Heat(val changes: List<Warmth>, val left: String) : LightPlan {
        fun said(failed: List<Heater>): String {
            val done = changes.filter { it.heater !in failed }.groupBy { it.said() }
                .map { (said, same) -> "${names(same.map { it.heater })} ${if (same.size == 1) "is" else "are"} $said." }
            return (done + listOfNotNull(if (failed.isEmpty()) null else "${names(failed)} did not answer.", left.ifEmpty { null })).joinToString(" ")
        }
    }

    /** Google tells whether it took the request, and nothing about what the speaker then does. So Echo never says that music plays. */
    data class Play(val speakers: List<Speaker>, val request: SpeakerRequest) : LightPlan {
        fun said(taken: Boolean) = if (taken) "I passed \"${request.sentence}\" on to ${names(speakers)}, but I cannot see whether it ${if (request.sentence.startsWith("play ")) "plays" else "worked"}."
            else "That failed. Google Home did not confirm that ${names(speakers)} got \"${request.sentence}\"."
    }

    data class Volume(val levels: List<Pair<Speaker, Int>>) : LightPlan {
        fun said(failed: List<Speaker>) = (levels.filter { it.first !in failed }.map { (speaker, percent) -> "I set ${speaker.called} to $percent percent." } +
            listOfNotNull(if (failed.isEmpty()) null else "${names(failed)} did not answer.")).joinToString(" ")
    }

    /** What each device is told, and in [left] why others stay as they are. */
    data class Work(val jobs: List<Job>, val left: String = "") : LightPlan {
        fun said(failed: List<Gadget>): String {
            val done = jobs.filter { it.gadget !in failed }.groupBy { it.said() }
                .map { (said, same) -> "${names(same.map { it.gadget })} ${if (same.size == 1) "is" else "are"} $said." }
            return (done + listOfNotNull(if (failed.isEmpty()) null else "${names(failed)} did not answer.", left.ifEmpty { null })).joinToString(" ")
        }
    }

    /** What each lock, door or alarm system is told, and in [left] why others stay as they are. */
    data class Secure(val jobs: List<Safeguard>, val left: String = "") : LightPlan {
        fun said(after: List<Guard?>) = (jobs.mapIndexed { i, job -> job.said(after.getOrNull(i)) } + listOfNotNull(left.ifEmpty { null })).joinToString(" ")
    }

    companion object {
        fun names(things: List<Placed>, last: String = "and"): String {
            val names = things.map { it.called }
            return if (names.size < 2) names.joinToString("") else names.dropLast(1).joinToString(", ") + " $last " + names.last()
        }
    }
}

/** One spoken command about lights: what to do, and the words that name them. It is taken only in the form of a
 * command, so a question about lights goes to Chat. English, as the rest of Ranyar. */
internal class LightOrder private constructor(
    private val percent: Int?,
    private val target: List<String>,
    /** The words gave no value: "set the study". */
    private val open: Boolean = false,
    /** Put together from two sentences, the second of which may be about something else. */
    private val guess: Boolean = false,
) : HomeOrder {
    private val every = target.any { it == "all" || it == "every" }
    private val plural = target.any { it in LIGHTS }
    /** The words say light, lamp or bulb where a command names one. */
    val aboutLights = target.withIndex().any { (i, word) -> (word in LIGHT || word in LIGHTS) && (i == target.lastIndex || target[i + 1] in JOINS || target[i + 1] in SWITCH) }

    override val sure get() = aboutLights

    override fun with(text: String): HomeOrder? {
        val words = plain(text)
        if (!open) {
            // "The bedroom one".
            val name = if (words.size > 1 && words.last() in setOf("one", "ones")) words.dropLast(1) else words
            return if (name.isEmpty()) null else LightOrder(percent, target + name, guess = true)
        }
        val value = words.dropWhile { it in ABOUT_IT }
        return when {
            value == listOf("on") -> LightOrder(null, target)
            value.size == 1 && value[0] in setOf("off", "out") -> LightOrder(0, target)
            else -> value(if (value.lastOrNull() == "percent") value.dropLast(1) else value)?.let { LightOrder(it, target) }
                // "Set the bedroom", then "21 degrees": the heating of that room.
                ?: HeatOrder.of("set ${target.joinToString(" ")} to $text")
        }
    }

    override fun plan(home: HomeLights, then: (Result<LightPlan?>) -> Unit) = home.list { then(it.map(::plan)) }

    /** What to do with these [lights]; null when the words name none and do not speak of lights. */
    fun plan(lights: List<Light>): LightPlan? {
        // What may open a way in is a light only to someone who names it and says so: "the gate light".
        val (doubtful, sound) = lights.partition { it.guards && !(aboutLights && bare(it.name) == key(target) - GENERIC) }
        val plan = choose(sound)
        if (guess) return plan.takeUnless { it is LightPlan.Say || it is LightPlan.Lost }
        val meant = if (plan == null || plan is LightPlan.Lost) doubtful.firstOrNull { key(it.name) == key(target) } else null
        return if (meant == null) plan else LightPlan.Say("${meant.name} may open a way in, so I leave it alone. If it is a light, say: the ${meant.name.lowercase()} light.")
    }

    private fun choose(lights: List<Light>): LightPlan? {
        val words = key(target)
        val core = words.filter { it !in GENERIC }.toSet()
        // "The bedroom lamp" is one lamp. Where no light fits it, another one in the bedroom is not meant.
        val single = !plural && words.any { it in LAMP }
        val room = lights.filter { core.isNotEmpty() && it.room != null && (key(it.room) == words || bare(it.room) == core) }
        // The name as it stands, then a room, then the name without the word light, then the words of one light in any order.
        // So "the bedroom light" is every light there, though one of them is called "Bedroom lamp".
        val named = lights.filter { key(it.name) == words }.ifEmpty { lights.filter { core.isNotEmpty() && (single || room.isEmpty()) && bare(it.name) == core } }
        // "the lamp in the bedroom" is that lamp, not the bedroom.
        val lamps = if (words.none { it in LAMP }) emptyList() else lights.filter { (key(it.name) + key(it.room.orEmpty())).containsAll(words) }
        val part = (if (single) listOf(words) else listOf(words, core)).firstNotNullOfOrNull { asked ->
            lights.filter { light -> asked.isNotEmpty() && (key(light.name) + key(light.room.orEmpty())).containsAll(asked) }.ifEmpty { null }
        }.orEmpty()
        if (!aboutLights && named.isEmpty() && room.isEmpty()) return null
        if (percent != null && percent !in 0..100) return LightPlan.Say("Choose a brightness from 0 to 100 percent.")
        if (lights.isEmpty()) return LightPlan.Lost("Google Home shared no lights with Ranyar.")
        return when {
            core.isEmpty() && words.none { it in LAMP } -> when {
                every -> change(lights, "All the lights")
                lights.size == 1 -> change(lights, "")
                else -> LightPlan.Ask("Which lights? Say a room or a light, or say all the lights.")
            }
            lamps.size == 1 || (plural && lamps.isNotEmpty()) -> change(lamps, LightPlan.names(lamps))
            single && core.isNotEmpty() && (named + part).isEmpty() -> LightPlan.Lost("I found no light called ${words.joinToString(" ")}.")
            room.isNotEmpty() && !single && (plural || named.isEmpty()) -> change(room, room.first().room!!.let {
                if (key(it).any(GENERIC::contains)) it else "$it lights"
            })
            named.size == 1 -> change(named, "")
            named.isEmpty() && part.size == 1 -> change(part, "")
            (named + part).isNotEmpty() -> LightPlan.Ask("I found ${LightPlan.names(described(named.ifEmpty { part }))}. Say which one.")
            "and" in target -> LightPlan.Say("Ask for one light or room at a time.")
            else -> LightPlan.Lost("I found no light or room called ${(core.ifEmpty { words }).joinToString(" ")}.")
        }
    }

    /** [group] is what to call them when they are several. */
    private fun change(lights: List<Light>, group: String): LightPlan {
        val called = lights.singleOrNull()?.name ?: group
        if (open) return LightPlan.Ask(if (lights.any { it.dims }) "$called: on, off, or what percentage?" else "$called: on or off?")
        if (percent == null || percent == 0) return LightPlan.Change(lights, percent, called)
        val (dims, plain) = lights.partition { it.dims }
        if (dims.isEmpty()) return LightPlan.Say("$called can only be turned on or off.")
        return LightPlan.Change(dims, percent, if (plain.isEmpty()) called else LightPlan.names(dims), plain)
    }

    /** Two lights of one name are told apart by their rooms. */
    private fun described(lights: List<Light>) = lights.map { light ->
        if (light.room != null && lights.count { it.name == light.name } > 1) light.copy(name = "${light.name} in ${light.room}") else light
    }

    companion object {
        private val LIGHT = setOf("light", "lighting", "lamp", "bulb")
        private val LIGHTS = setOf("lights", "lamps", "bulbs")
        private val LAMP = setOf("lamp", "bulb")
        private val GENERIC = LIGHT
        val JOINS = setOf("in", "on", "at", "of", "by", "near", "over", "under")
        private val SWITCH = setOf("switch", "switches")
        private val SMALL = JOINS + setOf("the", "a", "an", "my", "our", "all", "every", "both", "to")
        private val HELLO = setOf("hey", "hi", "ok", "okay", "listen", "echo", "please", "now", "and", "then", "just")
        private val OPEN = setOf("set", "change", "adjust", "turn", "switch", "put")
        // "Turn it on", "make it 40 percent", "to 40".
        private val ABOUT_IT = setOf("turn", "switch", "set", "put", "make", "it", "them", "to", "at")
        // More words than this between a verb and the end are a sentence, not a name.
        private const val NAMES = 7
        private val ASK = setOf("can", "could", "will", "would")
        private fun words(text: String) = Spoken.words(text.replace("%", " percent ").replace("per cent", "percent", ignoreCase = true))

        /** The words that tell one name from another. */
        fun key(words: List<String>) = words.filter { it !in SMALL }.map { if (it in LIGHTS) it.dropLast(1) else it }.toSet()
        fun key(name: String) = key(words(name))
        private fun bare(name: String) = key(name).filter { it !in GENERIC }.toSet()

        /** The words without the politeness around them. */
        fun plain(text: String): List<String> {
            var words = words(text)
            while (words.firstOrNull() in HELLO) words = words.drop(1)
            if (words.size > 2 && words[0] in ASK && words[1] == "you") words = words.drop(2)
            while (words.firstOrNull() in HELLO) words = words.drop(1)
            while (words.lastOrNull() in HELLO || words.takeLast(2) == listOf("for", "me") || words.takeLast(2) == listOf("thank", "you"))
                words = words.dropLast(if (words.last() in HELLO) 1 else 2)
            return words
        }

        /** "Set the study": a command that names something and says no value. It is one only if that is a light or a room. */
        fun begun(text: String): LightOrder? {
            val words = plain(text)
            if (words.size !in 2..NAMES || words[0] !in OPEN || words[1] in setOf("to", "on", "off") || of(text) != null) return null
            return LightOrder(null, words.drop(1), open = true)
        }

        /** Only the beginning of a command: "turn on", "set". */
        fun started(text: String) = plain(text).let { words -> words.isNotEmpty() && words[0] in OPEN + "dim" && words.drop(1).all { it == "on" || it == "off" } }

        fun of(text: String): LightOrder? {
            val words = plain(text)
            val verb = words.firstOrNull() ?: return null
            val level = level(words)
            val turns = verb in setOf("turn", "switch", "put")
            return when {
                // "turn on the lamp to 40 percent", "set the lamp to 40", "dim the lamp to half"
                level != null && (turns || verb in setOf("set", "dim", "brighten", "change", "make", "lower", "raise", "bring")) ->
                    order(level.second, level.first.drop(1).let { if (it.firstOrNull() in setOf("on", "up", "down")) it.drop(1) else it }
                        .let { if (it.lastOrNull() in setOf("on", "up", "down")) it.dropLast(1) else it })
                level != null -> null
                turns && words.getOrNull(1) in setOf("on", "off") -> order(if (words[1] == "off") 0 else null, words.drop(2))
                turns && words.last() in setOf("on", "off", "out") -> order(if (words.last() == "on") null else 0, words.drop(1).dropLast(1))
                verb == "dim" -> order(DIMMED, words.drop(1))
                verb == "brighten" -> order(100, words.drop(1))
                // "kitchen lights off": only right after the word light.
                words.size > 1 && words.last() in setOf("on", "off", "out") && words[words.size - 2].let { it in LIGHT || it in LIGHTS } ->
                    order(if (words.last() == "on") null else 0, words.dropLast(1))
                else -> null
            }
        }

        private fun order(percent: Int?, target: List<String>): LightOrder? {
            val named = target.dropWhile { it in setOf("of") }
            return if (named.isEmpty()) null else LightOrder(percent, named)
        }

        /** The words before a brightness at the end, and the brightness. */
        fun level(words: List<String>): Pair<List<String>, Int>? {
            val percent = words.lastOrNull() == "percent"
            val rest = if (percent) words.dropLast(1) else words
            val at = rest.indexOfLast { it == "to" || it == "at" }
            // Without "percent", only what follows "to" or "at" is a brightness: "lamp 2" is a name.
            val number = if (at >= 0) rest.drop(at + 1) else if (percent) rest.takeLastWhile { value(listOf(it)) != null } else return null
            val value = value(number) ?: return null
            return rest.dropLast(number.size + if (at >= 0) 1 else 0) to value
        }

        private fun value(words: List<String>): Int? = when (words.joinToString(" ")) {
            "half" -> 50
            "full", "max", "maximum", "a hundred", "one hundred", "full brightness" -> 100
            else -> Spoken.number(words)?.takeIf { it.second == words.size }?.first
        }

        /** What "dim the lights" sets, which names no brightness. */
        const val DIMMED = 30
    }
}
