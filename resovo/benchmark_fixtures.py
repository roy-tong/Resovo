"""Benchmark fixture builder that seeds VERIFIED claims via real run receipts.

Benchmarks and regression tests for graph/gate mechanics still need established
claims, but none may write status='VERIFIED' directly. This helper records a
PROPOSED claim, runs a real local receipt command over a private input file, and
lets the standard claim-trust transition promote it from evidence and links.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, Optional

from .receipt import run_receipt
from .schemas import Claim


def seed_verified_claim(
    store: Any,
    claim_kwargs: Dict[str, Any],
    *,
    caller_channel: str = "kernel_api",
    statement_override: Optional[str] = None,
    target_status: str = "VERIFIED",
) -> Dict[str, Any]:
    data = dict(claim_kwargs)
    data.pop("status", None)
    if statement_override is not None:
        data["statement"] = statement_override
    data.setdefault("scope", "benchmark fixture declared scope")
    data.setdefault("limitations", ["Synthetic benchmark fixture; not external empirical evidence."])
    cid = str(data["id"])
    pid = str(data["project_id"])
    store.put_primitive("claim", Claim(status="PROPOSED", **data).to_dict(), caller_channel=caller_channel)
    ws = Path(store.get_project(pid)["workspace_root"]) / ".benchmark-fixtures"
    ws.mkdir(parents=True, exist_ok=True)
    inp = ws / (cid.replace("/", "_") + ".input.txt")
    inp.write_text("fixture-input:%s:%s\n" % (pid, cid), encoding="utf-8")
    res = run_receipt(
        store,
        pid,
        [sys.executable, "-c", "print('benchmark-fixture-ok')"],
        input_files=[inp],
        claim_ids=[cid],
        summary="Benchmark fixture execution receipt for %s" % cid,
        implementation_independence=(
            "benchmark_independent_runner" if target_status == "VERIFIED" else "same_codebase"
        ),
        scope="benchmark_fixture",
    )
    current = store.get_primitive(pid, "claim", cid)
    if current is None or current.get("status") != target_status:
        raise RuntimeError("Benchmark fixture receipt did not reach %s for claim %s: %s" % (target_status, cid, res.get("verification_status")))
    return current
