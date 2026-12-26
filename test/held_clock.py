"""A clock that stands still, for the tests of scripts that read the date.

In a test's own process, `clock_at(moment)` takes the place of the `datetime` a script imported. To run a script as a
process of its own on such a clock:

    python test/held_clock.py <moment, in ISO 8601 with its offset> <script> [the script's arguments]

The script runs as the main program and knows nothing of this. The time zone the process should be in goes in its TZ, as
`SKF-14` for 14 hours ahead of UTC: POSIX and Windows both read that form.
"""

from __future__ import annotations

import datetime as clock
import runpy
import sys


def clock_at(moment: clock.datetime) -> type[clock.datetime]:
    """A `datetime` whose now() is always `moment`."""
    class Held(clock.datetime):
        @classmethod
        def now(cls, tz=None):
            return moment.astimezone(tz) if tz else moment.astimezone().replace(tzinfo=None)

    return Held


if __name__ == "__main__":
    at, script = sys.argv[1:3]
    clock.datetime = clock_at(clock.datetime.fromisoformat(at))
    del sys.argv[:2]
    runpy.run_path(script, run_name="__main__")
