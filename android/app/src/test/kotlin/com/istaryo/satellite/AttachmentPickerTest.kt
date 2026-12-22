package com.istaryo.satellite

import org.junit.Assert.*
import org.junit.Test

class AttachmentPickerTest {
    private val marker = "application/x-ranyar-test"
    private val inputs = FileInputs(marker)
    private fun types(vararg types: String) = inputs.types(arrayOf(*types)) { if (it == "jpg") "image/jpeg" else null }

    @Test fun anUnmarkedFrameOrAnEarlierPageCannotOpenThePicker() {
        assertNull(types("image/*"))
        assertNull(types("application/x-ranyar-old", "*/*"))
        assertNull(types())
    }

    @Test fun onlyTheAcceptedMimeTypesReachAndroidAndImagesOfferCapture() {
        val mixed = types("text/plain, .JPG", "image/jpeg", marker)!!
        assertEquals(listOf("text/plain", "image/jpeg"), mixed)
        assertTrue(FileInputs.images(mixed))
        assertTrue(FileInputs.images(types("image/*", marker)!!))
        assertFalse(FileInputs.images(types("text/*", "application/pdf", marker)!!))
        assertEquals(listOf("*/*"), types("", marker))
        assertTrue(FileInputs.images(types(marker)!!))
    }

    @Test fun cancellingAllowsAnotherPickAndAnswersEachExactlyOnce() {
        val results = mutableListOf<String?>()
        val choices = FileChoices<String> { fail() }
        choices.show({ results.add(it) }) {}
        choices.returned { choices.finish(null) }
        assertFalse(choices.active)
        choices.show({ results.add(it) }) {}
        choices.returned { choices.finish("new") }
        choices.returned { fail() }
        assertEquals(listOf(null, "new"), results)
    }

    @Test fun aReplacementCancelsTheFirstAndCannotReceiveItsLateResult() {
        val events = mutableListOf<String>()
        val choices = FileChoices<String> { events.add("discard capture") }
        choices.show({ events.add("first: $it") }) { events.add("launch first") }
        choices.show({ events.add("second: $it") }) { events.add("launch second") }
        choices.returned { choices.finish("stale") }
        choices.returned { choices.finish("new") }
        assertEquals(listOf("launch first", "first: null", "discard capture", "launch second", "second: new"), events)
    }

    @Test fun aResultWaitsForUnlockAndClosingTheDashboardCancelsIt() {
        val results = mutableListOf<String?>()
        val choices = FileChoices<String> { fail() }
        choices.show({ results.add(it) }) {}
        choices.suspendResult()
        choices.returned { choices.finish("photo") }
        assertTrue(choices.active)
        assertTrue(results.isEmpty())
        choices.resumeResult()
        assertEquals(listOf("photo"), results)

        choices.show({ results.add(it) }) {}
        choices.suspendResult()
        choices.returned { choices.finish("private") }
        choices.finish(null)
        choices.resumeResult()
        assertEquals(listOf("photo", null), results)
    }
}
