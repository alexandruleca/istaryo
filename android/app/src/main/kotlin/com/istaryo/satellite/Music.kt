package com.istaryo.satellite

/** A speaker of the person's Google home that has Google's own assistant. [volume] is in percent, null when it does not say. */
internal data class Speaker(val id: String, override val name: String, override val room: String?, val volume: Int?,
    /** Several that play as one (ADR 0675). It has no assistant of its own. */
    val group: Boolean = false,
    /** Google does not reach it. */
    val away: Boolean = false,
) : Placed {
    /** Many homes call each of them "Speaker". */
    override val called get() = if (room != null && bare(name, MusicOrder.KIND).isEmpty()) "$room ${name.lowercase()}" else name
}

/** What a speaker's own assistant is asked, in words (ADR 0655). That assistant takes any sentence, and could open a door or
 * send a message as the person who connected the home. So only this class makes one: one of four that are fixed, or "play" and
 * a few plain words that name nothing else in a home and begin no second order. */
internal class SpeakerRequest private constructor(val sentence: String) {
    /** The same on a group of speakers, which a speaker's assistant knows by its [name] (ADR 0675). Null when the name could be more than one. */
    fun on(name: String): SpeakerRequest? {
        val words = Spoken.words(name)
        if (words.isEmpty() || words.size > NAME || words.any { it in HOME || it in ORDERS || it in AND || it in WHILE }) return null
        return SpeakerRequest("$sentence on ${words.joinToString(" ")}")
    }

    companion object {
        val STOP = SpeakerRequest("stop the music")
        val PAUSE = SpeakerRequest("pause the music")
        val RESUME = SpeakerRequest("resume the music")
        val NEXT = SpeakerRequest("play the next song")

        private const val WORDS = 12
        private const val LETTERS = 80
        private const val NAME = 5
        /** What follows "and" is part of a name, such as "Simon and Garfunkel", or refused. */
        private const val AFTER_AND = 4

        // Refused wherever they stand, though a band may be called so.
        private val HOME = ("door doors doorbell lock locks unlock unlocks gate gates garage window windows blind blinds curtain curtains shutter shutters " +
            "alarm alarms camera cameras light lights lamp lamps bulb bulbs thermostat thermostats heating heater temperature oven stove cooker kettle " +
            "plug plugs outlet outlets socket sockets vacuum sprinkler sprinklers siren security disarm tv television " +
            "google assistant gemini alexa siri routine routines broadcast intercom voicemail message messages password pin " +
            "ușa poarta garajul descuie deschide").split(" ").toSet()
        private val AND = setOf("and", "then", "also", "plus", "afterwards", "next", "si", "și", "und", "et")
        private val WHILE = setOf("when", "while", "after", "before", "once", "until", "if", "so", "but", "or")
        // How a second order begins.
        private val ORDERS = ("open close shut turn switch set start stop run activate deactivate enable disable arm call phone dial ring text send email " +
            "write reply buy order purchase pay book reserve add create make delete remove cancel clear remind remember tell ask say announce read show " +
            "find search look get give let put take bring raise lower increase decrease dim brighten change adjust mute unmute install connect disconnect " +
            "pair share invite record navigate wake schedule water feed clean charge brew cook preheat heat warm cool use check launch transfer " +
            "aprinde stinge închide inchide sună suna trimite").split(" ").toSet()

        /** "Play" and [words], or null when they could be more than music. [said] is the whole sentence as it was heard, for its full stops. */
        fun play(words: List<String>, said: String): SpeakerRequest? {
            if (words.isEmpty() || words.size > WORDS || words.sumOf { it.length } > LETTERS || words.any { it in HOME }) return null
            if (words.withIndex().any { (i, word) ->
                val rest = words.drop(i + 1)
                (word == "then" && rest.isNotEmpty()) || (word in AND && rest.size > AFTER_AND) || ((word in AND || word in WHILE) && rest.any { it in ORDERS })
            }) return null
            // "Play jazz. Call my sister."
            val sentences = said.split(Regex("[.,;:!?&\\n]+")).map(Spoken::words)
            val music = sentences.indexOfFirst { "play" in it }
            if (sentences.drop(music + 1).any { sentence -> sentence.any { it in ORDERS } }) return null
            return SpeakerRequest("play " + words.joinToString(" "))
        }
    }
}

