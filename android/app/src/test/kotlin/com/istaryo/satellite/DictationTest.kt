package com.istaryo.satellite

import android.speech.SpeechRecognizer
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class DictationTest {
    /** Android's recognizer, played by hand: the test says what each turn hears. */
    private class Ear : Recognizer {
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

    private val ear = Ear()
    private var clock = 0L
    private var allowed: Boolean? = true
    private var asked: ((Boolean) -> Unit)? = null
    private var screenOn = false
    private val timers = mutableListOf<Pair<Long, () -> Unit>>()
    private val scripts = mutableListOf<String>()
    private val dictation = Dictation(ear, { then -> allowed?.let(then) ?: run { asked = then } },
        { ms, run -> timers += clock + ms to run }, { clock }, { screenOn = it }, { scripts += it })

    private fun pass(ms: Long) {
        val until = clock + ms
        while (true) {
            val due = timers.filter { it.first <= until }.minByOrNull { it.first } ?: break
            timers.remove(due)
            clock = maxOf(clock, due.first)
            due.second()
        }
        clock = until
    }

    /** What the page heard: "token text", "token listening", or "token ended" with the problem. */
    private fun page() = scripts.map {
        val head = "dispatchEvent(new CustomEvent('ranyar-dictation',{detail:"
        assertTrue(it.startsWith(head) && it.endsWith("}))"))
        val detail = JSONObject(it.removePrefix(head).removeSuffix("}))"))
        detail.getString("token") + " " + when {
            detail.has("text") -> detail.getString("text")
            detail.has("listening") -> "listening"
            else -> "ended" + if (detail.isNull("error")) "" else ": " + detail.getString("error")
        }
    }

    private fun silence(error: Int) {
        pass(5_000)
        ear.now.ended(error)
    }

    @Test fun phrasesGoOnThroughPausesUntilStop() {
        dictation.start("a")
        assertTrue(dictation.active)
        ear.now.ready()
        ear.now.phrase("Buy milk")
        ear.now.ended(null)
        assertEquals("the next turn starts at once", 2, ear.turns.size)
        ear.now.ready()
        silence(SpeechRecognizer.ERROR_SPEECH_TIMEOUT)
        silence(SpeechRecognizer.ERROR_NO_MATCH)
        repeat(500) { silence(SpeechRecognizer.ERROR_SPEECH_TIMEOUT) }
        assertTrue(dictation.active)
        ear.now.phrase("and bread")
        assertEquals(listOf("a listening", "a Buy milk", "a and bread"), page())
        dictation.stop("a")
        assertFalse("the microphone is free", dictation.active)
        ear.now.phrase("and tea")
        ear.now.ended(null)
        assertEquals(listOf("a and tea", "a ended"), page().takeLast(2))
        assertFalse(ear.open)
        assertFalse(screenOn)
    }

    @Test fun oneTurnHandsOverSeveralPhrases() {
        dictation.start("a")
        assertTrue(ear.turns.single().first.segments)
        ear.now.phrase("One")
        ear.now.phrase("two")
        ear.now.ended(null)
        assertEquals(listOf("a One", "a two"), page())
        assertEquals(2, ear.turns.size)
        assertTrue(ear.turns.last().first.segments)
    }

    @Test fun aTurnThatEndedIsNotHeardAgain() {
        dictation.start("a")
        val first = ear.now
        first.phrase("One")
        first.ended(null)
        first.phrase("One")
        first.ended(SpeechRecognizer.ERROR_CLIENT)
        assertEquals(listOf("a One"), page())
        assertEquals(2, ear.turns.size)
    }

    @Test fun wordsReachThePageAsQuotedJson() {
        dictation.start("a")
        val said = "it's \"off\"'}}));alert(1)//\n</script>"
        ear.now.phrase(said)
        assertEquals(listOf("a $said"), page())
        assertEquals(1, scripts.single().lines().size)
    }

    @Test fun stopWithNothingSaidEndsQuietly() {
        dictation.start("a")
        dictation.stop("other")
        assertTrue(dictation.active)
        dictation.stop("a")
        ear.now.ended(SpeechRecognizer.ERROR_NO_MATCH)
        assertEquals(listOf("a ended"), page())
        dictation.stop("a")
        assertEquals(1, scripts.size)
    }

    @Test fun stopDoesNotWaitForeverForTheLastWords() {
        dictation.start("a")
        dictation.stop("a")
        pass(Dictation.FINISH_MS)
        assertEquals(listOf("a ended: Android did not send the last words. Check the end of your text."), page())
        ear.now.phrase("too late")
        assertEquals(1, scripts.size)
    }

    @Test fun anErrorIsTriedAgainAndThenTold() {
        dictation.start("a")
        repeat(Dictation.TRIES) {
            ear.now.ended(SpeechRecognizer.ERROR_NETWORK)
            assertFalse(ear.open)
            pass(Dictation.RETRY_MS * Dictation.TRIES)
            assertEquals(it + 2, ear.turns.size)
        }
        assertEquals(listOf(true, true, true, false), ear.turns.map { it.first.segments })
        assertEquals(emptyList<String>(), page())
        ear.now.ended(SpeechRecognizer.ERROR_NETWORK)
        assertEquals(listOf("a ended: Speech recognition needs the network on this phone."), page())
        assertFalse(dictation.active)
        assertFalse(screenOn)
    }

    @Test fun aPhraseBetweenErrorsStartsTheCountAgain() {
        dictation.start("a")
        repeat(10) {
            ear.now.phrase("word")
            ear.now.ended(SpeechRecognizer.ERROR_SERVER)
            pass(Dictation.RETRY_MS * Dictation.TRIES)
        }
        assertTrue(dictation.active)
        assertEquals(11, ear.turns.size)
    }

    @Test fun aRecognizerThatEndsAtOnceIsNotAskedForever() {
        dictation.start("a")
        repeat(Dictation.TRIES + 1) {
            ear.now.ended(SpeechRecognizer.ERROR_NO_MATCH)
            pass(Dictation.RETRY_MS * Dictation.TRIES)
        }
        assertEquals(Dictation.TRIES + 1, ear.turns.size)
        assertEquals(listOf("a ended: The microphone hears nothing. Try again."), page())
    }

    @Test fun aMissingSpeechPackIsAskedOnlineAndStaysOnline() {
        dictation.start("a")
        ear.now.ended(Speech.LANGUAGE_UNAVAILABLE)
        pass(0)
        assertEquals(listOf(true, false), ear.turns.map { it.first.offline })
        ear.now.phrase("One")
        ear.now.ended(null)
        assertFalse(ear.turns.last().first.offline)
        ear.now.ended(Speech.LANGUAGE_UNAVAILABLE)
        assertTrue(page().last().startsWith("a ended: Download this phone's speech pack"))
        assertTrue(page().last().endsWith("to dictate."))
    }

    @Test fun whatAnotherTryCannotHelpIsToldAtOnce() {
        for (error in listOf(SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS, Speech.NO_RECOGNIZER, Speech.TOO_MANY_REQUESTS)) {
            dictation.start("t$error")
            ear.now.ended(error)
            assertEquals("t$error ended: " + Speech.problem(error, "dictate"), page().last())
        }
        assertEquals(3, ear.turns.size)
    }

    @Test fun stopBetweenTwoTriesListensNoMore() {
        dictation.start("a")
        ear.now.ended(SpeechRecognizer.ERROR_RECOGNIZER_BUSY)
        dictation.stop("a")
        assertEquals(listOf("a ended"), page())
        pass(60_000)
        assertEquals(1, ear.turns.size)
    }

    @Test fun leavingTheScreenClosesTheMicrophoneAtOnce() {
        dictation.start("a")
        ear.now.phrase("One")
        val turn = ear.now
        dictation.close("Dictation stopped when you left Ranyar.")
        assertFalse(ear.open)
        assertFalse(dictation.active)
        assertFalse(screenOn)
        turn.phrase("two")
        turn.ended(null)
        assertEquals(listOf("a One", "a ended: Dictation stopped when you left Ranyar."), page())
        assertEquals(1, ear.turns.size)
        dictation.close("again")
        assertEquals(2, scripts.size)
    }

    @Test fun thePinOverThePageStopsItAndKeepsTheLastWords() {
        dictation.start("a")
        dictation.stop(why = "Dictation stopped while Ranyar asked for your PIN.")
        ear.now.phrase("last words")
        ear.now.ended(null)
        assertEquals(listOf("a last words", "a ended: Dictation stopped while Ranyar asked for your PIN."), page())
        dictation.start("b")
        dictation.stop("b")
        ear.now.ended(null)
        assertEquals("b ended", page().last())
    }

    @Test fun aRecordingRefusesIt() {
        dictation.start("a", "Stop the recording before dictating.")
        assertEquals(listOf("a ended: Stop the recording before dictating."), page())
        assertFalse(dictation.active)
        assertFalse(screenOn)
        assertTrue(ear.turns.isEmpty())
    }

    @Test fun thePermissionComesFirst() {
        allowed = null
        dictation.start("a")
        assertTrue(dictation.active)
        assertTrue(ear.turns.isEmpty())
        asked!!(false)
        assertEquals(listOf("a ended: Allow the microphone to dictate."), page())
        dictation.start("b")
        dictation.stop("b")
        asked!!(true)
        assertTrue("a late answer opens nothing", ear.turns.isEmpty())
        dictation.start("c")
        asked!!(true)
        assertEquals(1, ear.turns.size)
    }

    @Test fun aSecondDictationEndsTheFirst() {
        dictation.start("a")
        val first = ear.now
        dictation.start("b")
        first.phrase("for a")
        ear.now.phrase("for b")
        dictation.stop("a")
        assertTrue(dictation.active)
        assertEquals(listOf("a ended", "b for b"), page())
    }

    @Test fun theScreenStaysOnThroughPausesButNotForADictationLeftRunning() {
        dictation.start("a")
        assertTrue(screenOn)
        pass(Dictation.AWAKE_MS - 1)
        ear.now.phrase("One")
        pass(Dictation.AWAKE_MS - 1)
        assertTrue(screenOn)
        pass(1)
        assertFalse(screenOn)
        assertTrue(dictation.active)
        ear.now.phrase("two")
        assertTrue(screenOn)
        dictation.stop("a")
        ear.now.ended(null)
        assertFalse(screenOn)
        dictation.start("b")
        pass(Dictation.AWAKE_MS - 1)
        assertTrue("an earlier dictation's timer is not this one's", screenOn)
    }
}
