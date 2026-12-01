# Tests for core/tracker.py - anonymous IDs by position
# Run from the project folder:  python -m unittest discover tests -v

import unittest
from unittest import mock

import config
from core.tracker import CentroidTracker


def ids(tracks):
    return [t.id for t in tracks]


class TestTracker(unittest.TestCase):
    """The original tracker (STRONG_TRACKING = False); the stronger one: tests/test_camera_upgrade.py."""

    def setUp(self):
        patch = mock.patch.object(config, "STRONG_TRACKING", False)
        patch.start()
        self.addCleanup(patch.stop)
        self.tracker = CentroidTracker(max_distance=60, max_missing=15)

    def test_new_faces_get_new_ids(self):
        tracks = self.tracker.update([(100, 100, 50, 50), (400, 100, 50, 50)])
        self.assertEqual(ids(tracks), ["S01", "S02"])
        self.assertEqual(tracks[0].name, "Student 01")

    def test_moving_face_keeps_its_id(self):
        self.tracker.update([(100, 100, 50, 50)])
        tracks = self.tracker.update([(120, 110, 50, 50)])   # moved ~22 px
        self.assertEqual(ids(tracks), ["S01"])

    def test_far_jump_is_a_new_student(self):
        self.tracker.update([(100, 100, 50, 50)])
        tracks = self.tracker.update([(500, 100, 50, 50)])
        self.assertEqual(ids(tracks), ["S02"])

    def test_order_of_faces_does_not_matter(self):
        self.tracker.update([(100, 100, 50, 50), (400, 100, 50, 50)])
        tracks = self.tracker.update([(405, 100, 50, 50), (95, 100, 50, 50)])
        self.assertEqual(ids(tracks), ["S02", "S01"])

    def test_two_faces_never_share_an_id(self):
        self.tracker.update([(100, 100, 50, 50)])
        # Two faces both close to S01: the nearer one keeps S01, the other is new
        tracks = self.tracker.update([(130, 100, 50, 50), (105, 100, 50, 50)])
        self.assertEqual(ids(tracks), ["S02", "S01"])

    def test_short_gap_keeps_the_id(self):
        self.tracker.update([(100, 100, 50, 50)])
        for _ in range(10):                                  # face missed for 10 frames
            self.tracker.update([])
        self.assertEqual(ids(self.tracker.update([(100, 100, 50, 50)])), ["S01"])

    def test_long_gap_forgets_the_student(self):
        self.tracker.update([(100, 100, 50, 50)])
        for _ in range(16):                                  # more than max_missing
            self.tracker.update([])
        self.assertEqual(self.tracker.tracks, [])
        self.assertEqual(ids(self.tracker.update([(100, 100, 50, 50)])), ["S02"])

    def test_extra_values_in_box_are_ignored(self):
        tracks = self.tracker.update([(100, 100, 50, 50, 0.93)])   # detector score included
        self.assertEqual(tracks[0].box, (100, 100, 50, 50))

    def test_reset_starts_again_at_s01(self):
        self.tracker.update([(100, 100, 50, 50), (400, 100, 50, 50)])
        self.tracker.reset()
        self.assertEqual(self.tracker.tracks, [])
        self.assertEqual(ids(self.tracker.update([(400, 100, 50, 50)])), ["S01"])


if __name__ == "__main__":
    unittest.main()
