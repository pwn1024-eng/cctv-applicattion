"""Envelope encryption for device credentials.

Each credential gets its own random AES-256-GCM data key (DEK). The DEK is
wrapped with the master key (KEK). Only ciphertext, nonce and the wrapped DEK
are stored.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_master_key, get_settings

_AAD = b"cctv-credential-v1"


@dataclass
class EncryptedSecret:
    ciphertext: bytes
    nonce: bytes
    wrapped_dek: bytes
    key_version: int


def encrypt_secret(data: dict, kek: bytes | None = None, key_version: int | None = None) -> EncryptedSecret:
    kek = kek or get_master_key()
    dek = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(12)
    ciphertext = AESGCM(dek).encrypt(nonce, json.dumps(data).encode(), _AAD)
    wrap_nonce = os.urandom(12)
    wrapped = wrap_nonce + AESGCM(kek).encrypt(wrap_nonce, dek, _AAD)
    return EncryptedSecret(ciphertext, nonce, wrapped, key_version or get_settings().key_version)


def decrypt_secret(enc: EncryptedSecret, kek: bytes | None = None) -> dict:
    kek = kek or get_master_key()
    dek = AESGCM(kek).decrypt(enc.wrapped_dek[:12], enc.wrapped_dek[12:], _AAD)
    return json.loads(AESGCM(dek).decrypt(enc.nonce, enc.ciphertext, _AAD))


def rewrap(enc: EncryptedSecret, old_kek: bytes, new_kek: bytes, new_version: int) -> EncryptedSecret:
    """KEK rotation: re-wrap the DEK without touching the ciphertext."""
    dek = AESGCM(old_kek).decrypt(enc.wrapped_dek[:12], enc.wrapped_dek[12:], _AAD)
    wrap_nonce = os.urandom(12)
    wrapped = wrap_nonce + AESGCM(new_kek).encrypt(wrap_nonce, dek, _AAD)
    return EncryptedSecret(enc.ciphertext, enc.nonce, wrapped, new_version)
