# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""rocky_audio_sink.Jbl without a Pi or sound: simulated JBL, aplay and clock."""
import array
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "robot"))

import rocky_audio_sink as sink  # noqa: E402


class FakeAplay:
    def __init__(self):
        self.stdin = io.BytesIO()
        self.code = None

    def poll(self):
        return self.code


class Rig:
    """A simulated JBL: on/off, calls, players opened and closed."""

    def __init__(self, on=True):
        self.t = 1000.0
        self.on = on
        self.pages = 0
        self.players = []
        self.stopped = []
        self.jbl = sink.Jbl(connected=lambda: self.on, page=self._page, start=self._start,
                            stop=self.stopped.append, clock=lambda: self.t, sleep=lambda s: None)

    def _page(self):
        self.pages += 1

    def _start(self):
        p = FakeAplay()
        self.players.append(p)
        return p

    def run(self, seconds):
        """Runs the monitoring loop for `seconds` of simulated time."""
        end = self.t + seconds
        while self.t < end:
            self.t += max(0.05, self.jbl.tick())


def voice(secs, level=1000):
    n = int(sink.RATE * secs)
    return sink.to_stereo(array.array("h", [level] * n).tobytes()), False, secs


def silence(secs):
    return sink.to_stereo(bytes(2 * int(sink.RATE * secs))), True, secs


def test_to_stereo_duplicates_each_sample():
    mono = array.array("h", [1, -2, 300]).tobytes()
    assert array.array("h", sink.to_stereo(mono)).tolist() == [1, 1, -2, -2, 300, 300]


def test_opens_when_rocky_connects_and_plays_voice():
    rig = Rig()
    rig.run(1)
    assert rig.players == []          # no Rocky: nothing open
    rig.jbl.rocky = True
    rig.run(1)
    assert len(rig.players) == 1
    rig.jbl.write(*voice(0.1))
    assert len(rig.players[0].stdin.getvalue()) == 4 * int(sink.RATE * 0.1)


def test_late_silence_is_skipped_but_voice_never():
    rig = Rig()
    rig.jbl.rocky = True
    rig.jbl.tick()                    # opens aplay, without advancing time
    out = rig.players[0].stdin
    for _ in range(20):               # 2s of voice at once: ahead of real time
        rig.jbl.write(*voice(0.1))
    n = len(out.getvalue())
    rig.jbl.write(*silence(0.1))   # late silence: skipped
    assert len(out.getvalue()) == n
    rig.jbl.write(*voice(0.1))        # voice always goes through
    assert len(out.getvalue()) > n
    rig.t += 3.0                      # real time has caught up: silence resumes
    rig.jbl.write(*silence(0.1))
    assert len(out.getvalue()) > n + 4 * int(sink.RATE * 0.1)


def test_jbl_off_pages_rarely_and_drops_sound():
    rig = Rig(on=False)
    rig.jbl.rocky = True
    rig.run(60)
    assert rig.pages == 3             # at 0, 20 and 40s, not every 2s
    rig.jbl.write(*voice(0.1))        # nothing to open: dropped without error
    assert rig.players == []
    rig.on = True                     # turn it on: it comes back on its own
    rig.run(3)
    assert len(rig.players) == 1
    assert rig.pages == 3


def test_keeps_stream_with_silence_after_rocky_leaves_then_releases():
    rig = Rig()
    rig.jbl.rocky = True
    rig.run(1)
    rig.jbl.rocky, rig.jbl.t_rocky_gone = False, rig.t
    rig.run(10)                       # Rocky's WiFi drops: the JBL receives silence
    assert rig.stopped == []
    assert len(rig.players[0].stdin.getvalue()) > 0
    rig.run(sink.LINGER_S)
    assert rig.stopped == [rig.players[0]]


def test_dead_player_is_reopened():
    rig = Rig()
    rig.jbl.rocky = True
    rig.run(1)
    rig.players[0].code = 1           # the JBL dropped off, aplay is dead
    rig.run(3)
    assert rig.stopped == [rig.players[0]]
    assert len(rig.players) == 2
