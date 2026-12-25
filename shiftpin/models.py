"""Fetch original OpenCV Zoo models only at installation. No network at runtime."""

import shutil
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / "models"
REVISION = "48b10fa505aeb51fbd127fc60a5c660040e823b7"
FILES = {
    "face_detection_yunet": (
        "face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    "face_recognition_sface": (
        "face_recognition_sface_2021dec.onnx",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
}


def valid(path: Path, expected: str) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as src:
        return file_digest(src, "sha256").hexdigest() == expected


def paths():
    result = []
    for name, digest in FILES.values():
        path = DIRECTORY / name
        if not valid(path, digest):
            raise RuntimeError(f"{name} missing or invalid. Run python -m shiftpin.models")
        result.append(str(path))
    return result


def download(url: str, target: Path, digest: str | None = None):
    if target.exists() and (not digest or valid(target, digest)):
        return
    tmp = target.with_suffix(target.suffix + ".part")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=90) as req, tmp.open("wb") as out:
                shutil.copyfileobj(req, out)
            if digest and not valid(tmp, digest):
                raise ValueError("Unexpected file digest from " + url)
            tmp.replace(target)
            print("Saved", target.name, flush=True)
            return
        except (OSError, ValueError):
            tmp.unlink(missing_ok=True)
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def install(folder: str):
    name, digest = FILES[folder]
    path = f"opencv/opencv_zoo/{REVISION}/models/{folder}"
    download(f"https://raw.githubusercontent.com/{path}/LICENSE", DIRECTORY / f"{folder}-LICENSE.txt")
    download(f"https://media.githubusercontent.com/media/{path}/{name}", DIRECTORY / name, digest)


if __name__ == "__main__":
    DIRECTORY.mkdir(exist_ok=True)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(install, FILES))
    paths()
    print("Both models verified.")
