# ============================================================
# SMART CLASSROOM - the SAME YuNet face detector, run by ONNX Runtime (v1.4.0, speed)
#
# Why: YuNet was the slowest step of the camera loop. The same file (models/face_detection_yunet.onnx) with the same
# weights runs 2-3 x faster in ONNX Runtime than in OpenCV on this laptop. The model file is only READ: the picture
# size (fixed at 640 x 640 in the file) is made flexible in MEMORY, nothing is written.
#
# The steps before and after the network are the ones OpenCV's FaceDetectorYN does, so detect() gives the same faces,
# boxes, 5 points and scores (tests/test_yunet_fast.py compares both on the same pictures):
#   1. the picture is filled up with black on the right / bottom to a multiple of 32
#   2. the network answers for 3 grids (one cell = 8, 16 or 32 px): face score, box, 5 points
#   3. score = square root of (class score x object score); cells under the limit are dropped
#   4. double boxes of one face are removed (non-maximum suppression, overlap 0.3)
# Switch: config.YUNET_BACKEND ("onnxruntime" / "opencv"). Missing package -> OpenCV, as before (models/detector.py).
# ============================================================

import cv2
import numpy as np

import config

STRIDES = (8, 16, 32)
NMS_OVERLAP = 0.3            # OpenCV's default for FaceDetectorYN
OUTPUTS = [f"{part}_{stride}" for part in ("cls", "obj", "bbox", "kps") for stride in STRIDES]


def flexible_model(path):
    """The model file as bytes with a free picture height / width (in memory only)."""
    import onnx
    model = onnx.load(path)
    size = model.graph.input[0].type.tensor_type.shape.dim
    size[2].dim_param, size[3].dim_param = "height", "width"
    for output in model.graph.output:                   # the number of grid cells depends on the picture size
        output.type.tensor_type.shape.dim[1].dim_param = "cells_" + output.name
    del model.graph.value_info[:]                       # sizes written down for 640 x 640 only
    return model.SerializeToString()


class FastYuNet:
    """Used exactly like cv2.FaceDetectorYN: setInputSize((w, h)), then detect(picture) -> (1, faces or None)."""

    def __init__(self, path=config.YUNET_PATH, score_threshold=config.YUNET_SCORE_THRESHOLD):
        import onnxruntime
        options = onnxruntime.SessionOptions()
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")    # threads sleep between pictures
        self.session = onnxruntime.InferenceSession(flexible_model(path), options, providers=["CPUExecutionProvider"])
        self.input = self.session.get_inputs()[0].name
        self.score_threshold = score_threshold

    def setInputSize(self, size):                       # noqa: N802 (same name as in OpenCV)
        """Nothing to prepare: the size is taken from each picture."""

    def detect(self, picture):
        height, width = picture.shape[:2]
        full_h, full_w = (height + 31) // 32 * 32, (width + 31) // 32 * 32
        if (full_h, full_w) != (height, width):
            picture = cv2.copyMakeBorder(picture, 0, full_h - height, 0, full_w - width, cv2.BORDER_CONSTANT, value=0)
        batch = np.ascontiguousarray(picture.transpose(2, 0, 1)[None], dtype=np.float32)
        answer = dict(zip(OUTPUTS, self.session.run(OUTPUTS, {self.input: batch})))
        found = [self._faces(answer, stride, full_w // stride) for stride in STRIDES]
        faces = np.concatenate(found)
        if len(faces) > 1:
            keep = cv2.dnn.NMSBoxes([[int(v) for v in f[:4]] for f in faces], faces[:, 14].tolist(),
                                    self.score_threshold, NMS_OVERLAP)
            faces = faces[np.array(keep).reshape(-1)]
        return 1, (faces if len(faces) else None)

    def _faces(self, answer, stride, columns):
        """The cells of one grid with a face: rows of x, y, w, h, 5 x (x, y), score."""
        score = np.sqrt(np.clip(answer[f"cls_{stride}"][0, :, 0], 0, 1) * np.clip(answer[f"obj_{stride}"][0, :, 0], 0, 1))
        cells = np.flatnonzero(score >= self.score_threshold)
        row, column = np.divmod(cells, columns)
        box, points = answer[f"bbox_{stride}"][0, cells], answer[f"kps_{stride}"][0, cells]
        centre_x, centre_y = (column + box[:, 0]) * stride, (row + box[:, 1]) * stride
        w, h = np.exp(box[:, 2]) * stride, np.exp(box[:, 3]) * stride
        faces = np.empty((len(cells), 15), np.float32)
        faces[:, 0], faces[:, 1], faces[:, 2], faces[:, 3] = centre_x - w / 2, centre_y - h / 2, w, h
        faces[:, 4:14:2] = (points[:, 0::2] + column[:, None]) * stride
        faces[:, 5:14:2] = (points[:, 1::2] + row[:, None]) * stride
        faces[:, 14] = score[cells]
        return faces
