package com.istaryo.satellite

import org.junit.Assert.*
import org.junit.Test

class SentencesTest {
    @Test fun anAnswerIsCutAfterItsSentences() {
        assertEquals(listOf("You have two meetings.", "The first is with Dr. Popa at 9.30!", "Is that fine?"),
            Sentences.pieces("You have two meetings. The first is with Dr. Popa at 9.30! Is that fine?"))
        assertEquals(listOf("Sună la dl. Ionescu, str. Lungă nr. 5.", "Apoi vino acasă…", "Bine?"),
            Sentences.pieces("Sună la dl. Ionescu, str. Lungă nr. 5. Apoi vino acasă… Bine?"))
        assertEquals(listOf("Milk", "1. Bread", "2. \"Eggs.\"", "Done."), Sentences.pieces("Milk\n1. Bread\n\n2. \"Eggs.\" Done."))
        assertTrue(Sentences.pieces(" \n ").isEmpty())
    }

    @Test fun nothingIsLostFromALongSentence() {
        val long = "The backup ran last night at two, copied four hundred files to the other disk, checked each one of them, and then " +
            "removed the oldest copy because the disk was nearly full, so that there is room for the next one and for a few more after it"
        for (first in listOf(true, false)) {
            val pieces = Sentences.pieces(long, first)
            assertEquals(long, pieces.joinToString(" "))
            assertTrue("$pieces", pieces.all { it.length in 20..140 })
        }
        assertEquals("The backup ran last night at two, copied four hundred files to the other disk,", Sentences.pieces(long, true).first())
        // Without a comma only what is too long for one piece is cut, between words.
        val plain = List(40) { "word" }.joinToString(" ")
        assertEquals(plain, Sentences.pieces(plain).joinToString(" "))
        assertTrue(Sentences.pieces(plain).all { it.length <= 140 })
        assertEquals("x".repeat(500), Sentences.pieces("x".repeat(500)).joinToString(""))
    }

    @Test fun eachSentenceIsReadInItsLanguage() {
        for (english in listOf("Hello.", "I am in the kitchen.", "What a nice day it is!", "Your next meeting starts at half past three.",
            "The timer is set for ten minutes.", "Turn the desk lamp off.", "Two notes mention the backup.", "I'm not sure about that.")) {
            assertEquals(english, "en", Sentences.language(english, "en"))
            if (english != "Hello.") assertEquals(english, "en", Sentences.language(english, "ro"))
        }
        for (romanian in listOf("Bună dimineața!", "Am găsit două notițe despre copia de siguranță.", "Am gasit doua notite despre copia de siguranta.",
            "Următoarea întâlnire începe la trei și jumătate.", "Nu stiu ce sa zic.", "Lumina din bucătărie e stinsă.", "Mâine plouă.")) {
            assertEquals(romanian, "ro", Sentences.language(romanian, "ro"))
            assertEquals(romanian, "ro", Sentences.language(romanian, "en"))
        }
    }

    @Test fun whatDoesNotTellIsInTheLanguageBeforeIt() {
        for (either in listOf("15:30.", "Ana Popescu", "OK!", "Istaryo Ranyar 1.9.2", "")) {
            assertEquals("en", Sentences.language(either, "en"))
            assertEquals("ro", Sentences.language(either, "ro"))
        }
    }

    @Test fun otherLanguagesAreLeftToAndroid() {
        for (other in listOf("Der Zug nach Berlin ist heute nicht da.", "Je ne sais pas où il est.", "¿Dónde está la estación?",
            "Il treno per Roma è in ritardo.", "Nem tudom, hogy hol van az állomás.", "Nie wiem, gdzie jest dworzec.",
            "Доброе утро!", "おはようございます。", "Καλημέρα σας.")) assertNull(other, Sentences.language(other, "en"))
    }
}
