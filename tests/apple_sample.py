"""Fetch Apple's public sample attestation for a historical interoperability test."""

import base64
import hashlib
import json
import urllib.request

from .media import FOLDER

SAMPLE = FOLDER / "apple-validation.cbor"
CHECKSUM = "e4ca508153f6619a29d0887eb0ffe19540b9f15c5a6aeccdac26c49affd5f61a"
URL = "https://developer.apple.com/tutorials/data/documentation/devicecheck/attestation-object-validation-guide.json"


def listings(obj):
    if isinstance(obj, dict):
        if obj.get("type") == "codeListing":
            yield from obj["code"]
        for child in obj.values():
            yield from listings(child)
    elif isinstance(obj, list):
        for child in obj:
            yield from listings(child)


if __name__ == "__main__":
    with urllib.request.urlopen(URL, timeout=20) as response:
        data = json.load(response)
    for text in listings(data["primaryContentSections"]):
        if len(text) < 3000:
            continue
        blob = base64.b64decode(text.strip('"'))
        if hashlib.sha256(blob).hexdigest() == CHECKSUM:
            FOLDER.mkdir(exist_ok=True)
            SAMPLE.write_bytes(blob)
            break
    else:
        raise RuntimeError("Apple's sample changed. Review the new sample before use.")
