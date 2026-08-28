"""AES-256-GCM field-level encryption for secrets stored at rest.

Used for the `credentials` table (LLM/guardrail API keys). The key is
derived from the MASTER_KEY env var (never stored in the DB). Ciphertext
layout stored in the DB: `nonce (12 bytes) || ciphertext+tag`.
"""

from __future__ import annotations

import base64
import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings

_NONCE_LEN = 12


class DecryptionError(ValueError):
    """Raised when ciphertext fails authentication (tampered or wrong key)."""


def _derive_key(master_key: str) -> bytes:
    # MASTER_KEY is an arbitrary-length random string (see .env.example);
    # derive a fixed 32-byte AES-256 key from it via SHA-256.
    return hashlib.sha256(master_key.encode("utf-8")).digest()


def _get_key() -> bytes:
    return _derive_key(get_settings().master_key)


def encrypt(plaintext: str) -> bytes:
    """Encrypt a plaintext string, returning nonce||ciphertext+tag bytes."""
    aesgcm = AESGCM(_get_key())
    nonce = os.urandom(_NONCE_LEN)
    ct = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), associated_data=None)
    return nonce + ct


def decrypt(blob: bytes) -> str:
    """Decrypt bytes produced by `encrypt`. Raises DecryptionError on tamper/wrong key."""
    if len(blob) < _NONCE_LEN:
        raise DecryptionError("ciphertext too short")
    nonce, ct = blob[:_NONCE_LEN], blob[_NONCE_LEN:]
    aesgcm = AESGCM(_get_key())
    try:
        pt = aesgcm.decrypt(nonce, ct, associated_data=None)
    except InvalidTag as exc:
        raise DecryptionError("ciphertext failed authentication (tampered or wrong key)") from exc
    return pt.decode("utf-8")


def encrypt_to_b64(plaintext: str) -> str:
    return base64.b64encode(encrypt(plaintext)).decode("ascii")


def decrypt_from_b64(b64_blob: str) -> str:
    try:
        blob = base64.b64decode(b64_blob, validate=True)
    except (ValueError, TypeError) as exc:
        # Malformed base64 means the same thing to every caller as a failed
        # AEAD tag check does: this ciphertext can't be decrypted (tampered,
        # truncated, or simply not what this column is supposed to hold).
        # binascii.Error (raised here) is a ValueError subclass.
        raise DecryptionError(f"stored value is not valid base64: {exc}") from exc
    return decrypt(blob)
