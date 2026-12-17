"""Primary-Source Reference Extraction & Verification Ledger.

Extracts structured references (numbered `[1]`, DOI, arXiv, URLs, author-year)
from Markdown/LaTeX manuscripts and registers them into ``evidence.jsonl`` with
``evidence_class='literature_primary'`` and ``verification_status='UNCHECKED'``
until checked against primary sources.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from .capability_log import log_capability, utc_now_iso
from .pdf_text import extract_text_from_file
from .schemas import Evidence, make_id
from .store import ResearchStore

# Match DOIs including balanced parentheses (e.g. Elsevier `10.1016/0022-0531(79)90031-0`)
# while still stopping at Markdown link delimiters like `[ref](https://doi.org/10.1086/262063)`.
DOI_RE = re.compile(r"(10\.\d{4,9}/(?:[^\s,;()\]>\"']|\([^\s,;()\]>\"']*\))+)", re.I)
ARXIV_RE = re.compile(r"arXiv:(\d{4}\.\d{4,5}(?:v\d+)?)", re.I)
REF_HEADER_RE = re.compile(r"(?:^#{1,3}\s+References\b|^\s*References\s*$)", re.I | re.M)


def parse_references_from_text(text: str) -> List[Dict[str, str]]:
    """Parse reference entries after a `## References` heading (or DOI/arXiv lines)."""
    m = REF_HEADER_RE.search(text)
    section = text[m.end():] if m else ""
    entries: List[Dict[str, str]] = []
    if section:
        # Split on blank lines or numbered entries [1] ...
        blocks = [b.strip() for b in re.split(r"\n\s*\n", section) if b.strip()]
        for blk in blocks:
            if blk.startswith("#"):
                break
            single = " ".join(ln.strip() for ln in blk.splitlines())
            if len(single) < 15:
                continue
            doi_m = DOI_RE.search(single)
            ax_m = ARXIV_RE.search(single)
            entries.append(
                {
                    "citation": single[:320],
                    "doi": doi_m.group(1).rstrip(".") if doi_m else "",
                    "arxiv": ax_m.group(1) if ax_m else "",
                }
            )
    return entries


def extract_and_register_references(
    store: ResearchStore,
    project_id: str,
    manuscript_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Extract references from manuscript(s) and register new UNCHECKED primary-source entries."""
    meta = store.get_project(project_id)
    ws = Path(meta["workspace_root"]).resolve()

    paths: List[Path] = []
    if manuscript_path is not None:
        paths.append(manuscript_path.resolve())
    else:
        for art in store.list_primitives(project_id, "artifact"):
            if art.get("role") == "manuscript":
                fp = ws / art["rel_path"]
                if fp.is_file():
                    paths.append(fp)

    existing = store.list_primitives(project_id, "evidence")
    existing_cites = {
        e.get("source_citation", "").strip()
        for e in existing
        if e.get("evidence_class") == "literature_primary"
    }
    existing_dois = {
        (e.get("metadata") or {}).get("doi", "").lower()
        for e in existing
        if e.get("evidence_class") == "literature_primary" and (e.get("metadata") or {}).get("doi")
    }
    existing_arxivs = {
        (e.get("metadata") or {}).get("arxiv", "").lower()
        for e in existing
        if e.get("evidence_class") == "literature_primary" and (e.get("metadata") or {}).get("arxiv")
    }
    existing_norm = {
        re.sub(r"[^a-z0-9]+", "", c.lower())[:80]
        for c in existing_cites
        if c
    }

    added: List[str] = []
    skipped = 0
    extraction_notes: List[Dict[str, str]] = []
    for fp in paths:
        text, extractor = extract_text_from_file(fp)
        extraction_notes.append({"file": fp.name, "extractor": extractor})
        if not text:
            continue
        parsed = parse_references_from_text(text)
        # Fallback for PDF/plain text where blank lines may collapse between numbered [1] entries
        if not parsed and REF_HEADER_RE.search(text):
            sec = text[REF_HEADER_RE.search(text).end():]  # type: ignore[union-attr]
            for line in sec.splitlines():
                s = line.strip()
                if len(s) >= 15 and (s.startswith("[") or DOI_RE.search(s) or ARXIV_RE.search(s)):
                    doi_m = DOI_RE.search(s)
                    ax_m = ARXIV_RE.search(s)
                    parsed.append(
                        {
                            "citation": s[:320],
                            "doi": doi_m.group(1).rstrip(".") if doi_m else "",
                            "arxiv": ax_m.group(1) if ax_m else "",
                        }
                    )
        for item in parsed:
            cite = item["citation"].strip()
            doi_l = item["doi"].lower()
            ax_l = item["arxiv"].lower()
            norm_k = re.sub(r"[^a-z0-9]+", "", cite.lower())[:80]
            if (
                cite in existing_cites
                or (doi_l and doi_l in existing_dois)
                or (ax_l and ax_l in existing_arxivs)
                or (norm_k and norm_k in existing_norm)
            ):
                skipped += 1
                continue
            ev = Evidence(
                id=make_id("REF"),
                project_id=project_id,
                evidence_class="literature_primary",
                summary=f"Extracted from {fp.name}; primary text not yet verified.",
                verification_method="pending_primary_source_check",
                verification_status="UNCHECKED",
                verification_scope="citation_existence_and_claim_support",
                source_citation=cite,
                metadata={"doi": item["doi"], "arxiv": item["arxiv"], "source_file": fp.name},
                limitations=["Extracted mechanically from manuscript; requires primary PDF/DOI verification."],
            )
            store.put_primitive("evidence", ev.to_dict())
            existing_cites.add(cite)
            if doi_l:
                existing_dois.add(doi_l)
            if ax_l:
                existing_arxivs.add(ax_l)
            if norm_k:
                existing_norm.add(norm_k)
            added.append(ev.id)

    log_capability(
        store.home,
        "resovo_extract_references",
        "ok",
        detail=f"{project_id}: added={len(added)}, skipped={skipped}",
    )
    return {
        "project_id": project_id,
        "added_count": len(added),
        "skipped_existing": skipped,
        "added_ids": added,
        "extractors": extraction_notes,
    }


