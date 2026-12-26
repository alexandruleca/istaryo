package com.istaryo.satellite

import android.speech.SpeechRecognizer
import javax.crypto.AEADBadTagException
import javax.crypto.KeyGenerator
import org.junit.Assert.*
import org.junit.Test

class EchoShareTest {
    @Test fun onlyANonEmptyPlainTextSendIsShared() {
        assertEquals("https://example.org/a", Shared.text("android.intent.action.SEND", "text/plain", "  https://example.org/a\n"))
        assertEquals("note", Shared.text("android.intent.action.SEND", "text/plain; charset=utf-8", "note"))
        assertNull(Shared.text("android.intent.action.VIEW", "text/plain", "note"))
        assertNull(Shared.text("android.intent.action.SEND", "image/png", "note"))
        assertNull(Shared.text("android.intent.action.SEND", "text/plain", "   "))
        assertNull(Shared.text("android.intent.action.SEND", "text/plain", null))
        assertNull(Shared.text("android.intent.action.SEND", "text/plain", "x".repeat(Shared.LIMIT + 1)))
    }

    @Test fun theConfirmationShowsAShortPreviewAndTheOutcomeNamesTheLaptop() {
        assertEquals(160, Shared.preview("y".repeat(500)).length)
        assertEquals("Saved to Laptop.", Shared.outcome("sent", "Laptop", ""))
        assertTrue(Shared.outcome("waiting", "", "").startsWith("Kept on this phone"))
        assertTrue(Shared.outcome("unconfirmed", "Laptop", "late").startsWith("Laptop did not confirm"))
        assertEquals("Nothing stored", Shared.outcome("failed", "Laptop", "Nothing stored"))
    }

    @Test fun longAnswersAreReadInPiecesCutBetweenSentencesOrWords() {
        val answer = "First sentence here. Second one follows, and then a much longer third sentence ends it."
        val pieces = Speech.chunks(answer, 30)
        assertTrue(pieces.all { it.length <= 30 && it.isNotBlank() })
        assertEquals(answer.split(' ').filter { it.isNotEmpty() }, pieces.joinToString(" ").split(' '))
        assertEquals(listOf("First sentence here."), Speech.chunks("  First sentence here.  ", 4000))
        assertEquals(listOf("abcd", "efgh", "ij"), Speech.chunks("abcdefghij", 4))
        assertTrue(Speech.chunks("   ", 10).isEmpty())
    }

    @Test fun aMissingOfflineSpeechPackIsAskedAgainOnlineOnce() {
        assertTrue(Speech.retryOnline(13, offline = true))
        assertTrue(Speech.retryOnline(12, offline = true))
        assertFalse(Speech.retryOnline(13, offline = false))
        assertFalse(Speech.retryOnline(SpeechRecognizer.ERROR_NO_MATCH, offline = true))
        assertTrue(Speech.problem(13).startsWith("Download this phone's speech pack"))
    }

    @Test fun recognizerErrorsAreExplained() {
        assertEquals("Echo heard nothing. Try again.", Speech.problem(SpeechRecognizer.ERROR_SPEECH_TIMEOUT))
        assertEquals("Allow the microphone to talk to Echo.", Speech.problem(SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS))
        assertEquals("Speech recognition failed (error 99).", Speech.problem(99))
        assertEquals("Allow the microphone to dictate.", Speech.problem(SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS, "dictate"))
        assertTrue(Speech.problem(Speech.NO_RECOGNIZER).startsWith("This phone has no speech recognition."))
    }

    @Test fun theCloudConnectionIsSealedForItsOwnEntry() {
        val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        val sealed = PairEnvelope.seal(key, "connection", """{"kind":"openai","key":"fake"}""")
        assertFalse(sealed.contains("fake"))
        assertEquals("""{"kind":"openai","key":"fake"}""", PairEnvelope.open(key, "connection", sealed))
        assertThrows(AEADBadTagException::class.java) { PairEnvelope.open(key, "pair-id", sealed) }
    }
}