/** One spoken command about music: what to ask of a speaker, or how loud it is (ADR 0655). English, by the rules of [LightOrder]. */
internal class MusicOrder private constructor(
    private val wish: Wish,
    /** The words that name the speaker; null when they are among what to play. */
    private val place: List<String>?,
    /** The words may be about something else: when they name no speaker, Chat gets them. */
    private val guess: Boolean = false,
) : HomeOrder {
    private sealed interface Wish {
        data class Play(val words: List<String>, val said: String) : Wish
        data class Ask(val request: SpeakerRequest) : Wish
        data class Volume(val percent: Int) : Wish
        data class Louder(val by: Int) : Wish
    }

    override val sure get() = !guess

    override fun with(text: String): MusicOrder? {
        val words = LightOrder.plain(text)
        val name = if (words.size > 1 && words.last() in setOf("one", "ones")) words.dropLast(1) else words
        return if (name.isEmpty()) null else MusicOrder(wish, name, guess = true)
    }

    override fun plan(home: HomeLights, then: (Result<LightPlan?>) -> Unit) = home.speakers { then(it.map(::plan)) }

    /** What to do with these [speakers]; null when the words name none of them and may be about something else. */
    fun plan(speakers: List<Speaker>): LightPlan? {
        val (music, there) = if (wish is Wish.Play) split(wish.words, speakers) else emptyList<String>() to emptyList()
        val tail = place ?: there
        // Before anything else: such a sentence is never asked about, nor completed.
        val request = when (wish) {
            is Wish.Ask -> wish.request
            is Wish.Play -> SpeakerRequest.play(music.ifEmpty { listOf("some", "music") }, wish.said) ?: return LightPlan.Say(REFUSED)
            is Wish.Volume -> if (wish.percent in 0..100) null else return LightPlan.Say("Choose a volume from 0 to 100 percent.")
            is Wish.Louder -> null
        }
        if (speakers.isEmpty()) return if (guess) null else LightPlan.Say("Google Home shared no speaker with Ranyar.")
        val words = bare(tail, KIND)
        val single = speakers.filter { !it.group }
        // "The home speakers": a group by its name, or by the words alone where Google shared none of that name.
        val said = LightOrder.key(tail) - setOf("music", "sound", "volume")
        val group = speakers.firstOrNull { it.group && plain(LightOrder.key(it.name)) == plain(said) }
        val called = group?.name ?: said.joinToString(" ").takeIf { said.lastOrNull() == "speakers" && said.size > 1 && named(speakers, said.toList(), KIND).first.isEmpty() }
        if (request != null && !guess && called != null) {
            val host = single.firstOrNull { !it.away } ?: single.firstOrNull() ?: return LightPlan.Say("Google Home shared no speaker with Ranyar that could play on $called.")
            return LightPlan.Play(listOf(host), request.on(called) ?: return LightPlan.Say(REFUSED))
        }
        val (named, together) = if (group != null) listOf(group) to false else named(speakers, tail, KIND)
        if (words.isNotEmpty() && named.isEmpty()) return if (guess) null else LightPlan.Say("I found no speaker or room called ${words.joinToString(" ")}.")
        // Two speakers would play one song out of step.
        val every = wish !is Wish.Play && (together || tail.any { it in setOf("all", "every", "everywhere", "both") })
        val meant = named.ifEmpty { if (every || single.size == 1) single else speakers }
        if (meant.size > 1 && !every) return LightPlan.Ask("Which speaker? I found ${LightPlan.names(meant)}.")
        if (request != null) return LightPlan.Play(meant, request)
        return LightPlan.Volume(meant.map { speaker ->
            speaker to if (wish is Wish.Volume) wish.percent else (speaker.volume ?: return LightPlan.Say("${speaker.called} does not say how loud it is. Say a percentage."))
                .plus((wish as Wish.Louder).by).coerceIn(0, 100)
        })
    }

    companion object {
        /** Words that tell no speaker from another. */
        val KIND = setOf("speaker", "speakers", "music", "sound", "volume", "it", "them", "room", "rooms", "house", "home", "everywhere", "here")
        const val REFUSED = "I only pass music on to a speaker, one thing at a time, and that sounds like more. I have asked it nothing."

        private fun plain(words: Set<String>) = words.map { if (it == "speakers") "speaker" else it }.toSet()

        private const val STEP = 10
        private val SPEAKER = setOf("speaker", "speakers")
        private val SOUND = setOf("music", "volume", "sound") + SPEAKER
        private val AT = setOf("on", "in", "through", "from", "over", "at", "to", "via")
        // Songs, where it can only be about what plays: "continue the song" may be about a text.
        private val TRACK = setOf("song", "songs", "track", "tune", "playing", "playback", "radio", "podcast", "album", "playlist")
        // What Chat can play, and what is no music.
        private val NO_MUSIC = Regex("^(?:the (?:role|part)|(?:a |an |some )?(?:\\w+ )?(?:game|games|role|video|videos|movie|film|recording|recordings|note|notes)|back|(?:the )?devils?|along|dumb|20|twenty|with|chess|cards)\\b| with me$")
        private val UP = setOf("raise", "increase")
        private val DOWN = setOf("lower", "reduce", "decrease")
        private val VOLUME = UP + DOWN + setOf("set", "turn", "put", "change", "make", "bring", "volume")

        /** What to play, and the words after it that name one of the [speakers], or that say "speaker". */
        private fun split(words: List<String>, speakers: List<Speaker>): Pair<List<String>, List<String>> {
            val tails = words.indices.filter { words[it] in AT && words.getOrNull(it + 1) !in AT }.map { words.take(it) to words.drop(it + 1) }
            return tails.firstOrNull { (_, tail) -> bare(tail, KIND).isNotEmpty() && named(speakers, tail, KIND).first.isNotEmpty() }
                ?: tails.lastOrNull { (_, tail) -> tail.lastOrNull() in SPEAKER } ?: (words to emptyList())
        }

        fun of(text: String): MusicOrder? {
            val words = LightOrder.plain(text)
            val verb = words.firstOrNull() ?: return null
            val rest = words.drop(1)
            return when {
                verb == "play" && rest.take(2).minus("the").firstOrNull() == "next" -> control(SpeakerRequest.NEXT, rest - "next")
                verb == "play" -> if (rest.isEmpty() || NO_MUSIC.containsMatchIn(rest.joinToString(" "))) null else MusicOrder(Wish.Play(rest, text), null)
                verb in setOf("next", "skip") -> control(SpeakerRequest.NEXT, rest.filter { it !in setOf("this", "to", "next") })
                verb in setOf("stop", "end") -> control(SpeakerRequest.STOP, rest)
                verb == "pause" -> control(SpeakerRequest.PAUSE, rest)
                verb in setOf("resume", "continue", "unpause") -> if (rest.any { it in setOf("song", "songs", "track", "album", "playlist") }) null else control(SpeakerRequest.RESUME, rest)
                verb in setOf("turn", "switch") && "off" in rest && "music" in rest -> control(SpeakerRequest.STOP, rest - "off")
                verb in VOLUME -> loud(words)
                else -> null
            }
        }

        /** "Stop the music in the kitchen", "pause the kitchen speaker": the words must speak of what plays. */
        private fun control(request: SpeakerRequest, target: List<String>): MusicOrder? {
            val about = target.withIndex().any { (i, word) -> (word in SOUND - "volume" || word in TRACK) && (i == target.lastIndex || target[i + 1] in AT || target[i + 1] in SOUND) }
            return if (about) MusicOrder(Wish.Ask(request), target.filter { it !in TRACK }, guess = target.size > 7) else null
        }

        /** "Set the volume to 40 percent in the kitchen", "turn the music down", "lower the volume by 20 percent". */
        private fun loud(heard: List<String>): MusicOrder? {
            val words = heard.map { when (it) { "louder" -> "up"; "quieter", "softer" -> "down"; else -> it } }
            // The speaker may be named after the number.
            val cut = words.indices.lastOrNull { words[it] in setOf("on", "in", "of") && LightOrder.level(words.take(it)) != null }
            val head = if (cut == null) words else words.take(cut)
            val level = LightOrder.level(head)
            val named = ((level?.first ?: head) + words.drop(cut?.plus(1) ?: words.size)).let { if (it.firstOrNull() == "volume") it else it.drop(1) }
            if (named.none { it in SOUND } || named.size > 8 || "off" in named) return null
            fun way(word: String) = named.withIndex().any { (i, at) -> at == word && (i == 0 || i == named.lastIndex || named[i - 1] in SOUND) }
            val way = if (words[0] in UP || way("up")) 1 else if (words[0] in DOWN || way("down")) -1 else 0
            val place = named.filter { it !in setOf("up", "down", "by") }
            return when {
                level != null && ("to" in head || "at" in head || way == 0) -> if ("by" in named) null else MusicOrder(Wish.Volume(level.second), place)
                way != 0 -> MusicOrder(Wish.Louder(way * (level?.second ?: STEP)), place)
                else -> null
            }
        }
    }
}
