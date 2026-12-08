"""Legacy AES helpers for PDDIKTI encrypted payloads and entity IDs.

The upstream used to expose ``/pencarian/enc/*`` endpoints whose ``data`` field
was AES-256-CBC encrypted, and entity IDs in the same format. These helpers are
kept for compatibility; current search endpoints return plain JSON and IDs are
opaque pass-through tokens.
"""

import base64
import binascii
import json
import os
from typing import Any, Optional

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .exceptions import ValidationError

DEFAULT_AES_KEY = "ecHyOABV9jgO2/+dzE49cfexQpr/H4SiAYWrHLD7PQ0="
DEFAULT_AES_IV = "Gu3qsglYJhOOm0eXf6aN2w=="


def _key() -> bytes:
    return base64.b64decode(os.environ.get("PDDIKTI_AES_KEY", DEFAULT_AES_KEY))


def _iv() -> bytes:
    return base64.b64decode(os.environ.get("PDDIKTI_AES_IV", DEFAULT_AES_IV))


def _decode_b64(value: str) -> bytes:
    value = value.strip()
    padded = value + "=" * (-len(value) % 4)
    try:
        return base64.b64decode(padded)
    except (binascii.Error, ValueError):
        try:
            return base64.urlsafe_b64decode(padded)
        except (binascii.Error, ValueError) as exc:
            raise ValidationError(f"Invalid base64 ciphertext: {exc}") from exc


def decrypt(ciphertext: str) -> Any:
    """Decrypt an AES-256-CBC, PKCS7, base64 payload; return JSON or text."""
    if not ciphertext:
        raise ValidationError("Cannot decrypt empty payload")
    raw = _decode_b64(ciphertext)
    if not raw or len(raw) % 16 != 0:
        raise ValidationError("Ciphertext length is not a multiple of the AES block size")

    decryptor = Cipher(algorithms.AES(_key()), modes.CBC(_iv())).decryptor()
    plaintext = decryptor.update(raw) + decryptor.finalize()

    padding = plaintext[-1]
    if not 1 <= padding <= 16 or plaintext[-padding:] != bytes([padding]) * padding:
        raise ValidationError(f"Invalid PKCS7 padding: {padding}")
    plaintext = plaintext[:-padding]

    try:
        return json.loads(plaintext)
    except ValueError:
        return plaintext.decode("utf-8", errors="replace")


def encrypt(plaintext: Any) -> str:
    """Encrypt a value (JSON-encoded if not str) into base64 AES-256-CBC."""
    if plaintext is None:
        raise ValidationError("Cannot encrypt None")
    if isinstance(plaintext, (dict, list)):
        data = json.dumps(plaintext, separators=(",", ":")).encode()
    elif isinstance(plaintext, bytes):
        data = plaintext
    else:
        data = str(plaintext).encode()

    pad = 16 - (len(data) % 16)
    data += bytes([pad]) * pad
    encryptor = Cipher(algorithms.AES(_key()), modes.CBC(_iv())).encryptor()
    return base64.b64encode(encryptor.update(data) + encryptor.finalize()).decode()


def decrypt_id(encrypted_id: str) -> str:
    plaintext = decrypt(encrypted_id)
    return plaintext if isinstance(plaintext, str) else json.dumps(plaintext)


def encrypt_id(plain_id: str) -> str:
    if not plain_id:
        raise ValidationError("Cannot encrypt empty ID")
    return encrypt(plain_id)


def try_decrypt(value: str) -> Optional[Any]:
    """Best-effort decrypt; return None if the value is not AES-CBC."""
    try:
        return decrypt(value)
    except ValidationError:
        return None
