"""Optional computer vision regression inputs. Never installed in the production image."""

import base64

import cv2

from shiftpin.models import ROOT, download, valid

FOLDER = ROOT / "test-results"
SOURCES = {
    "reference.webm": (
        "https://raw.githubusercontent.com/opencv/opencv_extra/4.x/testdata/cv/tracking/david/data/david.webm",
        "4bbe69b7d097379af4d7ad128f02692820dc57a6d8275ea2b9e7eef4399a3e61",
    ),
    "second.png": (
        "https://raw.githubusercontent.com/scikit-image/scikit-image/v0.24.0/skimage/data/astronaut.png",
        "88431cd9653ccd539741b555fb0a46b61558b301d4110412b5bc28b5e3ea6cb5",
    ),
}


def available():
    return all(valid(FOLDER / name, csum) for name, (_, csum) in SOURCES.items())


def encode(pixels):
    data = cv2.imencode(".jpg", pixels, [cv2.IMWRITE_JPEG_QUALITY, 90])[1]
    return base64.b64encode(data).decode("ascii")


def frames(vision):
    if not available():
        raise RuntimeError("Fetch the two optional public samples with python -m tests.media")
    detector, _ = vision.nets.queue[0]

    def crop(frame):
        height, width = frame.shape[:2]
        detector.setInputSize((width, height))
        _, faces = detector.detect(frame)
        x, y, w, h = faces[0][:4]
        side = int(min(max(w, h) * 1.75, height, width))
        x0 = max(0, min(int(x + w / 2 - side / 2), width - side))
        y0 = max(0, min(int(y + h / 2 - side / 2), height - side))
        return cv2.resize(
            frame[y0 : y0 + side, x0 : x0 + side], (480, 480), interpolation=cv2.INTER_CUBIC
        )

    clip = cv2.VideoCapture(str(FOLDER / "reference.webm"))
    samples = {}
    try:
        for i in range(520):
            ok, f = clip.read()
            if not ok:
                raise RuntimeError("Unable to decode the tracking sample")
            if i in {
                300,
                303,
                306,
                309,
                312,
                315,
                318,
                330,
                336,
                426,
                438,
                441,
                444,
                483,
                498,
                501,
                507,
                510,
                513,
                519,
            }:
                samples[i] = crop(f)
                if i in {426, 438, 441, 444, 483}:
                    samples[-i] = crop(cv2.flip(f, 1))
    finally:
        clip.release()
    samples[0] = crop(cv2.imread(str(FOLDER / "second.png")))
    return samples


if __name__ == "__main__":
    FOLDER.mkdir(exist_ok=True)
    for name, (url, digest) in SOURCES.items():
        download(url, FOLDER / name, digest)
    print("Both test assets verified.")
