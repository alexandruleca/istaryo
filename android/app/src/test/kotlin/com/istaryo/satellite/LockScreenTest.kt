package com.istaryo.satellite

import java.io.File
import org.junit.Assert.*
import org.junit.Test

class LockScreenTest {
    private val phone = Gate(1080f, 2340f, 3f)
    private val lowWindow = Gate(2340f, 1080f, 3f)
    private val tablet = Gate(2560f, 1600f, 2.125f)

    @Test fun theArchesGoOnFromTheMarkAndEndWhereTheyHaveFaded() {
        for (gate in listOf(phone, lowWindow, tablet)) {
            assertEquals(3, gate.rings.first())
            // The mark's own two arches are 14.45 and 28.9 of its 64 units wide, so the next is 43.35.
            assertEquals(gate.mark * 43.35f / 64, gate.radius(3), 0.01f)
            assertTrue(gate.radius(gate.rings.last()) - gate.stroke / 2 < gate.reach)
            assertTrue(gate.radius(gate.rings.last() + 1) - gate.stroke / 2 >= gate.reach)
        }
    }

    @Test fun theMarkIsCentredInTheUpperPartAndLeavesRoomBelowInALowWindow() {
        assertEquals(1080 * 0.36f, phone.mark, 0.01f)
        assertEquals(150 * 2.125f, tablet.mark, 0.01f)
        assertEquals(1080 * 0.32f, lowWindow.mark, 0.01f)
        for (gate in listOf(phone, lowWindow, tablet)) {
            assertEquals(gate.width / 2, gate.left + gate.side / 2, 0.01f)
            assertTrue(gate.top > 0)
            assertTrue(gate.name < gate.height / 2)
        }
    }

    @Test fun atRestEachArchIsFainterThanTheOneInside() {
        for (dark in listOf(true, false)) {
            val faint = (3..40).map { Gate.rest(it, dark) }
            assertEquals(faint.sortedDescending(), faint)
            assertTrue(faint.first() in 0.05f..0.12f)
            assertEquals(0f, faint.last(), 0f)
        }
    }

    @Test fun lightRunsOutwardWhileRanyarOpens() {
        fun peak(ring: Int) = (0..300).map { it / 100f }.filter { it - ring * 0.11f in 0f..Gate.LOOP }.maxByOrNull { Gate.sweep(ring, it) }!!
        assertEquals(0.06f, Gate.sweep(5, 0f), 0.001f)
        assertEquals(0.42f, Gate.sweep(3, 0.33f + 0.33f), 0.001f)
        val peaks = (3..10).map(::peak)
        assertEquals(peaks.sorted(), peaks)
        assertEquals(peaks.size, peaks.toSet().size)
        for (ring in 3..10) for (tenth in 0..50) assertTrue(Gate.sweep(ring, tenth / 10f) in 0.059f..0.421f)
    }

