package com.istaryo.satellite

import org.junit.Assert.assertEquals
import org.junit.Test

class PageSizeTest {
    private fun real(xdpi: Float, ydpi: Float, shipped: Int) = PageSize.real(xdpi, ydpi, shipped)

    @Test fun aScreenDrawnLargerThanItsRealDpiIsScaledDown() {
        assertEquals(0.858, real(344.406f, 342.231f, 400), 0.0)  // Legion Tab Y700, 8.8 inch
        assertEquals(0.885, real(425f, 425f, 480), 0.0)
    }

    @Test fun aScreenDrawnAtItsRealDpiOrSmallerIsLeftAlone() {
        assertEquals(1.0, real(422f, 422f, 420), 0.0)
        assertEquals(1.0, real(520f, 520f, 420), 0.0)
    }

    @Test fun controlsStayLargeEnoughToTouch() = assertEquals(0.8, real(280f, 280f, 400), 0.0)

    @Test fun aDpiTheMakerGotWrongChangesNothing() {
        assertEquals(1.0, real(160f, 160f, 480), 0.0)
        assertEquals(1.0, real(0f, 0f, 480), 0.0)
        assertEquals(1.0, real(Float.NaN, 400f, 480), 0.0)
        assertEquals(1.0, real(400f, 400f, 0), 0.0)
    }
}
