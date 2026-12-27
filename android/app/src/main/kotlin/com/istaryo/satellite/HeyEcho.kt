package com.istaryo.satellite

import android.Manifest
import android.annotation.SuppressLint
import android.app.role.RoleManager
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.os.BatteryManager
import android.os.Build
import android.os.SystemClock
import android.provider.AlarmClock
import android.speech.SpeechRecognizer
import android.util.Log
import kotlin.math.sqrt
import org.json.JSONObject

/** "Hey Echo" (ADR 0647): whether the person wants it, and what Android still needs for it. [HeyEchoService] listens. */
@SuppressLint("UseKtx") // The app does not depend on core-ktx for its edit { } helper.
internal object HeyEcho {
    /** What the person asked aloud, until Ranyar is unlocked and its page takes it. */
    val asked = Asked(SystemClock::elapsedRealtime)

    private fun prefs(context: Context) = context.getSharedPreferences("hey-echo", Context.MODE_PRIVATE)

    /** Off until the person turns it on. */
    fun on(context: Context) = prefs(context).getBoolean("on", false)

    fun turn(context: Context, on: Boolean) {
        prefs(context).edit().putBoolean("on", on).apply()
        HeyEchoService.follow()
    }

    /** Android's own recognizer on the device reads the sound Ranyar hands it, from Android 13. */
    fun available(context: Context) = Build.VERSION.SDK_INT >= 33 && SpeechRecognizer.isOnDeviceRecognitionAvailable(context)

    /** Android lets only the assistant the person chose use the microphone from the background. */
    fun assistant(context: Context) = context.getSystemService(RoleManager::class.java).isRoleHeld(RoleManager.ROLE_ASSISTANT)

    fun microphone(context: Context) =
        context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    fun charging(context: Context) = (context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        ?.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) ?: 0) != 0

    /** The page's Hey Echo card. */
    fun card(context: Context): String = JSONObject().put("available", available(context)).put("on", on(context))
        .put("assistant", assistant(context)).put("microphone", microphone(context)).put("charging", charging(context))
        .put("listening", HeyEchoService.listening).put("problem", HeyEchoService.problem).toString()

    /** One question, kept in memory for as long as it takes to unlock. */
    class Asked(private val clock: () -> Long) {
        /** [said] is what Echo did about it already, which the page only shows and says. */
        data class Kept(val question: String, val said: String?)

        private var kept: Kept? = null
        private var at = 0L
        val waits get() = kept != null && clock() - at < KEPT_MS

        fun keep(text: String, said: String? = null): Kept {
            at = clock()
            return Kept(text, said).also { kept = it }
        }

        /** Whether [mine] still waited; it does no more. */
        fun drop(mine: Kept): Boolean = (kept === mine).also { if (it) kept = null }

        fun take(): Kept? = kept.takeIf { waits }.also { kept = null }
    }

    private const val KEPT_MS = 2 * 60_000L
}

/** Finds speech in the microphone's sound, as the desktop's VoiceGate does (voice-client.ts): a burst begins once the
 * sound stays above the room's own noise, and ends after a pause. Fed 20 ms of 16 kHz sound at a time. Tuned to a
 * tablet, whose microphone hears a voice across the room at 3 to 7 times the noise. */
internal class SoundGate {
    enum class Step { QUIET, BEGAN, GOES_ON, ENDED }

    private var noise = .003
    // How loud the burst's speaker is: a rustle far below it does not hold the burst open.
    private var loudest = 0.0
    private var onset = 0
    private var silence = 0
    private var frames = 0
    private var active = false
    private val before = ArrayDeque<ShortArray>()

    /** The last 0.7 s before a burst was noticed, its first sound included. */
    fun lead(): List<ShortArray> = before.toList()

