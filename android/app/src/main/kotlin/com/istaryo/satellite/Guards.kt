package com.istaryo.satellite

import com.istaryo.satellite.Guard.Act
import com.istaryo.satellite.Guard.Alarm
import com.istaryo.satellite.Guard.Bolt
import com.istaryo.satellite.Guard.Kind
import com.istaryo.satellite.Guard.Leaf

/** A lock, a door, a garage door, a gate or an alarm system in the person's Google home (ADR 0673). What it does not tell is null. */
internal data class Guard(
    val id: String,
    override val name: String,
    override val room: String?,
    val kind: Kind,
    /** What it can be told. */
    val takes: Set<Act> = emptySet(),
    val bolt: Bolt? = null,
    val leaf: Leaf? = null,
    val alarm: Alarm? = null,
    /** What the alarm system is set to while it is on. */
    val level: Level? = null,
    val levels: List<Level> = emptyList(),
    /** Google does not reach it, so what it told last may be long past. */
    val away: Boolean = false,
) : Placed {
    enum class Kind(val noun: String) { LOCK("lock"), DOOR("door"), GARAGE("garage door"), GATE("gate"), ALARM("alarm system") }

    /** All that Ranyar can ask of one. Unlocking, opening and turning off are missing on purpose: with no word for them
     * here, no sentence, no misheard word and no mistake in the rules below can send one. Never add them. */
    enum class Act { LOCK, CLOSE, ARM }

    enum class Bolt(val said: String) {
        LOCKED("locked"), UNLOCKED("not locked"), HALF("not fully locked"), UNLATCHED("not locked, and its latch is open"),
        JAMMED("jammed and may not be locked");

        companion object {
            /** What the parts of one device tell together. Where one says that it is locked and another that it is not, nobody knows. */
            fun of(told: List<Bolt?>): Bolt? = told.filterNotNull().toSet().let { all ->
                listOf(JAMMED, HALF).firstOrNull(all::contains) ?: if (LOCKED in all && all.size > 1) null else listOf(UNLATCHED, UNLOCKED, LOCKED).firstOrNull(all::contains)
            }
        }
    }

    enum class Leaf(val said: String) {
        CLOSED("closed"), OPEN("open"), PARTLY("partly open"), FORCED("open and reports that it was forced"),
        MOVING("moving"), JAMMED("jammed or reporting a problem");

        companion object {
            /** What the parts of one device tell together: trouble before movement, and closed only when none of them says otherwise. */
            fun of(told: List<Leaf?>): Leaf? = told.filterNotNull().toSet().let { all ->
                listOf(JAMMED, MOVING).firstOrNull(all::contains) ?: if (CLOSED in all && all.size > 1) JAMMED.takeIf { FORCED in all }
                    else listOf(FORCED, PARTLY, OPEN, CLOSED).firstOrNull(all::contains)
            }
        }
    }

    enum class Alarm(val said: String) { ON("on"), OFF("off"), ARMING("turning on"), WARNING("on and about to sound"), SOUNDING("sounding") }

    /** One way for an alarm system to be on. [names] are what a person calls it; the first is Echo's. */
    data class Level(val id: String, val names: List<String>)

    /** "Hall door lock": many homes call each of them the same. */
    override val called get() = if (room != null && kind in setOf(Kind.LOCK, Kind.DOOR) && bare(name, PLAIN).isEmpty() && Spoken.words(room).none { it in PLAIN })
        "$room ${name.lowercase()}" else name

    /** How it is, after "is"; null when it tells nothing. */
    val state: String? get() = when {
        alarm == Alarm.ON && level != null -> "on, set to ${level.names.first()}"
        alarm != null -> alarm.said
        bolt == null -> leaf?.said
        leaf == null -> bolt.said
        bolt == Bolt.LOCKED && leaf == Leaf.CLOSED -> "closed and locked"
        bolt == Bolt.LOCKED -> "locked, but the door is ${leaf.said}"
        leaf == Leaf.CLOSED -> "closed, but ${bolt.said}"
        else -> "${leaf.said}, and ${bolt.said}"
    }

    private companion object {
        val PLAIN = setOf("door", "lock", "smart", "deadbolt")
    }
}

