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
from .schemas import (
    Artifact,
    Claim,
    Constitution,
    Evidence,
    Issue,
    Judgment,
    Link,
    ResearchEpisode,
    make_id,
    validate_primitive_record,
)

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


class ResearchStore:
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
        self._enforce_write_authority(kind, record, caller_channel)
        project_id = record["project_id"]
        pdir = self.project_dir(project_id)
        if not pdir.is_dir():
            raise KeyError(f"Project not initialized: {project_id}")
        with file_lock(self.home / ".resovo.lock"):
            prev = self.get_latest_map(project_id, kind).get(record.get("id", ""))
            validated = validate_primitive_record(kind, record, prev=prev)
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

    def _validate_issue_receipts(
        self,
        project_id: str,
        issue: Dict[str, Any],
        receipt_ids: List[str],
        *,
        require_scientific_resolution: bool = True,
    ) -> Tuple[List[str], List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Validate evidence/judgment validity, relevance, and independence (RES-103/104)."""
        existing_evidence = self.get_latest_map(project_id, "evidence")
        existing_judgments = self.get_latest_map(project_id, "judgment")
        links = self.list_primitives(project_id, "link")

        matched_ev: List[Dict[str, Any]] = []
        matched_jdg: List[Dict[str, Any]] = []
        valid_ids: List[str] = []

        for rid in receipt_ids:
            if rid in existing_evidence:
                ev = existing_evidence[rid]
                if ev.get("verification_status") != "PASS":
                    raise ValueError(
                        f"Evidence {rid} has verification_status='{ev.get('verification_status')}' "
                        "and cannot satisfy issue resolution (must be PASS)."
                    )
                if ev.get("lifecycle_scope", "active") in ("rejected_history", "superseded"):
                    raise ValueError(
                        f"Evidence {rid} has lifecycle_scope='{ev.get('lifecycle_scope')}' "
                        "and cannot satisfy issue resolution."
                    )
                matched_ev.append(ev)
                valid_ids.append(rid)
            elif rid in existing_judgments:
                jdg = existing_judgments[rid]
                if jdg.get("outcome") in ("PENDING_HUMAN_APPROVAL", "REJECTED"):
                    raise ValueError(
                        f"Judgment {rid} has outcome='{jdg.get('outcome')}' and cannot resolve an issue."
                    )
                if jdg.get("actor_type") == "HUMAN_SIGNED" and jdg.get("confirmation_channel") == "mcp_agent":
                    raise PermissionError(f"Judgment {rid} has invalid mcp_agent HUMAN_SIGNED channel.")
                matched_jdg.append(jdg)
                valid_ids.append(rid)
            else:
                raise ValueError(f"Unknown receipt/judgment ID: {rid}")

        severity = issue["severity"]
        if severity in ("critical", "major") and not valid_ids:
            raise ValueError(
                f"Cannot resolve {severity} issue {issue['id']} without at least one "
                "valid PASS Evidence or approved Judgment receipt ID."
            )

        if not require_scientific_resolution or severity not in ("critical", "major"):
            return valid_ids, matched_ev, matched_jdg

        # Relevance check: receipt/judgment must deterministically relate to affected_ids or issue_id
        issue_id = issue["id"]
        affected = set(issue.get("affected_ids", []))
        target_anchor_ids = affected | {issue_id}

        # Build undirected link map ONLY for substantive deterministic relations (RES-202: exclude related_to & inferred_semantic!)
        substantive_rels = {"depends_on", "computed_from", "verified_against", "supported_by", "contradicted_by"}
        linked_neighbors: Dict[str, set[str]] = {}
        for lk in links:
            if lk.get("relation") not in substantive_rels:
                continue
            if lk.get("confidence", "registered_deterministic") != "registered_deterministic":
                continue
            s, t = lk["source_id"], lk["target_id"]
            linked_neighbors.setdefault(s, set()).add(t)
            linked_neighbors.setdefault(t, set()).add(s)

        relevant_found = False
        for ev in matched_ev:
            eid = ev["id"]
            ev_meta = ev.get("metadata", {}) or {}
            ev_refs = (
                set(ev.get("artifact_refs", []))
                | set(ev_meta.get("issue_ids", []))
                | set(ev_meta.get("claim_ids", []))
                | linked_neighbors.get(eid, set())
            )
            if ev_refs & target_anchor_ids:
                relevant_found = True
                break
        if not relevant_found:
            for jdg in matched_jdg:
                j_refs = (
                    set(jdg.get("target_ids", []))
                    | set(jdg.get("issue_scope", []))
                    | linked_neighbors.get(jdg["id"], set())
                )
                if j_refs & target_anchor_ids:
                    relevant_found = True
                    break

        if not relevant_found:
            raise ValueError(
                f"Unrelated evidence/judgment {valid_ids} for {severity} issue {issue_id}: "
                f"none of the supplied receipts are linked to affected_ids={sorted(affected)} or '{issue_id}'. "
                "Link evidence to the target claim/issue first, or record EXECUTION_COMPLETED stage."
            )

        # Independence, verification authority & non-vacuity check for critical issues (RES-201 / RES-202)
        if severity == "critical":
            has_human_or_ext = any(
                j.get("actor_type") in ("HUMAN_SIGNED", "EXTERNAL_REVIEWED") for j in matched_jdg
            )
            has_verified_non_receipt_ev = False
            for ev in matched_ev:
                if ev.get("evidence_class") == "run_receipt":
                    continue
                auth = ev.get("verification_authority", "")
                reviewer = (ev.get("independence") or {}).get("reviewer", "none")
                # RES-201: Self-asserted MCP/proposed evidence without verification authority cannot close critical issues
                if auth in ("MACHINE_CHECKED", "INDEPENDENTLY_CHECKED", "HUMAN_ACCEPTED", "EXTERNAL_REVIEWED") or (
                    auth == "" and reviewer not in ("none", "unknown", "")
                ) or (
                    ev.get("evidence_class") in ("analytical_proof", "human_signoff", "external_review")
                    and auth not in ("PROPOSED",)
                    and ev.get("verification_method", "") != "mcp_self_asserted"
                ):
                    has_verified_non_receipt_ev = True
                    break

            has_grounded_or_independent_receipt = False
            for ev in matched_ev:
                if ev.get("evidence_class") != "run_receipt":
                    continue
                ind = ev.get("independence", {}) or {}
                meta = ev.get("metadata", {}) or {}
                has_inputs = bool(meta.get("input_digests")) or bool(meta.get("input_artifact_ids"))
                has_missing = bool(meta.get("missing_inputs")) or bool(meta.get("missing_outputs"))
                is_independent = (
                    ind.get("implementation") not in ("same_codebase", "unknown", "")
                    or ind.get("reviewer") not in ("machine_runner", "none", "")
                )
                if (has_inputs or is_independent) and not has_missing:
                    has_grounded_or_independent_receipt = True
                    break

            if not (has_human_or_ext or has_verified_non_receipt_ev or has_grounded_or_independent_receipt):
                raise ValueError(
                    f"Critical issue {issue_id} cannot be marked SCIENTIFIC_ISSUE_RESOLVED solely by "
                    "self-asserted or ungrounded same-codebase evidence without verified authority, "
                    "declared input artifacts, or independent/human verification. Record stage='EXECUTION_COMPLETED' "
                    "instead, or supply grounded inputs / independent verification / HUMAN_SIGNED judgment."
                )

        return valid_ids, matched_ev, matched_jdg

    def advance_issue_stage(
        self,
        project_id: str,
        issue_id: str,
        *,
        stage: str,
        receipt_ids: List[str],
        actor: str,
        actor_type: str = "MACHINE_VERIFIED",
        note: str = "",
    ) -> Dict[str, Any]:
        """Advance an Issue through 3-tier resolution stages without premature closure (RES-103).

        Stages:
        - ``EXECUTION_COMPLETED``: command executed (PASS receipt exists), issue stays OPEN/REOPENED.
        - ``EVIDENCE_ACCEPTED``: valid PASS evidence is linked to target claim/issue, issue stays OPEN/REOPENED.
        - ``SCIENTIFIC_ISSUE_RESOLVED``: delegates to ``close_issue()`` and sets status=RESOLVED.
        """
        if stage == "SCIENTIFIC_ISSUE_RESOLVED":
            return self.close_issue(
                project_id,
                issue_id,
                receipt_ids=receipt_ids,
                closed_by=actor,
                actor_type=actor_type,
                note=note,
            )
        if stage not in ("EXECUTION_COMPLETED", "EVIDENCE_ACCEPTED"):
            raise ValueError(
                f"Invalid intermediate stage '{stage}'. Use EXECUTION_COMPLETED, EVIDENCE_ACCEPTED, or SCIENTIFIC_ISSUE_RESOLVED."
            )
        issue = self.get_primitive(project_id, "issue", issue_id)
        if issue is None:
            raise KeyError(f"Unknown issue: {issue_id}")
        valid_receipts, _, _ = self._validate_issue_receipts(
            project_id,
            issue,
            receipt_ids,
            require_scientific_resolution=(stage == "EVIDENCE_ACCEPTED"),
        )
        updated = dict(issue)
        updated["closure_receipt_ids"] = list(
            dict.fromkeys(list(issue.get("closure_receipt_ids", [])) + valid_receipts)
        )
        updated["resolution_stage"] = stage
        updated["updated_at"] = utc_now_iso()
        if note:
            updated["description"] = (updated.get("description", "") + f"\n[{stage}] {note}").strip()
        saved = self.put_primitive("issue", updated)
        self._append_event(
            project_id,
            "issue_stage_advanced",
            {"issue_id": issue_id, "stage": stage, "receipt_ids": valid_receipts, "actor": actor},
        )
        return saved

    def close_issue(
        self,
        project_id: str,
        issue_id: str,
        *,
        receipt_ids: List[str],
        closed_by: str,
        actor_type: str = "MACHINE_VERIFIED",
        note: str = "",
        satisfied_criteria: Optional[List[str]] = None,
        criteria_evidence_map: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Resolve an Issue (SCIENTIFIC_ISSUE_RESOLVED) with strict validity, relevance, criteria & independence checks."""
        issue = self.get_primitive(project_id, "issue", issue_id)
        if issue is None:
            raise KeyError(f"Unknown issue: {issue_id}")
        valid_receipts, _, _ = self._validate_issue_receipts(
            project_id,
            issue,
            receipt_ids,
            require_scientific_resolution=True,
        )

        # RES-202 & RES-304: Item-by-item closure_criteria evidence binding (no bare self-declared strings on critical/major)
        declared_criteria = [c for c in issue.get("closure_criteria", []) if str(c).strip()]
        cem = dict(criteria_evidence_map or {})
        sat = list(satisfied_criteria or [])
        severity = issue.get("severity", "major")
        if declared_criteria:
            for crit, ev_id in cem.items():
                if ev_id not in valid_receipts:
                    raise ValueError(
                        f"criteria_evidence_map maps '{crit}' to '{ev_id}' which is not in validated receipt_ids={valid_receipts}."
                    )
                if crit not in sat:
                    sat.append(crit)
            if severity in ("critical", "major"):
                unbound_criteria = [c for c in declared_criteria if c not in cem]
                if unbound_criteria:
                    raise ValueError(
                        f"Cannot resolve {severity} issue {issue_id}: closure_criteria={unbound_criteria} "
                        "lack explicit evidence binding in criteria_evidence_map (RES-304). "
                        "Self-declared satisfied_criteria strings alone cannot close critical/major issues."
                    )
            missing_criteria = [c for c in declared_criteria if c not in sat]
            if missing_criteria:
                raise ValueError(
                    f"Cannot resolve issue {issue_id}: unmet closure_criteria={missing_criteria}. "
                    "Account for every criterion via criteria_evidence_map."
                )

        updated = dict(issue)
        updated["closure_receipt_ids"] = list(
            dict.fromkeys(list(issue.get("closure_receipt_ids", [])) + valid_receipts)
        )
        updated["satisfied_criteria"] = list(dict.fromkeys(list(issue.get("satisfied_criteria", [])) + sat))
        merged_cem = dict(issue.get("criteria_evidence_map", {}))
        merged_cem.update(cem)
        updated["criteria_evidence_map"] = merged_cem
        updated["status"] = "RESOLVED"
        updated["resolution_stage"] = "SCIENTIFIC_ISSUE_RESOLVED"
        updated["updated_at"] = utc_now_iso()
        if note:
            updated["description"] = (updated.get("description", "") + f"\n[Resolution] {note}").strip()
        saved = self.put_primitive("issue", updated)
        self._append_event(
            project_id,
            "issue_resolved",
            {
                "issue_id": issue_id,
                "receipt_ids": valid_receipts,
                "satisfied_criteria": updated["satisfied_criteria"],
                "closed_by": closed_by,
                "actor_type": actor_type,
                "resolution_stage": "SCIENTIFIC_ISSUE_RESOLVED",
            },
        )
        return saved

    def propose_human_judgment(
        self,
        project_id: str,
        *,
        proposed_by: str,
        decision_type: str,
        summary: str,
        rationale: str = "",
        target_ids: Optional[List[str]] = None,
        issue_scope: Optional[List[str]] = None,
        human_contribution_level: str = "N/A",
        confirmation_channel: str = "mcp_agent",
    ) -> Dict[str, Any]:
        """Create a PENDING_HUMAN_APPROVAL proposal (safe for Agent/MCP submission; RES-105)."""
        j = Judgment(
            id=make_id("JDG"),
            project_id=project_id,
            actor_type="AI_PROPOSED",
            actor_name=proposed_by,
            decision_type=decision_type,
            summary=summary,
            rationale=rationale,
            target_ids=list(target_ids or []),
            issue_scope=list(issue_scope or []),
            outcome="PENDING_HUMAN_APPROVAL",
            human_contribution_level=human_contribution_level,
            confirmation_channel=confirmation_channel,
        )
        saved = self.put_primitive("judgment", j.to_dict(), caller_channel="trusted_kernel")
        self._append_event(
            project_id,
            "human_judgment_proposed",
            {"judgment_id": saved["id"], "decision_type": decision_type, "proposed_by": proposed_by},
        )
        return saved

    def record_human_signoff(
        self,
        project_id: str,
        *,
        actor_name: str,
        summary: str,
        decision_type: str = "signoff",
        rationale: str = "",
        manuscript_ids: Optional[List[str]] = None,
        claim_ids: Optional[List[str]] = None,
        issue_scope: Optional[List[str]] = None,
        human_contribution_level: str = "H4",
        confirmation_channel: str = "human_signoff_entry",
    ) -> Dict[str, Any]:
        """Independent human signoff bound to exact manuscript SHA-256 & claim versions (RES-105/106)."""
        if confirmation_channel not in ("cli_interactive", "cli_confirmed", "human_signoff_entry"):
            raise PermissionError(
                f"Human signoff requires an independent confirmation channel, got '{confirmation_channel}'."
            )
        if not actor_name.strip():
            raise ValueError("Human signoff requires a non-empty actor_name.")

        artifacts = self.get_latest_map(project_id, "artifact")
        claims = self.get_latest_map(project_id, "claim")
        issues = self.get_latest_map(project_id, "issue")

        if manuscript_ids is not None:
            selected_ms = []
            for aid in manuscript_ids:
                if aid not in artifacts:
                    raise KeyError(f"Unknown artifact ID for signoff: {aid}")
                selected_ms.append(artifacts[aid])
        else:
            selected_ms = [
                a
                for a in artifacts.values()
                if a.get("role") == "manuscript" and a.get("lifecycle_scope", "active") == "active"
            ]

        artifact_hashes: List[str] = []
        target_versions: Dict[str, Any] = {}
        target_ids: List[str] = []

        for art in sorted(selected_ms, key=lambda x: x["id"]):
            artifact_hashes.append(art["sha256"])
            target_ids.append(art["sha256"])
            target_versions[art["id"]] = {
                "version": int(art.get("version", 1)),
                "sha256": art["sha256"],
                "rel_path": art.get("rel_path", ""),
            }

        selected_claim_ids = (
            list(claim_ids)
            if claim_ids is not None
            else sorted(
                cid
                for cid, c in claims.items()
                if c.get("lifecycle_scope", "active") == "active"
            )
        )
        for cid in selected_claim_ids:
            if cid not in claims:
                raise KeyError(f"Unknown claim ID for signoff: {cid}")
            target_ids.append(cid)
            target_versions[cid] = int(claims[cid].get("version", 1))

        resolved_issue_scope = (
            list(issue_scope)
            if issue_scope is not None
            else sorted(iid for iid, iss in issues.items() if iss.get("status") in ("OPEN", "REOPENED", "RESOLVED"))
        )

        receipt_payload = json.dumps(
            {
                "project_id": project_id,
                "actor_name": actor_name.strip(),
                "decision_type": decision_type,
                "artifact_hashes": sorted(set(artifact_hashes)),
                "target_versions": target_versions,
                "issue_scope": resolved_issue_scope,
                "confirmation_channel": confirmation_channel,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        approval_receipt_sha256 = hashlib.sha256(receipt_payload.encode("utf-8")).hexdigest()

        j = Judgment(
            id=make_id("JDG"),
            project_id=project_id,
            actor_type="HUMAN_SIGNED",
            actor_name=actor_name.strip(),
            decision_type=decision_type,
            summary=summary,
            rationale=rationale,
            target_ids=list(dict.fromkeys(target_ids)),
            target_versions=target_versions,
            artifact_hashes=list(dict.fromkeys(artifact_hashes)),
            issue_scope=resolved_issue_scope,
            approval_receipt_sha256=approval_receipt_sha256,
            outcome="APPROVED",
            human_contribution_level=human_contribution_level,
            confirmation_channel=confirmation_channel,
        )
        saved = self.put_primitive("judgment", j.to_dict(), caller_channel="trusted_kernel")
        self._append_event(
            project_id,
            "human_signoff_recorded",
            {
                "judgment_id": saved["id"],
                "actor_name": saved["actor_name"],
                "confirmation_channel": confirmation_channel,
                "artifact_hashes": saved["artifact_hashes"],
            },
        )
        return saved

    def approve_pending_judgment(
        self,
        project_id: str,
        proposal_id: str,
        *,
        actor_name: str,
        rationale: str = "",
        human_contribution_level: str = "H3",
        confirmation_channel: str = "cli_confirmed",
    ) -> Dict[str, Any]:
        """Convert a PENDING_HUMAN_APPROVAL proposal into a version-bound HUMAN_SIGNED judgment."""
        prop = self.get_primitive(project_id, "judgment", proposal_id)
        if prop is None:
            raise KeyError(f"Unknown judgment proposal: {proposal_id}")
        if prop.get("outcome") != "PENDING_HUMAN_APPROVAL":
            raise ValueError(
                f"Judgment {proposal_id} is '{prop.get('outcome')}', not PENDING_HUMAN_APPROVAL."
            )
        claims = self.get_latest_map(project_id, "claim")
        claim_targets = [tid for tid in prop.get("target_ids", []) if tid in claims]
        return self.record_human_signoff(
            project_id,
            actor_name=actor_name,
            summary=prop["summary"],
            decision_type=prop["decision_type"],
            rationale=rationale or prop.get("rationale", ""),
            claim_ids=claim_targets if claim_targets else None,
            issue_scope=prop.get("issue_scope") or None,
            human_contribution_level=(
                human_contribution_level
                if human_contribution_level != "N/A"
                else prop.get("human_contribution_level", "H3")
            ),
            confirmation_channel=confirmation_channel,
        )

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
