# Tests for upgrade Step A: multi-cue engagement (my CNN's emotion + head direction from YuNet points)
#  - head angles from the 5 face points (checked on a simple 3D face model with known angles)
#  - head states facing / down / side and the multi-cue engagement rule
#  - side faces: emotion not used ("emotion not readable"), head direction decides
#  - face alignment: the eyes are level after it
#  - all switches off = exactly as before
# Run from the project folder:  python -m unittest tests.test_multi_cue -v

import json
import math
import os
import unittest

import cv2
import numpy as np

import config
from core import head_pose
from models.classifier import align_face, eye_angle
from core.engagement import EMOTIONS, class_stats, engagement_level, student_state, update_student
from core.tracker import Track

SWITCHES = ("HEAD_POSE", "ENGAGEMENT_MODEL", "SIDE_FACE_SKIP", "FACE_ALIGNMENT", "MODEL_MODE", "FAR_FACE_EMOTION",
            "SMOOTHING", "QUALITY_GATE", "CONFIRM_GATE", "TEMPERATURE_SCALING")

# A simple 3D face (mm), nose tip at 0: x = right, y = down, z = away from the camera.
# Same proportions as the factors in config.py (eyes 64 mm apart, 32 mm behind the nose tip, ...)
FACE_3D = {"right_eye": (-32, -42, 32), "left_eye": (32, -42, 32), "nose": (0, 0, 0),
           "right_mouth": (-25, 31.7, 32), "left_mouth": (25, 31.7, 32)}


def project(yaw, pitch, roll=0.0, scale=1.5, centre=(300, 200)):
    """The 5 points a camera would see for a head turned by yaw / pitch / roll degrees."""
    y, p, r = (math.radians(a) for a in (yaw, pitch, roll))
    turn_yaw = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    turn_pitch = np.array([[1, 0, 0], [0, math.cos(p), -math.sin(p)], [0, math.sin(p), math.cos(p)]])
    turn_roll = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
    points = []
    for name in ("right_eye", "left_eye", "nose", "right_mouth", "left_mouth"):
        x, yy, _ = turn_roll @ turn_pitch @ turn_yaw @ np.array(FACE_3D[name], float)
        points.append((centre[0] + scale * x, centre[1] + scale * yy))
    return points


def one_hot(emotion):
    row = np.zeros(len(EMOTIONS))
    row[EMOTIONS.index(emotion)] = 1.0
    return row


class SwitchesTestCase(unittest.TestCase):
    """Saves the multi-cue switches before each test and puts them back afterwards."""

    def setUp(self):
        self.saved = {name: getattr(config, name) for name in SWITCHES}

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(config, name, value)

    def switch_on(self, model="multi_cue", side_skip=True):
        config.HEAD_POSE, config.ENGAGEMENT_MODEL, config.SIDE_FACE_SKIP = True, model, side_skip


class TestHeadAngles(unittest.TestCase):
    def test_front_face_is_about_zero(self):
        yaw, pitch = head_pose.head_angles(project(0, 0))
        self.assertAlmostEqual(yaw, 0, delta=1)
        self.assertAlmostEqual(pitch, 0, delta=3)

    def test_known_angles_are_found_again(self):
        # Checks the maths of head_angles (the real accuracy on students depends on YuNet's points).
        # Turned AND tilted at the same time is the hardest case: measured error max 7.3 deg (yaw) and
        # 9.2 deg (pitch), mean 1-2 deg, for yaw -45..45 and pitch -20..30.
        for yaw in (-40, -20, 0, 20, 40):
            for pitch in (-15, 0, 15, 30):
                found_yaw, found_pitch = head_pose.head_angles(project(yaw, pitch))
                self.assertAlmostEqual(abs(found_yaw), abs(yaw), delta=8, msg=(yaw, pitch))
                self.assertAlmostEqual(found_pitch, pitch, delta=10, msg=(yaw, pitch))

    def test_tilted_head_gives_the_same_answer(self):
        straight = head_pose.head_angles(project(25, 10))
        tilted = head_pose.head_angles(project(25, 10, roll=20))
        self.assertAlmostEqual(straight[0], tilted[0], delta=1)
        self.assertAlmostEqual(straight[1], tilted[1], delta=1)

    def test_no_points_no_angles(self):
        self.assertIsNone(head_pose.head_angles(None))              # Haar Cascade gives no points
        self.assertIsNone(head_pose.head_angles([(1, 1)] * 5))      # eyes on top of each other


