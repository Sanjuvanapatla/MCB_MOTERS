"""On-server one-to-one matching of demo frames or a liveness provider reference."""

import base64
import binascii
import hashlib
import warnings
from dataclasses import dataclass
from io import BytesIO
from queue import Empty, Queue

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from . import models
from .core import Problem


class Hint(Exception):
    """A recoverable image-quality issue. The user can continue the same capture."""


@dataclass
class Sample:
    vector: np.ndarray
    yaw: float
    digest: bytes


def unit(vector):
    norm = np.linalg.norm(vector)
    if not np.isfinite(norm) or norm <= 1e-6:
        raise Problem("invalid_face", "Could not read this face. Try again.", 422)
    return (vector / norm).astype("<f4")


def similar(a, b, threshold):
    score = float(np.dot(a, b))
    if not np.isfinite(score) or score < threshold:
        raise Problem(
            "mismatch",
            "Face didn't match. Use your own account and try again in even light. Contact your manager if this continues.",
            403,
        )


def decode(encoded):
    try:
        raw = base64.b64decode(encoded, validate=True)
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw), formats=["JPEG"]) as im:
                if im.width != im.height or not 320 <= im.width <= 720 or im.mode != "RGB":
                    raise ValueError
                pixels = np.array(im)
        return cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR)
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        binascii.Error,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise Problem("image", "Couldn't read the camera frame. Restart the camera.", 422) from exc


class Vision:
    def __init__(self, workers=2):
        detector, recognizer = models.paths()
        cv2.setNumThreads(2)
        # OpenCV network objects mutate internal buffers. Only one borrower per pair.
        self.nets = Queue(maxsize=workers)
        for _ in range(workers):
            self.nets.put(
                (
                    cv2.FaceDetectorYN.create(detector, "", (320, 320), 0.78, 0.3, 50),
                    cv2.FaceRecognizerSF.create(recognizer, ""),
                )
            )

    def measure(self, encoded: str) -> Sample:
        return self._measure_frame(decode(encoded))

    def reference(self, raw: bytes) -> Sample:
        """Keep the full provider image, including any extra faces, when resizing."""
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(BytesIO(raw), formats=["JPEG", "PNG"]) as im:
                    if min(im.size) < 240 or max(im.size) > 4096:
                        raise ValueError
                    rgb = ImageOps.exif_transpose(im).convert("RGB")
                    square = ImageOps.pad(rgb, (640, 640), color=(0, 0, 0))
                    frame = cv2.cvtColor(np.asarray(square), cv2.COLOR_RGB2BGR)
        except (
            OSError,
            ValueError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ) as exc:
            raise Problem("image", "Could not read the live reference. Try again.", 422) from exc
        try:
            return self._measure_frame(frame)
        except Hint as exc:
            raise Problem("quality", str(exc), 422) from exc

    def _measure_frame(self, frame):
        try:
            nets = self.nets.get(timeout=2)
        except Empty as exc:
            raise Problem("busy", "Face checks are busy. Try again in a moment.", 503) from exc
        try:
            return self._measure(frame, *nets)
        except cv2.error as exc:
            raise Problem("vision", "Face analysis failed. Please try again.", 503) from exc
        finally:
            self.nets.put(nets)

    @staticmethod
    def _measure(frame, detector, recognizer):
        size = frame.shape[0]
        detector.setInputSize((size, size))
        _, faces = detector.detect(frame)
        if faces is None or len(faces) == 0:
            raise Hint("Place your face in the oval in good light.")
        if len(faces) != 1:
            raise Hint("Only one face can be in the frame.")
        face = faces[0]
        x, y, w, h = face[:4] / size
        if not np.isfinite(face).all() or face[-1] < 0.84:
            raise Hint("Look toward the camera in even light.")
        if w < 0.25 or h < 0.32:
            raise Hint("Move a little closer.")
        if w > 0.84 or h > 0.94 or min(x, y) < -0.025 or x + w > 1.025 or y + h > 1.025:
            raise Hint("Move back so your whole face is visible.")
        if abs(x + w / 2 - 0.5) > 0.19 or abs(y + h / 2 - 0.5) > 0.20:
            raise Hint("Center your face in the oval.")
        left, right, nose, _, _ = face[4:14].reshape(5, 2)
        eye_axis = right - left
        span = float(np.linalg.norm(eye_axis))
        if span < size * 0.085 or abs(eye_axis[1]) > 0.36 * span:
            raise Hint("Hold your head upright and show both eyes.")
        # Signed landmark displacement in eye widths, independent of camera roll.
        yaw = float(np.dot(nose - (left + right) / 2, eye_axis) / span**2)
        if not np.isfinite(yaw) or abs(yaw) > 0.62:
            raise Hint("Turn back a little and keep both eyes visible.")
        crop = recognizer.alignCrop(frame, face)
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        if gray.mean() < 38 or gray.mean() > 225 or gray.std() < 17:
            raise Hint("Find softer, brighter light on your face.")
        if cv2.Laplacian(gray, cv2.CV_64F).var() < 32:
            raise Hint("Hold still for a sharper image.")
        vector = unit(recognizer.feature(crop).reshape(128).copy())
        return Sample(vector, yaw, hashlib.sha256(frame).digest())
