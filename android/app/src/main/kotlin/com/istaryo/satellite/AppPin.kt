package com.istaryo.satellite

import android.content.Context
import android.os.SystemClock
import android.provider.Settings
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64

/** Ranyar's own PIN, and the half hour one entry covers (ADR 0622): opening Ranyar, a share and the
 * actions on a laptop's agents. Times count from the device's start, sleep included, and carry which
 * start that was, so neither a changed clock nor a restart lengthens them.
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

    /** Whether the last PIN still counts. */
    fun open() = isSet && left(OPEN, OPEN_MS) > 0

    /** How long until a PIN is looked at again, in ms: 0 when it may be entered now. */
    fun waiting(): Long {
        val wait = wait(failures())
        if (wait == 0L) return 0
        val (from, until) = at(WAIT) ?: (null to 0L)
        val left = until - now()
        // After a restart the whole wait starts again: how much of it had passed is not known. More left than
        // the whole wait also tells of one, on a device without a count of starts.
        return (if (from == start() && left <= wait) left else wait - now()).coerceAtLeast(0)
    }

    /** Whether [pin] is the person's. The right one opens Ranyar for half an hour; a wrong one counts, on disk, before this returns. */
    @Synchronized fun enter(pin: String): Boolean {
        val salt = kept.get(SALT) ?: return false
        if (waiting() > 0) return false
        val right = MessageDigest.isEqual(sign(salt, pin), Base64.getDecoder().decode(kept.get(CHECK)))
        if (right) kept.put(mapOf(FAILURES to null, WAIT to null, OPEN to after(OPEN_MS)))
        else (failures() + 1).let { kept.put(mapOf(FAILURES to "$it", WAIT to after(wait(it)))) }
        return right
    }

    /** Keeps a new PIN, which opens Ranyar as entering it does. */
    @Synchronized fun set(pin: String) {
        require(fits(pin))
        val salt = Base64.getEncoder().encodeToString(ByteArray(16).also(SecureRandom()::nextBytes))
        kept.put(mapOf(SALT to salt, CHECK to Base64.getEncoder().encodeToString(sign(salt, pin)),
            FAILURES to null, WAIT to null, OPEN to after(OPEN_MS)))
    }

    private fun sign(salt: String, pin: String) = mac("$salt:$pin".toByteArray())

    private fun failures() = kept.get(FAILURES)?.toIntOrNull() ?: 0

    private fun after(ms: Long) = "${start()}:${now() + ms}"

    /** Which start of the device a kept time belongs to, and the time. */
    private fun at(key: String): Pair<Int, Long>? {
        val parts = kept.get(key)?.split(":") ?: return null
        return (parts[0].toIntOrNull() ?: return null) to (parts.getOrNull(1)?.toLongOrNull() ?: return null)
    }

    private fun left(key: String, most: Long): Long {
        val (from, until) = at(key) ?: return 0
        // Without a count of starts, a kept time may be from before a restart: it covers nothing.
        return if (from < 0 || from != start()) 0 else (until - now()).coerceIn(0, most)
    }

    companion object {
        const val SHORTEST = 4
        const val LONGEST = 12
        const val OPEN_MS = 30 * 60_000L
        const val FREE_TRIES = 4
        private const val SALT = "pin.salt"
        private const val CHECK = "pin.check"
        private const val FAILURES = "pin.failures"
        private const val WAIT = "pin.wait"
        private const val OPEN = "pin.open"

        fun fits(pin: String) = pin.length in SHORTEST..LONGEST && pin.all { it in '0'..'9' }

        /** After [failures] wrong PINs in a row: none for the first four, then 30 s, doubling up to half an hour. */
        fun wait(failures: Int): Long =
            if (failures <= FREE_TRIES) 0 else (30_000L shl (failures - FREE_TRIES - 1).coerceAtMost(6)).coerceAtMost(OPEN_MS)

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
