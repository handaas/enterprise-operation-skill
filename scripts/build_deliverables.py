#!/usr/bin/env python3
"""V3 Step 2 — Compile data.json (+ optional ai_insights.json) into final V3 deliverables.

Final V3 confirmed deliverables for `enterprise-operation-skill` (all scenarios):
  1. Institutional Editable Word Report (.docx) with 2x Retina embedded charts & colored Data Insights
  2. Clean structured data.json

Retired formats (.html / .xlsx / .md / .pdf) are never emitted and any stale copies in out_dir are purged.
Automatically executes `verify_gate.py` at completion.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Mapping, Optional, Set

from common import json_dumps, print_json
from v2_visual_kit import sanitize_scope_copy
from verify_gate import verify_directory

_KEEP_EXTS: Set[str] = {".docx", ".json"}
_RETIRED_EXTS: Set[str] = {".html", ".xlsx", ".md", ".pdf", ".pptx"}


def _purge_retired_files(out_dir: pathlib.Path, *, keep_exts: Set[str] = _KEEP_EXTS, purge_stale_docx: bool = False) -> None:
    """Remove all retired deliverable formats (and optional stale .docx before fresh build) in out_dir."""
    if not out_dir.exists():
        return
    for p in list(out_dir.iterdir()):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if p.name in ("report.html", "report.md"):
            p.unlink(missing_ok=True)
        elif ext in _RETIRED_EXTS or ext not in keep_exts:
            if p.name != "data.json":
                p.unlink(missing_ok=True)
        elif purge_stale_docx and ext == ".docx":
            p.unlink(missing_ok=True)


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "企业分析")[:40]


def _merge_ai_insights(payload: Dict[str, Any], insights: Mapping[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(payload)
    if isinstance(insights, Mapping) and isinstance(insights.get("data_insights"), list) and insights.get("data_insights"):
        out["data_insights"] = list(insights["data_insights"])
        out["data_insights_source"] = "ai_override"
    ds = out.setdefault("data_source", {})
    exec_hl = insights.get("executive_highlights")
    if isinstance(exec_hl, list) and exec_hl:
        out["executive_highlights"] = [dict(c) for c in exec_hl if isinstance(c, Mapping) and c.get("body")][:4]
    if isinstance(insights.get("executive_summary"), list) and insights["executive_summary"]:
        out["executive_summary"] = [str(x) for x in insights["executive_summary"] if str(x).strip()]
    if isinstance(insights.get("insights"), list) and insights["insights"]:
        out["insights"] = [dict(x) for x in insights["insights"] if isinstance(x, Mapping)]
    if insights.get("summary"):
        out["summary"] = str(insights["summary"])
    ds["ai_insights_applied"] = True
    ds["ai_insights_at"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    return out


def _scrub_user_copy(obj: Any, *, key: str = "") -> Any:
    if key in (
        "mcp_server", "mcp_servers", "server", "server_name", "server_dir",
        "tool", "tools", "analysis_mode", "keywordType", "schema_version",
        "report_type", "domain", "kind", "path", "url",
    ):
        return obj
    if key == "products" and isinstance(obj, list):
        return [_scrub_user_copy(x) for x in obj]
    if isinstance(obj, str):
        if key in ("body", "interpretation", "evidence", "executive_summary"):
            obj = obj.replace("均具备长期规范纳税底座", "均有长期登记的纳税人资格记录")
        return sanitize_scope_copy(obj)
    if isinstance(obj, list):
        return [_scrub_user_copy(x, key=key) for x in obj]
    if isinstance(obj, dict):
        return {k: _scrub_user_copy(v, key=str(k)) for k, v in obj.items()}
    return obj


def _clean_v2_bundle(payload: Mapping[str, Any]) -> Dict[str, Any]:
    out = _scrub_user_copy(copy.deepcopy(dict(payload)))
    out["schema_version"] = "v3"
    ds = out.setdefault("data_source", {})
    ds.pop("semantic_review", None)
    enabled = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), Mapping) else {}
    ca = out.get("core_analysis") if isinstance(out.get("core_analysis"), dict) else {}
    forensics = ca.get("operation_forensics") if isinstance(ca.get("operation_forensics"), dict) else None
    deep_on = bool(
        forensics.get("deep_probe_enabled")
        if isinstance(forensics, dict) and "deep_probe_enabled" in forensics
        else enabled.get("deep_probe_enabled", True)
    )
    if not deep_on:
        out.pop("risk_dual_track", None)
        ca.pop("enterprise_profile", None)
        if isinstance(forensics, dict):
            forensics["deep_probe_enabled"] = False
            forensics["l4_cross_checks"] = []
            if isinstance(forensics.get("summary_kpis"), dict):
                forensics["summary_kpis"].pop("l4_checks", None)
            forensics["methodology"] = "融资节奏、复投机构、榜单级别、同赛道相似项目对标与负面拐点拆解。"
    for k in ("abstract", "summary"):
        if out.get(k):
            out[k] = sanitize_scope_copy(out[k])
    if isinstance(out.get("executive_summary"), list):
        out["executive_summary"] = [sanitize_scope_copy(x) for x in out["executive_summary"]]
    if isinstance(out.get("caliber"), dict) and out["caliber"].get("limit"):
        out["caliber"]["limit"] = sanitize_scope_copy(out["caliber"]["limit"])
    return out


def compile_deliverables(
    payload: Mapping[str, Any],
    output_dir: pathlib.Path,
    *,
    ai_insights: Optional[Mapping[str, Any]] = None,
    emit_pdf: bool = False,
) -> Dict[str, Any]:
    _ = emit_pdf  # Retained strictly for CLI/caller backward compatibility; PDF is retired in V3.
    _ndg_dir = str(pathlib.Path(__file__).resolve().parent)
    if _ndg_dir not in sys.path:
        sys.path.insert(0, _ndg_dir)
    from no_data_guard import abort_if_no_data as _abort_if_no_data
    _abort_if_no_data(payload, domain_slug="enterprise-operation-skill", domain_label="企业经营与融资成长")

    out_dir = pathlib.Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    _purge_retired_files(out_dir, keep_exts=_KEEP_EXTS, purge_stale_docx=True)

    bundle = _clean_v2_bundle(payload)
    if isinstance(ai_insights, Mapping) and ai_insights:
        bundle = _merge_ai_insights(bundle, ai_insights)

    from report_wording import revise_report_copy
    revise_report_copy(bundle)

    from report_evidence import enrich_report
    enrich_report(bundle, "enterprise-operation")

    from data_insights_engine import build_data_insights as _build_di
    bundle["data_insights"] = _build_di(bundle)

    import compose_report as _domain_entry
    raw_deliverables = list(_domain_entry.generate_deliverables(bundle, out_dir) or [])

    # Enforce strict V3 deliverable set: ONLY .docx + data.json
    _purge_retired_files(out_dir, keep_exts=_KEEP_EXTS, purge_stale_docx=False)
    deliverables: List[Dict[str, str]] = [
        d for d in raw_deliverables
        if str(d.get("path") or "").lower().endswith(".docx") and pathlib.Path(str(d.get("path") or "")).is_file()
    ]

    data_path = out_dir / "data.json"
    deliverables.append({"kind": "data_json", "title": "结构化分析数据包", "path": str(data_path)})
    bundle["deliverables"] = deliverables
    data_path.write_text(json_dumps(bundle, pretty=True), encoding="utf-8")

    from report_layout_flow import apply_institutional_docx_flow as _apply_docx_flow
    for _dx_p in sorted(out_dir.glob("*.docx")):
        if _dx_p.is_file() and not _dx_p.name.startswith("~$"):
            _apply_docx_flow(_dx_p, bundle)

    _purge_retired_files(out_dir, keep_exts=_KEEP_EXTS, purge_stale_docx=False)
    gate = verify_directory(out_dir)
    return {
        "ok": gate["ok"],
        "output_dir": str(out_dir),
        "ai_insights_applied": bool((bundle.get("data_source") or {}).get("ai_insights_applied")),
        "deliverables": deliverables,
        "verify_gate": gate,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="V3 Step 2: Compile data.json (+ optional ai_insights.json) into Word (.docx) + data.json.")
    parser.add_argument("--input", required=True, help="Input data.json path")
    parser.add_argument("--insights", help="Optional ai_insights.json from host AI agent")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--pdf", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    payload = json.loads(pathlib.Path(args.input).expanduser().resolve().read_text(encoding="utf-8"))
    ai_ins = json.loads(pathlib.Path(args.insights).expanduser().resolve().read_text(encoding="utf-8")) if args.insights else None
    res = compile_deliverables(payload, pathlib.Path(args.output_dir), ai_insights=ai_ins, emit_pdf=args.pdf)
    print_json(res)
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
