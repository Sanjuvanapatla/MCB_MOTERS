"""Check provider schemas and failure handling without sending live requests."""

import json
import os
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

import boto3
from botocore.stub import ANY, Stubber

from shiftpin.core import Problem, now_ms
from shiftpin.providers import CHALLENGE, CloudVerification, Policy, verify_verdict

from .test_managed import POLICY, aws, verdict

SETTINGS = {
    "SHIFTPIN_LIVENESS_REGION": "us-east-1",
    "SHIFTPIN_STREAM_ROLE_ARN": "arn:aws:iam::123456789012:role/stream",
    "SHIFTPIN_LIVENESS_MIN": "96",
    "SHIFTPIN_MATCH_MIN": "0.55",
}
ANDROID = {
    "SHIFTPIN_PLAY_PACKAGE": POLICY.package,
    "SHIFTPIN_PLAY_MIN_VERSION": "3",
    "SHIFTPIN_PLAY_CERT_SHA256": ":".join(["00"] * 32),
}
APPLE = {"SHIFTPIN_APPLE_APP_ID": POLICY.apple_app_id}


class Providers(unittest.TestCase):
    def configuration(self, values):
        with patch.dict(os.environ, values, clear=True):
            return Policy.from_env()

    def test_only_fully_configured_platforms_are_offered(self):
        for incomplete in [{}, APPLE, ANDROID, SETTINGS, {**ANDROID, **APPLE}]:
            self.assertIsNone(self.configuration(incomplete))
        for platforms, fields in [
            (["android"], ANDROID),
            (["ios"], APPLE),
            (["android", "ios"], {**ANDROID, **APPLE}),
        ]:
            self.assertEqual(self.configuration({**SETTINGS, **fields}).platforms, platforms)
        for bad in [
            {"SHIFTPIN_PLAY_PACKAGE": "bad"},
            {"SHIFTPIN_PLAY_CERT_SHA256": "abc"},
            {"SHIFTPIN_PLAY_REQUIRE_LOCATION": "yes"},
            {"SHIFTPIN_APPLE_APP_ID": "bad"},
            {"SHIFTPIN_PLAY_MIN_VERSION": "0"},
            {"SHIFTPIN_LIVENESS_MIN": "nan"},
            {"SHIFTPIN_MATCH_MIN": "0"},
            {"SHIFTPIN_STREAM_ROLE_ARN": "wrong"},
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.configuration({**SETTINGS, **ANDROID, **APPLE, **bad})

    def test_optional_google_location_signal_can_be_required(self):
        policy = replace(POLICY, require_location_verdict=True)
        payload = verdict("bound")
        now = now_ms()
        with self.assertRaises(Problem):
            verify_verdict(policy, payload, "bound", now, now)
        env = payload["tokenPayloadExternal"]["environmentDetails"]
        env["locationSpoofingRiskVerdict"] = ["LOW_RISK_DEVICE", "LOW_RISK_NETWORK"]
        verify_verdict(policy, payload, "bound", now, now)
        for bad in [[], ["MEDIUM_RISK_NETWORK"], ["LOW_RISK_DEVICE", "HIGH_RISK_NETWORK"], None]:
            env["locationSpoofingRiskVerdict"] = bad
            with self.assertRaises(Problem):
                verify_verdict(policy, payload, "bound", now, now)

    def test_boto3_liveness_contract_and_minimal_stream_scope(self):
        cfg = self.configuration({**SETTINGS, **ANDROID})
        session = boto3.Session(
            aws_access_key_id="local", aws_secret_access_key="fixture", region_name=cfg.region
        )
        rek = session.client("rekognition")
        sts = session.client("sts")
        cloud = CloudVerification(cfg)
        cloud._aws = (rek, sts)
        key = "A" * 20
        identifier = str(uuid4())
        creds = {
            "AccessKeyId": key,
            "SecretAccessKey": "s" * 40,
            "SessionToken": "temporary",
            "Expiration": datetime.now(UTC) + timedelta(minutes=15),
        }
        expected_scope = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": "rekognition:StartFaceLivenessSession",
                    "Resource": "*",
                    "Condition": {"StringEquals": {"aws:RequestedRegion": cfg.region}},
                }
            ],
        }
        with Stubber(rek) as detector, Stubber(sts) as tokens:
            detector.add_response(
                "create_face_liveness_session",
                {"SessionId": identifier},
                {
                    "ClientRequestToken": ANY,
                    "Settings": {
                        "AuditImagesLimit": 0,
                        "ChallengePreferences": [
                            {"Type": CHALLENGE, "Versions": {"Minimum": "2.0.0", "Maximum": "2.0.0"}}
                        ],
                    },
                },
            )
            tokens.add_response(
                "assume_role",
                {"Credentials": creds},
                {
                    "RoleArn": cfg.stream_role,
                    "RoleSessionName": ANY,
                    "DurationSeconds": 900,
                    "Policy": json.dumps(expected_scope, separators=(",", ":")),
                },
            )
            detector.add_response(
                "get_face_liveness_session_results", aws(identifier, b"image"), {"SessionId": identifier}
            )
            data = cloud.open()
            self.assertEqual(set(data), {"session", "region", "access", "secret", "security_token"})
            self.assertEqual(data["session"], identifier)
            self.assertEqual(data["access"], key)
            self.assertEqual(cloud.reference(identifier), b"image")
            detector.add_client_error("get_face_liveness_session_results", service_message="hidden")
            with self.assertRaises(Problem) as err:
                cloud.reference(identifier)
            self.assertEqual(err.exception.status, 503)
            self.assertNotIn("hidden", err.exception.message)
            detector.assert_no_pending_responses()
            tokens.assert_no_pending_responses()

    def test_play_decode_is_server_only_and_fails_closed(self):
        cloud = CloudVerification(POLICY)
        cloud._google = object()
        with patch("google.auth.transport.requests.AuthorizedSession") as transport:
            post = transport.return_value.__enter__.return_value.post
            post.return_value.status_code = 200
            post.return_value.json.return_value = verdict("action")
            cloud.verify("test-token", "action", now_ms() - 5)
            post.assert_called_once_with(
                f"https://playintegrity.googleapis.com/v1/{POLICY.package}:decodeIntegrityToken",
                json={"integrityToken": "test-token"},
                timeout=(3, 6),
                allow_redirects=False,
            )
            for code, expected in [(400, 403), (429, 503), (500, 503)]:
                post.return_value.status_code = code
                with self.assertRaises(Problem) as err:
                    cloud.verify("test-token", "action", now_ms() - 5)
                self.assertEqual(err.exception.status, expected)
            post.side_effect = ConnectionError("never expose this")
            with self.assertRaises(Problem) as err:
                cloud.verify("test-token", "action", now_ms() - 5)
            self.assertNotIn("never expose", err.exception.message)
