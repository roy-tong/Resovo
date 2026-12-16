"""Execution Receipt Runner (L2 Execution Integrity).

Wraps real command execution (scripts, replications, symbolic checks, test
suites) and records an ``Evidence(evidence_class='run_receipt')`` containing
the exact command, Python/OS runtime summary, input/output artifact hashes,
stdout/stderr digests, exit code, and explicit trust boundary limitations.

Trust boundary (V3.0 §6.4):
A RunReceipt provides tamper-detectable L2 execution evidence within its
declared capture boundary; it does NOT by itself prove real-world external
validity or absence of pre-capture data bias.
"""
from __future__ import annotations

import hashlib
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .capability_log import log_capability, log_cost_event
from .schemas import Evidence, Link, make_id
from .store import ResearchStore, sha256_file


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def run_receipt(
    store: ResearchStore,
    project_id: str,
    command: List[str],
    *,
    cwd: Optional[Path] = None,
    timeout_sec: int = 300,
    input_files: Optional[List[Path]] = None,
    output_files: Optional[List[Path]] = None,
    claim_ids: Optional[List[str]] = None,
    summary: str = "",
    episode_id: str = "",
    scope: str = "reproducibility",
    implementation_independence: str = "same_codebase",
    data_independence: str = "declared_inputs",
) -> Dict[str, Any]:
    """Execute ``command`` and persist a deterministic L2 RunReceipt Evidence node."""
    meta = store.get_project(project_id)
    run_cwd = (cwd or Path(meta["workspace_root"])).resolve()

    input_digests: Dict[str, str] = {}
    for f in input_files or []:
        p = f.resolve()
        if p.is_file():
            input_digests[p.name], _ = sha256_file(p)

    t0 = time.monotonic()
    timed_out = False
    try:
        proc = subprocess.run(
            command,
            cwd=str(run_cwd),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        returncode = proc.returncode
        stdout = proc.stdout
        stderr = proc.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        returncode = -1
        stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        stderr = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
    duration_ms = int((time.monotonic() - t0) * 1000)

    output_digests: Dict[str, str] = {}
    for f in output_files or []:
        p = f.resolve()
        if p.is_file():
            output_digests[p.name], _ = sha256_file(p)

    # Persist stdout/stderr log inside project releases/receipts/
    ev_id = make_id("RCPT")
    receipts_dir = store.project_dir(project_id) / "receipts"
    receipts_dir.mkdir(parents=True, exist_ok=True)
    log_file = receipts_dir / f"{ev_id}.log"
    log_body = (
        f"$ {' '.join(command)}\n"
        f"exit_code={returncode} duration_ms={duration_ms} timed_out={timed_out}\n"
        f"--- STDOUT ---\n{stdout}\n--- STDERR ---\n{stderr}\n"
    )
    log_file.write_text(log_body, encoding="utf-8")

    ver_status = "PASS" if (returncode == 0 and not timed_out) else "FAIL"
    ev = Evidence(
        id=ev_id,
        project_id=project_id,
        evidence_class="run_receipt",
        summary=summary or f"Executed: {' '.join(command[:4])}",
        artifact_refs=list(input_digests.keys()) + list(output_digests.keys()),
        verification_method="resovo_receipt_runner",
        verification_status=ver_status,
        verification_scope=scope,
        independence={
            "implementation": implementation_independence,
            "data_source": data_independence,
            "reviewer": "machine_runner",
        },
        limitations=[
            "L2 execution receipt within declared capture boundary only; does not establish external real-world validity."
        ],
        capture_status="CAPTURED",
        metadata={
            "command": command,
            "exit_code": returncode,
            "timed_out": timed_out,
            "duration_ms": duration_ms,
            "python_version": platform.python_version(),
            "platform": platform.system(),
            "stdout_sha256": _sha256_text(stdout),
            "stderr_sha256": _sha256_text(stderr),
            "stdout_tail": stdout[-800:],
            "stderr_tail": stderr[-800:],
            "input_digests": input_digests,
            "output_digests": output_digests,
            "log_rel_path": f"receipts/{ev_id}.log",
        },
    )
    record = store.put_primitive("evidence", ev.to_dict())

    created_links: List[str] = []
    for cid in claim_ids or []:
        lk = Link(
            id=make_id("LNK"),
            project_id=project_id,
            source_id=cid,
            target_id=ev_id,
            relation="verified_against",
            confidence="registered_deterministic",
            note="Linked automatically by resovo receipt runner",
        )
        store.put_primitive("link", lk.to_dict())
        created_links.append(lk.id)

    log_capability(
        store.home,
        "resovo_receipt_run",
        "ok" if ver_status == "PASS" else "failed",
        duration_ms=duration_ms,
        detail=f"{project_id}:{ev_id} exit={returncode}",
    )
    log_cost_event(
        store.home,
        project_id,
        "experiment",
        episode_id=episode_id,
        activity=" ".join(command[:3]),
        note=f"exit={returncode}, duration_ms={duration_ms}",
    )
    return {
        "receipt": record,
        "links": created_links,
        "exit_code": returncode,
        "duration_ms": duration_ms,
        "verification_status": ver_status,
        "stdout_tail": stdout[-400:],
        "stderr_tail": stderr[-400:],
    }
