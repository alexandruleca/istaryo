package com.istaryo.satellite

import com.istaryo.satellite.PinFlow.Note
import com.istaryo.satellite.PinFlow.Step
import java.io.File
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import org.junit.Assert.*
import org.junit.Test

class AppPinTest {
    private val disk = mutableMapOf<String, String>()
    private var clock = 5_000L
    private var starts = 7
    private val minute = 60_000L

    /** A fresh one, as after Android ended the app: only the disk is shared. */
    private fun pin() = AppPin(object : AppPin.Kept {
        override fun get(key: String) = disk[key]
        override fun put(values: Map<String, String?>) =
            values.forEach { (key, value) -> if (value == null) disk.remove(key) else disk[key] = value }
    }, { bytes -> Mac.getInstance("HmacSHA256").run { init(SecretKeySpec(ByteArray(32) { 1 }, "HmacSHA256")); doFinal(bytes) } },
        { clock }, { starts })

    private fun wrong(times: Int) = repeat(times) {
        clock += pin().waiting()
        assertFalse(pin().enter("0000"))
    }

    @Test fun aPinHasAtLeastFourDigits() {
        for (good in listOf("1234", "0000", "123456789012")) assertTrue(good, AppPin.fits(good))
        for (bad in listOf("", "123", "1234567890123", "12a4", "12 4", "١٢٣٤")) assertFalse(bad, AppPin.fits(bad))
        assertThrows(IllegalArgumentException::class.java) { pin().set("123") }
        assertFalse(pin().isSet)
    }

    @Test fun oneEntryCountsForHalfAnHour() {
        val pin = pin()
        assertFalse(pin.open())
        pin.set("2468")
        assertTrue(pin.open())
        clock += 30 * minute - 1
        assertTrue(pin.open())
        clock += 1
        assertFalse(pin.open())
        assertTrue(pin.enter("2468"))
        clock += 29 * minute
        assertTrue(pin.open())
        clock += minute
        assertFalse(pin.open())
    }

    @Test fun beingAskedWhetherItIsOpenDoesNotLengthenTheHalfHour() {
        val pin = pin()
        pin.set("2468")
        repeat(30) { clock += minute; pin.open() }
        assertFalse(pin.open())
    }

    @Test fun leavingRanyarEndsItAtOnce() {
        val pin = pin()
        pin.set("2468")
        pin.leave()
        assertFalse(pin.open())
        assertTrue(pin.enter("2468"))
        assertTrue(pin.open())
        pin.leave()
        assertFalse(pin.enter("1111"))
        assertFalse(pin.open())
    }

    @Test fun echoAnswersForHalfAnHourAfterRanyarIsLeft() {
        val pin = pin()
        assertFalse(pin.openForEcho())
        pin.set("2468")
        pin.leave()
        assertTrue(pin.openForEcho())
        // Nothing else counts by it: not Ranyar, a share or an action, and no message is sent as confirmed.
        assertFalse(pin.open())
        assertNull(pin.age())
        clock += 30 * minute - 1
        assertTrue(pin.openForEcho())
        clock += 1
        assertFalse(pin.openForEcho())
        assertTrue(pin.enter("2468"))
        assertFalse(pin.enter("1111"))
        assertTrue(pin.openForEcho())
        assertEquals(setOf("pin.salt", "pin.check", "pin.failures", "pin.wait"), disk.keys)
        assertFalse(pin().openForEcho())  // Android ended the app.
    }

    /** Has the person choose, and answers whether that asked for the PIN, which they then enter or not. */
    private fun AppPin.chosen(minutes: Int, enters: Boolean = true): Boolean {
        var asked = false
        choose(minutes) { then ->
            asked = true
            if (enters) {
                assertTrue(enter("2468"))
                then()
            }
        }
        return asked
    }

    @Test fun aShorterTimeCountsAtOnceAlsoForTheLastPin() {
        val pin = pin()
        pin.set("2468")
        assertEquals(30, pin.minutes)
        clock += 6 * minute
        assertTrue(pin.open() && pin.openForEcho())
        assertFalse(pin.chosen(5))
        assertEquals(5, pin.minutes)
        assertFalse(pin.open() || pin.openForEcho())
        assertNull(pin.age())
        assertTrue(pin.enter("2468"))
        clock += 5 * minute - 1
        assertTrue(pin.open() && pin.openForEcho())
        clock += 1
        assertFalse(pin.open() || pin.openForEcho())
        assertEquals(5, pin().minutes)  // Android ended the app.
    }

