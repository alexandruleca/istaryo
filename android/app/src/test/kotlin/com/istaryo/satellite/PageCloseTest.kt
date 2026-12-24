package com.istaryo.satellite

import org.junit.Assert.*
import org.junit.Test

class PageCloseTest {
    private var clock = 0L
    private val waiting = mutableListOf<Pair<Long, () -> Unit>>()
    private var removals = 0
    private val close = PageClose({ ms, run -> waiting += clock + ms to run }) { removals++ }

    private fun runTo(time: Long) {
        clock = time
        while (true) {
            val due = waiting.filter { it.first <= clock }.minByOrNull { it.first } ?: return
            waiting.remove(due)
            due.second()
        }
    }

    @Test fun thePageGoesOnceItsWordsAreSavedAndTheLimitRemovesNothingMore() {
        close.asked("true")
        runTo(300)
        assertEquals(0, removals)
        close.saved()
        assertEquals("not inside the WebView's own callback", 0, removals)
        runTo(300)
        assertEquals(1, removals)
        runTo(5000)
        assertEquals(1, removals)
    }

    @Test fun aPageThatNeverSaysItsWordsAreSavedGoesAfterOneSecond() {
        close.asked("true")
        runTo(999)
        assertEquals(0, removals)
        runTo(1000)
        assertEquals(1, removals)
        close.saved()  // Too late to matter.
        runTo(1000)
        assertEquals(1, removals)
    }

    @Test fun aPageThatHangsBeforeItTakesTheRequestGoesAfterOneSecondToo() {
        runTo(1000)
        assertEquals(1, removals)
    }

    @Test fun aPageWithNothingToAskGoesAtOnce() {
        for (answer in listOf("false", "null", null)) {
            removals = 0
            val close = PageClose({ ms, run -> waiting += clock + ms to run }) { removals++ }
            close.asked(answer)
            runTo(clock)
            assertEquals(answer, 1, removals)
        }
    }
}
