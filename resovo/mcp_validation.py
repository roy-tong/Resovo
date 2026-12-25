"""Schema-driven parameter validation for Resovo MCP tools (F-MCP-03)."""
from __future__ import annotations

from typing import Any, Dict, Optional

TYPE_MAP = {
    "string": str, "object": dict, "array": list,
    "integer": int, "number": (int, float), "boolean": bool,
}


class ResovoParamError(Exception):
    def __init__(self, message: str, *, field: Optional[str] = None, expected: Any = None,
                 allowed: Any = None, missing: Optional[list] = None):
        super().__init__(message)
        self.field = field
        self.expected = expected
        self.allowed = allowed
        self.missing = list(missing or [])

    def to_payload(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"error": "InvalidParameter", "message": str(self)}
        if self.field is not None:
            out["field"] = self.field
        if self.expected is not None:
            out["expected"] = self.expected
        if self.allowed is not None:
            out["allowed"] = list(self.allowed) if isinstance(self.allowed, (list, tuple)) else self.allowed
        if self.missing:
            out["missing"] = self.missing
        return out


EPISODE_BRANCH_REQUIRED = {
    "start": ("intent", "goal"),
    "action": ("episode_id", "action"),
    "resume": ("episode_id",),
    "finish": ("episode_id",),
}

RECORD_PAYLOAD_REQUIRED = {
    "claim": ("claim_type", "statement"),
    "evidence": ("evidence_class", "summary"),
    "link": ("source_id", "target_id", "relation"),
    "issue": ("issue_type", "title"),
    "issue_stage": ("issue_id", "stage"),
    "issue_close": ("issue_id",),
}

DISCOVER_REQUIRED = {
    "opportunity": ("statement",),
    "mvr": ("opportunity_id", "evidence_id"),
    "novelty": ("claim_id",),
}

UNARY_BRANCH_SCHEMA = {
    "resovo_episode": {
        "op_field": "op", "branches": EPISODE_BRANCH_REQUIRED,
    },
    "resovo_record": {
        "op_field": "kind", "branches": RECORD_PAYLOAD_REQUIRED, "prefix": "payload",
    },
    "resovo_discover": {
        "op_field": "op", "branches": DISCOVER_REQUIRED,
    },
}


def episode_schema_allof() -> list:
    out = []
    for op, req in EPISODE_BRANCH_REQUIRED.items():
        out.append({
            "if": {"properties": {"op": {"const": op}}, "required": ["op"]},
            "then": {"required": list(req)},
        })
    return out


def _type_ok(val: Any, jtype: Any) -> bool:
    if jtype is None:
        return True
    types = jtype if isinstance(jtype, list) else [jtype]
    for t in types:
        py = TYPE_MAP.get(t)
        if py is None:
            return True
        if t in ("integer", "number") and isinstance(val, bool):
            continue
        if isinstance(val, py):
            return True
    return False


def _lookup(args: Dict[str, Any], parts) -> tuple:
    cur: Any = args
    for part in parts:
        if not isinstance(cur, dict) or part not in cur or cur[part] is None:
            return False, None
        cur = cur[part]
    return True, cur


def validate_tool_call(name: str, arguments: Any, tools: list) -> None:
    known_names = [t.get("name") for t in tools]
    if name not in known_names:
        raise ResovoParamError("unknown tool %r" % name, field="params.name", allowed=known_names)
    schema = next((t.get("inputSchema") or {} for t in tools if t.get("name") == name), {})
    if not isinstance(arguments, dict):
        raise ResovoParamError("arguments must be a JSON object", field="arguments", expected="object")
    props = schema.get("properties") or {}
    missing = []
    for k in schema.get("required") or []:
        v = arguments.get(k)
        if v is None or (isinstance(v, str) and not v.strip()):
            missing.append("arguments." + k)
    if missing:
        raise ResovoParamError(
            "missing required parameters: " + ", ".join(missing),
            field=missing[0], expected=(props.get(missing[0].split(".")[-1]) or {}).get("type"),
            missing=missing,
        )

    for k, val in arguments.items():
        if val is None or k not in props:
            continue
        spec = props[k]
        if not _type_ok(val, spec.get("type")):
            raise ResovoParamError("parameter %s has wrong type" % k, field="arguments." + k, expected=spec.get("type"))
        if spec.get("enum") and val not in spec["enum"]:
            raise ResovoParamError("parameter %s value %r not in allowed values" % (k, val), field="arguments." + k, allowed=spec["enum"])

    spec = UNARY_BRANCH_SCHEMA.get(name)
    if spec:
        op_field = spec["op_field"]
        branches = spec["branches"]
        op_val = arguments.get(op_field)
        if op_field == "op" and op_val is None and name == "resovo_discover":
            op_val = str(op_val or "")
        branch_req = branches.get(str(op_val), ()) if branches else ()
        prefix = spec.get("prefix") or ""
        b_missing = []
        for key in branch_req:
            dotted = (prefix + "." + key) if prefix else key
            ok, val = _lookup(arguments, tuple(dotted.split(".")))
            if not ok or (isinstance(val, str) and not val.strip()):
                b_missing.append("arguments." + dotted)
        if b_missing:
            raise ResovoParamError(
                "%s %r is missing branch parameters: %s" % (op_field, op_val, ", ".join(b_missing)),
                field=b_missing[0], missing=b_missing,
            )

    if name == "resovo_episode" and arguments.get("op") == "start":
        b = arguments.get("budget")
        if isinstance(b, dict):
            bad = [k for k, v in b.items() if isinstance(v, bool) or not isinstance(v, int) or v < 0]
            if bad:
                raise ResovoParamError("episode budget values must be non-negative integers", field="arguments.budget." + str(bad[0]), expected="integer")
        p = arguments.get("permissions")
        if isinstance(p, dict):
            badp = [k for k, v in p.items() if not isinstance(v, bool)]
            if badp:
                raise ResovoParamError("episode permission values must be booleans", field="arguments.permissions." + str(badp[0]), expected="boolean")

    if name == "resovo_receipt_run":
        cmd = arguments.get("command")
        if isinstance(cmd, list) and (not cmd or not all(isinstance(c, str) and c.strip() for c in cmd)):
            raise ResovoParamError("command must be a non-empty array of command strings", field="arguments.command", expected="array of string")
    if name == "resovo_sync_diff" and bool(arguments.get("file_a")) != bool(arguments.get("file_b")):
        raise ResovoParamError("file_a and file_b must be supplied together", field="arguments.file_a")


def error_payload(exc: Exception) -> Dict[str, Any]:
    import json

    if isinstance(exc, ResovoParamError):
        return exc.to_payload()
    if isinstance(exc, KeyError):
        key = str(exc.args[0]) if exc.args else ""
        return {
            "error": "InvalidParameterOrReference",
            "field": key,
            "message": "缺少必填参数或引用的记录不存在：%s" % key,
        }
    if isinstance(exc, TypeError):
        return {
            "error": "InvalidParameterType",
            "message": "参数类型与 inputSchema 声明不符（如 budget/permissions 需为对象，project_id 需为非空字符串）。",
        }
    return {"error": type(exc).__name__, "message": str(exc)}