    @Test fun aLongerTimeCountsOnlyOnceThePinIsEntered() {
        val pin = pin()
        pin.set("2468")
        assertTrue(pin.chosen(120, enters = false))
        assertEquals(30, pin.minutes)
        clock += 30 * minute
        assertFalse(pin.open())
        assertTrue(pin.chosen(120))
        assertEquals(120, pin.minutes)
        clock += 120 * minute - 1
        assertTrue(pin.open() && pin.openForEcho())
        clock += 1
        assertFalse(pin.open() || pin.openForEcho())
        // Back to a shorter one, and up again: also a time that counted before takes the PIN.
        assertFalse(pin.chosen(15))
        assertTrue(pin.chosen(30, enters = false))
        assertEquals(15, pin.minutes)
        // Leaving Ranyar and locking the device end a long time as they end the usual one.
        assertTrue(pin.chosen(240))
        pin.leave()
        assertFalse(pin.open())
        assertTrue(pin.openForEcho())
        pin.locked()
        assertFalse(pin.openForEcho())
    }

    @Test fun askedEveryTimeAPinCoversNothingAfterwards() {
        val pin = pin()
        pin.set("2468")
        assertFalse(pin.chosen(0))
        assertFalse(pin.open() || pin.openForEcho() || pin.covers(words = false))
        assertTrue(pin.enter("2468"))
        assertFalse(pin.open() || pin.openForEcho())
        assertTrue(pin.chosen(5))
        assertTrue(pin.open())
    }

    @Test fun onlyTheTimesOfferedCountAndAnythingElseIsHalfAnHour() {
        val pin = pin()
        pin.set("2468")
        for (other in listOf(1, 29, 31, 241, 1440, -5, Int.MAX_VALUE, Int.MIN_VALUE)) assertFalse("$other", pin.chosen(other))
        assertFalse(pin.chosen(30))
        assertFalse("pin.minutes" in disk)
        for (kept in listOf("45", "1440", "-5", "", "soon", "30.0", "99999999999")) {
            disk["pin.minutes"] = kept
            assertEquals(kept, 30, pin.minutes)
            assertTrue(pin.enter("2468"))
            clock += 30 * minute - 1
            assertTrue(kept, pin.open())
            clock += 1
            assertFalse(kept, pin.open() || pin.openForEcho())
        }
        assertEquals(240, AppPin.CHOICES.max())
    }

    /** The laptops take a PIN of the last half hour for the person's own words, however long it counts here (ADR 0629). */
    @Test fun aMessageAsThePersonsOwnWordsTakesAPinOfTheLastHalfHour() {
        val pin = pin()
        pin.set("2468")
        assertTrue(pin.chosen(240))
        clock += 30 * minute - 1
        assertTrue(pin.covers(words = true))
        clock += 1
        assertFalse(pin.covers(words = true))
        assertTrue(pin.covers(words = false))
        assertEquals(30 * minute, pin.age())
        assertTrue(pin.enter("2468"))
        assertTrue(pin.covers(words = true))
        // A shorter time ends it sooner.
        pin.chosen(5)
        clock += 5 * minute
        assertFalse(pin.covers(words = true) || pin.covers(words = false))
    }

    @Test fun lockingTheDeviceEndsWhatThePinCoversForEchoToo() {
        val pin = pin()
        pin.set("2468")
        pin.locked()
        assertFalse(pin.openForEcho())
        assertFalse(pin.open())
    }

    @Test fun whatIsSentUnderAPinSaysHowLongAgoItWasEntered() {
        val pin = pin()
        assertNull(pin.age())
        pin.set("2468")
        assertEquals(0L, pin.age())
        clock += 29 * minute
        assertEquals(29 * minute, pin.age())
        clock += minute
        assertNull(pin.age())
        assertFalse(pin.enter("1111"))
        assertNull(pin.age())
        assertTrue(pin.enter("2468"))
        clock += minute
        assertEquals(minute, pin.age())
        pin.leave()
        assertNull(pin.age())
    }

    @Test fun theEndOfTheAppEndsItToo() {
        pin().set("2468")
        assertFalse(pin().open())
        assertFalse(disk.keys.any { "open" in it })
    }

    @Test fun ranyarIsLeftOnceNothingOfItShows() {
        var left = 0
        val screen = OnScreen { left++ }
        screen.started()
        screen.stopped(false)  // Home, another app, or the screen went off.
        assertEquals(1, left)
        screen.started()
        screen.started()  // Its own camera starts before the page behind it stops.
        screen.stopped(false)
        screen.started()
        screen.stopped(false)
        assertEquals(1, left)
        screen.stopped(true)  // Android makes the activity anew, as when the theme changes.
        screen.started()
        assertEquals(1, left)
        screen.stopped(false)
        assertEquals(2, left)
    }

    @Test fun onlyTheRightPinOpens() {
        val pin = pin()
        pin.set("2468")
        pin.leave()
        for (other in listOf("2469", "24680", "246", "", "8642")) assertFalse(other, pin.enter(other))
        assertFalse(pin.open())
    }

