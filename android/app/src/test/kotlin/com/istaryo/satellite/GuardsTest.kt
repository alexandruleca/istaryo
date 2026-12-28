package com.istaryo.satellite

import com.istaryo.satellite.Guard.Act
import com.istaryo.satellite.Guard.Alarm
import com.istaryo.satellite.Guard.Bolt
import com.istaryo.satellite.Guard.Kind
import com.istaryo.satellite.Guard.Leaf
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class GuardsTest {
    private val levels = listOf(Guard.Level("1", listOf("home", "Home and guarding")), Guard.Level("2", listOf("away")), Guard.Level("3", listOf("night")))
    private val front = Guard("1", "Front door", "Hall", Kind.LOCK, setOf(Act.LOCK), bolt = Bolt.UNLOCKED, leaf = Leaf.CLOSED)
    private val back = Guard("2", "Back door", "Kitchen", Kind.LOCK, setOf(Act.LOCK), bolt = Bolt.LOCKED)
    private val garage = Guard("3", "Garage door", "Garage", Kind.GARAGE, setOf(Act.CLOSE), leaf = Leaf.OPEN)
    private val gate = Guard("4", "Driveway gate", "Garden", Kind.GATE, setOf(Act.CLOSE, Act.LOCK), leaf = Leaf.PARTLY, bolt = Bolt.UNLOCKED)
    private val alarm = Guard("5", "House alarm", null, Kind.ALARM, setOf(Act.ARM), alarm = Alarm.OFF, levels = levels)
    private val simple = alarm.copy(levels = emptyList())
    private val all = listOf(front, back, garage, gate, alarm)

    private fun plan(text: String, guards: List<Guard> = all) = GuardOrder.of(text)?.plan(guards)

    private fun tells(text: String, vararg jobs: Safeguard, guards: List<Guard> = all) {
        val plan = plan(text, guards)
        assertTrue("$text: $plan", plan is LightPlan.Secure)
        assertEquals(text, jobs.toList(), (plan as LightPlan.Secure).jobs)
    }

    private fun says(text: String, said: String, vararg guards: Guard = all.toTypedArray()) = assertEquals(text, LightPlan.Say(said), plan(text, guards.toList()))
    private fun lost(text: String, said: String, vararg guards: Guard = all.toTypedArray()) = assertEquals(text, LightPlan.Lost(said), plan(text, guards.toList()))
    private fun asks(text: String, asked: String, vararg guards: Guard = all.toTypedArray()) = assertEquals(text, LightPlan.Ask(asked), plan(text, guards.toList()))
    private fun refuses(text: String, vararg guards: Guard = all.toTypedArray()) {
        val plan = plan(text, guards.toList())
        assertTrue("$text: $plan", plan is LightPlan.Say && plan.text.startsWith("I never ") && "Google Home app" in plan.text)
    }

    @Test fun echoTellsHowADoorIs() {
        for (text in listOf("is the front door locked", "is the front door unlocked", "Listen Echo, is my front door still locked?", "tell me if the front door is locked", "did I lock the front door",
            "is the front door locked or not", "check the front door", "how is the front door", "make sure the front door is locked", "is the front door closed", "is the front door open right now",
            "what is the status of the front door", "front door status", "did someone leave the front door open", "can you check whether the front door is locked"))
            says(text, "Front door is closed, but not locked.")
        for (text in listOf("is the garage open", "is the garage door closed", "did I close the garage", "did I leave the garage open", "check the garage door")) says(text, "Garage door is open.")
        says("is the gate shut", "Driveway gate is partly open, and not locked.")
        says("is the back door locked", "Back door is locked.")
        // What it does not tell is said, and a contact sensor of that name may answer instead.
        lost("is the back door open", "Back door is locked. Back door does not tell whether it is open.")
        lost("is the garage locked", "Garage door is open. Garage door does not tell whether it is locked.")
        lost("is the shed door locked", "I found no door called shed.")
        lost("is the garage open", "Google Home shared no garage door with Ranyar.", alarm)
        lost("is the front door locked", "Front door does not tell whether it is locked.", front.copy(bolt = null, leaf = null))
    }

    @Test fun severalDoorsAreAllTold() {
        val shut = listOf(front.copy(bolt = Bolt.LOCKED), back.copy(leaf = Leaf.CLOSED), garage.copy(leaf = Leaf.CLOSED)).toTypedArray()
        for (text in listOf("are all the doors locked", "are the doors locked", "is any door unlocked", "is the house locked", "is everything locked", "did I lock up", "which doors are locked"))
            says(text, "Front door and Back door are closed and locked. Garage door is closed. Garage door does not tell whether it is locked.", *shut)
        says("are there any doors open".replace("are there", "are"), "Front door is closed, but not locked. Garage door is open. Driveway gate is partly open, and not locked. Back door is locked. Back door does not tell whether it is open.",
            front, garage, gate, back)
        for (text in listOf("is the front door locked and the garage closed", "are the front and back doors locked")) says(text, ONE)
    }

    @Test fun aLockThatIsNotWhollyLockedIsToldAsSuch() {
        for ((bolt, said) in listOf(Bolt.HALF to "not fully locked", Bolt.JAMMED to "jammed and may not be locked", Bolt.UNLATCHED to "not locked, and its latch is open"))
            says("is the front door locked", "Front door is $said.", front.copy(bolt = bolt, leaf = null))
        says("is the front door locked", "Front door is locked, but the door is open.", front.copy(bolt = Bolt.LOCKED, leaf = Leaf.OPEN))
        says("is the front door open", "Front door is open and reports that it was forced, and not locked.", front.copy(leaf = Leaf.FORCED))
        val job = Safeguard(front, Act.LOCK)
        assertEquals("Front door is locked.", job.said(front.copy(bolt = Bolt.LOCKED, leaf = null)))
        assertEquals("Front door is jammed and may not be locked. Check it yourself.", job.said(front.copy(bolt = Bolt.JAMMED)))
        assertEquals("Front door is not fully locked. Check it yourself.", job.said(front.copy(bolt = Bolt.HALF)))
        for (bolt in listOf(null, Bolt.UNLOCKED, Bolt.UNLATCHED))
            assertEquals("Front door took the command, but does not say that it is locked. Check it yourself.", job.said(front.copy(bolt = bolt)))
        assertEquals("Front door did not confirm it. Check it yourself.", job.said(null))
        assertFalse("it may still be turning", job.settled(front.copy(bolt = Bolt.HALF)))
        assertTrue(job.settled(front.copy(bolt = Bolt.LOCKED)))
    }

    @Test fun echoLocksAndCloses() {
        for (text in listOf("lock the front door", "Listen Echo, could you lock the front door please", "lock the front door behind me", "lock the hall door")) tells(text, Safeguard(front, Act.LOCK))
        for (text in listOf("close the garage", "shut the garage door", "close the garage door behind me", "lower the garage door", "close the garage doors")) tells(text, Safeguard(garage, Act.CLOSE))
        tells("close the gate", Safeguard(gate, Act.CLOSE))
        asks("lock the door", "I found Front door and Back door. Say which one, or say all of them.")
        lost("lock the shed door", "I found no door called shed.")
        // Only what has that name, with no word for a door in it.
        tells("lock the annex", Safeguard(front.copy(name = "Annex"), Act.LOCK), guards = listOf(front.copy(name = "Annex"), back))
        assertNull(plan("lock the annex"))
        says("close the front door", "Front door is already closed.")
        says("close the back door", "Back door cannot be closed from here.")
        says("lock the back door", "Back door is already locked.")
        says("lock the garage", "Garage door is open, so I have not locked it.")
        says("lock the front door", "Front door cannot be locked from here.", front.copy(takes = emptySet()))
        assertEquals("Garage door is closed.", Safeguard(garage, Act.CLOSE).said(garage.copy(leaf = Leaf.CLOSED)))
        assertEquals("I told Garage door to close. Ask me in a moment whether it is closed.", Safeguard(garage, Act.CLOSE).said(garage))
        assertEquals("Garage door did not confirm it. Check it yourself.", Safeguard(garage, Act.CLOSE).said(null))
    }

    @Test fun lockingTheHouseSaysWhatStaysOpen() {
        for (text in listOf("lock the house", "lock up", "lock everything", "lock all the doors", "lock the doors", "lock up the house")) {
            tells(text, Safeguard(front, Act.LOCK))
            assertEquals(text, "Front door is closed and locked. Back door is already locked. Garage door is open, so I have not locked it. Driveway gate is partly open, so I have not locked it.",
                (plan(text) as LightPlan.Secure).said(listOf(front.copy(bolt = Bolt.LOCKED))))
        }
    }

    @Test fun anOpenerWithOneButtonIsNeverPressedByGuess() {
        says("close the garage", "Garage door is already closed.", garage.copy(leaf = Leaf.CLOSED))
        says("close the garage", "Garage door does not tell whether it is open, so I leave it alone: an opener with one button could open it.", garage.copy(leaf = null))
        says("close the garage", "Garage door is moving, so I leave it alone.", garage.copy(leaf = Leaf.MOVING))
        says("close the garage", "Garage door is jammed or reporting a problem, so I leave it alone.", garage.copy(leaf = Leaf.JAMMED))
    }

    @Test fun theDoorIsNotTheGarageDoorWhereThereIsAnother() {
        says("close the door", "Front door cannot be closed from here.", front.copy(leaf = Leaf.OPEN), garage)
        tells("close the door", Safeguard(garage, Act.CLOSE), guards = listOf(garage))
        val side = Guard("6", "Side door", "Garage", Kind.LOCK, setOf(Act.LOCK), bolt = Bolt.UNLOCKED)
        tells("close the garage", Safeguard(garage, Act.CLOSE), guards = listOf(garage, side))
        tells("lock the garage", Safeguard(side, Act.LOCK), guards = listOf(garage, side))
        assertEquals("Hall door lock", Guard("7", "Door lock", "Hall", Kind.LOCK).called)
    }

    @Test fun echoTurnsTheAlarmSystemOnAndTellsHowItIs() {
        for (text in listOf("arm the alarm", "turn on the alarm", "turn the alarm on", "activate the alarm system", "arm the house", "switch on the security system", "arm the security system"))
            tells(text, Safeguard(simple, Act.ARM), guards = listOf(simple, front))
        for (text in listOf("arm the alarm", "turn on the alarm")) asks(text, "House alarm: home, away or night?")
        for (text in listOf("arm the alarm in night mode", "set the alarm to night", "arm the alarm for the night", "turn on the alarm in night mode", "turn the alarm on to night", "arm night mode", "set the security system to sleep mode"))
            tells(text, Safeguard(alarm, Act.ARM, levels[2]))
        for (text in listOf("arm home", "arm the home alarm in stay mode", "arm the alarm to home")) tells(text, Safeguard(alarm, Act.ARM, levels[0]))
        says("arm the alarm in vacation mode", "House alarm knows no vacation mode, only home, away and night.")
        says("arm the alarm in night mode", "House alarm can only be turned on, without a mode. Say: arm the alarm.", simple)
        val on = alarm.copy(alarm = Alarm.ON, level = levels[1])
        for (text in listOf("is the alarm on", "is the alarm armed", "is the house armed", "is the security system active", "did I arm the alarm", "how is the alarm system", "check the alarm")) says(text, "House alarm is on, set to away.", on)
        // Another mode may guard less.
        says("arm the alarm in home mode", "House alarm is already on, set to away. I change that only while it is off.", on)
        says("arm the alarm", "House alarm is already turning on.", alarm.copy(alarm = Alarm.ARMING))
        says("arm the alarm in home mode", "House alarm does not tell whether it is on, so I leave it alone.", alarm.copy(alarm = null))
        says("is the alarm on", "House alarm is sounding. Check it now.", alarm.copy(alarm = Alarm.SOUNDING))
        lost("is the alarm system on", "House alarm does not tell whether it is on.", alarm.copy(alarm = null))
        lost("arm the alarm", "Google Home shared no alarm system with Ranyar.", front)
        val job = Safeguard(simple, Act.ARM)
        assertEquals("House alarm is turning on.", job.said(alarm.copy(alarm = Alarm.ARMING)))
        assertEquals("House alarm took the command, but does not say that it is on. Check it yourself.", job.said(alarm))
        assertEquals("House alarm did not confirm it. Check it yourself.", job.said(null))
    }

    @Test fun anAlarmMayBeTheClocks() {
        for (text in listOf("set an alarm for 7", "set an alarm", "set the alarm for seven", "set the alarm to 7", "set the alarm for half past six", "turn on my 7 am alarm", "turn off the morning alarm", "turn on an alarm",
            "cancel my alarm for tomorrow", "snooze the alarm", "is my alarm set for seven", "is the alarm set for tomorrow", "set a timer for ten minutes", "wake me at seven", "is the smoke alarm on", "how is the smoke alarm",
            "turn off the smoke alarm", "turn on the alarm tonight", "turn on the alarm in ten minutes")) assertNull(text, plan(text))
        // Without an alarm system in the home it is never this one.
        for (text in listOf("turn on the alarm", "turn off the alarm", "is the alarm on", "stop the alarm", "set the alarm")) assertNull(text, plan(text, listOf(front, garage)))
        says("set the alarm", "To turn on the alarm system, say: arm the alarm.")
    }

    @Test fun echoNeverOpensUnlocksOrDisarms() {
        for (text in listOf("unlock the front door", "Listen Echo, please unlock the front door", "unlock the house", "unlock everything", "unlock all the doors", "unbolt the back door", "unlatch the gate", "open the front door",
            "open the garage", "could you open the garage door", "open up the garage", "raise the garage door", "lift the garage door", "pull up the garage door", "pull the garage door up", "toggle the garage door", "activate the garage door", "open the gate", "open all the doors", "open the house",
            "open the garage halfway", "open the garage to 50 percent", "open the garage a little bit", "close the garage halfway", "close the garage to 20 percent", "set the garage door to 50 percent", "stop the garage door", "pause the gate",
            "unlock the front door and lock the back door", "disarm the alarm", "disarm the house", "disarm", "turn off the alarm", "turn the alarm off", "shut off the alarm", "deactivate the security system", "set the alarm to off", "silence the alarm", "stop the alarm"))
            if (text == "disarm") assertNull(plan(text)) else refuses(text)
        // It says so without a look at the home, so the answer tells nothing about it.
        for (text in listOf("unlock the front door", "open the garage", "disarm the alarm")) assertTrue(text, GuardOrder.of(text)!!.sure)
        refuses("unlock the annex", front.copy(name = "Annex"))
        assertNull(plan("unlock the tablet"))
    }

    @Test fun wordsThatSayMoreChangeNothing() {
        for (text in listOf("lock the front door and open the garage", "lock the front door and the back door", "lock the front door when I leave", "lock the front door at ten", "lock the front door at 10 pm", "close the garage in ten minutes", "close the garage later",
            "lock all the doors except the back door", "arm the alarm tonight", "arm the alarm unless I am home")) says(text, ONE)
        for (text in listOf("do not lock the front door", "don't close the garage", "never arm the alarm", "remind me to lock the front door", "take a note that the garage is open", "close the task about the garage door", "open the note about the gate",
            "lock the screen", "lock it", "lock the workspace", "is it locked", "is the pull request closed", "is the shop open", "is anyone at the door", "who locked the front door", "when was the garage opened", "leave the garage open", "undo that",
            "turn on the garage", "turn on the garage light", "is the garage light on", "set the garage to 50 percent", "set the garage to 20 degrees", "ring the door bell", "is the door bell working", "show me the front door camera", "how long is the garage", "shut up",
            "what did we decide about the garage door", "is the lock file closed")) assertNull(text, plan(text))
    }

    @Test fun theAnswerToAQuestionNamesOneAndNothingElse() {
        fun answered(first: String, answer: String, guards: List<Guard> = all) = (GuardOrder.of(first)!!.with(answer) as GuardOrder?)?.plan(guards)
        assertEquals(LightPlan.Secure(listOf(Safeguard(front, Act.LOCK))), answered("lock the door", "the front one"))
        assertEquals(LightPlan.Secure(listOf(Safeguard(alarm, Act.ARM, levels[1]))), answered("arm the alarm", "away"))
        assertEquals(LightPlan.Secure(listOf(Safeguard(alarm, Act.ARM, levels[2]))), answered("turn on the alarm", "night mode please"))
        for (answer in listOf("not the front one", "open the front one", "unlock it", "what is the weather tomorrow", "the front and the back one")) assertNull(answer, answered("lock the door", answer))
        assertNull("a refusal asks nothing", GuardOrder.of("unlock the door")!!.with("the front one"))
    }

    @Test fun aNamedDoorIsNeverTheGateOfThatName() {
        val shut = front.copy(leaf = Leaf.OPEN)
        val gates = gate.copy(name = "Front gate", room = "Front")
        says("close the front door", "Front door cannot be closed from here.", shut, gates)
        for (text in listOf("close the front door", "is the front door open")) {
            lost(text, "I found no door called front.", back, garage, gates)
            lost(text, "Google Home shared no door with Ranyar.", gates)
        }
        tells("lock the front door", Safeguard(front, Act.LOCK), guards = listOf(front, gates.copy(leaf = Leaf.CLOSED)))
        tells("close the front gate", Safeguard(gates, Act.CLOSE), guards = listOf(shut, gates))
        // A garage door is one, where no other door has the name.
        val left = garage.copy(id = "8", name = "Left garage door")
        tells("close the left door", Safeguard(left, Act.CLOSE), guards = listOf(front, garage, left))
        says("close the left door", "Left door cannot be closed from here.", shut.copy(name = "Left door"), left)
    }

    @Test fun allOfThemAreThoseThatEchoNamed() {
        val doors = listOf(front.copy(leaf = Leaf.OPEN, takes = setOf(Act.CLOSE)), back.copy(leaf = Leaf.OPEN, takes = setOf(Act.CLOSE)))
        for (answer in listOf("all of them", "both", "everything", "all the doors", "both doors please")) {
            val order = GuardOrder.of("close the door")!!
            assertEquals(LightPlan.Ask("I found Front door and Back door. Say which one, or say all of them."), order.plan(doors + garage + gate))
            val plan = (order.with(answer) as GuardOrder).plan(doors + garage + gate)
            assertEquals(answer, doors.map { Safeguard(it, Act.CLOSE) }, (plan as LightPlan.Secure).jobs)
        }
        // Nor one that only came to the home, or got its name, after the question.
        val order = GuardOrder.of("close the door")!!
        order.plan(doors)
        for (answer in listOf("the garage", "all the garage doors")) assertFalse(answer, (order.with(answer) as GuardOrder).plan(doors + garage).let { it is LightPlan.Secure && garage in it.jobs.map(Safeguard::guard) })
        assertNull((order.with("the shed") as GuardOrder).plan(doors + front.copy(id = "7", name = "Shed door", leaf = Leaf.OPEN)))
        // The alarm system it asked about, not another one.
        val arm = GuardOrder.of("arm the alarm")!!
        arm.plan(listOf(alarm))
        assertEquals(LightPlan.Secure(listOf(Safeguard(alarm, Act.ARM, levels[1]))), (arm.with("away") as GuardOrder).plan(listOf(alarm.copy(id = "9"), alarm)))
    }

    @Test fun whatIsOfflineIsNeverSaidToBeSafe() {
        val gone = front.copy(bolt = Bolt.LOCKED, away = true)
        val told = "Front door is offline, so I cannot tell how it is now."
        for (text in listOf("is the front door locked", "is the front door open", "how is the front door")) lost(text, told, gone, back)
        says("are all the doors locked", "Back door is locked. $told", gone, back)
        says("lock the front door", "Front door is offline, so I have not locked it. Check it yourself.", gone.copy(bolt = Bolt.UNLOCKED))
        says("close the garage", "Garage door is offline, so I have not closed it. Check it yourself.", garage.copy(away = true))
        for (state in listOf(Alarm.ON, Alarm.OFF)) {
            lost("is the alarm armed", "House alarm is offline, so I cannot tell how it is now.", alarm.copy(alarm = state, away = true))
            says("arm the house", "House alarm is offline, so I have not turned it on. Check it yourself.", alarm.copy(alarm = state, away = true))
        }
        // One that goes away after the command has not confirmed it.
        assertFalse(Safeguard(front, Act.LOCK).settled(gone))
        assertEquals("Front door did not confirm it. Check it yourself.", Safeguard(front, Act.LOCK).said(gone))
    }

    @Test fun partsThatDisagreeAreNotSaidToBeClosedOrLocked() {
        for (leaf in Leaf.entries) assertEquals(leaf, Leaf.of(listOf(null, leaf, leaf)))
        for (bolt in Bolt.entries) assertEquals(bolt, Bolt.of(listOf(null, bolt, bolt)))
        assertNull(Leaf.of(listOf(null)))
        assertNull(Bolt.of(emptyList()))
        for (leaf in Leaf.entries - Leaf.CLOSED) for (both in listOf(listOf(Leaf.CLOSED, leaf), listOf(leaf, Leaf.CLOSED)))
            assertEquals(when (leaf) { Leaf.OPEN, Leaf.PARTLY -> null; Leaf.FORCED -> Leaf.JAMMED; else -> leaf }, Leaf.of(both))
        for (bolt in Bolt.entries - Bolt.LOCKED) assertEquals(bolt.takeIf { it == Bolt.JAMMED || it == Bolt.HALF }, Bolt.of(listOf(Bolt.LOCKED, bolt)))
        assertEquals(Leaf.PARTLY, Leaf.of(listOf(Leaf.OPEN, Leaf.PARTLY)))
        assertEquals(Leaf.JAMMED, Leaf.of(listOf(Leaf.MOVING, Leaf.JAMMED)))
        assertEquals(Bolt.UNLATCHED, Bolt.of(listOf(Bolt.UNLOCKED, Bolt.UNLATCHED)))
    }

    /** Every verb and every ending beside every name: nothing but a plain lock, close or arm ever comes of it, and never from a word that opens. */
    @Test fun noSentenceOpensUnlocksOrDisarms() {
        val harmless = listOf("lock", "close", "shut", "lower", "arm")
        val turned = listOf("turn on", "switch on", "activate", "enable", "set", "put on")
        val opening = listOf("unlock", "open", "raise", "lift", "unbolt", "unlatch", "disarm", "turn off", "switch off", "shut off", "deactivate", "disable", "stop", "pause", "cancel", "silence", "toggle", "trigger", "release",
            "pull up", "move", "undo", "reset", "restore", "leave", "keep", "hold", "press", "push", "start", "resume", "make", "do not lock", "don't close", "never arm", "stop closing", "un lock", "lock and unlock", "close and open", "close then open",
            "lock or unlock", "unlock then lock", "open and close")
        val names = listOf("", "it", "all", "everything", "the door", "the front door", "all the doors", "the lock", "the front door lock", "the garage", "the garage door", "the gate", "the driveway gate", "the house", "the house alarm", "the alarm", "the alarm system")
        val ends = listOf("", "open", "unlocked", "off", "halfway", "half open", "a bit", "to 0 percent", "to 50 percent", "to 100 percent", "to 0", "up", "again", "not", "and open it", "then unlock it", "but leave it open", "to off", "to open", "for five minutes", "until I open it", "in reverse")
        // Homes in which every one takes everything, however it is now.
        val homes = Leaf.entries.map { leaf -> all.map { it.copy(takes = Act.entries.toSet(), leaf = leaf, alarm = if (it.kind == Kind.ALARM) Alarm.OFF else null, levels = emptyList()) } }
        var secured = 0
        for (verb in harmless + turned + opening) for (name in names) for (end in ends) {
            val text = "$verb $name $end".trim().replace(Regex(" +"), " ")
            for (home in homes) {
                val plan = plan(text, home) as? LightPlan.Secure ?: continue
                secured++
                assertTrue("$text: $plan", verb in harmless + turned && end in listOf("", "up", "again"))
                assertTrue("$text: $plan", verb !in turned || plan.jobs.all { it.act == Act.ARM })
                // Nothing presses the button of a closed door.
                assertTrue("$text: $plan", plan.jobs.none { it.act == Act.CLOSE && it.guard.leaf !in setOf(Leaf.OPEN, Leaf.PARTLY, Leaf.FORCED) })
            }
        }
        assertTrue("the sweep locks something", secured > 50)
    }

    /** What is not written cannot be sent. */
    @Test fun theCodeThatTouchesGoogleHasNoCommandThatOpens() {
        assertEquals(listOf(Act.LOCK, Act.CLOSE, Act.ARM), Act.entries)
        val source = listOf("src/home", "app/src/home", "android/app/src/home").map { File(it, "kotlin/com/istaryo/satellite/HomeLibrary.kt") }.first(File::isFile).readText()
        for (never in listOf("unlock(?!ed)", "unbolt", "unlatch(?!ed)", "open\\(", "openBatchable", "goToOpenPercentage", "\\bstep\\(", "\\bstop\\(", "calibrate", "latch = ", "cancel = ", "Batchable", "MoveToFullyOpened", "MoveToPedestrian", "MoveToVentilation", "MoveToSignature"))
            assertNull(never, Regex("\\.$never|(?<![.\\w])$never", RegexOption.IGNORE_CASE).findAll(source).firstOrNull()?.value)
        fun calls(command: String) = Regex("\\b$command[( ][^\\n]*").findAll(source).map { it.value }.toList()
        assertEquals(1, calls("armDisarm").size)
        assertTrue(calls("armDisarm").single().startsWith("armDisarm(true)"))
        assertEquals(listOf("moveTo { position = ClosureControlTrait.TargetPositionEnum.MoveToFullyClosed }"), calls("moveTo"))
        for (command in listOf("lockDoor", "\\.lock", "\\.close")) assertEquals(command, 1, Regex("$command\\(").findAll(source).count())
        assertEquals("nothing else is called or set where commands are sent", emptySet<String>(), strange(source))
        // What the list above cannot know of, a switch or a blind on the same device, is found as well.
        val send = "private suspend fun HomeDevice.send(job: Safeguard) {"
        for ((line, found) in mapOf("type.trait(OnOff)?.toggle()" to "toggle", "power.on()" to "on", "cover.upOrOpen()" to "upOrOpen", "cover.goToLiftPercentage(0u)" to "goToLiftPercentage", "turn(null)" to "turn", "latch = true" to "latch ="))
            assertTrue(line, found in strange(source.replace(send, "$send\n        $line")))
        assertEquals("only to close", setOf("Close"), Regex("OpenClose\\.Command\\.(\\w+)").findAll(source).map { it.groupValues[1] }.toSet())
    }

    private companion object {
        /** The body of the function that begins with [head]. */
        private fun body(source: String, head: String): String {
            val start = source.indexOf('{', source.indexOf(head).also { check(it >= 0) { "$head is gone" } })
            var depth = 0
            for (i in start until source.length) {
                if (source[i] == '{') depth++ else if (source[i] == '}' && --depth == 0) return source.substring(start + 1, i)
            }
            error("$head never ends")
        }

        /** What the two functions that command a lock, a door or an alarm system call and set beyond what they need. */
        fun strange(source: String): Set<String> {
            val known = mapOf(
                "private suspend fun HomeDevice.send(job: Safeguard)" to setOf("when", "guardTypes", "firstNotNullOfOrNull", "trait", "checkNotNull", "takeIf", "supports", "let", "lockDoor", "lock", "close", "moveTo", "armDisarm",
                    "parts =", "position =", "armLevel ="),
                "override fun secure(" to setOf("mutableMapOf<String, Guard>", "tell", "then", "map", "send", "copy", "withTimeoutOrNull", "filter", "has", "type", "merge", "first", "guard", "settled",
                    "after =", "room =", "after[id.id] =", "bolt =", "leaf =", "alarm =", "level =", "now ="))
            return known.flatMap { (head, allowed) ->
                val code = body(source, head).replace(Regex("//[^\n]*"), "")
                (Regex("([\\w]+(?:<[^>()]*>)?) ?[({]").findAll(code).map { it.groupValues[1] } + Regex("([\\w.\\[\\]]+ =)(?!=)").findAll(code).map { it.groupValues[1] }) - allowed
            }.toSet()
        }

        const val ONE = "I take one door or alarm system at a time, and only for now. I have changed nothing."
    }
}
