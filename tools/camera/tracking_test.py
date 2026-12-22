# ============================================================
# SMART CLASSROOM - Camera upgrade 4: does stronger tracking keep the same anonymous ID? (no camera needed)
#
# 3 simulated lessons of 60 s at 6.5 frames per second (tools/camera/synthetic_classroom.py TrackingVideo, memory only):
# 20 students; each looks down about twice a minute (face gone 0.5-2.5 s, comes back a bit lower); 3 people walk
# through the picture in front of the students. Real YuNet face detection on every frame; then the OLD tracker
# (STRONG_TRACKING = False) and the NEW one (True) get exactly the same faces.
# Measured:
#   ID switches            a student's ID changes (should be 0)
#   same ID after looking down
#   IDs taken by a walker  the person walking past got a student's ID
#   anonymous IDs created  (ideal: 20 students; walkers are not students)
#   class count correct    frames where the counted students = the 20 students in the room (looking down = still there)
#
#   python tools\camera\tracking_test.py          (about 3 minutes)
# Output: results\tracking_test.json
# ============================================================

import json
import os
import sys
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.detector import FaceDetector, overlap
from core.tracker import CentroidTracker
from tools.camera.synthetic_classroom import TrackingVideo

SEEDS = [0, 1, 2]
OUTPUT = os.path.join("results", "tracking_test.json")


def detections(video):
    """Real YuNet faces on every frame + the true student boxes (frames thrown away at once)."""
    detector = FaceDetector("yunet")
    frames = []
    config.TILED_DETECTION = False           # the same faces for both trackers (tiles are tested separately)
    for i in range(video.count):
        picture, truth, t = video.frame(i)
        frames.append((detector.detect(picture), truth, t))
    return frames


def owner(face, truth):
    """The student this detected face belongs to (true box overlaps), or None (a walker)."""
    best = max(((overlap(face, box), number) for number, box in truth.items() if box), default=(0, None))
    return best[1] if best[0] > 0.3 else None


def run(frames, video, strong):
    students = len(video.students)
    with mock.patch.object(config, "STRONG_TRACKING", strong):
        tracker = CentroidTracker()
        last_id, switches, taken, owners = {}, 0, 0, {}
        id_at, correct, close, errors = {}, 0, 0, []
        for faces, truth, t in frames:
            tracks = tracker.update(faces, now=t)
            for face, track in zip(faces, tracks):
                number = owner(face, truth)
                if number is None:
                    if owners.get(track.id) is not None:
                        taken += 1                               # the walker got a student's ID
                    continue
                owners.setdefault(track.id, number)
                if number in last_id and last_id[number] != track.id:
                    switches += 1
                last_id[number] = track.id
                id_at.setdefault(number, []).append((t, track.id))
            counted = sum(1 for tr in tracker.tracks if CentroidTracker.counted(tr))
            if t >= 1.5:                                         # after the first faces were confirmed
                correct += counted == students
                close += abs(counted - students) <= 1
                errors.append(abs(counted - students))
        # same ID after looking down: the ID just before the student looked down vs just after
        kept = total = 0
        for number, s in enumerate(video.students):
            seen = id_at.get(number, [])
            for a, b in s["down"]:
                before = [i for time_, i in seen if time_ < a]
                after = [i for time_, i in seen if time_ >= b]
                if before and after:
                    total += 1
                    kept += before[-1] == after[0]
        measured = [f for f in frames if f[2] >= 1.5]
        return {"id_switches": switches, "same_id_after_looking_down_pct": round(100 * kept / max(1, total), 1),
                "looking_down_events": total, "ids_taken_by_walker": taken, "ids_created": tracker.next_number - 1,
                "count_correct_pct": round(100 * correct / max(1, len(measured)), 1),
                "count_within_1_pct": round(100 * close / max(1, len(measured)), 1),
                "mean_count_error": round(float(np.mean(errors)), 2)}


def main():
    report = {"lessons": len(SEEDS), "seconds": 60, "fps": 6.5, "students": 20, "walkers_per_lesson": 3, "runs": []}
    for seed in SEEDS:
        video = TrackingVideo(seconds=60, fps=6.5, seed=seed)
        frames = detections(video)
        row = {"seed": seed, "old": run(frames, video, False), "new": run(frames, video, True)}
        report["runs"].append(row)
        print(f"lesson {seed}: old {row['old']} | new {row['new']}", flush=True)
    for name in ("old", "new"):
        rows = [r[name] for r in report["runs"]]
        report[name] = {key: (round(float(np.mean([r[key] for r in rows])), 2) if isinstance(rows[0][key], float)
                              else int(sum(r[key] for r in rows))) for key in rows[0]}
    print("TOTAL old", report["old"], "| new", report["new"])
    with open(OUTPUT, "w") as f:
        json.dump(report, f, indent=2)
    print(f"Saved {OUTPUT}")


if __name__ == "__main__":
    main()