    @Test fun wrongPinsWaitLongerEachTimeAlsoAfterTheAppWasClosed() {
        assertEquals(listOf(0L, 0L, 0L, 0L, 0L, 30L, 60L, 120L, 240L, 480L, 960L, 1800L, 1800L), (0..12).map { AppPin.wait(it) / 1000 })
        assertEquals(30 * minute, AppPin.wait(Int.MAX_VALUE))
        pin().set("2468")
        wrong(4)
        assertEquals(0, pin().waiting())
        wrong(1)
        assertEquals(30_000, pin().waiting())
        assertFalse(pin().enter("2468"))  // Not even looked at.
        clock += 29_999
        assertEquals(1, pin().waiting())
        clock += 1
        assertTrue(pin().enter("2468"))
        wrong(4)
        assertEquals(0, pin().waiting())  // The right one cleared the count.
    }

    @Test fun aTryDuringTheWaitDoesNotCount() {
        pin().set("2468")
        wrong(5)
        repeat(20) { assertFalse(pin().enter("1111")) }
        clock += 30_000
        assertTrue(pin().enter("2468"))
    }

    @Test fun aRestartDoesNotCutTheWaitShort() {
        pin().set("2468")
        wrong(8)
        starts++
        clock = 10_000
        assertEquals(4 * minute - 10_000, pin().waiting())
        assertFalse(pin().enter("2468"))
        clock = 4 * minute
        assertTrue(pin().enter("2468"))
    }

    @Test fun wrongPinsWaitWithoutACountOfStartsToo() {
        starts = -1
        clock = 600 * minute
        pin().set("2468")
        wrong(5)
        assertEquals(30_000, pin().waiting())
        assertFalse(pin().enter("2468"))
        clock = 1_000  // Restarted: the whole wait again, and no longer.
        assertEquals(29_000, pin().waiting())
        clock = 30_000
        assertTrue(pin().enter("2468"))
    }

    @Test fun whatIsKeptDoesNotShowThePinAndDiffersEachTime() {
        pin().set("2468")
        val first = disk.toMap()
        assertFalse(first.values.any { "2468" in it })
        pin().set("2468")
        assertNotEquals(first["pin.check"], disk["pin.check"])
        assertNotEquals(first["pin.salt"], disk["pin.salt"])
    }

    @Test fun theFirstPinIsChosenTwiceAfterTheScreenLock() {
        val pin = pin()
        val flow = PinFlow(pin)
        assertEquals(Step.PROVE, flow.step)
        flow.submit("2468")
        assertEquals(Step.PROVE, flow.step)
        flow.proved()
        flow.submit("246")
        assertEquals(Step.CHOOSE, flow.step)
        flow.submit("2468")
        assertEquals(Step.REPEAT, flow.step)
        assertFalse(pin().isSet)
        flow.submit("2469")
        assertEquals(Step.CHOOSE to Note.DIFFERENT, flow.step to flow.note)
        flow.submit("1357")
        flow.submit("2468")  // The first pair is forgotten.
        assertEquals(Step.CHOOSE, flow.step)
        flow.submit("1357")
        flow.submit("1357")
        assertEquals(Step.DONE to null, flow.step to flow.note)
        assertTrue(pin.open())
    }

    @Test fun thePinOpensAndAWrongOneSaysSo() {
        val pin = pin()
        pin.set("2468")
        pin.leave()
        val flow = PinFlow(pin)
        assertEquals(Step.ENTER, flow.step)
        flow.submit("1111")
        assertEquals(Step.ENTER to Note.WRONG, flow.step to flow.note)
        flow.submit("2468")
        assertEquals(Step.DONE, flow.step)
        assertTrue(pin.open())
    }

    @Test fun changingItTakesTheOldOneAlsoWhileItCounts() {
        val pin = pin()
        pin.set("2468")
        assertTrue(pin.open())
        val flow = PinFlow(pin, change = true)
        flow.submit("1111")
        assertEquals(Step.ENTER, flow.step)
        flow.submit("2468")
        flow.submit("13579")
        flow.submit("13579")
        assertEquals(Step.DONE, flow.step)
        assertFalse(pin().enter("2468"))
        assertTrue(pin().enter("13579"))
    }

    @Test fun aForgottenPinIsReplacedOnlyAfterTheScreenLock() {
        pin().set("2468")
        wrong(9)
        val flow = PinFlow(pin())
        flow.proved()
        flow.submit("1357")
        assertTrue(pin().waiting() > 0)
        flow.submit("1357")
        assertEquals(Step.DONE, flow.step)
        assertEquals(0, pin().waiting())
        assertTrue(pin().enter("1357"))
    }
}