    fun feed(frame: ShortArray): Step {
        val level = sqrt(frame.sumOf { val v = it / 32768.0; v * v } / frame.size)
        val voiced = level > maxOf(QUIETEST, noise * 2)
        if (!active) {
            before += frame.copyOf()
            if (before.size > LEAD) before.removeFirst()
            onset = if (voiced) onset + 1 else 0
            if (!voiced) noise = minOf(.02, noise * .98 + level * .02)
            if (onset < ONSET) return Step.QUIET
            active = true
            loudest = level
            frames = before.size
            silence = 0
            return Step.BEGAN
        }
        frames++
        loudest = maxOf(loudest * FADE, level)
        silence = if (voiced && level > loudest * FAINT) 0 else silence + 1
        if (silence < PAUSE && frames < LONGEST) return Step.GOES_ON
        reset()
        return Step.ENDED
    }

    /** The next sound begins a burst of its own. */
    fun reset() {
        active = false
        onset = 0
        before.clear()
    }

    companion object {
        const val FRAME = 320
        const val FRAME_MS = 20
        private const val QUIETEST = .004
        private const val ONSET = 5
        // The phrase's soft beginning may pass unnoticed, so all of it is handed over.
        private const val LEAD = 35
        private const val PAUSE = 40
        private const val FAINT = .2
        private const val FADE = .995
        private const val LONGEST = 20_000 / FRAME_MS
    }
}

/** "Hey Echo" in what a recognizer heard, by the desktop's rules (imprint/wake.py): a greeting, then Echo, within the
 * first four words. Recognizers write Echo as "Ecco" or "Gecko", or run the two together. From across a room a soft
 * "Hey" is often lost, so Echo as the very first word counts too. */
internal object WakePhrase {
    private val GREETINGS = setOf("hey", "hay", "hi", "hai", "high", "ok", "okay", "hello", "he", "here", "there")
    private val NAME = Regex("^(?:g?e|i|a)(?:c|cc|ch|k|kk|ck|kh)o(?:s|es|'s)?$")
    private val ALONE = Regex("^e(?:ch|cc|k|kk)o$")
    private val MERGED = Regex("^(?:hey|hay|hi|he|hai|here)[eai]?(?:cho|cco|co|ko|kko|cko|kho)$")
    private val WORD = Regex("[a-z']+", RegexOption.IGNORE_CASE)
    private val NOTHING = setOf("stop", "cancel", "never mind", "nevermind", "nothing", "be quiet", "quiet", "thanks", "thank you")

    /** What follows the phrase in [text], or null without the phrase. */
    fun after(text: String): String? {
        val words = WORD.findAll(text).take(4).map { it.value.lowercase() to it.range.last + 1 }.toList()
        val first = words.firstOrNull() ?: return null
        val end = if (MERGED.matches(first.first) || ALONE.matches(first.first)) first else words.zipWithNext().firstOrNull { (greeting, name) ->
            greeting.first in GREETINGS && NAME.matches(name.first)
        }?.second ?: return null
        return text.substring(end.second).trimStart(' ', ',', '.', ';', ':', '!', '?', '-', '—').trim().take(2_000)
    }

    /** The person wants nothing more. */
    fun nothing(question: String) = question.lowercase().trim(' ', '.', '!') in NOTHING
}

/** What to do about a burst of speech, from the words heard so far. */
internal sealed interface Heard {
    /** Too early to say, or the person still speaks. */
    data object More : Heard
    /** Not for Echo: what was heard is forgotten. */
    data object Nothing : Heard
    /** The phrase alone: the question comes next. */
    data object Called : Heard
    data class Asked(val question: String) : Heard

    companion object {
        /** The phrase is looked for only in the first words, so a talk between people is not followed further. */
        const val DECIDED_MS = 3_000

        /** [called]: the phrase came just before, so this is the question. [over]: the person stopped speaking. */
        fun of(text: String, ms: Int, over: Boolean, called: Boolean): Heard {
            val question = WakePhrase.after(text)
            return when {
                question == null && !called -> if (over || ms > DECIDED_MS) Nothing else More
                !over -> More
                else -> (question ?: text.trim()).let {
                    if (it.isNotEmpty()) Asked(it) else if (question != null) Called else Nothing
                }
            }
        }
    }
}

