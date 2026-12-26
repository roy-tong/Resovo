"""Local-First Research Workspace Store (JSONL/YAML source-of-truth + SQLite index).

Layout mirrors OVO Family ``FOLOVO_HOME`` conventions:

    RESOVO_HOME/
    ├── resovo.db                 # Rebuildable SQLite index
    ├── capabilities.jsonl        # ovo.capability-usage/1
    ├── cost_events.jsonl         # resovo.cost-event/1
    ├── artifacts/sha256/         # Content-addressed sealed blobs (optional copies)
    └── projects/
        └── <project_id>/
            ├── project.json      # Project metadata & external workspace root binding
            ├── constitution.yaml # Frozen research charter (human-approved amendments)
            ├── artifacts.jsonl
            ├── claims.jsonl
            ├── evidence.jsonl
            ├── links.jsonl
            ├── issues.jsonl
            ├── judgments.jsonl
            ├── episodes.jsonl
            ├── events.jsonl      # Append-only audit stream
            └── releases/

Zero external dependencies: uses Python stdlib JSON/SQLite and a clean minimal
YAML serializer/parser (delegating to PyYAML if installed).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

from .capability_log import log_capability, utc_now_iso
from .file_lock import file_lock
from .schemas import Constitution, Judgment, make_id, validate_primitive_record

try:
    import yaml as _pyyaml  # type: ignore
except ImportError:
    _pyyaml = None


def resolve_home(home: Optional[str | Path] = None) -> Path:
    if home is not None:
        return Path(home).expanduser().resolve()
    env = os.environ.get("RESOVO_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return (Path.cwd() / "resovo-home").resolve()


def sha256_file(path: Path) -> Tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def dump_yaml(data: Dict[str, Any]) -> str:
    """Serialize dict as clean human-readable YAML (zero-dep fallback)."""
    if _pyyaml is not None:
        return _pyyaml.safe_dump(
            data, allow_unicode=True, sort_keys=False, default_flow_style=False
        )
    lines: List[str] = []

    def _emit(obj: Any, indent: int = 0) -> None:
        pad = "  " * indent
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, (dict, list)) and v:
                    lines.append(f"{pad}{k}:")
                    _emit(v, indent + 1)
                else:
                    lines.append(f"{pad}{k}: {json.dumps(v, ensure_ascii=False)}")
        elif isinstance(obj, list):
            for item in obj:
                if isinstance(item, (dict, list)) and item:
                    lines.append(f"{pad}-")
                    _emit(item, indent + 1)
                else:
                    lines.append(f"{pad}- {json.dumps(item, ensure_ascii=False)}")

    _emit(data)
    return "\n".join(lines) + "\n"


def load_yaml(text: str) -> Dict[str, Any]:
    """Parse constitution YAML (PyYAML if present, else clean subset/JSON parser)."""
    if _pyyaml is not None:
        loaded = _pyyaml.safe_load(text)
        return loaded if isinstance(loaded, dict) else {}
    stripped = text.strip()
    if not stripped:
        return {}
    if stripped.startswith("{"):
        return json.loads(stripped)

    root: Dict[str, Any] = {}
    current_key: Optional[str] = None
    current_dict_key: Optional[str] = None
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        line = raw.strip()
        if indent == 0 and ":" in line:
            key, _, val = line.partition(":")
            key = key.strip()
            val = val.strip()
            current_dict_key = None
            if val == "":
                root[key] = []
                current_key = key
            else:
                root[key] = _parse_scalar(val)
                current_key = None
        elif indent >= 2 and current_key is not None:
            if line.startswith("- "):
                if not isinstance(root[current_key], list):
                    root[current_key] = []
                root[current_key].append(_parse_scalar(line[2:].strip()))
            elif ":" in line:
                if not isinstance(root[current_key], dict):
                    root[current_key] = {}
                sk, _, sv = line.partition(":")
                root[current_key][sk.strip()] = _parse_scalar(sv.strip())
                current_dict_key = sk.strip()
    return root


def _parse_scalar(val: str) -> Any:
    if val in ("true", "True"):
        return True
    if val in ("false", "False"):
        return False
    if val in ("null", "None", "~"):
        return None
    if val == "[]":
        return []
    if val == "{}":
        return {}
    try:
        return json.loads(val)
    except (json.JSONDecodeError, ValueError):
        pass
    try:
        return int(val)
    except ValueError:
        pass
    try:
        return float(val)
    except ValueError:
        pass
    return val.strip("'\"")


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s:
            rows.append(json.loads(s))
    return rows


def _append_jsonl(path: Path, row: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


from .store_governance import ResearchStoreGovernanceMixin


class ResearchStore(ResearchStoreGovernanceMixin):
    """Dual-write Research Workspace store (JSONL/YAML + rebuildable SQLite)."""

    PRIMITIVE_FILES = {
        "artifact": "artifacts.jsonl",
        "claim": "claims.jsonl",
        "evidence": "evidence.jsonl",
        "link": "links.jsonl",
        "issue": "issues.jsonl",
        "judgment": "judgments.jsonl",
        "episode": "episodes.jsonl",
    }

    def __init__(self, home: Optional[str | Path] = None) -> None:
        self.home = resolve_home(home)
        self.db_path = self.home / "resovo.db"
        self.projects_dir = self.home / "projects"
        self.blobs_dir = self.home / "artifacts" / "sha256"

    def init_home(self) -> Path:
        self.home.mkdir(parents=True, exist_ok=True)
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.blobs_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()
        log_capability(self.home, "resovo_store_init", "ok", detail=str(self.home.name))
        return self.home

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.home.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    project_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    workspace_root TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nodes (
                    project_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    id TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT '',
                    version INTEGER NOT NULL DEFAULT 1,
                    recorded_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (project_id, kind, id)
                );
                CREATE TABLE IF NOT EXISTS links (
                    project_id TEXT NOT NULL,
                    id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    relation TEXT NOT NULL,
                    confidence TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1,
                    payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_links_target
                    ON links(project_id, target_id);
                CREATE INDEX IF NOT EXISTS idx_links_source
                    ON links(project_id, source_id);
                """
            )

    def project_dir(self, project_id: str) -> Path:
        return self.projects_dir / project_id

    def create_project(
        self,
        project_id: str,
        title: str,
        workspace_root: Optional[Path] = None,
        constitution: Optional[Constitution] = None,
    ) -> Dict[str, Any]:
        self.init_home()
        pdir = self.project_dir(project_id)
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "releases").mkdir(exist_ok=True)
        now = utc_now_iso()
        ws = str(workspace_root.resolve()) if workspace_root else str((pdir / "workspace").resolve())
        if workspace_root is None:
            (pdir / "workspace").mkdir(exist_ok=True)
        meta = {
            "project_id": project_id,
            "title": title,
            "workspace_root": ws,
            "created_at": now,
            "updated_at": now,
        }
        (pdir / "project.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        const = constitution or Constitution(project_id=project_id, title=title)
        (pdir / "constitution.yaml").write_text(
            dump_yaml(const.to_dict()), encoding="utf-8"
        )
        for fname in list(self.PRIMITIVE_FILES.values()) + ["events.jsonl", "checkpoints.jsonl"]:
            fpath = pdir / fname
            if not fpath.exists():
                fpath.write_text("", encoding="utf-8")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO projects(project_id, title, workspace_root, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (project_id, title, ws, now, now),
            )
        self._append_event(project_id, "project_created", {"title": title})
        return meta

    def list_projects(self) -> List[Dict[str, Any]]:
        if not self.projects_dir.is_dir():
            return []
        out: List[Dict[str, Any]] = []
        for child in sorted(self.projects_dir.iterdir()):
            meta_file = child / "project.json"
            if child.is_dir() and meta_file.is_file():
                out.append(json.loads(meta_file.read_text(encoding="utf-8")))
        return out

    def get_project(self, project_id: str) -> Dict[str, Any]:
        meta_file = self.project_dir(project_id) / "project.json"
        if not meta_file.is_file():
            raise KeyError(f"Unknown project: {project_id}")
        return json.loads(meta_file.read_text(encoding="utf-8"))

    def get_constitution(self, project_id: str) -> Dict[str, Any]:
        cpath = self.project_dir(project_id) / "constitution.yaml"
        if not cpath.is_file():
            raise KeyError(f"Missing constitution for project: {project_id}")
        return load_yaml(cpath.read_text(encoding="utf-8"))

    def update_constitution(
        self,
        project_id: str,
        updates: Dict[str, Any],
        *,
        approved_by: str,
        actor_type: str = "HUMAN_SIGNED",
        rationale: str = "",
    ) -> Dict[str, Any]:
        """Amend frozen Constitution — strictly requires HUMAN_SIGNED approval."""
        if actor_type != "HUMAN_SIGNED" or not approved_by.strip():
            raise PermissionError(
                "Constitution is frozen: amendments require actor_type='HUMAN_SIGNED' "
                "and a non-empty human approved_by identifier."
            )
        current = self.get_constitution(project_id)
        updated = dict(current)
        updated.update(updates)
        updated["version"] = int(current.get("version", 1)) + 1
        updated["approved_by"] = approved_by
        updated["updated_at"] = utc_now_iso()
        (self.project_dir(project_id) / "constitution.yaml").write_text(
            dump_yaml(updated), encoding="utf-8"
        )
        # Record mandatory Judgment ledger entry for constitution change
        j = Judgment(
            id=make_id("JDG"),
            project_id=project_id,
            actor_type="HUMAN_SIGNED",
            actor_name=approved_by,
            decision_type="constitution_amendment",
            summary=f"Amended Constitution to v{updated['version']}",
            rationale=rationale or "Human-approved constitution update",
            target_ids=[f"CONSTITUTION@v{updated['version']}"],
            outcome="APPROVED",
            human_contribution_level="H3",
        )
        self.put_primitive("judgment", j.to_dict(), caller_channel="trusted_kernel")
        self._append_event(
            project_id,
            "constitution_amended",
            {"version": updated["version"], "approved_by": approved_by},
        )
        return updated

    def seal_blob(self, file_path: Path) -> Tuple[str, int, Path]:
        digest, size = sha256_file(file_path)
        self.blobs_dir.mkdir(parents=True, exist_ok=True)
        dest = self.blobs_dir / digest
        if not dest.exists():
            shutil.copy2(file_path, dest)
        return digest, size, dest

    def _enforce_write_authority(
        self, kind: str, record: Dict[str, Any], caller_channel: str
    ) -> None:
        """Unified proposal vs. verification authority guard shared by CLI, MCP & API (RES-303)."""
        agent_env = os.environ.get("RESOVO_AGENT_MODE", "").strip().lower() in ("1", "true", "yes")
        restricted = caller_channel in ("mcp_agent", "cli_agent") or (
            agent_env and caller_channel != "trusted_kernel"
        )
        if not restricted:
            return
        if kind == "claim":
            if record.get("status") in ("VERIFIED", "SUPPORTED"):
                raise PermissionError(
                    "Authority violation (RES-303): agent channel cannot self-assign Claim status "
                    f"'{record.get('status')}'. Propose as PROPOSED/OBSERVED and verify via receipts or human approval."
                )
            if record.get("verification_authority") in (
                "MACHINE_CHECKED",
                "INDEPENDENTLY_CHECKED",
                "HUMAN_ACCEPTED",
                "EXTERNAL_REVIEWED",
            ):
                raise PermissionError(
                    f"Authority violation (RES-303): agent channel cannot self-assign verification_authority='{record.get('verification_authority')}'."
                )
        elif kind == "evidence":
            is_runner_receipt = (
                record.get("evidence_class") == "run_receipt"
                and record.get("verification_method") == "resovo_receipt_runner"
            )
            if record.get("verification_status") == "PASS" and not is_runner_receipt:
                raise PermissionError(
                    "Authority violation (RES-303): agent channel cannot self-stamp Evidence as PASS. "
                    "Use `resovo receipt run` or record UNCHECKED candidate evidence."
                )
        elif kind == "link":
            if (
                record.get("relation") == "verified_against"
                and record.get("confidence", "registered_deterministic") == "registered_deterministic"
            ):
                raise PermissionError(
                    "Authority violation (RES-303): agent channel cannot self-assert deterministic "
                    "'verified_against' links; use `resovo receipt run --claim ...` or confidence='inferred_semantic'."
                )
        elif kind == "judgment":
            if (
                record.get("actor_type") == "HUMAN_SIGNED"
                and record.get("outcome") != "PENDING_HUMAN_APPROVAL"
                and not record.get("_human_receipt_verified")
            ):
                raise PermissionError(
                    "Authority violation (RES-303): agent channel cannot commit HUMAN_SIGNED judgments directly. "
                    "Queue outcome='PENDING_HUMAN_APPROVAL' and confirm via `resovo signoff` / `resovo approve`."
                )

    def put_primitive(
        self, kind: str, record: Dict[str, Any], *, caller_channel: str = "kernel_api"
    ) -> Dict[str, Any]:
        if kind not in self.PRIMITIVE_FILES:
            raise ValueError(f"Unknown primitive kind: {kind}")
        if not isinstance(record, dict) or not record.get("project_id"):
            raise ValueError(f"Primitive '{kind}' must be a dict containing 'project_id'.")
        record = dict(record)
        record.pop("_human_receipt_verified", None)
        if (
            kind == "judgment"
            and record.get("actor_type") == "HUMAN_SIGNED"
            and record.get("outcome") != "PENDING_HUMAN_APPROVAL"
            and record.get("decision_type") != "constitution_amendment"
        ):
            from .human_auth import receipt_signing_bytes, verify_human_approval_receipt
            import hashlib

            receipt = record.get("approval_receipt")
            if not isinstance(receipt, dict):
                raise PermissionError("HUMAN_SIGNED judgment requires a verified human approval receipt")
            info = verify_human_approval_receipt(
                receipt,
                project_id=record["project_id"],
                target_versions=record.get("target_versions") or {},
                artifact_hashes=record.get("artifact_hashes") or [],
                issue_scope=record.get("issue_scope") or [],
                decision_type=record.get("decision_type") or "",
                actor_name=record.get("actor_name") or "",
                human_contribution_level=record.get("human_contribution_level") or "",
            )
            record["approval_receipt_sha256"] = hashlib.sha256(receipt_signing_bytes(receipt)).hexdigest()
            record["human_signer_id"] = info["signer_id"]
            record["confirmation_channel"] = "verified_human_receipt"
            record["_human_receipt_verified"] = True
        self._enforce_write_authority(kind, record, caller_channel)
        project_id = record["project_id"]
        pdir = self.project_dir(project_id)
        if not pdir.is_dir():
            raise KeyError(f"Project not initialized: {project_id}")
        from .claim_trust import (
            SUPPORT_LINK_RELATIONS,
            ClaimTransitionError,
            evaluate_store_claim,
            record_statement_digest,
        )

        record = dict(record)
        if kind == "claim":
            record["verification_authority"] = "PROPOSED"
        with file_lock(self.home / ".resovo.lock"):
            prev = self.get_latest_map(project_id, kind).get(record.get("id", ""))
            validated = validate_primitive_record(kind, record, prev=prev)
            if kind == "link" and validated.get("relation") in SUPPORT_LINK_RELATIONS:
                claim_row = self.get_latest_map(project_id, "claim").get(validated["source_id"])
                if claim_row is not None:
                    validated["claim_digest"] = record_statement_digest(claim_row)
            if kind == "claim" and validated.get("status") in ("SUPPORTED", "VERIFIED"):
                if validated.get("lifecycle_scope", "active") != "active":
                    raise ClaimTransitionError(
                        f"Claim {validated['id']} cannot be {validated['status']} while lifecycle_scope={validated.get('lifecycle_scope')}."
                    )
                verdict = evaluate_store_claim(self, project_id, validated)
                need_key = "can_verified" if validated["status"] == "VERIFIED" else "can_supported"
                if not verdict[need_key]:
                    raise ClaimTransitionError(
                        f"Claim {validated['id']} cannot transition to {validated['status']}: "
                        + "; ".join(verdict["reasons"])
                    )
                validated["verification_authority"] = verdict["derived_authority"]
            validated.pop("_human_receipt_verified", None)
            _append_jsonl(pdir / self.PRIMITIVE_FILES[kind], validated)
            self._index_record(kind, validated)
            self._append_event(
                project_id,
                f"{kind}_recorded",
                {"id": validated["id"], "version": validated["version"], "channel": caller_channel},
            )
        return validated

    def _index_record(self, kind: str, record: Dict[str, Any]) -> None:
        self._init_db()
        project_id = record["project_id"]
        rec_id = record["id"]
        status = str(
            record.get("status")
            or record.get("verification_status")
            or record.get("outcome")
            or ""
        )
        version = int(record.get("version", 1))
        recorded_at = str(
            record.get("recorded_at") or record.get("updated_at") or utc_now_iso()
        )
        payload = json.dumps(record, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO nodes(project_id, kind, id, status, version, recorded_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (project_id, kind, rec_id, status, version, recorded_at, payload),
            )
            if kind == "link":
                conn.execute(
                    """
                    INSERT OR REPLACE INTO links(project_id, id, source_id, target_id, relation, confidence, version, payload_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        project_id,
                        rec_id,
                        record["source_id"],
                        record["target_id"],
                        record["relation"],
                        record.get("confidence", "registered_deterministic"),
                        version,
                        payload,
                    ),
                )

    def transition_claim_status(
        self,
        project_id: str,
        claim_id: str,
        target_status: str,
        *,
        note: str = "",
    ) -> Dict[str, Any]:
        """Promote or demote a claim through the unified evidence-backed validator."""
        current = self.get_primitive(project_id, "claim", claim_id)
        if current is None:
            raise KeyError(f"Unknown claim: {claim_id}")
        updated = dict(current, status=target_status)
        if note:
            updated["occurred_at"] = utc_now_iso()
        return self.put_primitive("claim", updated, caller_channel="kernel_transition")

    def get_latest_map(self, project_id: str, kind: str) -> Dict[str, Dict[str, Any]]:
        """Return latest state per ID by replaying append-only JSONL."""
        if kind not in self.PRIMITIVE_FILES:
            raise ValueError(f"Unknown primitive kind: {kind}")
        rows = _read_jsonl(self.project_dir(project_id) / self.PRIMITIVE_FILES[kind])
        latest: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            latest[row["id"]] = row
        return latest

    def list_primitives(self, project_id: str, kind: str) -> List[Dict[str, Any]]:
        return list(self.get_latest_map(project_id, kind).values())

    def get_primitive(self, project_id: str, kind: str, rec_id: str) -> Optional[Dict[str, Any]]:
        return self.get_latest_map(project_id, kind).get(rec_id)

    def get_history(self, project_id: str, kind: str, rec_id: Optional[str] = None) -> List[Dict[str, Any]]:
        rows = _read_jsonl(self.project_dir(project_id) / self.PRIMITIVE_FILES[kind])
        if rec_id is None:
            return rows
        return [r for r in rows if r.get("id") == rec_id]

    def rebuild_index(self) -> Dict[str, int]:
        """Rebuild SQLite index from JSONL/YAML ground truth (verifies rebuildability)."""
        if self.db_path.exists():
            self.db_path.unlink()
        self._init_db()
        counts: Dict[str, int] = {"projects": 0, "nodes": 0, "links": 0}
        for meta in self.list_projects():
            pid = meta["project_id"]
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO projects(project_id, title, workspace_root, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        pid,
                        meta["title"],
                        meta["workspace_root"],
                        meta["created_at"],
                        meta["updated_at"],
                    ),
                )
            counts["projects"] += 1
            for kind in self.PRIMITIVE_FILES:
                latest = self.get_latest_map(pid, kind)
                for rec in latest.values():
                    self._index_record(kind, rec)
                    counts["nodes"] += 1
                    if kind == "link":
                        counts["links"] += 1
        return counts


    def _append_event(self, project_id: str, event_type: str, detail: Dict[str, Any]) -> None:
        _append_jsonl(
            self.project_dir(project_id) / "events.jsonl",
            {
                "at": utc_now_iso(),
                "project_id": project_id,
                "event": event_type,
                "detail": detail,
            },
        )

    def read_events(self, project_id: str) -> List[Dict[str, Any]]:
        return _read_jsonl(self.project_dir(project_id) / "events.jsonl")
