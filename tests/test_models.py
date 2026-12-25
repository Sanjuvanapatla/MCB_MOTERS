import unittest

import cv2
import numpy as np

from shiftpin.capture import CENTER_MATCH, TURN_DELTA, TURN_MATCH
from shiftpin.core import Problem
from shiftpin.vision import Hint, Vision, decode, similar

from .media import available, encode, frames


class Images(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vision = Vision(1)
        if available():
            cls.samples = frames(cls.vision)

    def test_empty_and_invalid(self):
        for frame in [
            "!?" * 90,
            encode(np.zeros((720, 800, 3), np.uint8)),
            encode(np.zeros((128, 128, 3), np.uint8)),
        ]:
            with self.assertRaises(Problem):
                decode(frame)
        with self.assertRaises(Hint):
            self.vision.measure(encode(np.zeros((480, 480, 3), np.uint8)))

    @unittest.skipUnless(available(), "Run python -m tests.media for photographic checks")
    def test_positive_negative_and_both_turns(self):
        v = self.vision
        a = v.measure(encode(self.samples[306]))
        other = v.measure(encode(self.samples[0]))
        with self.assertRaises(Problem):
            similar(a.vector, other.vector, CENTER_MATCH)
        for i in [315, 510, 501]:
            front = v.measure(encode(self.samples[i]))
            similar(a.vector, front.vector, CENTER_MATCH)
        for direction in [-1, 1]:
            turn = v.measure(encode(self.samples[direction * 441]))
            similar(a.vector, turn.vector, TURN_MATCH)
            self.assertGreater((a.yaw - turn.yaw) * direction, TURN_DELTA)

    @unittest.skipUnless(available(), "Run python -m tests.media for photographic checks")
    def test_more_than_one_face(self):
        frame = np.zeros((480, 480, 3), np.uint8)
        frame[90:330, :240] = cv2.resize(self.samples[0], (240, 240))
        frame[90:330, 240:] = cv2.resize(self.samples[306], (240, 240))
        with self.assertRaisesRegex(Hint, "Only one"):
            self.vision.measure(encode(frame))