def verify_reference_primary(
    store: ResearchStore,
    project_id: str,
    evidence_id: str,
    *,
    status: str,
    reviewer: str,
    note: str = "",
    method: str = "primary_pdf_inspection",
) -> Dict[str, Any]:
    """Update a registered literature_primary Evidence node after primary verification."""
    ev = store.get_primitive(project_id, "evidence", evidence_id)
    if ev is None:
        raise KeyError(f"Unknown reference evidence: {evidence_id}")
    if ev.get("evidence_class") != "literature_primary":
        raise ValueError(f"{evidence_id} is not literature_primary")
    if status not in ("PASS", "FAIL", "INDETERMINATE"):
        raise ValueError("Reference verification status must be PASS, FAIL, or INDETERMINATE")

    updated = dict(ev)
    updated["verification_status"] = status
    updated["verification_method"] = method
    updated["verification_authority"] = "HUMAN_ACCEPTED" if status == "PASS" else "INDEPENDENTLY_CHECKED"
    updated["independence"] = dict(updated.get("independence", {}))
    updated["independence"]["reviewer"] = reviewer
    if note:
        updated["summary"] = note
    updated["recorded_at"] = utc_now_iso()
    return store.put_primitive("evidence", updated)


def lookup_doi_datacite(doi: str, timeout_sec: int = 8) -> Dict[str, Any]:
    """Optional stdlib-only DataCite metadata lookup (covers LIPIcs, arXiv, Zenodo DOIs)."""
    clean = doi.strip()
    url = f"https://api.datacite.org/dois/{urllib.parse.quote(clean, safe='')}"
    req = urllib.request.Request(url, headers={"User-Agent": "resovo/1.3 (OVO Lab)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        attrs = (payload.get("data") or {}).get("attributes") or {}
        titles = [t.get("title", "") for t in (attrs.get("titles") or []) if isinstance(t, dict)]
        return {
            "found": True,
            "doi": clean,
            "registry": "datacite",
            "title": titles[0] if titles else "",
            "year": attrs.get("publicationYear"),
            "type": (attrs.get("types") or {}).get("resourceTypeGeneral", ""),
            "status": "PASS",
        }
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return {
            "found": False,
            "doi": clean,
            "registry": "datacite",
            "status": "INDETERMINATE",
            "error": str(exc),
        }


def lookup_doi_crossref(doi: str, timeout_sec: int = 8, *, fallback_datacite: bool = True) -> Dict[str, Any]:
    """Optional stdlib-only Crossref (+ DataCite fallback) metadata lookup.

    Falls back to DataCite when Crossref returns HTTP 404 so valid DataCite DOIs
    (e.g. ``10.4230/LIPIcs.*``, ``10.48550/arXiv.*``) are not falsely rejected.
    """
    clean = doi.strip()
    url = f"https://api.crossref.org/works/{urllib.parse.quote(clean, safe='')}"
    req = urllib.request.Request(url, headers={"User-Agent": "resovo/1.3 (OVO Lab)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        msg = payload.get("message", {})
        titles = msg.get("title") or []
        issued = (msg.get("issued") or {}).get("date-parts") or [[]]
        year = issued[0][0] if issued and issued[0] else None
        return {
            "found": True,
            "doi": clean,
            "registry": "crossref",
            "title": titles[0] if titles else "",
            "year": year,
            "type": msg.get("type", ""),
            "status": "PASS",
        }
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and fallback_datacite:
            dc = lookup_doi_datacite(clean, timeout_sec=timeout_sec)
            if dc.get("found"):
                return dc
        return {
            "found": False,
            "doi": clean,
            "registry": "crossref",
            "status": "INDETERMINATE",
            "error": str(exc),
        }
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return {
            "found": False,
            "doi": clean,
            "registry": "crossref",
            "status": "INDETERMINATE",
            "error": str(exc),
        }
