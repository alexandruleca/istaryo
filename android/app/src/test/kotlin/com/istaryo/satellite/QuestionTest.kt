package com.istaryo.satellite

import android.speech.SpeechRecognizer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class QuestionTest {
    private val ear = PlayedRecognizer()
    private val time = PlayedTime()
    private val question = Question(ear, time::later, time::now)
    private val answers = mutableListOf<Pair<String, Int?>>()

    private val words = mutableListOf<String>()

    private fun ask() = question.ask({ words += it }) { text, error -> answers += text to error }

    private fun says(vararg partial: String, ms: Long = 300) = partial.forEach {
        ear.now.partial(it)
        time.pass(ms)
    }

    @Test fun theWaitDependsOnTheWords() {
        for (text in listOf("turn off the kitchen lights", "Set the study to 40 percent.", "turn the lights on", "set a timer for ten minutes", "close the bedroom blinds", "start the vacuum", "lock the front door", "close the garage", "arm the alarm in night mode", "never mind"))
            assertEquals(text, Pause.SHORT, Pause.after(text))
        for (text in listOf("What is on my board?", "tell me about the train to Brasov", "what is Codex up to", "what is it like", "Ce am de făcut mâine",
            "40 percent")) assertEquals(text, Pause.ORDINARY, Pause.after(text))
        for (text in listOf("", "set the study", "set the alarm", "lock the front door and", "turn on", "turn off the", "set the study to", "I want to know what", "remind me to", "the plan for the garden and",
            "so um", "vreau să", "spune-mi despre", "turn off the lights in")) assertEquals(text, Pause.LONG, Pause.after(text))
    }

    @Test fun aPauseInMidSentenceDoesNotEndIt() {
        ask()
        assertTrue(ear.turns.single().first.run { offline && segments && partial })
        says("I want", "I want to know what")
        ear.now.phrase("I want to know what")
        time.pass(Pause.LONG - 500)
        assertTrue(answers.isEmpty())
        says("we decided", "we decided about the garden")
        ear.now.phrase("we decided about the garden.")
        time.pass(Pause.ORDINARY)
        assertEquals(listOf("I want to know what we decided about the garden." to null), answers)
        assertFalse("the microphone is free", ear.open)
    }

    @Test fun aWholeCommandIsAnsweredAtOnce() {
        ask()
        says("turn", "turn off", "turn off the kitchen", "turn off the kitchen lights", ms = 200)
        time.pass(Pause.SHORT - 200)
        assertEquals(listOf("turn off the kitchen lights" to null), answers)
    }

    @Test fun theSameWordsAgainDoNotMakeItWaitLonger() {
        ask()
        ear.now.partial("what is on my board")
        time.pass(Pause.ORDINARY - 100)
        ear.now.phrase("What is on my board?")
        time.pass(100)
        assertEquals(listOf("What is on my board?" to null), answers)
        assertEquals("the page shows them once", listOf("what is on my board"), words)
    }

    @Test fun aRecognizerThatEndsAtThePauseIsStartedAgain() {
        ask()
        says("set the study")
        ear.now.phrase("set the study")
        ear.now.ended(null)
        assertEquals(2, ear.turns.size)
        assertTrue(answers.isEmpty())
        time.pass(1_500)
        ear.now.ended(SpeechRecognizer.ERROR_NO_MATCH)
        assertEquals("the pause goes on", 3, ear.turns.size)
        says("to 40", "to 40 percent")
        ear.now.phrase("to 40 percent")
        time.pass(Pause.SHORT)
        assertEquals(listOf("set the study to 40 percent" to null), answers)
    }

    @Test fun oneThatEndsAtOnceIsNotStartedForever() {
        ask()
        ear.now.phrase("tell me about the")
        ear.now.ended(null)
        repeat(3) { ear.now.ended(SpeechRecognizer.ERROR_NO_MATCH) }
        assertEquals(2, ear.turns.size)
        time.pass(Pause.LONG)
        assertEquals(listOf("tell me about the" to null), answers)
    }

    @Test fun partialWordsCountWhenTheResultIsEmpty() {
        ask()
        says("what is due today")
        ear.now.ended(SpeechRecognizer.ERROR_NO_MATCH)
        time.pass(Pause.ORDINARY)
        assertEquals(listOf("what is due today" to null), answers)
    }

    @Test fun theLastWordsMayStillBeCorrected() {
        ask()
        ear.now.partial("where does Ilinka live")
        time.pass(Pause.ORDINARY)
        assertTrue("it waits for the recognizer's own end", answers.isEmpty())
        ear.now.phrase("Where does Ilinca live?")
        assertEquals(listOf("Where does Ilinca live?" to null), answers)
        ask()
        ear.now.partial("where does Marek live")
        time.pass(Pause.ORDINARY + Question.LAST_WORDS_MS)
        assertEquals("where does Marek live" to null, answers.last())
    }

    @Test fun nothingHeardAndErrorsSayWhy() {
        ask()
        ear.now.ended(SpeechRecognizer.ERROR_SPEECH_TIMEOUT)
        ask()
        ear.now.ended(null)
        ask()
        ear.now.ended(SpeechRecognizer.ERROR_AUDIO)
        assertEquals(listOf("" to SpeechRecognizer.ERROR_NO_MATCH, "" to SpeechRecognizer.ERROR_NO_MATCH, "" to SpeechRecognizer.ERROR_AUDIO), answers)
        // Words said before the trouble are not lost.
        ask()
        ear.now.phrase("What is due")
        ear.now.ended(SpeechRecognizer.ERROR_NETWORK)
        assertEquals("What is due" to null, answers.last())
    }

    @Test fun withoutASpeechPackItAsksOnceMoreOnline() {
        ask()
        ear.now.ended(Speech.LANGUAGE_UNAVAILABLE)
        time.pass(0)
        assertEquals(listOf(true, false), ear.turns.map { it.first.offline })
        ear.now.ended(Speech.LANGUAGE_UNAVAILABLE)
        assertEquals(1, answers.size)
    }

    @Test fun closedItSaysNothing() {
        ask()
        says("what is on")
        val turn = ear.now
        question.close()
        turn.phrase("what is on my board")
        turn.ended(null)
        time.pass(10_000)
        assertTrue(answers.isEmpty())
        assertFalse(ear.open)
    }
}
