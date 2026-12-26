"""Wait for the wall clock to move, for tests where one thing happens after another."""

import time


def next_tick() -> None:
    """Return once ``time.time()`` shows a later millisecond.

    Windows' clock moves in steps of about 16 ms, so what a test does next
    could otherwise get the same time as what it did before."""
    before, limit = int(time.time() * 1000), time.monotonic() + 5
    while int(time.time() * 1000) <= before:
        if time.monotonic() > limit:
            raise AssertionError('the clock stood still for 5 seconds')
        time.sleep(0.001)
