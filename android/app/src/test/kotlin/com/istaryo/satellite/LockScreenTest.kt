package com.istaryo.satellite

import com.istaryo.satellite.LockScreen.Reader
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

    @Test fun itNamesOnlyWhatOpensRanyarOnThisDevice() {
        assertEquals(Reader.FINGERPRINT, Reader.of(fingerprint = true, face = false))
        assertEquals(Reader.FACE, Reader.of(fingerprint = false, face = true))
        assertEquals(Reader.EITHER, Reader.of(fingerprint = true, face = true))
        assertEquals(Reader.NONE, Reader.of(fingerprint = false, face = false))
        val strings = File("src/main/res/values/strings.xml").readText()
        fun hint(name: String) = Regex("""name="$name">([^<]*)<""").find(strings)!!.groupValues[1].lowercase()
        assertFalse("fingerprint" in hint("hint_face"))
        assertFalse("face" in hint("hint_fingerprint"))
        assertFalse(Regex("fingerprint|face") in hint("hint_none"))
    }
}
