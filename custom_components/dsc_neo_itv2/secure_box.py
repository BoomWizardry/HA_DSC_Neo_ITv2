"""Encrypted part of a secure snapshot (the Codes tab values).

The key comes from the installer code and the master code together
(scrypt), so a snapshot file in a backup holds only ciphertext and opening
it needs both codes; neither code is stored. AES-256-GCM authenticates the
data: wrong codes fail to open instead of giving garbage.
"""
from __future__ import annotations

import base64
import json
import os
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

SECURE_FORMAT = "dsc_neo_itv2.secure/1"
# scrypt cost: about 0.1-0.3 s per try on a small HA box; with an 8-digit
# installer code plus the master code there are far too many to try.
SCRYPT_N = 2**15
SCRYPT_R = 8
SCRYPT_P = 1


class WrongCodes(Exception):
    """The installer and master codes do not open this secure part."""


def _key(installer_code: str, master_code: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    secret = f"{installer_code.strip()}\n{master_code.strip()}".encode()
    return Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(secret)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def seal(installer_code: str, master_code: str, payload: Any) -> dict[str, Any]:
    """Encrypt ``payload`` (JSON-able). Runs scrypt: call from an executor."""
    salt = os.urandom(16)
    nonce = os.urandom(12)
    key = _key(installer_code, master_code, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    data = AESGCM(key).encrypt(
        nonce, json.dumps(payload, ensure_ascii=False).encode(), SECURE_FORMAT.encode())
    return {
        "format": SECURE_FORMAT,
        "cipher": "AES-256-GCM",
        "kdf": {"name": "scrypt", "n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P,
                "salt": _b64(salt)},
        "nonce": _b64(nonce),
        "data": _b64(data),
    }


def open_box(installer_code: str, master_code: str, box: dict[str, Any]) -> Any:
    """Decrypt a sealed part; ``WrongCodes`` when the codes do not fit."""
    try:
        kdf = box["kdf"]
        if box.get("format") != SECURE_FORMAT or kdf.get("name") != "scrypt":
            raise WrongCodes
        key = _key(installer_code, master_code, base64.b64decode(kdf["salt"]),
                   int(kdf["n"]), int(kdf["r"]), int(kdf["p"]))
        plain = AESGCM(key).decrypt(
            base64.b64decode(box["nonce"]), base64.b64decode(box["data"]),
            SECURE_FORMAT.encode())
    except (InvalidTag, KeyError, ValueError, TypeError) as err:
        raise WrongCodes from err
    return json.loads(plain)
