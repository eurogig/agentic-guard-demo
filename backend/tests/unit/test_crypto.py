from __future__ import annotations

import pytest

from app.security.crypto import DecryptionError, decrypt, decrypt_from_b64, encrypt, encrypt_to_b64


def test_round_trip():
    plaintext = "a value that must round-trip exactly, including symbols !@#$%^&*()"
    blob = encrypt(plaintext)
    assert decrypt(blob) == plaintext


def test_b64_round_trip():
    plaintext = "another-value"
    b64 = encrypt_to_b64(plaintext)
    assert isinstance(b64, str)
    assert decrypt_from_b64(b64) == plaintext


def test_ciphertext_is_not_the_plaintext():
    plaintext = "must-not-appear-in-ciphertext"
    blob = encrypt(plaintext)
    assert plaintext.encode() not in blob


def test_tamper_detection_raises():
    blob = bytearray(encrypt("some secret"))
    blob[-1] ^= 0xFF
    with pytest.raises(DecryptionError):
        decrypt(bytes(blob))


def test_two_encryptions_of_same_plaintext_differ():
    # Nonce must be random per call — otherwise identical secrets would be
    # distinguishable by ciphertext alone.
    a = encrypt("same-value")
    b = encrypt("same-value")
    assert a != b


def test_malformed_base64_raises_decryption_error_not_binascii_error():
    # Real bug caught while testing the DecryptionError-catching 503 fix:
    # base64.b64decode's default lenient mode either silently mangles
    # invalid input or raises binascii.Error, neither of which callers were
    # catching — only AESGCM's InvalidTag was. A corrupted/tampered
    # `credentials` row must fail the same, catchable way regardless of
    # which layer (base64 vs AEAD) first detects the corruption.
    with pytest.raises(DecryptionError):
        decrypt_from_b64("not-valid-base64-ciphertext-at-all")
