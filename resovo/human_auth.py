"""Receipt-bound human judgments using Ed25519 and an external OS-owned trust root."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

SCHEMA_HUMAN_APPROVAL = "resovo.human-approval-receipt/1"
_Q = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _Q - 2, _Q)) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)
_BY = (4 * pow(5, _Q - 2, _Q)) % _Q
_BX = 15112221349535400772501151409588531511454012693041857206046113283949847762202
_BASE = (_BX, _BY, 1, (_BX * _BY) % _Q)
_IDENT = (0, 1, 1, 0)


def _add(p: tuple, q: tuple) -> tuple:
    z1_inv = pow(p[2], _Q - 2, _Q)
    z2_inv = pow(q[2], _Q - 2, _Q)
    x1, y1 = p[0] * z1_inv % _Q, p[1] * z1_inv % _Q
    x2, y2 = q[0] * z2_inv % _Q, q[1] * z2_inv % _Q
    product = x1 * x2 * y1 * y2
    x3 = (x1 * y2 + x2 * y1) * pow(1 + _D * product, _Q - 2, _Q) % _Q
    y3 = (y1 * y2 + x1 * x2) * pow(1 - _D * product, _Q - 2, _Q) % _Q
    return x3, y3, 1, x3 * y3 % _Q


def _mul(scalar: int, point: tuple = _BASE) -> tuple:
    result, addend = _IDENT, point
    while scalar:
        if scalar & 1:
            result = _add(result, addend)
        addend = _add(addend, addend)
        scalar >>= 1
    return result


def _compress(point: tuple) -> bytes:
    x, y, z, _ = point
    zi = pow(z, _Q - 2, _Q)
    affine_x, affine_y = x * zi % _Q, y * zi % _Q
    return (affine_y | ((affine_x & 1) << 255)).to_bytes(32, "little")


def _decompress(data: bytes) -> tuple:
    if len(data) != 32:
        raise ValueError("invalid point encoding")
    raw = int.from_bytes(data, "little")
    y, sign = raw & ((1 << 255) - 1), raw >> 255
    if y >= _Q:
        raise ValueError("non-canonical point")
    xx = (y * y - 1) * pow(_D * y * y + 1, _Q - 2, _Q) % _Q
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q:
        x = x * _I % _Q
    if (x * x - xx) % _Q or x & 1 != sign:
        x = _Q - x if x & 1 != sign else x
    if (x * x - xx) % _Q:
        raise ValueError("point is not on curve")
    return x, y, 1, x * y % _Q


def _point_equal(p: tuple, q: tuple) -> bool:
    z1, z2 = pow(p[2], _Q - 2, _Q), pow(q[2], _Q - 2, _Q)
    return p[0] * z1 % _Q == q[0] * z2 % _Q and p[1] * z1 % _Q == q[1] * z2 % _Q


def public_key_from_seed(seed: bytes) -> bytes:
    if len(seed) != 32:
        raise ValueError("Ed25519 seed must be 32 bytes")
    scalar = bytearray(hashlib.sha512(seed).digest()[:32])
    scalar[0] &= 248
    scalar[31] &= 63
    scalar[31] |= 64
    return _compress(_mul(int.from_bytes(scalar, "little")))


def sign_with_seed(seed: bytes, message: bytes) -> bytes:
    digest = hashlib.sha512(seed).digest()
    scalar_bytes = bytearray(digest[:32])
    scalar_bytes[0] &= 248
    scalar_bytes[31] &= 63
    scalar_bytes[31] |= 64
    scalar = int.from_bytes(scalar_bytes, "little")
    public = _compress(_mul(scalar))
    nonce = int.from_bytes(hashlib.sha512(digest[32:] + message).digest(), "little") % _L
    encoded_r = _compress(_mul(nonce))
    challenge = int.from_bytes(hashlib.sha512(encoded_r + public + message).digest(), "little") % _L
    return encoded_r + ((nonce + challenge * scalar) % _L).to_bytes(32, "little")


def verify_signature(public_key: bytes, message: bytes, signature: bytes) -> bool:
    if len(public_key) != 32 or len(signature) != 64:
        return False
    try:
        point_a = _decompress(public_key)
        point_r = _decompress(signature[:32])
    except ValueError:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _L:
        return False
    challenge = int.from_bytes(hashlib.sha512(signature[:32] + public_key + message).digest(), "little") % _L
    return _point_equal(_mul(s), _add(point_r, _mul(challenge, point_a)))


def _canonical_bytes(value: Mapping[str, Any]) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def receipt_signing_bytes(receipt: Mapping[str, Any]) -> bytes:
    return _canonical_bytes({k: v for k, v in receipt.items() if k != "signature_hex"})


def issue_human_approval_receipt(
    seed: bytes,
    *,
    actor_name: str,
    decision_type: str,
    project_id: str,
    target_versions: Mapping[str, Any],
    artifact_hashes: list,
    issue_scope: list,
    human_contribution_level: str,
    ttl_seconds: int = 900,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    body: Dict[str, Any] = {
        "schema": SCHEMA_HUMAN_APPROVAL,
        "actor_name": actor_name.strip(),
        "decision_type": decision_type,
        "project_id": project_id,
        "target_versions": dict(target_versions),
        "artifact_hashes": sorted(set(artifact_hashes)),
        "issue_scope": sorted(set(issue_scope)),
        "human_contribution_level": human_contribution_level,
        "public_key_hex": public_key_from_seed(seed).hex(),
        "issued_at": now.isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(seconds=ttl_seconds)).isoformat().replace("+00:00", "Z"),
        "nonce": secrets.token_hex(16),
    }
    return dict(body, signature_hex=sign_with_seed(seed, receipt_signing_bytes(body)).hex())


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _trust_path(path: Optional[str] = None) -> Path:
    raw = path or os.environ.get("RESOVO_HUMAN_TRUST_STORE") or "/etc/resovo/human-trust.json"
    return Path(raw).expanduser().resolve()


def _require_external_trust_store(path: Optional[str] = None) -> Path:
    candidate = _trust_path(path)
    if candidate.is_symlink() or not candidate.is_file():
        raise PermissionError("human approval trust store must be an existing regular file")
    current_uid = os.geteuid()
    cursor = candidate
    while True:
        info = cursor.stat()
        if cursor == candidate:
            if info.st_uid == current_uid or (info.st_mode & 0o022):
                raise PermissionError("human approval trust store is caller-owned or writable")
        elif info.st_uid == current_uid and (info.st_mode & 0o222):
            raise PermissionError("human approval trust store has a caller-writable parent")
        if cursor.parent == cursor:
            break
        cursor = cursor.parent
    return candidate


def verify_human_approval_receipt(
    receipt: Mapping[str, Any],
    *,
    project_id: str,
    target_versions: Mapping[str, Any],
    artifact_hashes: list,
    issue_scope: list,
    decision_type: str,
    actor_name: str,
    human_contribution_level: str,
    trust_store: Optional[str] = None,
) -> Dict[str, Any]:
    if receipt.get("schema") != SCHEMA_HUMAN_APPROVAL:
        raise PermissionError("invalid human approval receipt schema")
    try:
        public_key = bytes.fromhex(str(receipt["public_key_hex"]))
        signature = bytes.fromhex(str(receipt["signature_hex"]))
        if not verify_signature(public_key, receipt_signing_bytes(receipt), signature):
            raise PermissionError("human approval receipt signature invalid")
        expires_at = _parse_time(str(receipt["expires_at"]))
        issued_at = _parse_time(str(receipt["issued_at"]))
    except (KeyError, ValueError, TypeError) as exc:
        raise PermissionError("malformed human approval receipt") from exc
    now = datetime.now(timezone.utc)
    if expires_at.tzinfo is None or issued_at.tzinfo is None or now > expires_at or now < issued_at:
        raise PermissionError("human approval receipt is expired or not yet valid")
    expected = {
        "project_id": project_id,
        "target_versions": dict(target_versions),
        "artifact_hashes": sorted(set(artifact_hashes)),
        "issue_scope": sorted(set(issue_scope)),
        "decision_type": decision_type,
        "actor_name": actor_name.strip(),
        "human_contribution_level": human_contribution_level,
    }
    for key, value in expected.items():
        if receipt.get(key) != value:
            raise PermissionError("human approval receipt binding mismatch: " + key)
    trusted_path = _require_external_trust_store(trust_store)
    doc = json.loads(trusted_path.read_text(encoding="utf-8"))
    entry = (doc.get("authorities") or {}).get(str(receipt["public_key_hex"]))
    if not isinstance(entry, dict):
        raise PermissionError("human approval signer is not enrolled in the external trust store")
    return {"signer_id": str(entry.get("label") or receipt["public_key_hex"][:16]), "public_key_hex": receipt["public_key_hex"]}