    @Test fun theMarksStrokesStayInsideItsDrawing() {
        val drawing = File("src/main/res/drawable/mark.xml").readText()
        fun number(name: String) = Regex("""android:$name="([\d.]+)"""").find(drawing)!!.groupValues[1].toFloat()
        // The outer arch runs from 3.1 to 60.9, and half its stroke goes past each.
        assertTrue(number("translateX") + 3.1f - number("strokeWidth") / 2 >= 0)
        assertTrue(number("translateX") + 60.9f + number("strokeWidth") / 2 <= number("viewportWidth"))
    }

    /** Leaving right after the unlock stops the sync service before it is up, which ends the app
     * if it was started with startForegroundService (seen on Android 16). */
    @Test fun theSyncServiceIsStartedSoThatItCanBeStoppedAtOnce() {
        val main = File("src/main/kotlin/com/istaryo/satellite/MainActivity.kt").readText()
        assertTrue("stopService(Intent(this, SyncService::class.java))" in main)
        assertFalse(Regex("""startForegroundService\(Intent\(\w+(@\w+)?, SyncService""").containsMatchIn(main))
    }

    @Test fun besideTheKeypadTheGateMovesWithItsMark() {
        val gate = Gate(2340f, 1080f, 3f, 702f)
        assertEquals(702f, gate.left + gate.side / 2, 0.01f)
        assertEquals(lowWindow.mark, gate.mark, 0f)
        assertEquals(lowWindow.name, gate.name, 0f)
    }

    @Test fun theKeysFillTheRoomTheyAreGiven() {
        for (dp in listOf(1f, 2.125f, 3f)) for (key in listOf(36, 64, 200)) {
            val high = PinPad.height(key, dp)
            assertEquals(key, PinPad.keyIn(high, dp))
            assertEquals(key, PinPad.keyIn(high + 3, dp))
        }
    }

    private val sources = File("src/main/kotlin").walk().filter { it.extension == "kt" }.associate { it.name to it.readText() }

    /** The PIN is what Ranyar asks; Android's screen lock proves the person only before one is chosen (ADR 0622). */
    @Test fun androidsPromptTakesOnlyTheScreenLockAndOnlyBeforeAPinIsChosen() {
        assertEquals(setOf("PinDoor.kt"), sources.filterValues { "BiometricPrompt" in it }.keys)
        val door = sources.getValue("PinDoor.kt")
        assertEquals(1, Regex("""BiometricPrompt\.Builder\(""").findAll(door).count())
        assertTrue(".setAllowedAuthenticators(DEVICE_CREDENTIAL)" in door)
        assertFalse(sources.values.any { "BIOMETRIC_WEAK" in it || "BIOMETRIC_STRONG" in it })
    }

    /** Android delivers a scan after onStart, when Ranyar already opens by itself while the PIN counts. */
    @Test fun aScannedCodePairsWhicheverOfItAndTheDashboardComesLast() {
        val main = sources.getValue("MainActivity.kt")
        assertTrue("pairScanned()" in main.substringAfter("registerForActivityResult(ScanContract())").substringBefore("\n    }\n"))
        val open = main.substringAfter("private fun open() {").substringBefore("\n    }\n")
        assertFalse("scanned =" in open || "= scanned" in open)
        assertTrue(open.indexOf("dashboard = server") in 0 until open.indexOf("pairScanned()"))
    }

    /** Android's Back (ADR 0683): Cancel on the lock screen first, then the page's own while no lock lies over it. */
    @Test fun backReachesThePageOnlyWhileItShowsAndOnlyIfItCanGoBack() {
        val source = sources.getValue("MainActivity.kt")
        fun body(start: String) = source.substringAfter(start).substringBefore("\n    }\n")
        // Of two that take it, Android asks the one added last.
        assertTrue(source.indexOf("addCallback(this, pageBack)") in 0 until source.indexOf("addCallback(this, back)"))
        assertTrue("OnBackPressedCallback(false)" in source.substringAfter("private val pageBack = ").substringBefore("\n"))
        assertTrue("reachPage(false)" in body("private fun showLock("))
        assertTrue("reachPage(true)" in body("private fun hideLock("))
        assertTrue("pageBack.isEnabled = reach && pageGoesBack\n" in body("private fun reachPage("))
        // The app's own pageOpen would do for one window; a second one under this has its lock up.
        assertTrue("pageBack.isEnabled = pageGoesBack && pageReached\n" in source)
        // The next page says for itself whether it can.
        assertTrue("pageGoesBack = false" in body("private fun closeDashboard("))
    }

    /** One PIN for all of Ranyar, and leaving Ranyar ends what its last entry covers (ADR 0623). */
    @Test fun leavingRanyarEndsWhatThePinCovers() {
        val app = sources.getValue("IstaryoApp.kt")
        assertTrue("    }) {\n        pin.leave()\n" in app.substringAfter("val screen = OnScreen("))
        assertTrue("screen.watch(this)" in app)
        assertEquals(setOf("IstaryoApp.kt"), sources.filterValues { "AppPin.of(" in it }.keys)
    }

    @Test fun everyUnlockActionAndShareGoesThroughThePin() {
        val main = sources.getValue("MainActivity.kt")
        assertTrue("if (door.open) return opens()" in main)
        assertTrue("if (door.covers(words)) return allowed(door.age)" in main)
        assertTrue("askOverPage(reason, false, { allowed(0) }, denied)" in main)
        val act = main.substringAfter("private fun confirmAction(").substringBefore("/** Runs a reply's script")
        assertTrue(act.indexOf("confirm(title, words, { pinAge ->") in 0 until act.indexOf("confirmed_action"))
        assertTrue("askOverPage(null, true," in main)  // Changing it asks for it, also while the last entry counts.
        // A longer time is kept by what the right PIN runs, and nothing else of the app chooses one.
        assertTrue(Regex("""pin\.choose\(minutes\) \{ then -> askOverPage\(.+, false, then, \{}\) }""").containsMatchIn(main))
        assertEquals(1, sources.values.sumOf { Regex("""\bpin\.choose\(""").findAll(it).count() })
        val share = sources.getValue("ShareActivity.kt")
        assertTrue("button(R.string.share_send) { if (door.open) send(text) else enterPin(text) }" in share)
        val asked = share.substringAfter("cancel = true) { passed ->").substringBefore("\n        }\n")
        assertTrue(asked.indexOf("door.leave()") in 0 until asked.indexOf("if (passed) send(text) else finish()"))
        assertEquals(3, Regex("""\bsend\(text""").findAll(share).count())  // Those two and send itself.
    }
}
