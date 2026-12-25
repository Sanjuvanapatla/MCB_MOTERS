"""Only the server decodes Google tokens and fetches AWS liveness decisions."""

import base64
import hashlib
import json
import math
import os
import re
import secrets
from dataclasses import dataclass
from threading import Lock
from uuid import uuid4

from .core import Problem, now_ms

CHALLENGE = "FaceMovementAndLightChallenge"
CHALLENGE_VERSION = "2.0.0"
PLAY_SCOPE = "https://www.googleapis.com/auth/playintegrity"


def url64(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def sha256url(raw):
    return url64(hashlib.sha256(raw).digest())


def unavailable():
    return Problem(
        "verification_unavailable",
        "Verification is temporarily unavailable. No attendance was recorded. Contact your manager.",
        503,
    )


def require_integrity(ok):
    if not ok:
        raise Problem(
            "integrity",
            "This phone or app could not be verified. Use your enrolled phone and close screen sharing.",
            403,
        )


@dataclass(frozen=True)
class Policy:
    package: str
    certificate: str
    min_version: int
    region: str
    stream_role: str
    liveness_min: float
    match_min: float
    apple_app_id: str = ""
    require_location_verdict: bool = False

    @property
    def platforms(self):
        return (["android"] if self.package else []) + (["ios"] if self.apple_app_id else [])

    @classmethod
    def from_env(cls):
        settings = (
            "SHIFTPIN_PLAY_PACKAGE",
            "SHIFTPIN_PLAY_CERT_SHA256",
            "SHIFTPIN_PLAY_MIN_VERSION",
            "SHIFTPIN_LIVENESS_REGION",
            "SHIFTPIN_STREAM_ROLE_ARN",
            "SHIFTPIN_LIVENESS_MIN",
            "SHIFTPIN_MATCH_MIN",
        )
        values = [os.getenv(k, "").strip() for k in settings]
        apple = os.getenv("SHIFTPIN_APPLE_APP_ID", "").strip()
        if not all(values[3:]) or (not all(values[:3]) and not apple):
            return None
        if any(values[:3]) and not all(values[:3]):
            raise ValueError("Configure the Play package, certificate and minimum version together.")
        package, fingerprint, version, region, role, confidence, match = values
        cert = fingerprint.replace(":", "")
        if package and not re.fullmatch(r"[a-z][a-z0-9_]*(?:[.][a-z][a-z0-9_]*)+", package):
            raise ValueError("Invalid Play package name.")
        if package and not re.fullmatch(r"[a-fA-F0-9]{64}", cert):
            raise ValueError("Use the SHA-256 fingerprint of the Play app signing certificate.")
        if not re.fullmatch(r"[a-z]{2}-[a-z]+-[0-9]+", region):
            raise ValueError("Set an approved AWS Face Liveness region.")
        if not re.fullmatch(r"arn:aws:iam::[0-9]{12}:role/[a-zA-Z0-9_+=,.@/-]+", role):
            raise ValueError("Provide an AWS streaming role ARN.")
        if not (
            (not package or 1 <= int(version) <= 2_100_000_000)
            and 90 <= float(confidence) <= 100
            and 0.47 <= float(match) < 1
        ):
            raise ValueError("Review production app version, liveness and face match settings.")
        require_location = os.getenv("SHIFTPIN_PLAY_REQUIRE_LOCATION", "0").strip()
        if require_location not in ("0", "1"):
            raise ValueError("Set SHIFTPIN_PLAY_REQUIRE_LOCATION to 0 or 1.")
        if apple and not re.fullmatch(r"[A-Z0-9]{10}\.[A-Za-z0-9-]+(?:[.][A-Za-z0-9-]+)+", apple):
            raise ValueError("Use the App ID prefix and bundle ID for App Attest.")
        return cls(
            package,
            url64(bytes.fromhex(cert)),
            int(version or 0),
            region,
            role,
            float(confidence),
            float(match),
            apple,
            require_location == "1",
        )


def verify_verdict(policy, response, expected_hash, after, now):
    """Reject partial responses, testing overrides, old clients, and unsafe environments."""
    try:
        verdict = response["tokenPayloadExternal"]
        request = verdict["requestDetails"]
        app = verdict["appIntegrity"]
        device = verdict["deviceIntegrity"]["deviceRecognitionVerdict"]
        env = verdict["environmentDetails"]
        access = env["appAccessRiskVerdict"]["appsDetected"]
        stamp = int(request["timestampMillis"])
        certs = app["certificateSha256Digest"]
        require_integrity(
            request["requestPackageName"] == policy.package
            and request["requestHash"] == expected_hash
            and max(after - 3000, now - 20_000) <= stamp <= now + 3000
            and verdict.get("testingDetails", {}).get("isTestingResponse", False) is False
            and app["appRecognitionVerdict"] == "PLAY_RECOGNIZED"
            and app["packageName"] == policy.package
            and int(app["versionCode"]) >= policy.min_version
            and isinstance(certs, list)
            and len(certs) == 1
            and certs[0].rstrip("=") == policy.certificate
            and verdict["accountDetails"]["appLicensingVerdict"] == "LICENSED"
            and isinstance(device, list)
            and {"MEETS_DEVICE_INTEGRITY", "MEETS_STRONG_INTEGRITY"}.issubset(device)
            and "MEETS_VIRTUAL_INTEGRITY" not in device
            and env["playProtectVerdict"] == "NO_ISSUES"
            and isinstance(access, list)
            and bool(access)
            and set(access) <= {"KNOWN_INSTALLED", "UNKNOWN_INSTALLED"}
        )
        # Some projects receive additional location risk labels. Never treat
        # their absence as evidence of an accurate location.
        if policy.require_location_verdict or "locationSpoofingRiskVerdict" in env:
            labels = env["locationSpoofingRiskVerdict"]
            require_integrity(
                isinstance(labels, list)
                and bool(labels)
                and set(labels) <= {"LOW_RISK_DEVICE", "LOW_RISK_NETWORK"}
            )
    except (TypeError, AttributeError, KeyError, ValueError, OverflowError):
        require_integrity(False)


def live_reference(policy, result, session):
    """Accept only the reference from the exact high-assurance session we issued."""
    try:
        score = result["Confidence"]
        photo = result["ReferenceImage"]["Bytes"]
        if (
            result["SessionId"] == session
            and result["Status"] == "SUCCEEDED"
            and result["Challenge"]["Type"] == CHALLENGE
            and result["Challenge"]["Version"] == CHALLENGE_VERSION
            and isinstance(score, (int, float))
            and math.isfinite(score)
            and policy.liveness_min <= score <= 100
            and isinstance(photo, bytes)
            and 0 < len(photo) <= 5_242_880
        ):
            return photo
    except (TypeError, KeyError, OverflowError):
        pass
    raise Problem(
        "liveness",
        "Could not confirm a live face. Try again in even light or ask your manager for help.",
        403,
    )


class CloudVerification:
    """Uses workload credentials. No long-lived secrets are built into the phone app."""

    def __init__(self, policy):
        self.policy = policy
        self._lock = Lock()
        self._aws = None
        self._google = None

    def verify(self, token, digest, after):
        try:
            from google.auth import default
            from google.auth.transport.requests import AuthorizedSession

            with self._lock:
                if self._google is None:
                    self._google, _ = default(scopes=[PLAY_SCOPE])
            endpoint = (
                f"https://playintegrity.googleapis.com/v1/{self.policy.package}:decodeIntegrityToken"
            )
            with AuthorizedSession(self._google, max_refresh_attempts=0, refresh_timeout=6) as http:
                response = http.post(
                    endpoint, json={"integrityToken": token}, timeout=(3, 6), allow_redirects=False
                )
                if response.status_code == 400:
                    require_integrity(False)
                if response.status_code != 200:
                    raise unavailable()
                verdict = response.json()
        except Problem:
            raise
        except Exception:
            # Provider errors can contain tokens. Do not log or expose them.
            raise unavailable() from None
        verify_verdict(self.policy, verdict, digest, after, now_ms())

    def _clients(self):
        with self._lock:
            if self._aws is None:
                import boto3
                from botocore.config import Config

                runtime = Config(
                    region_name=self.policy.region,
                    connect_timeout=3,
                    read_timeout=6,
                    retries={"mode": "standard", "total_max_attempts": 2},
                    ignore_configured_endpoint_urls=True,
                )
                session = boto3.session.Session()
                self._aws = (
                    session.client("rekognition", config=runtime),
                    session.client("sts", config=runtime),
                )
        return self._aws

    def open(self):
        try:
            rek, sts = self._clients()
            session = rek.create_face_liveness_session(
                ClientRequestToken=str(uuid4()),
                Settings={
                    "AuditImagesLimit": 0,
                    "ChallengePreferences": [
                        {
                            "Type": CHALLENGE,
                            "Versions": {"Minimum": CHALLENGE_VERSION, "Maximum": CHALLENGE_VERSION},
                        }
                    ],
                },
            )["SessionId"]
            # The streaming action has no resource-level ARN. Intersect the
            # role with this single region and action for STS's minimum lifetime.
            scope = {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": "rekognition:StartFaceLivenessSession",
                        "Resource": "*",
                        "Condition": {"StringEquals": {"aws:RequestedRegion": self.policy.region}},
                    }
                ],
            }
            temporary = sts.assume_role(
                RoleArn=self.policy.stream_role,
                RoleSessionName="shiftpin-" + secrets.token_hex(12),
                DurationSeconds=900,
                Policy=json.dumps(scope, separators=(",", ":")),
            )["Credentials"]
            return {
                "session": session,
                "region": self.policy.region,
                "access": temporary["AccessKeyId"],
                "secret": temporary["SecretAccessKey"],
                "security_token": temporary["SessionToken"],
            }
        except Exception:
            raise unavailable() from None

    def reference(self, session):
        try:
            rek, _ = self._clients()
            result = rek.get_face_liveness_session_results(SessionId=session)
        except Exception:
            raise unavailable() from None
        return live_reference(self.policy, result, session)
