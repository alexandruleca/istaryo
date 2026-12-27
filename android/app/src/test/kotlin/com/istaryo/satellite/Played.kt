package com.istaryo.satellite

/** Android's recognizer, played by hand: the test says what each turn hears. */
internal class PlayedRecognizer : Recognizer {
    val turns = mutableListOf<Pair<Turn, Hears>>()
    var open = false
    val now get() = turns.last().second
    override fun listen(how: Turn, hears: Hears) {
        open = true
        turns += how to hears
    }
    override fun finish() = open
    override fun close() { open = false }
}

/** A clock and its timers, moved on by the test. */
internal class PlayedTime {
    private var clock = 0L
    private val timers = mutableListOf<Pair<Long, () -> Unit>>()

    fun now() = clock

    fun later(ms: Long, run: () -> Unit) { timers += clock + ms to run }

    fun pass(ms: Long) {
        val until = clock + ms
        while (true) {
            val due = timers.filter { it.first <= until }.minByOrNull { it.first } ?: break
            timers.remove(due)
            clock = maxOf(clock, due.first)
            due.second()
        }
        clock = until
    }
}
