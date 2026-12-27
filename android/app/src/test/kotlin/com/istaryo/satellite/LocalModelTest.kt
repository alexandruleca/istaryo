package com.istaryo.satellite

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class LocalModelTest {
    @Test fun theLargestWindowLeavesAndroidItsMemory() {
        assertNull(ModelWindow.largest(4_000))
        assertEquals(8_192, ModelWindow.largest(5_200))
        assertEquals(65_536, ModelWindow.largest(6_000))
        assertEquals(262_144, ModelWindow.largest(9_000))
        for (window in ModelWindow.SIZES) assertTrue(ModelWindow.largest(ModelWindow.needs(window) + ModelWindow.SPARE_MB)!! >= window)
    }

    /** What the tablet used, in MB: ADR 0634. Too low a need once ended in a restart of the whole tablet. */
    @Test fun theNeedCoversWhatWasMeasured() {
        assertTrue(ModelWindow.needs(131_072) >= 3_635)
        assertTrue(ModelWindow.needs(262_144) >= 5_645)
    }

    @Test fun aShortChatTakesTheSmallestWindow() {
        assertEquals(8_192, ModelWindow.holding(2_600))
        assertEquals(32_768, ModelWindow.holding(8_193))
        assertEquals(262_144, ModelWindow.holding(200_000))
        assertNull(ModelWindow.holding(262_145))
    }

    @Test fun aLongWindowKeepsItsTextOffTheAiChip() {
        assertFalse("-nkvo" in ModelWindow.arguments(65_536, chip = true))
        val long = ModelWindow.arguments(131_072, chip = true)
        assertTrue(long.containsAll(listOf("-nkvo", "-fa", "-ub")))
        assertEquals(listOf("-dev", "none", "-ngl", "0", "-c", "131072"), ModelWindow.arguments(131_072, chip = false))
    }

    @Test fun aProcessorWithoutTheEnginesInstructionsIsRefused() {
        val new = "Features\t: fp asimd atomics fphp asimdhp asimddp i8mm bf16 bti\n"
        assertTrue(ModelProcessor.fits("processor\t: 0\n$new"))
        assertFalse(ModelProcessor.fits("processor\t: 0\n" + new.replace(" i8mm", "")))
        assertFalse(ModelProcessor.fits(""))
    }
}
