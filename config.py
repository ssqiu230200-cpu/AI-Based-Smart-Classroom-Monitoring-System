# ============================================================
# SMART CLASSROOM - All settings in one place
# Other files import from here, e.g.  from config import ALERT_THRESHOLD
# Settings marked (*) can also be changed by the teacher on the
# Settings page; the values here are the defaults.
# ============================================================

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# v1.3.0 folder layout: trained models + face detectors + labels in models\, databases in data\ (FOLDER_MAP.md)
MODELS_DIR = os.path.join(BASE_DIR, "models")
DATA_DIR = os.path.join(BASE_DIR, "data")
ENV_PATH = os.path.join(BASE_DIR, ".env")       # secrets file (API keys, the photo encryption key)

# Load secrets (e.g. GEMINI_API_KEY) from the .env file next to app.py into the environment.
# .env is in .gitignore, so keys are never shared.


def load_env_file(path):
    """Small built-in reader for NAME=value lines, used when python-dotenv is not installed
    (e.g. no internet to install it). Values already set in Windows are not overwritten."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            os.environ.setdefault(name.strip(), value.strip().strip('"').strip("'"))


try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, ".env"))
except ImportError:
    load_env_file(os.path.join(BASE_DIR, ".env"))


# ------------------------------------------------------------
# Emotion model (my own CNN; same 48x48 grayscale input and 7 labels for v2 and v3)
# ------------------------------------------------------------
# Which of my trained CNNs the live system uses. Switch back with one setting: MODEL_VERSION = "v2"
#   v2: train_model_v2.py - test accuracy 63.5% (64.2% with mirror averaging)
#   v3: train_model_v3.py (v2 trained further) - test accuracy 66.3% (66.9% with mirror averaging)
MODEL_VERSION = "v3"
MODEL_FILES = {"v2": "emotion_model_v2_best.keras", "v3": "emotion_model_v3_best.keras",
               "v4": "emotion_model_v4_best.keras", "v4b": "emotion_model_v4b_best.keras",
               "v4c": "emotion_model_v4c_best.keras",     # v4c: model upgrade Step 2 (train_model_v4c.py)
               "v6arch": "emotion_model_v6arch_best.keras",  # v6-arch: Step 3, SE block + wider dense (train_model_v6arch.py)
               "v6b": "emotion_model_v6b_best.keras"}        # v6b: v6-arch + KDEF 90 deg side faces (train_model_v6b.py)
MODEL_PATH = os.path.join(MODELS_DIR, MODEL_FILES[MODEL_VERSION])
# Upgrade Step G: v3 and v4 (my same CNN, trained again with FER+ labels + head turns) WORK TOGETHER - v3 is never
# replaced. "v3" = only v3 (as before). "ensemble_pose" = by the head turn (yaw, from the YuNet points):
#   |yaw| <  ENSEMBLE_FRONTAL_YAW          frontal: weighted average of v3 + v4 (weight chosen on validation)
#   ENSEMBLE_FRONTAL_YAW ... SIDE_FACE_YAW side: mostly v4 (weight chosen on side-face validation pictures)
#   |yaw| >  SIDE_FACE_YAW                 no emotion, only the head direction
# The numbers below come from tools/models/v4_compare.py --labels ferplus (results/model_v4/comparison_ferplus.md):
# weights chosen on v3's validation pictures with the FER+ labels (10 people per face), side limit = 45 deg.
# FER+ labels: straight faces 69.0% (v3) -> 79.1% (ensemble_pose), 45 deg 43.6% -> 70.7%. "v3" = exactly as before.
MODEL_MODE = "ensemble_pose"
# Final upgrade Part 2: which model is "v4" inside ensemble_pose ("v4" or "v4b" - v4b learned small faces), and which
# model reads FAR faces (under MIN_FACE_SIZE_EMOTION): "ensemble_pose" (as near faces) or "v4b" (FAR_MIX_WEIGHT_V3 x v3
# + the rest x v4b). Chosen by tools/models/v4b_compare.py (results/model_v4b/size_pose_comparison.md). Every file stays.
# Result (FER+ labels, 20-32 px faces): v3 + v4 51.3% -> v3 + v4b 59.5% macro-F1, never worse at any size or angle;
# with the original labels v3 + v4b is the best of all. So v4b is the partner of v3 everywhere (v3 is never replaced).
# If the v4b file is missing, v4 is used; if that is missing too, v3 alone.
# ---- LIVE MODEL SET (model upgrade, chosen by the student on 2026-11-20) - ONE line to go back ----
#   "v3+v6b_tuned"    = v3 + v6b (v6-arch + KDEF 90 deg side faces), tuned on validation (student chose 2026-11-22).
#                       FER+ 80.8%, RAF-DB 74.6/66.5, KDEF 0/45/90 deg 84.6/81.5/52.1 macro-F1, same CNN time
#                       (results\model_v6b\comparison.md)
#   "v3+v6arch_tuned" = the previous live mix (2026-11-20): FER+ 80.3% (results\model_v4c\comparison.md) - FALLBACK
#   "v3+v4b"          = the older live mix
LIVE_MODEL_SET = "v3+v6b_tuned"
if LIVE_MODEL_SET not in ("v3+v6b_tuned", "v3+v6arch_tuned", "v3+v4b"):
    raise ValueError('LIVE_MODEL_SET must be "v3+v6b_tuned", "v3+v6arch_tuned" or "v3+v4b"')
NEW_MIX = LIVE_MODEL_SET in ("v3+v6b_tuned", "v3+v6arch_tuned")      # tuned weights + per-emotion bias
# Which model works with v3 ("v4", "v4b", "v4c", "v6arch" or "v6b"). Every model file stays.
V4_MODEL = {"v3+v6b_tuned": "v6b", "v3+v6arch_tuned": "v6arch", "v3+v4b": "v4b"}[LIVE_MODEL_SET]
FAR_FACE_MODEL = "ensemble_pose"     # far faces use the same mix as near faces (v4b alone was not clearly better)
FAR_MIX_WEIGHT_V3 = 0.0
V4_MODEL_PATH = os.path.join(MODELS_DIR, MODEL_FILES[V4_MODEL])
V4_FALLBACK_PATH = os.path.join(MODELS_DIR, MODEL_FILES["v4"])
V4B_MODEL_PATH = os.path.join(MODELS_DIR, MODEL_FILES["v4b"])
# RAF-DB test: v5 (fine-tuned on FER+ + RAF-DB) as a THIRD model in the mix. 0.0 = off (as before, v3 + v4b only).
# > 0: v3 keeps its head-turn weight, v5 gets V5_MIX_WEIGHT, v4b the rest. Off until the student says yes.
V5_MIX_WEIGHT = 0.0
V5_MODEL_PATH = os.path.join(MODELS_DIR, "emotion_model_v5_best.keras")
ENSEMBLE_FRONTAL_YAW = 20
ENSEMBLE_FRONTAL_WEIGHT_V3 = 0.3     # frontal faces: 0.3 x v3 + 0.7 x v4b
ENSEMBLE_SIDE_WEIGHT_V3 = 0.1        # side faces: 0.1 x v3 + 0.9 x v4b
# ---- Tuned weights + per-emotion bias (set by LIVE_MODEL_SET above), tuned on VALIDATION faces only ----
# ENSEMBLE_TUNED_WEIGHTS: the v3 weight for straight / turned faces (instead of 0.3 / 0.1 above).
# CLASS_BIAS_CALIBRATION: per-emotion bias (logit adjustment): probability x e^bias, then added up to 1 again.
# v3 + v6arch tuned (tools\models\final_candidates.py): v3 0.2 straight / 0.0 turned; the bias LOWERS fear and surprise a
#   little and raises neutral, because v6-arch says fear / surprise more often and FER+ (mostly neutral) punishes it.
# Step 1 values for v3 + v4b (not used, failed the 80% rule): weights 0.3 / 0.7; bias angry -0.3, disgust +1.0,
#   sad -0.1, surprise +0.5 (results\model_v4c\step1_calibration.md).
ENSEMBLE_TUNED_WEIGHTS = NEW_MIX
TUNED_FRONTAL_WEIGHT_V3 = 0.2
TUNED_SIDE_WEIGHT_V3 = 0.0
CLASS_BIAS_CALIBRATION = NEW_MIX
# v3 + v6b tuned (tools\models\v6b_compare.py --part accuracy): v3 0.2 / 0.0 (results\model_v6b\comparison.md).
# 2026-11-25 (student): back to this FIRST tuning: FER+ 80.8%, RAF-DB 74.6% (bias angry -0.9, fear -1.2, sad -0.5).
# V6B_BIAS_RETUNED = True switches to the re-tuned bias (tools\models\v6b_bias_retune.py, results\model_v6b\bias_retune.md):
# FER+ 80.8%, RAF-DB 74.1%, FER+ angry F1 76.6 -> 77.2, fear 52.9 -> 53.4, sad 54.9 -> 59.7. OFF (kept as an option).
V6B_BIAS_RETUNED = False
V6B_FIRST_BIAS = {"angry": -0.9, "disgust": -0.4, "fear": -1.2, "happy": 0.0, "neutral": 0.4, "sad": -0.5,
                  "surprise": -1.1}
V6B_RETUNED_BIAS = {"angry": -0.5, "disgust": -0.4, "fear": -0.8, "happy": 0.0, "neutral": 0.4, "sad": 0.0,
                    "surprise": -1.1}
CLASS_BIASES = {
    "v3+v6b_tuned": V6B_RETUNED_BIAS if V6B_BIAS_RETUNED else V6B_FIRST_BIAS,
    "v3+v6arch_tuned": {"angry": 0.0, "disgust": -0.7, "fear": -1.0, "happy": 0.0, "neutral": 0.7, "sad": 0.0,
                        "surprise": -1.4},
}
CLASS_BIAS = CLASS_BIASES.get(LIVE_MODEL_SET, CLASS_BIASES["v3+v6arch_tuned"])
# Mirror averaging inside ensemble_pose. Off would be faster (25 faces: 6.2 instead of 5.7 FPS) but loses up to
# 1.8 points on turned faces and the side limit drops to 30 deg - so it stays on (comparison_ferplus_nomirror.md).
ENSEMBLE_MIRROR_AVERAGING = True
# Final upgrade Part 5: how my CNNs are run. "keras" = TensorFlow (as before), "onnx" = the same networks with the
# same weights in ONNX Runtime (tools/models/export_onnx.py makes the files). Missing ONNX file -> that model uses Keras.
# Measured (results/speed_part5.md): same answers (0.0 points), but SLOWER on this Intel CPU (25 faces: Keras 249 ms,
# ONNX 374-656 ms) because TensorFlow's compiled graph with oneDNN is already fast - so Keras stays.
INFERENCE_BACKEND = "keras"
ONNX_FILES = {name: file.replace("_best.keras", ".onnx") for name, file in MODEL_FILES.items()}
LABELS_PATH = os.path.join(MODELS_DIR, "labels.json")
IMAGE_SIZE = 48           # the model expects 48x48 grayscale faces, pixels scaled 0-1
# Look at every face twice (normal + mirrored) and average both answers.
# Test set: v2 63.5% -> 64.2% accuracy, every emotion slightly better. Costs ~2 ms extra.
MIRROR_AVERAGING = True


# ------------------------------------------------------------
# Face detector: "yunet" (default) or "haar"
# YuNet found 97% of test faces, Haar only 63% (Step 0 test).
# The DNN res10 detector cannot be used: OpenCV 5 removed its Caffe loader.
# ------------------------------------------------------------
FACE_DETECTOR = "yunet"
YUNET_PATH = os.path.join(MODELS_DIR, "face_detection_yunet.onnx")
YUNET_SCORE_THRESHOLD = 0.6          # minimum confidence to accept a face
# v1.4.0 speed: which program runs the YuNet file. "onnxruntime" = same file, same faces / boxes / points, 2-3 x faster
# (models/yunet_fast.py, results/speed/v140_camera_speed.md); "opencv" = as before (also used when it is missing).
YUNET_BACKEND = "onnxruntime"
HAAR_PATH = os.path.join(MODELS_DIR, "haarcascade_frontalface_default.xml")
# Two face sizes (Step F result: my CNN keeps its quality down to about 36 px, results/robustness.md):
MIN_FACE_SIZE_COUNT = 20             # faces from 20 px: the student is counted (head direction only)
MIN_FACE_SIZE_EMOTION = 36           # faces from 36 px: the emotion is read at full quality ("near" faces)
MIN_FACE_SIZE = MIN_FACE_SIZE_COUNT  # older name, same value: smaller faces are ignored completely
# Final upgrade Part 3: FAR faces (20 to 35 px) also get an emotion, because v3 + v4b learned small faces
# (FER+ macro-F1 on 20-32 px faces 51.3% -> 59.5%, results/model_v4b/size_pose_comparison.md). They are marked "Far"
# and count FAR_FACE_WEIGHT (half) in the class percentages, because a small face is still less certain.
# False = as before: faces under 36 px are counted with the head direction only.
FAR_FACE_EMOTION = True
FAR_FACE_WEIGHT = 0.5


# ------------------------------------------------------------
# Camera
# ------------------------------------------------------------
# (*) Where the pictures come from:
#   0, 1, 2 ...                   camera number (0 = built-in webcam, 1 = USB camera)
#   "test_videos/class.mp4"       a video file (played in a loop, like a camera)
#   "demo"                        simulated classroom (no camera, no AI model)
CAMERA_SOURCE = 0
# Demo mode (simulated classroom) is OFF: the dashboard shows only real data from the camera.
# True = "Demo" appears again (Settings camera list, "Use demo mode" button, start_demo.bat) for presentations.
DEMO_MODE = False
# v1.0.1 - portable edition fallback: START_SIMULATION.bat (no webcam available) sets this variable for its own
# dashboard only, so the CLEARLY LABELLED simulated classroom can be shown. This file stays False; the simulated
# classroom uses its own demo database and every page is marked as simulated data.
if os.environ.get("SMART_CLASSROOM_SIMULATION") == "1":
    DEMO_MODE = True
VIDEO_FOLDER = os.path.join(BASE_DIR, "test_videos")     # put video files here to choose them in Settings
CAMERA_INDEX = 0                     # kept for older code: same as a numeric CAMERA_SOURCE
# The camera picture size asked from the camera. Faces are always cut from this FULL picture (only the live
# view for the browser is made smaller, after the faces were read).
# W6 webcam = camera 0 (USB 2.0 Camera; the built-in FaceTime camera has a driver error). Measured 14 Nov 2026
# (results/camera_test.md): the W6 sends only uncompressed YUY2 (MJPG is refused), so it gives about 10 FPS at
# 1280 x 720 but only 2.5 FPS at 1920 x 1080 -> 1280 x 720 chosen (the dashboard ran at 10 FPS with the upgrade on).
CAMERA_RESOLUTION = (1280, 720)
FRAME_WIDTH, FRAME_HEIGHT = CAMERA_RESOLUTION
# ---- Speed plan Step 2 (no delay) - every part has a switch; False = as before ----
# CAPTURE_THREAD: a small thread reads the camera all the time and keeps ONLY the newest picture (core/camera_reader.py);
#   the AI always works on the newest picture, never an old one, and never the same one twice. (Video files: as before.)
# ONE_CAMERA_LOCK: only one part of the program may use the camera at a time (lesson, Test camera, Camera setup check)
#   and two "Start lesson" clicks at the same moment start only one lesson.
# SINGLE_INSTANCE_CHECK: starting the dashboard a second time stops at once ("already running") instead of loading
#   a second AI model (~400 MB RAM, 30 s of CPU) and then failing.
# PAUSED (2026-11-19): code + tests ready, NOT yet measured on the W6 -> all OFF (program works as before).
CAPTURE_THREAD = False
ONE_CAMERA_LOCK = False
SINGLE_INSTANCE_CHECK = False
# Speed Part 3: give the picture size when opening the camera (one start instead of two). OFF until measured on the W6.
FAST_CAMERA_OPEN = False
# Small faces (students at the back): YuNet also looks at 2 x 2 overlapping parts of the picture, each enlarged
# x TILE_UPSCALE, and the faces found twice are merged. Costs time - see results\robustness.md (tiles).
# Camera upgrade 1 (results/tile_timing.json, simulated room with 25 faces of 60 ... 22 px): no tiles 7.0 FPS and
# 10 of 25 students found; tiles on every frame 1.4 FPS / 16; tiles every 2 s 5.8 FPS / 16 (under 6); TOP tiles every
# 3 s 6.2 FPS / 14 -> chosen (False = as before: no tiles).
TILED_DETECTION = True
TILE_OVERLAP = 0.2                   # neighbouring parts overlap by 20% (a face on a border is found whole)
TILE_UPSCALE = 2.0                   # each part enlarged x2, so a 20 px face looks like 40 px to YuNet
# Tiles only every TILE_EVERY_N_SECONDS (normal detection still on EVERY frame). The small faces found by the tiles
# are remembered until the next tile pass (students sit still), so they are counted on every frame.
# 0 = tiles on every frame. TILE_IN_BACKGROUND: the tile pass runs in a second thread on a copy of the picture
# (memory only); on this 2-core laptop that was not faster, so the tile pass runs in the camera loop.
TILE_EVERY_N_SECONDS = 3.0
TILE_IN_BACKGROUND = False
TILE_TOP_ONLY = True                 # only the 2 top parts (back rows, where faces are small) - half the time
# Camera upgrade 3: lighting.
# LOCK_CAMERA_SETTINGS: a few seconds after the lesson starts (when the camera has adjusted itself), exposure,
# white balance and autofocus are fixed, so the picture does not keep changing (if the camera allows it; video files
# are never changed). CLAHE_MODE: local contrast for dark / backlit faces on the 48 x 48 face before my CNN:
# "off" (as before), "dark" (only faces with a mean brightness under CLAHE_DARK_BELOW) or "always".
# Lock measured with the W6 (14 Nov 2026, results/camera_test.md): the W6 accepts exposure + white balance (not
# focus); with one person the IDs made were 1 / 1 / 2 with the lock and 1 / 2 / 3 without - not clearly better
# with so few faces, and FPS a little lower -> stays OFF until it is checked with a full class.
LOCK_CAMERA_SETTINGS = False
LOCK_AFTER_SECONDS = 3.0
# CLAHE measured (results/clahe_test.json, clahe_test_40.json, FER2013 + RAF-DB test faces made darker):
#  limit 80: very dark faces +4.1 / +2.5 macro-F1 but normal RAF-DB faces -0.3 and backlit -1 -> not used
#  limit 40: very dark +3.7 / +2.0, dim +0.5 / +0.7, backlit and normal unchanged (<1% of normal faces touched) -> ON
CLAHE_MODE = "dark"
CLAHE_DARK_BELOW = 40
# Run the CNN (emotion) every N-th frame to keep the video smooth. Face detection, tracking and the head
# direction run on EVERY frame. Part 5 measured N = 1-4 with 25 faces (results/speed_part5.md): every 3rd frame
# 5.9 FPS, every 4th frame 7.0 FPS (goal >= 6). EMA smoothing uses the real time, so the label is not slower to settle.
CNN_EVERY_N_FRAMES = 4
PREDICT_EVERY_N_FRAMES = CNN_EVERY_N_FRAMES   # older name, same value (used by the engine and the capture)


# ------------------------------------------------------------
# Tracking + smoothing (anonymous IDs, reset every session)
# ------------------------------------------------------------
TRACK_MATCH_DISTANCE = 60            # max centre movement (pixels) to count as the same student
TRACK_MAX_MISSING_FRAMES = 15        # forget a student after this many frames without a face
# Camera upgrade 4: stronger tracking (False = as before, the two lines above).
#  - a lost face (head down, someone walks past) keeps its ID for TRACK_KEEP_SECONDS (time, not frames)
#  - matching by distance in FACE WIDTHS, and a face much bigger / smaller (TRACK_MAX_SIZE_RATIO) never takes an ID
#  - a new face counts as a student only after TRACK_CONFIRM_SECONDS without crossing the room (a passer-by is not
#    counted; a passer-by that disappears is forgotten at once)
#  Measured (results/tracking_test.json, 3 simulated lessons, 20 students): ID switches 35 -> 20, same ID after
#  looking down 84% -> 92%, IDs taken by a person walking past 44 -> 16, count error 2.8 -> 2.4 students -> ON.
STRONG_TRACKING = True
TRACK_KEEP_SECONDS = 2.5               # also covers the 2 s between tile passes (upgrade 1)
TRACK_MATCH_FACE_WIDTHS = 0.75       # a seen face may move 0.75 face widths per frame (lost faces 1.5 x more)
TRACK_MAX_SIZE_RATIO = 1.5
TRACK_CONFIRM_SECONDS = 1.0
TRACK_PASSING_FACE_WIDTHS = 2.0      # moved more than 2 face widths before it was confirmed = passing, not a student
SMOOTHING_WINDOW = 10                # average each student's last 10 predictions


# ------------------------------------------------------------
# Final upgrade Part 4 (Step H): fewer false results. Measured by tools/evaluation/step_h_eval.py (results/step_h.md).
# Every switch off ("window" / False) = the system works exactly as before.
# ------------------------------------------------------------
# 8. Smoothing: "window" = average of the last SMOOTHING_WINDOW predictions (as before, about 5 s),
#    "ema" = exponential moving average over about EMA_SECONDS (newer answers count more, reacts faster)
SMOOTHING = "ema"
EMA_SECONDS = 2.0
PREDICTION_INTERVAL = 0.5            # seconds between two CNN answers for one student (used when no clock is given)
# 9. Quality gate: a face too dark or too blurry gets no emotion in that frame (the head still counts)
QUALITY_GATE = True
# Measured: my CNN still reads dim and dark faces (x0.5: 79.9%, x0.25: 78.3% accuracy), so only an almost black
# face is skipped. Sharpness = edges / contrast (light does not change it): normal faces >= 0.26 (2nd percentile),
# blurred faces 0.002-0.14 (accuracy 57-74% instead of 80%).
QUALITY_MIN_BRIGHTNESS = 20          # average grey value of the face (0-255)
QUALITY_MIN_SHARPNESS = 0.1          # Laplacian variance / face variance (48 x 48 or smaller)
# 10. Temperature scaling: each model's confidence made honest (T chosen on validation, lowest NLL)
TEMPERATURE_SCALING = True
# T < 1: the models were too UNSURE (FER+ soft labels teach "70% sad"); test ECE v3 3.25 -> 2.66%, v4b 9.72 -> 1.60%
TEMPERATURES = {"v3": 0.89, "v4": 0.73, "v4b": 0.68, "v5": 0.74,      # v5: fitted on validation (tools/models/v5_compare.py)
                "v4c": 0.70,                                          # v4c: fitted on validation (tools/models/v4c_compare.py)
                "v6arch": 0.70,                                       # v6-arch: fitted on validation (tools/models/final_candidates.py)
                "v6b": 0.68}                                          # v6b: fitted on validation (tools/models/v6b_compare.py)
# 11. Confirmation: a student counts as Low for the ALERT, and a critical emotion is CAPTURED, only when
#     v3 and v4b agree, the (calibrated) confidence is at least CONFIRM_MIN_CONFIDENCE, for CONFIRM_SECONDS
# Measured (results/step_h.md): with the gate only 1 of 18 real low periods gave an alert (17 missed), and the false
# capture rate did not go down (19.0% -> 20.1%) - so it is OFF until the student decides.
CONFIRM_GATE = False
CONFIRM_MIN_CONFIDENCE = 0.5
CONFIRM_SECONDS = 2.0


# ------------------------------------------------------------
# Multi-cue engagement (upgrade Step A, core/head_pose.py). Emotion still comes ONLY from my own CNN.
# Every switch below OFF ("emotion_only" / False) = the system works exactly as before.
# ------------------------------------------------------------
# Head direction from the 5 YuNet points I already use (no new model):
#   facing = looking at the board · down = reading / writing · side = looking away
HEAD_POSE = False                    # True = work out the head direction and show "Facing · Reading/writing · Looking away"
ENGAGEMENT_MODEL = "emotion_only"    # "emotion_only" (as before) or "multi_cue" (CNN emotion level + head direction)
SIDE_FACE_SKIP = False               # True = a face turned more than SIDE_FACE_YAW is "emotion not readable"
FACE_ALIGNMENT = False               # True = turn the face so the eyes are level before my CNN sees it
ALIGN_MIN_DEGREES = 2                # smaller tilts are left as they are
ALIGN_MAX_DEGREES = 45               # bigger "tilts" mean the eye points are wrong: no change
EYE_STATE = False                    # eyes open/closed: NOT used - MediaPipe needs ~560 ms for 25 faces (FPS < 6)

HEAD_SIDE_YAW = 35                   # turned more than 35 degrees left/right = "side" (looking away)
HEAD_DOWN_PITCH = 20                 # head down more than 20 degrees = "down" (reading / writing)
# Beyond this the emotion is shown with "?" (SIDE_FACE_EMOTION). 45 before; 60 since v6b (2026-11-22, student said
# yes): KDEF 45 deg 74.6 -> 81.5 and 90 deg 22.2 -> 52.1 macro-F1 (results\model_v6b\comparison.md).
SIDE_FACE_YAW = 60 if LIVE_MODEL_SET == "v3+v6b_tuned" else 45
# Side faces (2026-11-22): turned more than SIDE_FACE_YAW. KDEF full-profile test (tools/datasets/kdef_profile_test.py,
# 14 test people): live model only 29.2% accuracy / 21.9% macro-F1 (45 deg: 75.9% / 74.9%) -> weak.
#   "uncertain" = the emotion is read and shown with a "?" ("Sad? · looking away"), counts with SIDE_FACE_WEIGHT
#                 in the class percentages and is NEVER used for capture
#   "hidden"    = as before: no emotion, head direction only
SIDE_FACE_EMOTION = "uncertain"
SIDE_FACE_WEIGHT = 0.5
# Geometry of an average face (head_pose.py): nose tip ~30 mm in front of the eyes, eyes 64 mm apart, ...
HEAD_YAW_FACTOR = 2.0                # yaw = atan(2.0 x nose offset / eye distance)
HEAD_PITCH_FACTOR = 2.3              # pitch = atan(2.3 x (nose height - neutral))
HEAD_PITCH_NEUTRAL = 0.57            # nose height on front faces: median of 1,902 FER2013 test faces (YuNet)

# multi_cue: engagement score 0-1 = weight x emotion level + weight x head direction
MULTI_CUE_WEIGHTS = {"emotion": 0.5, "head": 0.5}
EMOTION_LEVEL_SCORE = {"High": 1.0, "Medium": 0.5, "Low": 0.0}
HEAD_STATE_SCORE = {"facing": 1.0, "down": 0.75, "side": 0.0}
HEAD_SIDE_SCORE_GROUP_WORK = 0.75    # in Group work, looking to the side (at a classmate) is normal
MULTI_CUE_HIGH = 0.8                 # score >= 0.8 -> High
MULTI_CUE_MEDIUM = 0.45              # score >= 0.45 -> Medium, below -> Low


# ------------------------------------------------------------
# Explainable alerts (upgrade Step B, core/explain.py): one short reason from the class numbers,
# e.g. "Why low: 58% looking away · 30% sad · sad rising". False = everything as before.
# ------------------------------------------------------------
EXPLAIN_ALERTS = False
EXPLAIN_WINDOW_SECONDS = 60          # the reason looks at the last minute
EXPLAIN_MIN_PCT = 20                 # a cue is named only if at least 20% of the faces show it
EXPLAIN_RISE_FROM_SECONDS = 180      # "rising" = compared with 3-5 minutes ago ...
EXPLAIN_RISE_TO_SECONDS = 300
EXPLAIN_RISE_POINTS = 10             # ... at least 10 percentage points more


# ------------------------------------------------------------
# Online AI for advice text (core/ai_assistant.py)
# Only NUMBERS are sent - never images, faces, names or IDs.
# The rule-based advisor (core/advisor.py) is always the offline fallback.
# ------------------------------------------------------------
AI_PROVIDER = "gemini"               # "gemini" (free tier), "claude" or "off" - the only setting to switch
AI_MODELS = {
    "gemini": "gemini-2.5-flash",    # fast Gemini Flash model
    "claude": "claude-haiku-5-5",    # fast Claude model
}
AI_KEY_NAMES = {"gemini": "GEMINI_API_KEY", "claude": "ANTHROPIC_API_KEY"}   # keys live in .env only
AI_TIMEOUT_SECONDS = 4               # slower than this -> rule-based advice, the dashboard never waits
LESSON_LENGTH_MINUTES = 60           # planned length of a lesson (sent to the AI as lesson_length_min)
AI_MIN_SECONDS_BETWEEN_CALLS = 120   # at most one call every 2 minutes while an alert is active

# Lesson summary after Stop + weekly sentence (core/lesson_summary.py). Without AI they are made in code.
LESSON_SUMMARY = True                # 2-3 sentences + 1 idea for the next lesson after Stop (False = none)
AI_LESSON_SUMMARY = True             # let the online AI write the summary (False = always the code version)
AI_WEEKLY_SENTENCE = True            # let the online AI write the weekly sentence per class (False = code)


# ------------------------------------------------------------
# AI teaching assistant (core/advisor.py)
# ------------------------------------------------------------
# Minimum faces before the assistant gives advice. 1 = works with one face (e.g. testing on a
# laptop webcam). In a real classroom 3 or more gives a fairer picture of the whole class.
ADVISOR_MIN_STUDENTS = 1


# ------------------------------------------------------------
# Teaching mode: the Coach (core/coach.py) decides WHEN to show a message.
# The advisor decides WHAT to suggest. Each message = level + engagement % + arrow + ONE action + why.
# ------------------------------------------------------------
COACH = True                         # False = no Coach messages (the rest of the dashboard is unchanged)
# The AI teaching assistant ON THE SCREEN: its panel on the Live Monitor, the Coach tips in the alert banner,
# the pop-ups, F9 and "Break taken". False = hidden (the code stays; True shows it again).
AI_ASSISTANT = True
# Job 3 (2026-11-23): the AI Coach panel is ALWAYS on the Live Monitor during a lesson (core/ai_coach.py):
# every 30 s level + emotion bars + 1 main tip + 2 extra tips, 👍/👎 per tip. False = hidden (as before).
AI_COACH_PANEL = True
# Job 6: 3 estimated learning states from emotion + head direction (core/learning_states.py). False = off.
LEARNING_STATES = True
COACH_CHECK_MINUTES = 10            # class check every 5 / 10 / 15 minutes (0 = off)
COACH_SILENT_START_MINUTES = 5       # no automatic messages in the first 5 minutes of the lesson
COACH_SILENT_END_MINUTES = 5         # ... and in the last 5 minutes (of LESSON_LENGTH_MINUTES)
COACH_SOUND_GAP_SECONDS = 180        # at most 1 sound every 3 minutes
COACH_SAME_TIP_SECONDS = 600         # never the same tip twice in 10 minutes
COACH_QUIET_MINUTES = 15             # "Quiet 15 min" button
COACH_GOOD_NEWS_POINTS = 8           # engagement up by 8+ points after a tip -> "it worked"
# Rest first when students need it ("signs of fatigue" - the CNN has no "tired" emotion)
COACH_BREAK_AFTER_MINUTES = 40       # this long without a break
COACH_FALLING_MINUTES = 10           # engagement falling for about this long
COACH_REST_GAP_MINUTES = 20          # suggest a rest at most once every 20 minutes

# Real-classroom rules
# Activity chosen next to Start/Stop. Group work = fewer messages; Quiz/Exam and Video = no messages
# (and no alerts - low engagement is normal then). Saved with the lesson numbers for the reports.
ACTIVITIES = {"lecture": "Lecture", "group": "Group work", "quiz": "Quiz / Exam", "video": "Video"}
QUIET_ACTIVITIES = ("quiz", "video")        # no Coach messages, alerts paused
FEWER_MESSAGES_ACTIVITIES = ("group",)      # class check only half as often
COACH_AUTO_CHECK = True              # 3 minutes after every Watch/Act message: did it get better? (False = off)
COACH_AUTO_CHECK_SECONDS = 180
COACH_BETTER_POINTS = 5              # "better" = engagement up by 5+ points after 3 minutes
COACH_PREFER_WORKING_TIPS = True     # the advisor prefers tips that worked before for this teacher

# ----- Instant feedback on Live Monitor (Part 1 B, core/instant_feedback.py) -----
# A small banner at once when the class changes quickly (not every 10 minutes). Class numbers only.
INSTANT_FEEDBACK = True              # False = no instant banners (the Coach works as before)
INSTANT_FEEDBACK_SOUND = False       # no sound by default
INSTANT_COOLDOWN_SECONDS = 120       # the same alert type at most once every 2 minutes
INSTANT_RECENT_SECONDS = 30          # "now" = the last 30 seconds ...
INSTANT_BEFORE_FROM_SECONDS = 60     # ... compared with 1-2 minutes ago
INSTANT_BEFORE_TO_SECONDS = 120
INSTANT_MIN_SECONDS = 10             # each window needs at least 10 seconds with faces
INSTANT_NEGATIVE_MIN_PCT = 30        # negative emotions (sad, angry, fear, disgust) now at least 30% ...
INSTANT_NEGATIVE_RISE_POINTS = 20    # ... and up by 20 points or more (e.g. 10% -> 30%)
INSTANT_ENGAGEMENT_DROP_POINTS = 15  # estimated engagement down by 15 points or more (e.g. 70% -> 55%)

# ----- Lesson report + Records (Part 1 D/E) -----
NEGATIVE_MOMENT_PCT = 30             # a minute with >= 30% sad/angry/fear/disgust = a negative-emotion moment
REPORT_EFFECT_MINUTES = 5            # Coach suggestion effect: engagement 5 min before vs 5 min after
REPORT_PATTERN_LESSONS = 3           # patterns across lessons only with 3 or more lessons of the class
SMALL_CLASS_FACES = 5                # fewer faces: messages show counts ("3 of 4 students") ...
SMALL_CLASS_WAIT_FACTOR = 2          # ... and an alert waits twice as long (one face = 25% or more)
DISCREET_MESSAGES = True             # (*) banner shows only the tip - no low %, no "not participating"
PRESENTING_SWITCH = True             # "Presenting" button on the Live Monitor (hides camera, list, % cards)

# Proof with real use (web/evaluation.py, page "Evaluation")
EVALUATION_PAGE = True               # real-class check + SUS questionnaire + student notice
REAL_CHECK_TOLERANCE_MINUTES = 1     # observer and system may differ by 1 minute and still "match"
REQUIRE_STUDENTS_INFORMED = True     # a real lesson can start only after "Students were informed" is ticked
# Observer study (upgrade Step D, web/observer_eval.py): 2 observers rate each student High / Medium / Low every
# round; compared with emotion_only and multi_cue (accuracy, F1, Cohen's kappa). False = no Observer page / card.
OBSERVER_STUDY = False
OBSERVER_ROUND_SECONDS = 120         # one round = 2 minutes (each observer rates every visible student once)

# "AI Model" page (web/model_page.py): my CNN, the FER2013 dataset and the evaluation results in the dashboard
MODEL_PAGE = True                    # False = no "AI Model" link / page
MODEL_TRY_FACES = 8                  # "Try the model": how many random FER2013 test faces per click


# ------------------------------------------------------------
# Alerts
# ------------------------------------------------------------
ALERT_THRESHOLD = 25                 # (*) % of students with low engagement
ALERT_TRIGGER_SECONDS = 60           # (*) how long it must stay above the threshold (real classes: 60 s)
ALERT_SOUND = False                  # (*) play a sound when an alert starts


# ------------------------------------------------------------
# Dashboard
# ------------------------------------------------------------
CLASS_NAME = "Class 1"               # shown in the Live Monitor header
UPDATE_INTERVAL_SECONDS = 1          # dashboard refresh rate
HISTORY_MINUTES = 8                  # length of the "engagement over time" chart
DEMO_STUDENTS = 24                   # number of simulated students in --demo mode

# v1.3.0: the databases live in data\. A database still in the old place (project folder) is used where it is
# until app.py moves it into data\ at a start when no other dashboard is running (move_old_databases in app.py).
LEGACY_DATABASE_PATH = os.path.join(BASE_DIR, "smart_classroom.db")
LEGACY_DEMO_DATABASE_PATH = os.path.join(BASE_DIR, "demo_classroom.db")


def _database_file(name, legacy):
    """data\<name>, or the old file in the project folder while it has not been moved yet."""
    new = os.path.join(DATA_DIR, name)
    return legacy if (not os.path.exists(new) and os.path.exists(legacy)) else new


DATABASE_PATH = _database_file("smart_classroom.db", LEGACY_DATABASE_PATH)
# Demo mode (scripts\start_demo.bat / --demo) uses its OWN database: simulated lessons and the demo teachers
# of tools/database/seed_demo.py are never written to the real database, the weekly report or the results.
DEMO_DATABASE_PATH = _database_file("demo_classroom.db", LEGACY_DEMO_DATABASE_PATH)
# Portable edition only: its launchers point the dashboard at the separate PRESENTATION database in _portable# (and its own simulation database). Never set in the original project.
if os.environ.get("SMART_CLASSROOM_DATABASE"):
    DATABASE_PATH = os.path.abspath(os.environ["SMART_CLASSROOM_DATABASE"])
if os.environ.get("SMART_CLASSROOM_DEMO_DATABASE"):
    DEMO_DATABASE_PATH = os.path.abspath(os.environ["SMART_CLASSROOM_DEMO_DATABASE"])
REAL_DATABASE_PATH = DATABASE_PATH
# Phase 1 database safety: how long a write waits when another connection holds the database for a moment
# (e.g. a capture save or the daily clean-up) before it gives up with "database is locked". Was 5 s (Python default).
DATABASE_BUSY_TIMEOUT_SECONDS = 10
# Phase 1 session reliability (3 Dec 2026): the dashboard holds a lock on "<database>.lock" (database/instance_lock.py).
# A tool started while no dashboard holds it closes an unfinished lesson of the REAL database only when that lesson
# saved nothing for this many seconds (protects a lesson of a dashboard started before this version, which has no lock).
RECOVERY_QUIET_SECONDS = 120
# Phase 1 background database writer (database/db_writer.py): the camera loop puts each second's numbers in a queue,
# one thread writes them (several per transaction). Off (False) = the camera loop writes itself, as before.
DB_BACKGROUND_WRITER = True
DB_WRITE_QUEUE_MAX = 3000            # items waiting at most (~25 min of a lesson); more = overflow, kept in a file
DB_WRITE_BATCH_MAX = 100             # items saved together in one transaction at most
DB_WRITE_RETRIES = 3                 # extra tries after "database is locked" (each after the 10 s busy timeout)
DB_WRITE_FLUSH_SECONDS = 15          # Stop / closing the program waits at most this long for the queue

# ------------------------------------------------------------
# Test isolation (Phase 1, 1 Dec 2026)
# While the automated tests run, every database path points to a temporary folder, so a test can
# never change the real lessons, summaries, settings or captures. As a second, hard guard,
# database/db.py refuses to open the two files below while tests run (it stops with an error).
# ------------------------------------------------------------
PROTECTED_DATABASE_PATHS = (DATABASE_PATH, DEMO_DATABASE_PATH, LEGACY_DATABASE_PATH, LEGACY_DEMO_DATABASE_PATH,
                            os.path.join(DATA_DIR, "smart_classroom.db"), os.path.join(DATA_DIR, "demo_classroom.db"))
# The student's real database FILE (never redirected, also not by tools that point REAL_DATABASE_PATH at a copy):
# used where "is this the real file?" matters - the safety copy before an upgrade, the quiet-lesson recovery rule
PROJECT_DATABASE_PATH = DATABASE_PATH
TEST_ENV_FLAG = "SMART_CLASSROOM_TESTS"     # "1" = automated tests are running (also set for child processes)


def started_by_test_runner(first_argument):
    """True when Python was started by unittest / pytest, or a file inside the tests folder is run directly."""
    first = first_argument or ""
    tests_folder = os.path.normcase(os.path.join(BASE_DIR, "tests")) + os.sep
    return ("unittest" in first or "pytest" in first or "py.test" in first
            or os.path.normcase(os.path.abspath(first)).startswith(tests_folder))


def _first_argument():
    import sys
    return sys.argv[0] if sys.argv else ""


RUNNING_TESTS = os.environ.get(TEST_ENV_FLAG) == "1" or started_by_test_runner(_first_argument())
if RUNNING_TESTS:
    import atexit
    import shutil
    import tempfile
    os.environ[TEST_ENV_FLAG] = "1"
    TEST_DATABASE_FOLDER = tempfile.mkdtemp(prefix="smart_classroom_tests_")
    DATABASE_PATH = REAL_DATABASE_PATH = os.path.join(TEST_DATABASE_FOLDER, "real_for_tests.db")
    DEMO_DATABASE_PATH = os.path.join(TEST_DATABASE_FOLDER, "demo_for_tests.db")
    atexit.register(shutil.rmtree, TEST_DATABASE_FOLDER, True)     # deleted when the test run ends


# ------------------------------------------------------------
# Security (university dashboard)
# ------------------------------------------------------------
# Secret key that signs the login cookie. If SMART_CLASSROOM_SECRET is not set, a random key is
# created once and kept in this file (never commit it - it is in .gitignore).
SECRET_KEY = os.environ.get("SMART_CLASSROOM_SECRET")
SECRET_KEY_FILE = os.path.join(BASE_DIR, "instance", "secret_key.txt")

SESSION_COOKIE_NAME = "scm_session"
# True = the login cookie is only sent over HTTPS. Turn ON when the dashboard runs on the
# university network with https://. Must stay False for http://127.0.0.1 on this laptop.
SESSION_COOKIE_SECURE = os.environ.get("SMART_CLASSROOM_HTTPS") == "1"
REMEMBER_ME_HOURS = 12               # "Remember me on this computer": signed in for 12 hours on that browser
                                     # (v1.3.0, student's choice; was 7 days). Review captures still ask the password.
BROWSER_HOST = "localhost"           # the address the launchers open and print (http://localhost:5000): the SAME
                                     # address in the original and the portable edition, so the browser's saved
                                     # password fills in on both (saved passwords belong to one exact address)
IDLE_TIMEOUT_MINUTES = 30            # without "Remember me": signed out after 30 minutes without activity
MAX_LOGIN_ATTEMPTS = 5               # wrong passwords before the account is locked for a while
LOCKOUT_MINUTES = 5
MIN_PASSWORD_LENGTH = 8
HOST = "127.0.0.1"                   # only this computer can open the dashboard
PORT = 5000
# Speed (Part 3): the browser keeps CSS / JS / icons this long (a changed file always gets a new address,
# so the newest file is used at once). 0 = ask the server again on every page (as before).
STATIC_CACHE_SECONDS = 7 * 24 * 3600
# Open the dashboard on a phone (iPhone) on the SAME Wi-Fi or the phone's hotspot.
# True = Flask listens on the local network (0.0.0.0) and Settings & Help shows the laptop address + a QR code.
# Still only local: requests from internet addresses are refused; login, cookies and CSRF stay the same.
# Restart the dashboard after changing this. Windows asks once to allow Python on "Private networks".
ALLOW_PHONE_ACCESS = False
# v1.3.0 presentation day: the PORTABLE launchers decide LAN mode for one run (SMART_CLASSROOM_LAN):
#   "1" = START_PRESENTATION_LAN.bat (this laptop + the local network), "0" = START_SMART_CLASSROOM.bat (this
#   laptop only, whatever the database says). Not set (original project) = ALLOW_PHONE_ACCESS / the Health switch.
# The portable edition (SMART_CLASSROOM_PORTABLE=1, set by its launchers) works on its PRESENTATION database.
PORTABLE_EDITION = os.environ.get("SMART_CLASSROOM_PORTABLE") == "1"
PRESENTATION_DATABASE = PORTABLE_EDITION
# The yellow "default password" banner: shown in the original project, hidden in the portable edition (the
# presentation keeps the usual sign-in; it is never online).
SHOW_DEFAULT_PASSWORD_BANNER = not PORTABLE_EDITION
# LAN mode (2026-11-22): the administrator can also switch it on in the Health page (saved in the database,
# used at the next start). Waitress threads: each open Live Monitor keeps 1 for its camera stream.
WEB_THREADS = 16
# v1.4.0: how much of the camera stream may wait inside the web server for ONE slow device (Waitress default: 16 MB =
# a phone on weak Wi-Fi could fall far behind the lesson). ~300 KB = a few pictures: it then skips pictures instead.
WEB_BUFFER_BYTES = 300_000
# v1.4.0: a running lesson is available to the Head of Department by itself ("Watch Live Class", view only) when the
# lesson belongs to a class and its teacher confirmed "Students were informed". The teacher sees "Head of Department
# is viewing" and can stop sharing a lesson. False = as before: only after the teacher presses "Share class with admin".
AUTO_SHARE_WITH_HEAD = True
# The camera stream for OTHER devices (by IP) is made smaller: Wi-Fi (often through a repeater) is much
# slower than the laptop itself. The laptop's own browser still gets the full picture. Only made when asked.
LAN_STREAM_WIDTH = 640
LAN_STREAM_QUALITY = 60
LAN_STREAM_MAX_FPS = 8               # v1.4.0: 5 -> 8 (smoother on the supervisor's phone; never more than the camera loop makes)
# Health page + AI model supervisor (admin only). It only shows and warns, nothing changes by itself.
HEALTH_REFRESH_SECONDS = 5
SUPERVISOR_LOW_CONFIDENCE = 0.50      # a face read whose top emotion is below 50% counts as "low confidence"
SUPERVISOR_MIN_READS = 30             # fewer face reads than this: "not enough data yet", no warnings
# Online viewing from anywhere through a secure tunnel (Cloudflare quick tunnel, started by start_online.bat).
# False = nothing goes online: requests that come through a tunnel are refused.
# True  = people with the link can sign in from the internet. The camera video is never sent to them.
# Online mode refuses to start while any account still has its default password.
ONLINE_MODE = False
CLOUDFLARED = r"C:\Program Files (x86)\cloudflared\cloudflared.exe"   # installed with: winget install Cloudflare.cloudflared


# ------------------------------------------------------------
# Critical emotion capture with lecturer review (core/capture_rules.py)
# My CNN is about 67% correct, so a person checks it: for a CRITICAL emotion only, a small face
# photo is kept (encrypted) until the lecturer answers Yes (correct) or No (wrong).
# The system never recognises WHO a student is - only a person can, from the photo.
# ------------------------------------------------------------
# The whole feature on/off. False = the dashboard works and looks exactly as before ("no images stored").
# Switched here on purpose (not on a page): keeping face photos is a decision of the system owner.
# Needs the cryptography package (pip install cryptography); without it the feature stays off.
CAPTURE_CRITICAL = False
# Which emotions may be captured. happy, surprise and neutral are ALWAYS normal (never captured),
# whatever is written here - see core/capture_rules.NEVER_CAPTURE.
EMOTION_PRIORITY = {"sad": "critical", "angry": "critical", "fear": "critical", "disgust": "critical",
                    "happy": "normal", "surprise": "normal", "neutral": "normal"}
# (*) The values below: defaults; the head of department can change them on Settings & Help.
CAPTURE_MIN_SECONDS = 10             # the student's own (smoothed) critical emotion must last this long
# THE capture threshold - the ONE place it is set (core/capture_rules.above_limit uses it everywhere):
# a critical emotion is captured only when the CNN confidence is ABOVE this value.
# History: Step H 0.60 -> 0.70 (results/step_h.md); 2026-11-24 the student: 0.70 -> 0.55 (more captures,
# the lecturer's Yes / No review filters the wrong ones).
CAPTURE_MIN_CONFIDENCE = 0.55
CAPTURE_ONCE_PER_EMOTION = True      # a student (anonymous ID) is captured only ONCE per emotion per lesson
CAPTURE_MAX_PER_LESSON = 30          # safety limit (Part 2, 2026-11-22: 100 -> 30 captures per lesson)
CAPTURE_SIZE_PX = 224               # square face crop, big enough for a person to recognise the student
CAPTURE_JPEG_QUALITY = 80            # about 10-20 KB per photo
CAPTURE_MIN_FACE_PX = 60             # faces smaller than this are never captured
# ----- Part 2 (2026-11-22): capture AT THE MOMENT of a critical emotion -----
# Why the old rule never captured: it needed 10 s of the SMOOTHED emotion WITHOUT one break, and the label
# flips to neutral for a moment every few seconds (results/capture/report.md).
# "reads"   = new rule: 2 of the face's last 3 emotion reads show the same critical emotion with confidence
#             >= its threshold (about 1-1.5 s); the best face crop of the last ~2 s is saved (encrypted at once)
# "seconds" = the old rule (CAPTURE_MIN_SECONDS without a break, once per emotion) - kept for comparison
CAPTURE_RULE = "reads"
CAPTURE_READS_NEEDED = 2             # ... this many of
CAPTURE_READS_WINDOW = 3             # ... the last 3 reads of the same face
CAPTURE_READS_MAX_AGE = 2.5          # the reads that count must be from the last 2.5 seconds
CAPTURE_BUFFER_SECONDS = 2.0         # face crops kept in RAM per face (critical reads only, never on disk)
CAPTURE_FACE_COOLDOWN_SECONDS = 30   # the same face is not captured again for 30 s (2026-11-24: 60 -> 30, half)
CAPTURE_MAX_TURN_DEGREES = 45        # a face turned more than 45 degrees is skipped
# Learning from the teachers WITHOUT images: a "No" raises only THAT emotion's threshold (numbers only)
CAPTURE_LEARN_FROM_NO = True
CAPTURE_NO_STEP = 0.03               # +0.03 per "No"
CAPTURE_THRESHOLD_MIN = CAPTURE_MIN_CONFIDENCE   # a threshold never goes below the normal threshold ...
CAPTURE_THRESHOLD_MAX = 0.90         # ... and 0.90
# Learns from the lecturer (upgrade Step C, core/calibration.py): from the lecturer's Yes / No answers, each
# critical emotion gets its own confidence limit = the lowest one where >= 75% of the answers were Yes.
# False = one limit for all emotions, exactly as before.
FEEDBACK_CALIBRATION = False
CALIBRATION_TARGET_PRECISION = 0.75  # lecturer-confirmed precision to reach
CALIBRATION_MIN_REVIEWS = 20         # answers per emotion before anything changes
CALIBRATION_MIN_ABOVE = 10           # a limit is judged only with at least 10 answers at or above it
CALIBRATION_STEP = 0.05              # limits tried: normal setting, +5%, +10%, ...
CALIBRATION_MAX_THRESHOLD = 0.90     # safe maximum: never stricter than 90%
RETENTION_DAYS = 7                   # photos are deleted after this many days at the latest (max 7)
# Review captures / Accepted cases pages (web/capture_pages.py): extra protection
CAPTURE_REAUTH_MINUTES = 15          # the password is asked again before opening them (at most every 15 min)
CAPTURE_IDLE_MINUTES = 5             # ... and again after 5 minutes without activity there
