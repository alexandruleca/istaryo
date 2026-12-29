package com.istaryo.satellite

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class OrbTest {
    private val phone = Area(0, 80, 1080, 2300)
    private val turned = Area(80, 0, 2400, 1040)
    private val size = 168

    @Test fun onlyTheButtonsOwnKeyOpensAQuickAction() {
        assertEquals("page:talk", QuickAction.asked("TALK", "k", "k"))
        assertEquals("page:needs", QuickAction.asked("NEEDS", "k", "k"))
        assertNull(QuickAction.asked("OPEN", "k", "k"))  // Ranyar as it opens by itself.
        for (forged in listOf(null, "", "other")) assertNull(forged, QuickAction.asked("TALK", forged, "k"))
        assertNull(QuickAction.asked("TALK", "k"))  // The process's own key is random.
        assertNull(QuickAction.asked("page:talk", "k", "k"))
        assertNull(QuickAction.asked(null, "k", "k"))
        // Nor does a notification's link, which any app can send.
        assertNull(PushNotice.validTarget("page:talk"))
    }

    @Test fun aQuickActionEndsWithItsVisitAndANotificationsItemWaits() {
        val next = NextPage()
        next.quick("page:needs")
        next.left()
        assertNull(next.take())
        // The short line opens a page too, and Ranyar can be stopped before the PIN.
        for (open in listOf("agent:p-1", "task:T-abc12", "artifact:A-abc12", PushNotice.ALL, PushNotice.COMMENTED)) {
            next.notified(open)
            next.left()
            assertEquals(open, next.take())
            assertNull(next.take())
        }
        next.notified("task:T-abc12")
        next.quick("page:echo")
        assertEquals("page:echo", next.take())
    }

    @Test fun theButtonRestsAtTheNearerEdge() {
        assertEquals(OrbPlace(false, 0f), OrbPlace.dropped(300, 80, phone, size))
        assertEquals(OrbPlace(true, 1f), OrbPlace.dropped(700, 2300 - size, phone, size))
        assertEquals(0 to 80, OrbPlace(false, 0f).corner(phone, size))
        assertEquals(1080 - size to 2300 - size, OrbPlace(true, 1f).corner(phone, size))
        val (x, y) = OrbPlace.dropped(900, 1200, phone, size).corner(phone, size)
        assertEquals(1080 - size to 1200, x to y)
    }

    @Test fun theButtonStaysOnScreenWhenTheDeviceIsTurned() {
        for (down in listOf(0f, 0.3f, 1f)) for (right in listOf(false, true)) {
            val (x, y) = OrbPlace(right, down).corner(turned, size)
            assertEquals(if (right) turned.right - size else turned.left, x)
            assertTrue("$y", y >= turned.top && y + size <= turned.bottom)
        }
        // A place kept wrongly, or a screen lower than the button, still gives one inside its top.
        assertEquals(turned.top, OrbPlace(true, -3f).corner(turned, size).second)
        assertEquals(10, OrbPlace(true, 1f).corner(Area(0, 10, 500, 60), size).second)
        assertEquals(0f, OrbPlace.dropped(0, 30, Area(0, 10, 500, 60), size).down)
    }

    @Test fun theRingOpensTowardTheFreeSideInsideTheScreen() {
        val dp = 3f
        for (area in listOf(phone, turned)) for (right in listOf(false, true)) for (down in listOf(0f, 0.5f, 1f)) {
            val (x, y) = OrbPlace(right, down).corner(area, size)
            val ring = RingLayout.of(x + size / 2f, y + size / 2f, right, area, dp)
            val half = RingLayout.ACTION / 2 * dp
            assertEquals(4, ring.actions.size)
            for ((ax, ay) in ring.actions) {
                assertTrue("$ax", ax - half >= area.left && ax + half <= area.right)
                assertTrue("$ay", ay - half >= area.top - 0.5f && ay + half <= area.bottom + 0.5f)
                assertTrue(if (right) ax < ring.x else ax > ring.x)
            }
            // From top to bottom, each far enough from the next, and from the button, for a finger.
            ring.actions.zipWithNext { (ax, ay), (bx, by) ->
                assertTrue(by > ay)
                assertTrue(Math.hypot((bx - ax).toDouble(), (by - ay).toDouble()) >= (RingLayout.ACTION + 8) * dp)
            }
            for ((ax, ay) in ring.actions)
                assertTrue(Math.hypot((ax - ring.x).toDouble(), (ay - ring.y).toDouble()) >= (RingLayout.ACTION + OrbView.SIZE) / 2 * dp)
        }
        // With room above and below, the button stays where it is.
        assertEquals(1200f, RingLayout.of(500f, 1200f, true, phone, dp).y)
    }

    @Test fun theButtonGivesWayWhileRanyarShows() {
        val log = mutableListOf<String>()
        val screen = OnScreen(came = { log += "came" }) { log += "left" }
        assertFalse(screen.visible)
        screen.started()
        screen.started()  // A share beside it.
        assertTrue(screen.visible)
        screen.stopped(false)
        assertEquals(listOf("came"), log)
        screen.stopped(false)
        assertFalse(screen.visible)
        assertEquals(listOf("came", "left"), log)
    }
}