class TestHeadStates(unittest.TestCase):
    def test_three_states(self):
        self.assertEqual(head_pose.state_from_angles(5, 5), "facing")
        self.assertEqual(head_pose.state_from_angles(0, config.HEAD_DOWN_PITCH + 5), "down")
        self.assertEqual(head_pose.state_from_angles(config.HEAD_SIDE_YAW + 5, 0), "side")
        self.assertEqual(head_pose.state_from_angles(-(config.HEAD_SIDE_YAW + 5), 30), "side")

    def test_states_from_a_projected_face(self):
        self.assertEqual(head_pose.state_from_angles(*head_pose.head_angles(project(0, 0))), "facing")
        self.assertEqual(head_pose.state_from_angles(*head_pose.head_angles(project(0, 35))), "down")
        self.assertEqual(head_pose.state_from_angles(*head_pose.head_angles(project(55, 0))), "side")

    def test_smoothed_over_the_last_frames(self):
        track = Track(1, (0, 0, 100, 100))
        for _ in range(9):
            head_pose.observe(track, project(0, 0))
        head_pose.observe(track, project(60, 0))                    # one odd frame does not change it
        self.assertEqual(head_pose.head_state(track), "facing")
        self.assertTrue(track.side_now)                             # ... but this frame is too far to the side
        self.assertEqual(len(track.head), config.SMOOTHING_WINDOW)


class TestEngagementRule(SwitchesTestCase):
    def test_emotion_only_is_as_before(self):
        config.ENGAGEMENT_MODEL = "emotion_only"
        for level in ("High", "Medium", "Low"):
            for head in ("facing", "down", "side", None):
                self.assertEqual(engagement_level(level, head), level)

    def test_multi_cue_examples(self):
        config.ENGAGEMENT_MODEL = "multi_cue"
        cases = [("High", "facing", "High"),      # happy, looking at the board
                 ("High", "down", "High"),        # happy, writing
                 ("Medium", "facing", "Medium"),  # neutral, looking at the board
                 ("Medium", "down", "Medium"),    # neutral, reading / writing = working
                 ("Low", "facing", "Medium"),     # sad but following the lesson
                 ("Low", "down", "Low"),
                 ("Medium", "side", "Low"),       # neutral, looking away in a lecture
                 ("High", "side", "Medium")]
        for emotion_level, head, expected in cases:
            self.assertEqual(engagement_level(emotion_level, head, "lecture"), expected, (emotion_level, head))

    def test_looking_to_the_side_is_normal_in_group_work(self):
        config.ENGAGEMENT_MODEL = "multi_cue"
        self.assertEqual(engagement_level("Medium", "side", "lecture"), "Low")
        self.assertEqual(engagement_level("Medium", "side", "group"), "Medium")

    def test_not_readable_uses_the_head_direction_only(self):
        for model in ("emotion_only", "multi_cue"):
            config.ENGAGEMENT_MODEL = model
            self.assertEqual(engagement_level(None, "side", "lecture"), "Low")
            self.assertEqual(engagement_level(None, "side", "group"), "Medium")
            self.assertEqual(engagement_level(None, "facing", "lecture"), "High")

    def test_haar_without_points_keeps_the_emotion_level(self):
        config.ENGAGEMENT_MODEL = "multi_cue"
        self.assertEqual(engagement_level("Medium", None), "Medium")


class TestSideFaces(SwitchesTestCase):
    def test_side_face_emotion_not_used(self):
        self.switch_on()
        track = Track(1, (0, 0, 100, 100))
        for _ in range(10):
            head_pose.observe(track, project(config.SIDE_FACE_YAW + 10, 0))   # past the side limit
            update_student(track, None if track.side_now else one_hot("sad"))
        state = student_state(track)
        self.assertEqual(len(track.history), 0)                     # no CNN answer was used
        self.assertIsNone(state["emotion"])
        self.assertFalse(state["emotion_readable"])
        self.assertEqual((state["head"], state["level"]), ("side", "Low"))

    def test_class_counts(self):
        self.switch_on()
        students = []
        for number, (angles, emotion) in enumerate([((0, 0), "happy"), ((0, 0), "neutral"),
                                                    ((0, 35), "neutral"), ((60, 0), "sad")], start=1):
            track = Track(number, (0, 0, 100, 100))
            for _ in range(5):
                head_pose.observe(track, project(*angles))
                update_student(track, None if track.side_now else one_hot(emotion))
            students.append(student_state(track))
        stats = class_stats(students)
        self.assertEqual(stats["head_counts"], {"facing": 2, "down": 1, "side": 1})
        self.assertEqual(stats["not_readable"], 1)
        self.assertEqual(sum(stats["emotion_counts"].values()), 3)   # the side face has no emotion
        self.assertEqual(stats["total"], 4)
        self.assertNotIn(None, stats["low_emotion_counts"])


