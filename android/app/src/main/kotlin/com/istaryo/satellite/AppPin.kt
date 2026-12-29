package com.istaryo.satellite

import android.content.Context
import android.os.SystemClock
import android.provider.Settings
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64

/** Ranyar's own PIN, and what one entry covers for as long as the person chose, half an hour unless they did
 * (ADR 0693): the actions on a laptop's agents, only until the person leaves Ranyar (ADRs 0622, 0623), and Echo's
 * answers over other apps, only until the device locks (ADR 0659).
 * An entry is never kept, so it ends with the process too.
 * Times count from the device's start, sleep included, so a changed clock does not move them; the wait after
 * wrong PINs is kept with which start that was.
 * [mac] signs with a key that never leaves the Android Keystore, so a copy of what is [kept] cannot be
 * searched for the PIN elsewhere. */
internal class AppPin(private val kept: Kept, private val mac: (ByteArray) -> ByteArray,
                      private val now: () -> Long, private val start: () -> Int) {
    /** Where it is kept. [put] returns once it is on disk; a null value removes its key. */
    interface Kept {
        fun get(key: String): String?
        fun put(values: Map<String, String?>)
    }

    val isSet get() = kept.get(CHECK) != null
    /** When the last PIN was entered; null once it counts for nothing. */
    private var entered: Long? = null

    /** The same for Echo over other apps: a time of its own, which [leave] does not end. */
    private var enteredForEcho: Long? = null

    /** How many minutes one entry counts, 0 to ask every time. Read at each question, so a new choice reaches the last entry too. */
    val minutes get() = kept.get(MINUTES)?.toIntOrNull()?.takeIf { it in CHOICES } ?: USUAL

    private fun age(entered: Long?) = entered?.let { now() - it }?.takeIf { it in 0 until minutes * 60_000L }

    /** Whether the last PIN still counts. */
    fun open() = age() != null

    /** Whether it covers a message to an agent now. One that is to count as the person's own [words] takes a PIN of the
     * last half hour: the laptops take no older one so, whatever the person chose here (ADR 0629). */
    fun covers(words: Boolean) = age()?.let { !words || it < WORDS_MS } ?: false

    /** Whether Echo over other apps may answer (ADR 0659). It opens nothing else: not Ranyar, a share or an agent's action. */
    fun openForEcho() = age(enteredForEcho) != null

    /** The person chose how long an entry counts. A shorter time counts at once, for the last entry too. A longer one
     * counts only once [ask] had them enter the PIN: whoever holds the open device could choose it otherwise. */
    fun choose(minutes: Int, ask: (then: () -> Unit) -> Unit) {
        if (minutes !in CHOICES) return
        fun keep() = kept.put(mapOf(MINUTES to "$minutes"))
        if (minutes < this.minutes) keep() else if (minutes > this.minutes) ask(::keep)
    }

    /** The device was locked: the last PIN counts for nothing more. */
    fun locked() {
        leave()
        enteredForEcho = null
    }

    /** How long ago the PIN that counts now was entered, in ms; null when none does. A message sent under it tells the
     * laptop so, which can take it as the person's own words (ADR 0629). An age, since the clock may be wrong. */
    fun age(): Long? = age(entered)

    /** The person left Ranyar: the next opening, share or action asks again. Echo still answers under [enteredForEcho]. */
    fun leave() { entered = null }

    /** How long until a PIN is looked at again, in ms: 0 when it may be entered now. */
    fun waiting(): Long {
        val wait = wait(failures())
        if (wait == 0L) return 0
        val (from, end) = waitUntil() ?: (null to 0L)
        val left = end - now()
        // After a restart the whole wait starts again: how much of it had passed is not known. More left than
        // the whole wait also tells of one, on a device without a count of starts.
        return (if (from == start() && left <= wait) left else wait - now()).coerceAtLeast(0)
    }

    /** Whether [pin] is the person's. The right one counts for [minutes] or until [leave]; a wrong one counts, on disk, before this returns. */
    @Synchronized fun enter(pin: String): Boolean {
        val salt = kept.get(SALT) ?: return false
        if (waiting() > 0) return false
        val right = MessageDigest.isEqual(sign(salt, pin), Base64.getDecoder().decode(kept.get(CHECK)))
        if (right) {
            kept.put(mapOf(FAILURES to null, WAIT to null))
            counts()
        } else (failures() + 1).let { kept.put(mapOf(FAILURES to "$it", WAIT to "${start()}:${now() + wait(it)}")) }
        return right
    }

    /** Keeps a new PIN, which counts as entering it does. */
    @Synchronized fun set(pin: String) {
        require(fits(pin))
        val salt = Base64.getEncoder().encodeToString(ByteArray(16).also(SecureRandom()::nextBytes))
        kept.put(mapOf(SALT to salt, CHECK to Base64.getEncoder().encodeToString(sign(salt, pin)),
            FAILURES to null, WAIT to null))
        counts()
    }

    private fun counts() {
        entered = now()
        enteredForEcho = entered
    }

    private fun sign(salt: String, pin: String) = mac("$salt:$pin".toByteArray())

    private fun failures() = kept.get(FAILURES)?.toIntOrNull() ?: 0

    /** Which start of the device the kept wait belongs to, and its end. */
    private fun waitUntil(): Pair<Int, Long>? {
        val parts = kept.get(WAIT)?.split(":") ?: return null
        return (parts[0].toIntOrNull() ?: return null) to (parts.getOrNull(1)?.toLongOrNull() ?: return null)
    }

    companion object {
        const val SHORTEST = 4
        const val LONGEST = 12
        /** How many minutes an entry may count (ADR 0693). */
        val CHOICES = listOf(0, 5, 15, 30, 60, 120, 240)
        const val USUAL = 30
        /** How old a PIN laptops take for the person's own words: person_words.PIN_SECONDS there. */
        const val WORDS_MS = 30 * 60_000L
        const val FREE_TRIES = 4
        private const val LONGEST_WAIT = 30 * 60_000L
        private const val MINUTES = "pin.minutes"
        private const val SALT = "pin.salt"
        private const val CHECK = "pin.check"
        private const val FAILURES = "pin.failures"
        private const val WAIT = "pin.wait"

        fun fits(pin: String) = pin.length in SHORTEST..LONGEST && pin.all { it in '0'..'9' }

        /** After [failures] wrong PINs in a row: none for the first four, then 30 s, doubling up to half an hour. */
        fun wait(failures: Int): Long =
            if (failures <= FREE_TRIES) 0 else (30_000L shl (failures - FREE_TRIES - 1).coerceAtMost(6)).coerceAtMost(LONGEST_WAIT)

        fun of(context: Context): AppPin {
            val app = context.applicationContext
            val prefs = app.getSharedPreferences("unlock", Context.MODE_PRIVATE)
            return AppPin(object : Kept {
                override fun get(key: String) = prefs.getString(key, null)
                override fun put(values: Map<String, String?>) {
                    // commit, not apply: a wrong try must be on disk before the person learns it was wrong.
                    val saved = prefs.edit().apply { values.forEach { (key, value) -> putString(key, value) } }.commit()
                    check(saved) { "The PIN could not be kept" }
                }
            }, { keystoreMac("istaryo.pin.v1", it) }, SystemClock::elapsedRealtime,
                { Settings.Global.getInt(app.contentResolver, Settings.Global.BOOT_COUNT, -1) })
        }
    }
}