/** What one of them is told, and for an alarm system to which [level]. */
internal data class Safeguard(val guard: Guard, val act: Act, val level: Guard.Level? = null) {
    /** Whether waiting longer tells no more. A door takes a while to close, so nobody waits for that. */
    fun settled(now: Guard) = !now.away && when (act) {
        Act.LOCK -> now.bolt == Bolt.LOCKED || now.bolt == Bolt.JAMMED
        Act.CLOSE -> true
        Act.ARM -> now.alarm != null && now.alarm != Alarm.OFF
    }

    /** What came of it, by what the device itself says [now]; null when it did not take the command. */
    fun said(now: Guard?): String {
        val name = guard.called
        return when {
            now == null || now.away -> "$name did not confirm it. Check it yourself."
            act == Act.LOCK -> if (now.bolt == Bolt.LOCKED) "$name is ${now.state}."
                else if (now.bolt == Bolt.JAMMED || now.bolt == Bolt.HALF) "$name is ${now.bolt.said}. Check it yourself."
                else "$name took the command, but does not say that it is locked. Check it yourself."
            act == Act.CLOSE -> if (now.leaf == Leaf.CLOSED) "$name is closed."
                else if (now.leaf == Leaf.JAMMED) "$name is ${now.leaf.said}. Check it yourself."
                else "I told $name to close. Ask me in a moment whether it is closed."
            now.alarm != null && now.alarm != Alarm.OFF -> "$name is ${now.state}."
            else -> "$name took the command, but does not say that it is on. Check it yourself."
        }
    }
}

/** One spoken command to lock, close or arm something, a question how it is, or a refusal (ADR 0673). By the rules of
 * [LightOrder], and stricter: every word has to be accounted for before anything is sent. */
