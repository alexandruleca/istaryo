package com.istaryo.satellite

import com.istaryo.satellite.Gadget.Act
import com.istaryo.satellite.Gadget.Doing
import com.istaryo.satellite.Gadget.Kind
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class GadgetsTest {
    private val switched = setOf(Act.ON, Act.OFF)
    private val moved = setOf(Act.OPEN, Act.CLOSE, Act.LEVEL, Act.PAUSE)
    private val tree = Gadget("1", "Christmas tree", "Living room", Kind.PLUG, switched, on = true)
    private val heaterPlug = Gadget("2", "Desk plug", "Study", Kind.PLUG, switched, on = false)
    private val fan = Gadget("3", "Fan", "Bedroom", Kind.FAN, switched + Act.LEVEL, on = true, percent = 30)
    private val ceiling = Gadget("4", "Ceiling fan", "Kitchen", Kind.FAN, switched, on = false)
    private val other = fan.copy(id = "30", room = "Study")
    private val desk = fan.copy(id = "31", name = "Desk fan")
    private val ac = Gadget("5", "Climate", "Bedroom", Kind.CONDITIONER, switched + Act.COOL, on = true, cools = 2300)
    private val tv = Gadget("6", "Living room TV", "Living room", Kind.TV, switched + Act.START + Act.PAUSE, on = false)
    private val blinds = Gadget("7", "Bedroom blinds", "Bedroom", Kind.COVER, moved, percent = 0)
    private val curtains = Gadget("8", "Curtains", "Living room", Kind.COVER, moved, percent = 40)
    private val robot = Gadget("9", "Dusty", "Hall", Kind.VACUUM, setOf(Act.START, Act.PAUSE, Act.DOCK), doing = Doing.DOCKED)
    private val washer = Gadget("10", "Washing machine", "Bathroom", Kind.WASHER, doing = Doing.RUNNING, left = 75)
    private val damp = Gadget("11", "Hygrometer", "Bathroom", Kind.HUMIDITY, percent = 61)
    private val window = Gadget("12", "Kitchen window", "Kitchen", Kind.CONTACT, on = true)
    private val motion = Gadget("13", "Motion sensor", "Hall", Kind.MOTION, on = false)
    private val smoke = Gadget("14", "Smoke alarm", "Kitchen", Kind.SMOKE, on = false)
    private val leak = Gadget("15", "Leak sensor", "Bathroom", Kind.LEAK, on = true)
    private val air = Gadget("16", "Air monitor", "Study", Kind.AIR, air = "very poor")
    private val all = listOf(tree, heaterPlug, fan, ceiling, ac, tv, blinds, curtains, robot, washer, damp, window, motion, smoke, leak, air)

    private fun plan(text: String, gadgets: List<Gadget> = all) = GadgetOrder.of(text)?.plan(gadgets)

    private fun tells(text: String, vararg jobs: Job, gadgets: List<Gadget> = all) {
        val plan = plan(text, gadgets)
        assertTrue("$text: $plan", plan is LightPlan.Work)
        assertEquals(text, jobs.toList(), (plan as LightPlan.Work).jobs)
    }

    private fun says(text: String, said: String, gadgets: List<Gadget> = all) = assertEquals(text, LightPlan.Say(said), plan(text, gadgets))
    private fun lost(text: String, said: String, gadgets: List<Gadget> = all) = assertEquals(text, LightPlan.Lost(said), plan(text, gadgets))
    private fun asks(text: String, asked: String, gadgets: List<Gadget>) = assertEquals(text, LightPlan.Ask(asked), plan(text, gadgets))

    @Test fun aNameARoomOrTheOnlyOneOfItsKindIsMeant() {
        for (text in listOf("turn off the bedroom fan", "Listen Echo, turn the bedroom fan off please", "switch off the fan in the bedroom", "bedroom fan off")) tells(text, Job(fan, Act.OFF))
        tells("turn on the ceiling fan", Job(ceiling, Act.ON))
        for (text in listOf("turn on the TV", "turn on the television", "switch the telly on", "TV on")) tells(text, Job(tv, Act.ON))
        for (text in listOf("turn off the AC", "turn off the air conditioning", "turn the bedroom air conditioner off")) tells(text, Job(ac, Act.OFF))
        tells("turn on the desk plug", Job(heaterPlug, Act.ON))
        tells("turn off all the fans", Job(fan, Act.OFF), Job(ceiling, Act.OFF))
        // One is called just "Fan"; where two are, Echo asks.
        tells("turn off the fan", Job(fan, Act.OFF))
        asks("turn off the fan", "I found Bedroom fan and Study fan. Say which one, or say all of them.", listOf(fan, other))
        asks("turn off the fan", "I found Ceiling fan and Desk fan. Say which one, or say all of them.", listOf(ceiling, desk))
        lost("turn on the garden fan", "I found no fan called garden.")
        lost("turn on the fan", "Google Home shared no fan with Ranyar.", listOf(tv))
    }

    @Test fun aDeviceIsKnownByItsOwnNameAndNeverByItsRoomAlone() {
        for (text in listOf("turn off the Christmas tree", "switch the christmas tree off", "turn off the tree")) tells(text, Job(tree, Act.OFF))
        for (text in listOf("turn on the kitchen", "turn off the living room", "turn on the radio", "turn off dark mode")) assertNull(text, plan(text))
        // A plug that is called after what hangs on it.
        val plugged = Gadget("20", "TV", "Attic", Kind.PLUG, switched)
        tells("turn off the TV", Job(plugged, Act.OFF), gadgets = listOf(plugged, fan))
        tells("turn off the TV", Job(tv, Act.OFF), gadgets = listOf(plugged, tv))
        // A light is not the TV it stands beside.
        assertNull(plan("turn on the TV lamp"))
    }

    @Test fun theAnswerToAQuestionNamesOne() {
        fun answered(first: String, answer: String) = (GadgetOrder.of(first)!!.with(answer) as GadgetOrder).plan(listOf(fan, other))
        assertEquals(LightPlan.Work(listOf(Job(fan, Act.OFF))), answered("turn off the fan", "the bedroom one"))
        assertEquals(LightPlan.Work(listOf(Job(fan, Act.OFF), Job(other, Act.OFF))), answered("turn off the fan", "all of them"))
        assertNull(answered("turn off the fan", "what is the weather tomorrow"))
    }

    @Test fun blindsAndCurtainsOpenCloseAndStopInBetween() {
        for (text in listOf("open the bedroom blinds", "raise the blinds in the bedroom", "pull up the bedroom blinds", "pull the bedroom blinds up")) tells(text, Job(blinds, Act.OPEN))
        for (text in listOf("close the curtains", "shut the living room curtains")) tells(text, Job(curtains, Act.CLOSE))
        tells("close all the blinds", Job(blinds, Act.CLOSE))
        tells("open the bedroom blinds halfway", Job(blinds, Act.LEVEL, 50))
        tells("close the bedroom blinds half way", Job(blinds, Act.LEVEL, 50))
        for (text in listOf("set the bedroom blinds to 40 percent", "open the bedroom blinds to 40%", "open the bedroom blinds 40 percent")) tells(text, Job(blinds, Act.LEVEL, 40))
        tells("stop the bedroom blinds", Job(blinds, Act.PAUSE))
        says("set the bedroom blinds to 140 percent", "Choose a percentage from 0 to 100.")
        assertEquals("Bedroom blinds is opening.", (plan("open the bedroom blinds") as LightPlan.Work).said(emptyList()))
    }

    /** What opens a way in is never touched, whatever Google calls it. */
    @Test fun aDoorAGateOrALockIsLeftAlone() {
        for (text in listOf("open the garage door", "open the front door", "unlock the front door", "open the gate", "open the garage", "close the garage door", "disarm the alarm",
            "lock the door", "turn off the camera")) assertNull(text, plan(text))
        val door = Gadget("21", "Garage door", "Garage", Kind.COVER, moved)
        val gate = Gadget("22", "Gate opener", "Garden", Kind.PLUG, switched)
        val garage = Gadget("23", "Garage plug", "Garage", Kind.PLUG, switched)
        for (text in listOf("open the garage door", "open the garage door blind", "turn on the gate opener", "turn on the gate opener plug", "turn on the garage plug", "turn on all the plugs", "open the blinds"))
            assertTrue(text, plan(text, listOf(door, gate, garage)).let { it == null || (it is LightPlan.Say && "leave it alone" in it.text) || it is LightPlan.Ask })
        tells("turn on all the plugs", Job(tree, Act.ON), gadgets = listOf(gate, tree))
        assertEquals("Christmas tree is on. Gate opener may open or guard a way in, so I leave it alone.",
            (plan("turn on all the plugs", listOf(gate, tree)) as LightPlan.Work).said(emptyList()))
        // Named after what it is made of, or only by its room.
        for ((name, room) in listOf("Garage roller shutter" to "Outside", "Garage shutters" to null, "Shutter" to "Garage", "Roller" to "Double garage", "Entrance shutter" to "Hall", "Shutter door" to "Shed")) {
            val shutter = Gadget("24", name, room, Kind.COVER, moved, percent = 0)
            for (text in listOf("open the ${name.lowercase()}", "open the shutter", "open all the blinds", "set the shutter to 100 percent", "open the ${room?.lowercase()} shutter"))
                assertTrue("$text: $name in $room", (plan(text, listOf(shutter)) as? LightPlan.Work) == null)
            assertEquals("open all the blinds", listOf(Job(blinds, Act.OPEN)), (plan("open all the blinds", listOf(blinds, shutter)) as LightPlan.Work).jobs)
        }
        assertNull((plan("turn on plug 3", listOf(Gadget("25", "Plug 3", "Garage", Kind.PLUG, switched))) as? LightPlan.Work))
    }

    @Test fun speedsAndTemperatures() {
        tells("set the bedroom fan to 50 percent", Job(fan, Act.LEVEL, 50))
        tells("turn the bedroom fan up to 80", Job(fan, Act.LEVEL, 80))
        says("set the ceiling fan to 50", "Ceiling fan takes no percentage.")
        for (text in listOf("set the air conditioner to 22 degrees", "set the AC to 22", "turn the bedroom AC down to 22 degrees")) tells(text, Job(ac, Act.COOL, 2200))
        says("set the air conditioner to 8 degrees", "Choose a temperature from 16 to 30 degrees.")
        says("set the AC to 22", "Climate is not set to cooling, so I have not changed it.", listOf(ac.copy(takes = switched)))
    }

    @Test fun theVacuumStartsPausesAndGoesBack() {
        for (text in listOf("start the vacuum", "run the robot vacuum", "vacuum the house", "hoover the floor", "start the hoover")) tells(text, Job(robot, Act.START))
        for (text in listOf("stop the vacuum", "pause the robot")) tells(text, Job(robot, Act.PAUSE))
        for (text in listOf("send the vacuum home", "send the robot back to its dock", "dock the vacuum", "send Dusty home")) tells(text, Job(robot, Act.DOCK))
        says("what is the vacuum doing", "Dusty is on its dock.")
        // It cannot do one room, so it must not do them all.
        for (text in listOf("vacuum the kitchen", "start the engine", "start the meeting", "stop the recording", "send the report home")) assertNull(text, plan(text))
    }

    @Test fun aMachineWithLaundryOrFoodInItOnlyTells() {
        for (text in listOf("is the washing machine done", "is the washing machine still running", "how long does the washing machine need", "how long is left on the washing machine",
            "when will the washing machine be finished", "what is the washing machine doing", "how long until the washing machine is done"))
            says(text, "Washing machine is running, with one hour and 15 minutes left.")
        for (text in listOf("start the washing machine", "turn on the washing machine", "stop the washing machine")) says(text, "I can say what Washing machine is doing, but not start or stop it.")
        lost("is the dishwasher done", "Google Home shared no dishwasher with Ranyar.")
    }

    @Test fun sensorsAndStates() {
        for (text in listOf("how humid is it in the bathroom", "what is the humidity in the bathroom", "what is the bathroom humidity", "bathroom humidity", "how humid is the bathroom"))
            says(text, "Hygrometer measures 61 percent humidity.")
        for (text in listOf("how is the air in the study", "what is the air quality in the study", "how good is the air quality")) says(text, "Air monitor says the air is very poor.")
        says("is the kitchen window open", "Kitchen window is open.")
        for (text in listOf("is there any movement in the hall", "is anyone in the hall", "is there someone in the hall")) says(text, "Hall motion sensor notices no movement.")
        says("is there smoke in the kitchen", "Kitchen smoke alarm has found nothing.")
        says("is there a water leak", "Bathroom leak sensor has found water. Check it now.")
        says("is the TV on", "Living room TV is off.")
        says("is the bedroom fan on", "Bedroom fan is on, at 30 percent.")
        says("are the bedroom blinds closed", "Bedroom blinds is closed.")
        says("is the air conditioner on", "Climate is on, set to 23 degrees.")
        says("is the kitchen window open", "Kitchen window does not tell.", listOf(window.copy(on = null)))
    }

    @Test fun otherQuestionsGoToChat() {
        for (text in listOf("is anyone working on the release", "is the build done", "how is the weather", "how long is the flight to Paris", "how humid is it in Singapore", "what is Codex doing",
            "is the deployment running", "when is the meeting done", "is there water on Mars", "how is the air in Delhi", "is there someone I should call", "close the pull request", "open the last note",
            "how long does a turkey take in the oven", "start a story about a robot", "play the video of the robot vacuum", "how long is the warranty of the dishwasher", "open the note about the TV",
            "close the task about the fan", "is the invoice for the oven done", "pause the story about the vacuum", "what is the best robot doing",
            "run the tests", "stop the agent", "play some jazz", "set the study to 40 percent", "what is a vacuum", "make a plan", "is the shop open", "continue"))
            for (gadgets in listOf(all, listOf(tree))) assertNull(text, plan(text, gadgets))
        for (text in listOf("how long does a turkey take in the oven", "start a story about a robot")) assertEquals(text, false, GadgetOrder.of(text)?.sure ?: false)
    }

    @Test fun whatDidNotAnswerIsNamed() {
        val plan = plan("turn off all the fans") as LightPlan.Work
        assertEquals("Bedroom fan and Ceiling fan are off.", plan.said(emptyList()))
        assertEquals("Bedroom fan is off. Ceiling fan did not answer.", plan.said(listOf(ceiling)))
        assertEquals("Bedroom fan and Ceiling fan did not answer.", plan.said(listOf(fan, ceiling)))
    }
}