/** What the lock screen asks next. Nothing here touches Android, which proves the person for [PROVE]. */
internal class PinFlow(private val pin: AppPin, private val change: Boolean = false) {
    enum class Step {
        /** No PIN yet, or a forgotten one: the device's own screen lock says who this is. */
        PROVE,
        ENTER, CHOOSE, REPEAT, DONE
    }

    enum class Note { WRONG, DIFFERENT }

    var step = if (pin.isSet) Step.ENTER else Step.PROVE
        private set
    /** Why the last digits were not taken. */
    var note: Note? = null
        private set
    private var first: String? = null

    /** The person passed the device's screen lock, so they may choose a PIN. */
    fun proved() = go(Step.CHOOSE)

    fun submit(digits: String) {
        if (!AppPin.fits(digits)) return
        when (step) {
            Step.ENTER -> when {
                pin.waiting() > 0 -> go(Step.ENTER)
                !pin.enter(digits) -> go(Step.ENTER, Note.WRONG)
                else -> go(if (change) Step.CHOOSE else Step.DONE)
            }
            Step.CHOOSE -> {
                first = digits
                go(Step.REPEAT)
            }
            Step.REPEAT -> if (digits == first) {
                pin.set(digits)
                go(Step.DONE)
            } else go(Step.CHOOSE, Note.DIFFERENT)
            Step.PROVE, Step.DONE -> {}
        }
    }

    private fun go(next: Step, why: Note? = null) {
        step = next
        note = why
        if (next != Step.REPEAT) first = null
    }
}