internal class GuardOrder private constructor(
    private val wish: Wish,
    /** Null for every way into the home, or with [byName] for what only its own name tells. */
    private val about: Kind?,
    private val target: List<String>,
    /** What the alarm system shall be set to: "night". */
    private val mode: String? = null,
    /** The words can mean nothing but the home. "The alarm" may be the clock's. */
    private val certain: Boolean = true,
    val byName: Boolean = false,
    private val guess: Boolean = false,
    /** Those Echo asked about, and nothing else, may be meant by the answer: "all of them". */
    private val among: Set<String>? = null,
) : HomeOrder {
    private enum class Asked(val gap: String) { BOLT("locked"), LEAF("open"), ALARM("on"), ALL("open or locked") }

    private sealed interface Wish {
        data class Tell(val asked: Asked) : Wish
        data class Do(val act: Act) : Wish
        /** Echo says this and does nothing. */
        data class Refuse(val text: String) : Wish
    }

    private val asked = LightOrder.key(target) - (if (about == Kind.ALARM) ALARMS else NOUNS) - PLACE
    // "Is there a door open" is about each of them.
    private val many = about == null && !byName || target.any { it in EVERY || it in NOUNS && it.endsWith("s") } || wish is Wish.Tell && asked.isEmpty() && "a" in target
    // Set with the question that offers them.
    private var offered: Set<String>? = null

    override val sure get() = certain && !byName && !guess

    override fun with(text: String): HomeOrder? {
        val words = LightOrder.plain(text)
        if (wish !is Wish.Do || words.isEmpty() || words.any { it in NEVER || it in CUTS }) return null
        // "Night", "the night mode".
        if (about == Kind.ALARM && mode == null) mode(words, true).let { (rest, mode) ->
            if (mode != null && LightOrder.key(rest).isEmpty()) return GuardOrder(wish, about, target, mode, certain, byName, guess = true, among = offered)
        }
        // "The back one".
        val name = if (words.size > 1 && words.last() in setOf("one", "ones")) words.dropLast(1) else words
        return GuardOrder(wish, about, target + name, mode, certain, byName, guess = true, among = offered)
    }

    override fun plan(home: HomeLights, then: (Result<LightPlan?>) -> Unit) = when {
        // A refusal that needs no look at the home tells nothing about it either.
        wish is Wish.Refuse && sure -> then(Result.success(plan(emptyList())))
        // A door with nothing but a contact sensor counts too when somebody asks about the doors.
        wish is Wish.Tell && about != Kind.ALARM && (many || asked.isEmpty()) -> home.guards { guards -> home.gadgets { gadgets ->
            then(guards.mapCatching { plan(it + sensed(gadgets.getOrThrow(), it, wish.asked)) })
        } }
        else -> home.guards { then(it.map(::plan)) }
    }

    /** The contact sensors that may sit on a door, as doors that can only be told of. Asked what is locked, only an open one matters. */
    private fun sensed(gadgets: List<Gadget>, guards: List<Guard>, asked: Asked) = gadgets
        .filter { sensor -> sensor.kind == Gadget.Kind.CONTACT && guards.none { it.id == sensor.id } && Spoken.words(sensor.name).none { it in WINDOWS } }
        .map { Guard(it.id, it.called, it.room, Kind.DOOR, leaf = it.on?.let { open -> if (open) Leaf.OPEN else Leaf.CLOSED }) }
        .filter { asked != Asked.BOLT || it.leaf == Leaf.OPEN }

    /** What to do with these [guards]; null when the words name none of them and may be about something else. */
    fun plan(guards: List<Guard>): LightPlan? {
        if (wish is Wish.Refuse && sure) return LightPlan.Say(wish.text)
        val pool = pool(guards).filter { among == null || it.id in among }
        if (pool.isEmpty()) return lost("Google Home shared no ${about?.noun ?: "lock"} with Ranyar.")
        val meant = if (asked.isEmpty()) named(pool, target, NOUNS + PLACE).first.takeUnless { many }.orEmpty().ifEmpty { pool }
            else named(pool, target, (if (about == Kind.ALARM) ALARMS else NOUNS) + PLACE).first
        if (meant.isEmpty()) return lost("I found no ${about?.noun ?: "lock"} called ${asked.joinToString(" ")}.")
        return when (wish) {
            is Wish.Refuse -> LightPlan.Say(wish.text)
            is Wish.Tell -> tell(meant, wish.asked)
            is Wish.Do -> act(meant, wish.act)
        }
    }

    private fun lost(text: String) = if (guess || byName || !certain) null else LightPlan.Lost(text)

    /** Those the words may mean before their names are looked at. */
    private fun pool(guards: List<Guard>): List<Guard> {
        val ways = guards.filter { it.kind != Kind.ALARM }
        fun of(kind: Kind, words: Set<String>) = ways.filter { it.kind == kind || Spoken.words("${it.name} ${it.room.orEmpty()}").any(words::contains) }
        return when (about) {
            null -> if (byName) guards.filter { LightOrder.key(it.name) == LightOrder.key(target) } else ways
            Kind.ALARM -> guards - ways.toSet()
            Kind.GARAGE -> of(Kind.GARAGE, GARAGES)
            Kind.GATE -> of(Kind.GATE, GATES)
            Kind.LOCK -> ways.filter { it.kind == Kind.LOCK || it.bolt != null || Act.LOCK in it.takes }
            Kind.DOOR -> if (many) ways else {
                val doors = ways.filter { it.kind == Kind.LOCK || it.kind == Kind.DOOR }
                // "The door" is not the garage door where there is another, and "the front door" never the front gate.
                if (asked.isEmpty()) doors.ifEmpty { ways.filter { it.kind == Kind.GARAGE } }
                else doors.takeIf { named(it, target, NOUNS + PLACE).first.isNotEmpty() } ?: ways.filter { it in doors || Spoken.words(it.name).any(DOORS::contains) }
            }
        }
    }

    private fun tell(chosen: List<Guard>, about: Asked): LightPlan {
        val (away, meant) = chosen.partition { it.away }
        fun Guard.lacks() = when (about) {
            Asked.BOLT -> bolt == null
            Asked.LEAF -> leaf == null
            Asked.ALARM -> alarm == null
            Asked.ALL -> state == null
        }
        val known = meant.filter { it.state != null }.groupBy { it.state }.map { (state, same) ->
            "${LightPlan.names(same)} ${if (same.size == 1) "is" else "are"} $state.${if (same.any { it.alarm == Alarm.SOUNDING }) " Check it now." else ""}" }
        val lacking = meant.filter { it.lacks() }
        val gap = if (lacking.isEmpty()) null else "${LightPlan.names(lacking)} ${if (lacking.size == 1) "does not tell whether it is" else "do not tell whether they are"} ${about.gap}."
        val silent = if (away.isEmpty()) null else "${LightPlan.names(away)} ${if (away.size == 1) "is" else "are"} offline, so I cannot tell how ${if (away.size == 1) "it is" else "they are"} now."
        val text = (known + listOfNotNull(gap, silent)).joinToString(" ")
        // A contact sensor of that name may know better whether a door is open.
        return if (lacking.size == meant.size) LightPlan.Lost(text) else LightPlan.Say(text)
    }

    private fun act(meant: List<Guard>, act: Act): LightPlan {
        val chosen = if (many) meant else meant.filter { act in it.takes }.ifEmpty { meant }
        if (chosen.size > 1 && !many) {
            offered = chosen.map { it.id }.toSet()
            return LightPlan.Ask("I found ${LightPlan.names(chosen)}. Say which one, or say all of them.")
        }
        val told = chosen.map { if (act == Act.ARM) arm(it) else shut(it, act) }
        told.filterIsInstance<LightPlan.Ask>().firstOrNull()?.let {
            offered = chosen.map { guard -> guard.id }.toSet()
            return it
        }
        val jobs = told.filterIsInstance<Safeguard>()
        val left = told.filterIsInstance<String>().joinToString(" ")
        return if (jobs.isEmpty()) LightPlan.Say(left) else LightPlan.Secure(jobs, left)
    }

    /** Lock or close [guard], or why it stays as it is. */
    private fun shut(guard: Guard, act: Act): Any {
        val name = guard.called
        if (guard.away) return "$name is offline, so I have not ${if (act == Act.LOCK) "locked" else "closed"} it. Check it yourself."
        return if (act == Act.LOCK) when {
            guard.leaf != null && guard.leaf != Leaf.CLOSED -> "$name is ${guard.leaf.said}, so I have not locked it."
            guard.bolt == Bolt.LOCKED -> "$name is already locked."
            Act.LOCK !in guard.takes -> "$name cannot be locked from here."
            else -> Safeguard(guard, act)
        } else when {
            guard.leaf == Leaf.CLOSED -> "$name is already closed."
            Act.CLOSE !in guard.takes -> "$name cannot be closed from here."
            // Many a door opener only knows one button: told to close while it is closed, it opens.
            guard.leaf == null -> "$name does not tell whether it is open, so I leave it alone: an opener with one button could open it."
            guard.leaf == Leaf.MOVING -> "$name is moving, so I leave it alone."
            guard.leaf == Leaf.JAMMED -> "$name is ${guard.leaf.said}, so I leave it alone."
            else -> Safeguard(guard, act)
        }
    }

    /** Turn the alarm system [guard] on, ask to which level, or why it stays as it is. One that is on keeps its level, since another may guard less. */
    private fun arm(guard: Guard): Any {
        val name = guard.called
        val fit = if (mode == null) guard.levels else guard.levels.filter { level -> level.names.any { called ->
            val words = Spoken.words(called) - "mode"
            words == listOf(mode) || (SAME.firstOrNull { mode in it } ?: emptySet()).any { listOf(it) == words }
        } }
        fun which(levels: List<Guard.Level>, last: String) = LightPlan.names(levels.map { Named(it.names.first()) }, last)
        return when {
            guard.away -> "$name is offline, so I have not turned it on. Check it yourself."
            guard.alarm != null && guard.alarm != Alarm.OFF -> "$name is already ${guard.state}.${if (mode != null) " I change that only while it is off." else ""}"
            Act.ARM !in guard.takes -> "$name cannot be turned on from here."
            guard.alarm == null && guard.levels.isNotEmpty() -> "$name does not tell whether it is on, so I leave it alone."
            fit.size == 1 -> Safeguard(guard, Act.ARM, fit[0])
            fit.size > 1 -> LightPlan.Ask("$name: ${which(fit, "or")}?")
            mode == null -> Safeguard(guard, Act.ARM)
            guard.levels.isEmpty() -> "$name can only be turned on, without a mode. Say: arm the alarm."
            else -> "$name knows no $mode mode, only ${which(guard.levels, "and")}."
        }
    }

    private data class Named(override val name: String) : Placed { override val room = null }

    companion object {
        private const val UNLOCK = "I never unlock anything. Use the key or the Google Home app."
        private const val OPEN = "I never open a door, a garage or a gate. Use the key, its own button or the Google Home app."
        private const val PART = "I never open or stop one halfway, and only close it all the way. Use its own button or the Google Home app."
        private const val DISARM = "I never turn off the alarm system. Do that at its keypad or in the Google Home app."
        private const val ONE = "I take one door or alarm system at a time, and only for now. I have changed nothing."

        private val GARAGES = setOf("garage", "garages")
        private val GATES = setOf("gate", "gates")
        private val DOORS = setOf("door", "doors")
        private val LOCKS = setOf("lock", "locks", "deadbolt", "deadbolts")
        private val NOUNS = GARAGES + GATES + DOORS + LOCKS
        private val ALARMS = setOf("alarm", "system", "security", "burglar", "intruder", "house", "home")
        private val WINDOWS = setOf("window", "windows")
        private val EVERY = setOf("all", "every", "both", "any", "everything", "anything", "each")
        private val HOUSE = setOf("house", "home", "flat", "apartment")
        private val PLACE = HOUSE + setOf("it", "them", "everything", "anything", "any", "some", "each", "whole", "here", "there", "up", "entire")
        private val FOLLOWS = LightOrder.JOINS + "to"
        // What a sentence about the Board, a Note or a file has beside the door in it.
        private val TALK = ("about note notes task tasks issue issues ticket tickets bug bugs file files page pages document doc artifact chat project folder " +
            "tab request branch meeting conversation session app settings list reminder question called named").split(" ").toSet()
        // With one of these comes another command, a condition, an exception or a time.
        private val CUTS = setOf("and", "then", "but", "or", "except", "unless", "if", "when", "while", "after", "before", "until", "once", "because",
            "minute", "minutes", "hour", "hours", "second", "seconds", "oclock", "am", "pm", "tonight", "today", "tomorrow", "later", "soon", "noon", "midnight")
        private val NEVER = setOf("not", "dont", "no", "never", "without", "cannot", "cant", "wont", "nobody", "none")
        private val UNLOCKS = setOf("unlock", "unbolt", "unlatch")
        private val OPENS = setOf("open", "raise", "lift", "toggle", "trigger", "activate")
        private val CLOSES = setOf("close", "shut", "lower")
        private val HALTS = setOf("stop", "pause", "halt", "hold")
        private val TURN = setOf("turn", "switch", "put")
        private val QUIET = setOf("deactivate", "disable", "silence", "mute", "stop", "cancel", "kill")
        private val PARTS = listOf("half way", "halfway", "half", "a bit", "a little", "a little bit", "a crack", "partly", "partially", "slightly", "part way", "partway").map { it.split(" ") }
        private val MODES = setOf("home", "stay", "away", "night", "sleep", "instant")
        private val SAME = listOf(setOf("home", "stay"), setOf("night", "sleep"))
        // More words than this are a sentence, not a name.
        private const val NAMES = 7

        private const val HOW = "((?:un)?locked|open|opened|closed|shut|ajar|on|off|armed|disarmed|set|active|activated|enabled|disabled|sounding|going off)"
        private const val MOSTLY = "(?: (?:not|still|already|really|actually|now|properly|fully|completely|all|both|currently))*"
        private const val END = "(?: up)?(?: or \\w+)?(?: (?:right now|right|at the moment|now|again|properly))?$"
        private val STATES = listOf(
            Regex("^(?:is|are|was|were) (?:there )?(.+?)$MOSTLY $HOW$END"),
            Regex("^(?:which|what|how many) (?:of )?(.+?) (?:is|are)$MOSTLY $HOW$END"),
            Regex("^(?:(?:tell me|check|see|look|find out|do you know) (?:if|whether|that)|make sure(?: that)?) (.+?) (?:is|are)$MOSTLY $HOW$END"),
            Regex("^(?:did|have) (?:i|we|you|anyone|anybody|someone|somebody) (?:leave|left) (.+?) $HOW$"),
        )
        private val DID = Regex("^(?:did|have) (?:i|we|you|anyone|anybody|someone|somebody)(?: (?:just|already|really|actually))? (lock|locked|close|closed|shut|arm|armed|activate|activated|set)(?: (up))?(?: (.+))?$")
        private val STATUS = listOf(
            Regex("^(?:how is|how are|hows|check|check on|(?:what is|whats|tell me|check) the (?:status|state) of) (.+)$"),
            Regex("^(.+) (?:status|state)$"),
        )

        fun of(text: String): GuardOrder? {
            val words = LightOrder.plain(text).let { if (it.takeLast(2) in setOf(listOf("behind", "me"), listOf("behind", "us"))) it.dropLast(2) else it }
            if (words.size < 2 || words.any { it in TALK }) return null
            question(words)?.let { return it }
            val cut = words.indexOfFirst { it in CUTS || it in NEVER }
            if (cut < 0) return command(words)
            // "Lock the front door and open the garage", "arm the alarm when I leave": nothing of it is done.
            val first = words.take(cut).takeIf { it.size > 1 }?.let { question(it) ?: command(it) }?.takeIf { it.sure } ?: return null
            return if (first.wish is Wish.Refuse) first else GuardOrder(Wish.Refuse(ONE), first.about, first.target)
        }

        /** What [words] are about, where they name one: so not in "the garage light" or "the door bell". */
        private fun about(words: List<String>): Kind? {
            fun ends(i: Int) = i == words.lastIndex || words[i + 1] in FOLLOWS
            val alarm = words.indices.any { i -> ends(i) && (words[i] == "alarm" || words[i] == "system" && i > 0 && words[i - 1] in setOf("alarm", "security")
                || words[i] == "security" && i > 0 && words[i - 1] in HOUSE) }
            if (alarm) return Kind.ALARM
            val head = words.indices.firstOrNull { words[it] in NOUNS && ends(it) } ?: return null
            return when {
                words.any { it in GARAGES } -> Kind.GARAGE
                words.any { it in GATES } -> Kind.GATE
                words[head] in DOORS -> Kind.DOOR
                else -> Kind.LOCK
            }
        }

        /** "The house", "up", "all": every way in. "It" could be anything. */
        private fun whole(words: List<String>) = LightOrder.key(words).all { it in PLACE } && words.any { it in HOUSE || it in setOf("everything", "anything", "up", "all") }

        /** Whether [words] name the alarm system and not a clock's alarm: "an alarm for seven", "my morning alarm". */
        private fun certain(words: List<String>) = words.any { it in setOf("system", "security", "burglar", "intruder") }
        private fun clock(words: List<String>) = !certain(words) && ("a" in words || "an" in words || (LightOrder.key(words) - ALARMS - PLACE).isNotEmpty())

        private fun question(words: List<String>): GuardOrder? {
            val sentence = words.joinToString(" ")
            for (form in STATES) form.find(sentence)?.let { return asks(Spoken.words(it.groupValues[1]), it.groupValues[2]) }
            DID.find(sentence)?.let { found ->
                val (verb, up, target) = found.destructured
                val said = Spoken.words(target)
                // "Did I lock up?", "did I set the alarm?"
                return if (said.isEmpty()) (if (verb.startsWith("lock") && up.isNotEmpty()) GuardOrder(Wish.Tell(Asked.BOLT), null, listOf("everything")) else null)
                    else asks(said, when (verb) { "lock", "locked" -> "locked"; "arm", "armed" -> "armed"; "activate", "activated", "set" -> "set"; else -> "closed" })
            }
            for (form in STATUS) form.find(sentence)?.let { found ->
                val target = Spoken.words(found.groupValues[1])
                return when (val about = about(target)) {
                    null -> null
                    Kind.ALARM -> asks(target, "on")
                    else -> if (target.size > NAMES || target.any { it in CUTS }) null else GuardOrder(Wish.Tell(Asked.ALL), about, target)
                }
            }
            return null
        }

        private fun asks(target: List<String>, how: String): GuardOrder? {
            val about = about(target)
            if (target.any { it in CUTS || it in NEVER }) return about?.takeIf { it != Kind.ALARM }?.let { GuardOrder(Wish.Refuse(ONE), it, target) }
            if (target.size > NAMES) return null
            val locks = how == "locked" || how == "unlocked"
            val opens = how in setOf("open", "opened", "closed", "shut", "ajar")
            return when {
                about == Kind.ALARM || (how in setOf("armed", "disarmed") && whole(target)) -> when {
                    locks || opens -> null
                    how in setOf("armed", "disarmed") || certain(target) -> GuardOrder(Wish.Tell(Asked.ALARM), Kind.ALARM, target)
                    clock(target) -> null
                    else -> GuardOrder(Wish.Tell(Asked.ALARM), Kind.ALARM, target, certain = false)
                }
                !locks && !opens -> null
                about != null -> GuardOrder(Wish.Tell(if (locks || about == Kind.LOCK) Asked.BOLT else Asked.LEAF), about, target)
                whole(target) -> if (locks) GuardOrder(Wish.Tell(Asked.BOLT), null, target) else null
                else -> GuardOrder(Wish.Tell(if (locks) Asked.BOLT else Asked.LEAF), null, target, byName = true)
            }
        }

        private fun command(words: List<String>): GuardOrder? {
            val verb = words[0]
            val rest = words.drop(1)
            return alarm(verb, rest) ?: way(if (verb == "pull" && (rest.first() == "up" || rest.last() == "up")) "raise" else verb,
                if (rest.size < 2) rest else if (rest.first() == "up") rest.drop(1) else if (rest.last() == "up") rest.dropLast(1) else rest)
        }

        private fun way(verb: String, rest: List<String>): GuardOrder? {
            val part = PARTS.filter { rest.takeLast(it.size) == it }.maxByOrNull { it.size }?.let { rest.dropLast(it.size) } ?: LightOrder.level(rest)?.first
            // "At ten" is no percentage but a time.
            val timed = part != null && rest.getOrNull(part.size) == "at"
            val target = part ?: rest
            if (target.isEmpty() || target.size > NAMES) return null
            val about = about(target)?.takeIf { it != Kind.ALARM }
            fun order(wish: Wish) = when {
                about != null -> GuardOrder(wish, about, target)
                LightOrder.key(target).isEmpty() && "all" !in target -> null
                whole(target) -> if (verb == "lock" || verb in UNLOCKS || verb == "open" && target.any { it in HOUSE && it != "home" }) GuardOrder(wish, null, target) else null
                else -> GuardOrder(wish, null, target, byName = true)
            }
            return when {
                timed -> if (about != null && (verb == "lock" || verb in CLOSES)) order(Wish.Refuse(ONE)) else null
                // "Set the garage to 40 percent" is about its lights, and "to 20 degrees" about its heating.
                part != null -> if ((verb in OPENS + CLOSES || verb in TURN + setOf("set", "move") && target.any { it in DOORS || it in GATES }) && about != null) order(Wish.Refuse(PART)) else null
                verb in UNLOCKS -> order(Wish.Refuse(UNLOCK))
                verb in OPENS -> if (about == null && verb != "open") null else order(Wish.Refuse(OPEN))
                verb in HALTS -> if (about == null) null else order(Wish.Refuse(PART))
                verb == "lock" -> order(Wish.Do(Act.LOCK))
                verb in CLOSES -> order(Wish.Do(if (about == Kind.LOCK) Act.LOCK else Act.CLOSE))
                else -> null
            }
        }

        private fun alarm(verb: String, rest: List<String>): GuardOrder? {
            val arms = verb == "arm"
            // "Turn the alarm off", "turn off the alarm", "set the alarm to off".
            val switch = listOf(rest.first(), rest.last()).firstOrNull { it == "on" || it == "off" }.takeIf { verb in TURN || verb == "set" || verb == "shut" }
            val inner = if (switch == null) rest else (if (rest.first() == switch) rest.drop(1) else rest.dropLast(1)).let { if (it.lastOrNull() == "to") it.dropLast(1) else it }
            val off = switch == "off" || verb == "disarm" || verb in QUIET
            val on = arms || switch == "on" || verb in setOf("activate", "enable", "set") || verb in TURN
            if (!off && !on || inner.isEmpty() || inner.size > NAMES) return null
            val (target, mode) = if (off) inner to null else mode(inner, arms)
            val about = about(target)
            if (about != Kind.ALARM && !((arms || verb == "disarm") && LightOrder.key(target).all { it in ALARMS || it in PLACE })) return null
            val certain = arms || verb == "disarm" || certain(target) || (mode != null && !clock(target))
            if (!certain && clock(target)) return null
            return when {
                off -> GuardOrder(Wish.Refuse(DISARM), Kind.ALARM, target, certain = certain)
                // "Set the alarm" is what one says to a clock.
                verb == "set" && switch == null && mode == null -> GuardOrder(Wish.Refuse("To turn on the alarm system, say: arm the alarm."), Kind.ALARM, target, certain = false)
                verb in TURN && switch == null && mode == null -> null
                else -> GuardOrder(Wish.Do(Act.ARM), Kind.ALARM, target, mode, certain)
            }
        }

        /** The mode at the end of [words], and the words before it: "the alarm in night mode". [free] is after "arm", which no clock is told. */
        private fun mode(words: List<String>, free: Boolean): Pair<List<String>, String?> {
            val named = words.lastOrNull() == "mode" && words.size > 1
            val said = if (named) words.dropLast(1) else words
            val mode = said.lastOrNull() ?: return words to null
            // "Arm the home" is the house.
            if (!named && (mode !in MODES || mode == "home" && said.getOrNull(said.size - 2) in setOf("the", "my", "our", "at", "whole"))) return words to null
            return said.dropLast(1).dropLastWhile { it in setOf("in", "to", "as", "on", "the") || free && it == "for" } to mode
        }
    }
}
