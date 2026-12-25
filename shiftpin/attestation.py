"""Validate signed device requests. No app-supplied root is trusted."""

import base64
import hashlib
import hmac
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from .core import Problem
from .providers import require_integrity, sha256url, url64


def decode_url(text):
    raw = base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)
    if url64(raw) != text:
        raise ValueError("Non-canonical base64url")
    return raw


def android_key(proof, payload, signature):
    try:
        der = decode_url(proof.key)
        key = serialization.load_der_public_key(der)
        require_integrity(
            isinstance(key, ec.EllipticCurvePublicKey) and isinstance(key.curve, ec.SECP256R1)
        )
        canonical = key.public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        require_integrity(der == canonical)
        key.verify(decode_url(signature), payload, ec.ECDSA(hashes.SHA256()))
        return der
    except Exception:
        require_integrity(False)


def _decode_object(raw):
    import cbor2

    obj = cbor2.loads(raw, max_depth=8, allow_indefinite=False, allow_duplicate_keys=False)
    if not isinstance(obj, dict):
        raise ValueError
    return obj


def _apple_chain(certificates):
    from OpenSSL import crypto

    root_bytes = Path(__file__).with_name("apple-app-attest-root.crt").read_bytes()
    root = x509.load_pem_x509_certificate(root_bytes)
    store = crypto.X509Store()
    store.add_cert(crypto.X509.from_cryptography(root))
    leaf, issuer = [x509.load_der_x509_certificate(x) for x in certificates]
    ctx = crypto.X509StoreContext(
        store, crypto.X509.from_cryptography(leaf), [crypto.X509.from_cryptography(issuer)]
    )
    ctx.verify_certificate()
    return leaf


def apple_key(attestation, client_hash, key_id, app_id):
    """Check the Apple App Attest credential and production environment."""
    try:
        obj = _decode_object(decode_url(attestation))
        require_integrity(app_id and obj["fmt"] == "apple-appattest")
        auth = obj["authData"]
        leaf = _apple_chain(obj["attStmt"]["x5c"])
        nonce = hashlib.sha256(auth + client_hash).digest()
        extension = leaf.extensions.get_extension_for_oid(
            x509.ObjectIdentifier("1.2.840.113635.100.8.2")
        )
        # Apple nonce is a DER sequence holding an explicit [1] OCTET STRING (32 bytes).
        require_integrity(
            hmac.compare_digest(extension.value.value, bytes.fromhex("3024a1220420") + nonce)
        )
        key = leaf.public_key()
        require_integrity(
            isinstance(key, ec.EllipticCurvePublicKey) and isinstance(key.curve, ec.SECP256R1)
        )
        point = key.public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        require_integrity(
            sha256url(point) == key_id
            and len(auth) >= 87
            and auth[:32] == hashlib.sha256(app_id.encode("ascii")).digest()
            and auth[32] & 0x40
            and auth[33:37] == bytes(4)
            and auth[37:53] == b"appattest" + bytes(7)
            and auth[53:55] == bytes([0, 32])
            and auth[55:87] == decode_url(key_id)
        )
        return key.public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    except Exception:
        require_integrity(False)


def apple_assertion(assertion, client_hash, der, app_id, previous):
    try:
        obj = _decode_object(decode_url(assertion))
        auth = obj["authenticatorData"]
        require_integrity(
            app_id and len(auth) >= 37 and auth[:32] == hashlib.sha256(app_id.encode("ascii")).digest()
        )
        count = int.from_bytes(auth[33:37], "big")
        require_integrity(count > previous)
        key = serialization.load_der_public_key(der)
        key.verify(obj["signature"], auth + client_hash, ec.ECDSA(hashes.SHA256()))
        return count
    except Problem:
        raise
    except Exception:
        require_integrity(False)