class TestAllSwitchesOff(SwitchesTestCase):
    def test_defaults_are_off(self):
        with open(os.path.join(config.BASE_DIR, "config.py"), encoding="utf-8") as f:
            source = f.read()
        self.assertIn('HEAD_POSE = False', source)
        self.assertIn('ENGAGEMENT_MODEL = "emotion_only"', source)
        self.assertIn('SIDE_FACE_SKIP = False', source)
        self.assertIn('FACE_ALIGNMENT = False', source)
        self.assertIn('EYE_STATE = False', source)

    def test_student_and_class_numbers_as_before(self):
        config.HEAD_POSE, config.ENGAGEMENT_MODEL, config.SIDE_FACE_SKIP = False, "emotion_only", False
        config.MODEL_MODE = "v3"                                    # Step G off too (v3 alone)
        config.FAR_FACE_EMOTION = False                             # final upgrade Part 3 off too
        config.SMOOTHING, config.QUALITY_GATE, config.CONFIRM_GATE = "window", False, False   # Step H off too
        config.TEMPERATURE_SCALING = False
        track = Track(1, (0, 0, 100, 100))
        state = update_student(track, one_hot("sad"))
        self.assertEqual(set(state), {"id", "name", "box", "emotion", "confidence", "level", "participating",
                                      "engaged_pct"})
        self.assertEqual((state["emotion"], state["level"]), ("sad", "Low"))
        stats = class_stats([state])
        self.assertNotIn("head_counts", stats)
        self.assertNotIn("not_readable", stats)


class TestFaceAlignment(unittest.TestCase):
    def picture_with_eyes(self, angle):
        """A grey picture with two white 'eyes' 40 px apart, tilted by angle degrees."""
        picture = np.full((300, 300), 90, np.uint8)
        centre, half = np.array([150.0, 140.0]), 20
        dx, dy = half * math.cos(math.radians(angle)), half * math.sin(math.radians(angle))
        eyes = [(centre[0] - dx, centre[1] - dy), (centre[0] + dx, centre[1] + dy)]
        for x, y in eyes:
            cv2.circle(picture, (round(x), round(y)), 4, 255, -1)
        return picture, eyes + [(150, 160), (135, 185), (165, 185)]

    def eye_rows(self, face):
        """y position of the left and right white dot in the aligned face."""
        half = face.shape[1] // 2
        rows = []
        for part in (face[:, :half], face[:, half:]):
            ys, _ = np.nonzero(part > 200)
            rows.append(ys.mean())
        return rows

    def test_eyes_are_level_after_alignment(self):
        for angle in (-25, -12, 12, 25):
            picture, points = self.picture_with_eyes(angle)
            self.assertAlmostEqual(eye_angle(points), angle, delta=1)
            face = align_face(picture, (100, 90, 100, 100), points)
            self.assertEqual(face.shape, (100, 100))                 # the same box size as before
            left, right = self.eye_rows(face)
            self.assertLess(abs(left - right), 1.5, angle)

    def test_level_eyes_are_not_changed(self):
        picture, points = self.picture_with_eyes(0)
        face = align_face(picture, (100, 90, 100, 100), points)
        self.assertTrue(np.array_equal(face, picture[90:190, 100:200]))


class TestDashboardTexts(unittest.TestCase):
    def test_new_texts_in_three_languages(self):
        for lang in ("en", "ckb", "ms"):
            with open(os.path.join(config.BASE_DIR, "translations", f"{lang}.json"), encoding="utf-8") as f:
                texts = json.load(f)
            for key in ("head_counts", "head_facing", "head_down", "head_side", "emotion_not_readable",
                        "emotion_not_readable_n"):
                self.assertIn(f"live.{key}", texts, (lang, key))
            for value in ("{facing}", "{down}", "{side}"):
                self.assertIn(value, texts["live.head_counts"], lang)

    def test_live_page_line_is_hidden_until_switched_on(self):
        with open(os.path.join(config.BASE_DIR, "templates", "live_monitor.html"), encoding="utf-8") as f:
            self.assertIn('id="head-counts" hidden', f.read())


if __name__ == "__main__":
    unittest.main()