/** A timer asked for aloud. English, as the lights' commands. */
internal data class TimerOrder(val seconds: Int) {
    /** "10 minutes", "1 hour and 30 minutes". */
    fun spoken(): String {
        val parts = listOf(seconds / 3600 to "hour", seconds / 60 % 60 to "minute", seconds % 60 to "second")
            .filter { it.first > 0 }.map { (count, unit) -> "$count $unit${if (count == 1) "" else "s"}" }
        return if (parts.size < 2) parts.joinToString() else parts.dropLast(1).joinToString(", ") + " and " + parts.last()
    }

    /** Has the device's clock app keep it; what Echo says about that. */
    fun set(context: Context) = try {
        context.startActivity(Intent(AlarmClock.ACTION_SET_TIMER).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            .putExtra(AlarmClock.EXTRA_LENGTH, seconds).putExtra(AlarmClock.EXTRA_SKIP_UI, true))
        "Timer set for ${spoken()}."
    } catch (error: RuntimeException) {
        Log.w("Istaryo", "No timer was set (${error.javaClass.simpleName})")
        "This device has no clock app that sets timers."
    }

    companion object {
        private val UNITS = mapOf("second" to 1, "seconds" to 1, "sec" to 1, "secs" to 1, "minute" to 60, "minutes" to 60, "min" to 60,
            "mins" to 60, "hour" to 3600, "hours" to 3600)
        // All that may stand beside the time, so "how long is a ten minute timer in seconds" is not one.
        private val AROUND = setOf("set", "start", "put", "make", "give", "me", "a", "an", "the", "timer", "for", "of", "on", "in", "and",
            "please", "now", "can", "could", "will", "would", "you", "new", "another", "countdown")
        private const val LONGEST = 24 * 3600

        /** Null when [text] asks for no timer, or for one without a time that makes sense. */
        fun of(text: String): TimerOrder? {
            val words = Spoken.words(text)
            if ("timer" !in words && "countdown" !in words) return null
            var seconds = 0
            var at = 0
            while (at < words.size) {
                val (value, used) = Spoken.number(words.drop(at)) ?: when (words[at]) {
                    "a", "an" -> 1 to 1
                    "half" -> 0 to 0
                    in AROUND -> { at++; continue }
                    else -> return null
                }
                val half = words[at] == "half" && words.getOrNull(at + 1) in setOf("a", "an")
                val unit = UNITS[words.getOrNull(at + if (half) 2 else used)]
                when {
                    half && unit != null -> { seconds += unit / 2; at += 3 }
                    half -> return null
                    unit != null -> {
                        seconds += value * unit
                        at += used + 1
                        // "an hour and a half".
                        if (words.drop(at).take(3) == listOf("and", "a", "half")) { seconds += unit / 2; at += 3 }
                    }
                    words[at] in AROUND -> at++
                    else -> return null
                }
                if (seconds > LONGEST) return null
            }
            return if (seconds > 0) TimerOrder(seconds) else null
        }
    }
}

/** Numbers as people say them and recognizers write them. */
internal object Spoken {
    private val SMALL = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen " +
        "sixteen seventeen eighteen nineteen").split(" ").withIndex().associate { it.value to it.index }
    private val TENS = listOf("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety").withIndex()
        .associate { it.value to it.index * 10 + 20 }

    fun words(text: String) = text.lowercase().replace(Regex("['’]"), "").split(Regex("[^\\p{L}\\p{N}]+")).filter { it.isNotEmpty() }

    /** The number [words] begin with, up to 999, and how many of them it takes. */
    fun number(words: List<String>): Pair<Int, Int>? {
        val first = words.firstOrNull() ?: return null
        first.toIntOrNull()?.let { return if (it in 0..999) it to 1 else null }
        SMALL[first]?.let { return it to 1 }
        val ten = TENS[first] ?: return null
        val one = SMALL[words.getOrNull(1)]?.takeIf { it in 1..9 } ?: return ten to 1
        return ten + one to 2
    }
}
