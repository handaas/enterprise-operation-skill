#!/usr/bin/env python3
"""Cross-MCP L4 probe for enterprise-operation-skill (capital vs risk encumbrance check)."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import threading
import time
import pathlib
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence

from mcp_server_wrapper import local_stdio_env

# 单 MCP 闭环配置：生产环境严格仅连接当前 Skill 专属 MCP 服务（enterprise-operation-mcp-server）；
# 仅在研发测试阶段显式设置 HANDAAS_ALLOW_EXPERIMENTAL_CROSS_MCP=1 时才允许跨源实验探查。
OWN_ENV_PREFIX = 'ENTERPRISE_OPERATION'
OWN_SERVER_DIR = 'enterprise-operation-mcp-server'
SINGLE_MCP_ONLY = True
OWN_ALLOWED_TOOLS = frozenset(['operation_insight_brand_profile', 'operation_insight_business_scale', 'operation_insight_chattel_mortgage', 'operation_insight_company_trends', 'operation_insight_enterprise_base_info', 'operation_insight_enterprise_holder_info', 'operation_insight_enterprise_rankings', 'operation_insight_financing_info', 'operation_insight_fuzzy_search', 'operation_insight_litigation_risk_profile', 'operation_insight_news_sentiment_stats', 'operation_insight_product_tags', 'operation_insight_similar_projects', 'operation_insight_tax_qualifications'])
PRUNED_TOOLS = frozenset(['enterprise_risk_insight_score'])


def _allow_experimental_cross_mcp() -> bool:
    return os.environ.get("HANDAAS_ALLOW_EXPERIMENTAL_CROSS_MCP", "").strip().lower() in ("1", "true", "yes")


def _is_placeholder(value: str) -> bool:
    t = (value or "").strip().lower()
    return not t or "your_" in t or "example" in t or t in {"todo", "xxx"}


def _find_repo_root() -> Optional[pathlib.Path]:
    env_root = os.environ.get("HANDAAS_MCP_SERVER_ROOT", "").strip()
    if env_root:
        p = pathlib.Path(env_root).expanduser()
        if p.exists():
            return p
    here = pathlib.Path(__file__).resolve()
    for parent in here.parents:
        cand = parent / "handaas-mcp-server"
        if cand.is_dir():
            return cand
    return None


def _get_own_connection() -> Optional[Dict[str, str]]:
    url = os.environ.get(f"{OWN_ENV_PREFIX}_MCP_URL", "").strip() or os.environ.get("HANDAAS_MCP_URL", "").strip()
    if url and not _is_placeholder(url):
        tok = os.environ.get(f"{OWN_ENV_PREFIX}_MCP_TOKEN", "").strip()
        return {"mode": "remote", "url": url, "token": tok}
    repo_root = _find_repo_root()
    if repo_root:
        spath = repo_root / OWN_SERVER_DIR / "server" / "mcp_server.py"
        if spath.is_file():
            return {"mode": "local", "server_path": str(spath)}
    return None


def _get_experimental_connection(domain: str) -> Optional[Dict[str, str]]:
    if not _allow_experimental_cross_mcp():
        return None
    raw_map = os.environ.get("HANDAAS_EXPERIMENTAL_CROSS_SERVERS", "").strip()
    if not raw_map:
        return None
    try:
        mapping = json.loads(raw_map)
    except Exception:
        return None
    cfg = mapping.get(domain) if isinstance(mapping, dict) else None
    if isinstance(cfg, dict):
        url = str(cfg.get("url") or "").strip()
        if url and not _is_placeholder(url):
            return {"mode": "remote", "url": url, "token": str(cfg.get("token") or "").strip()}
        sdir = str(cfg.get("server_dir") or "").strip()
        repo_root = _find_repo_root()
        if sdir and repo_root:
            spath = repo_root / sdir / "server" / "mcp_server.py"
            if spath.is_file():
                return {"mode": "local", "server_path": str(spath)}
    return None


def _get_connection(domain: str = "own") -> Optional[Dict[str, str]]:
    if domain in ("", "own", OWN_SERVER_DIR):
        return _get_own_connection()
    return _get_experimental_connection(domain)


def _resolve_wrapper_path() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent / "mcp_server_wrapper.py"

def _sys_exec() -> str:
    py = os.environ.get("HANDAAS_MCP_PYTHON", "").strip()
    if py:
        return py
    repo_root = _find_repo_root()
    if repo_root:
        venv_py = repo_root / "mcp_env" / "bin" / "python"
        if venv_py.is_file():
            return str(venv_py)
    return sys.executable or "python3"


def _plain(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return _plain(obj.model_dump())
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_plain(v) for v in obj]
    return obj


def _extract_result(res: Any) -> Any:
    raw = _plain(res)
    if isinstance(raw, dict):
        if raw.get("structuredContent") is not None:
            return raw["structuredContent"]
        for blk in raw.get("content") or []:
            if isinstance(blk, dict) and isinstance(blk.get("text"), str):
                txt = blk["text"].strip()
                try:
                    return json.loads(txt)
                except Exception:
                    return {"text": txt}
    return raw


def _as_res(raw: Any) -> Any:
    if isinstance(raw, dict) and isinstance(raw.get("result"), (dict, list)):
        return raw["result"]
    return raw


def _first_list(raw: Any) -> List[Any]:
    r = _as_res(raw)
    if isinstance(r, list):
        return r
    if isinstance(r, dict):
        for k in ("resultList", "holderList", "list", "items", "records", "data"):
            if isinstance(r.get(k), list):
                return r[k]
    return []


DEFAULT_PRODUCT_QPS = 5.0

_TOOL_PRODUCT_IDS: Dict[str, tuple[str, ...]] = {
    "operation_insight_enterprise_base_info": ("66dbccbec7a7e3460f5e613f", "6682b0b370f56cb7d77701e0", "669e531ce1fd7bff82321d8d",),
    "operation_insight_enterprise_holder_info": ("66b485eadaf8c77fb249a441",),
    "operation_insight_chattel_mortgage": ("66a0e19aa84e3d948a9fc373",),
    "operation_insight_litigation_risk_profile": ("66bb1aa834d3cd3e43928163",),
}


def _resolve_product_qps(default: float = DEFAULT_PRODUCT_QPS) -> float:
    raw = os.environ.get("HANDAAS_PRODUCT_QPS")
    if raw is None or not str(raw).strip():
        return default
    try:
        val = float(str(raw).strip())
    except ValueError:
        return default
    if val != val or val == float("inf") or val == float("-inf"):
        return default
    return val


def _product_keys_for_tool(tool: str) -> tuple[str, ...]:
    return _TOOL_PRODUCT_IDS.get(tool) or (tool,)


class _AsyncProductRateLimiter:
    """相同 product_id 的异步频率限制器（默认 5 QPS，不同商品互不阻塞）。"""

    def __init__(self, qps: Optional[float] = None) -> None:
        self._fixed_qps = qps
        self._lock = threading.Lock()
        self._next_allowed: Dict[str, float] = {}

    def _qps(self) -> float:
        return _resolve_product_qps() if self._fixed_qps is None else self._fixed_qps

    def _reserve_wait(self, product_ids: Sequence[str]) -> float:
        qps = self._qps()
        keys = tuple(dict.fromkeys(pid for pid in product_ids if pid))
        if qps <= 0 or not keys:
            return 0.0
        interval = 1.0 / qps
        with self._lock:
            now = time.monotonic()
            if len(self._next_allowed) > 1024:
                self._next_allowed = {k: v for k, v in self._next_allowed.items() if v > now}
            scheduled = max([now, *(self._next_allowed.get(k, now) for k in keys)])
            next_slot = scheduled + interval
            for k in keys:
                self._next_allowed[k] = next_slot
            return max(0.0, scheduled - now)

    async def acquire(self, *product_ids: str) -> float:
        wait = self._reserve_wait(product_ids)
        if wait > 0:
            await asyncio.sleep(wait)
        return wait

    def reset(self, product_id: Optional[str] = None) -> None:
        with self._lock:
            if product_id is None:
                self._next_allowed.clear()
            else:
                self._next_allowed.pop(product_id, None)


_PRODUCT_RATE_LIMITER = _AsyncProductRateLimiter()


async def _call_domain(domain: str, calls: List[tuple[str, str, Dict[str, Any]]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    own_calls: List[tuple[str, str, Dict[str, Any]]] = []
    exp_calls: List[tuple[str, str, Dict[str, Any]]] = []
    for lbl, tool, targs in calls:
        if tool in PRUNED_TOOLS:
            out[lbl] = {"_pruned": True, "_error": f"已剔除低价值冗余工具: {tool}"}
        elif tool in OWN_ALLOWED_TOOLS:
            own_calls.append((lbl, tool, targs))
        elif _allow_experimental_cross_mcp():
            exp_calls.append((lbl, tool, targs))
        else:
            out[lbl] = {"_error": f"单MCP闭环模式已禁止运行时跨源调用: {tool}"}

    async def _run_batch(target_domain: str, batch: List[tuple[str, str, Dict[str, Any]]]) -> None:
        if not batch:
            return
        conn = _get_connection(target_domain)
        if not conn:
            for lbl, _, _ in batch:
                out[lbl] = {"_error": f"{OWN_SERVER_DIR} MCP未配置"}
            return
        from mcp.client.session import ClientSession
        async with contextlib.AsyncExitStack() as stack:
            if conn["mode"] == "remote":
                import httpx
                from mcp.client.streamable_http import streamable_http_client
                headers = {"Authorization": f"Bearer {conn['token']}"} if conn.get("token") else {}
                hc = await stack.enter_async_context(
                    httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(45, read=90), follow_redirects=True)
                )
                r, w, _ = await stack.enter_async_context(streamable_http_client(conn["url"], http_client=hc))
            else:
                from mcp.client.stdio import StdioServerParameters, stdio_client
                wp = _resolve_wrapper_path()
                sp = pathlib.Path(conn["server_path"])
                args = [str(wp), str(sp)]
                params = StdioServerParameters(command=_sys_exec(), args=args, cwd=str(sp.parent.parent), env=local_stdio_env())
                r, w = await stack.enter_async_context(stdio_client(params))
            sess = await stack.enter_async_context(ClientSession(r, w))
            await sess.initialize()
            for lbl, tool, targs in batch:
                try:
                    await _PRODUCT_RATE_LIMITER.acquire(*_product_keys_for_tool(tool))
                    res = await sess.call_tool(tool, targs)
                    out[lbl] = _extract_result(res)
                except Exception:
                    out[lbl] = {"_error": "调用失败"}

    await _run_batch("own", own_calls)
    await _run_batch(domain, exp_calls)
    return out


def _to_int(val: Any) -> int:
    if isinstance(val, bool) or val is None:
        return 0
    if isinstance(val, (int, float)):
        return int(val)
    try:
        return int(float(str(val).replace(",", "").strip()))
    except (TypeError, ValueError):
        return 0


def _fmt_money(val: Any) -> str:
    """Format raw capital value or nested {value/amount, coinType} dict preserving upstream precision."""
    if val in (None, "", "-", "—"):
        return "-"
    coin = "元"
    num: Optional[float] = None
    if isinstance(val, Mapping):
        raw_coin = str(val.get("coinType") or val.get("currency") or "人民币").strip()
        coin = raw_coin if raw_coin else "人民币"
        raw_v = val.get("value") if val.get("value") not in (None, "") else val.get("amount")
        if raw_v in (None, "", "-"):
            return "-"
        try:
            num = float(str(raw_v).replace(",", "").strip())
        except (TypeError, ValueError):
            return f"{raw_v} {coin}".strip()
    elif isinstance(val, (int, float)) and not isinstance(val, bool):
        num = float(val)
        coin = "人民币"
    else:
        txt = " ".join(str(val).split())
        return txt or "-"

    if num is None or num <= 0:
        return "0" if num == 0 else "-"
    if num >= 1e8:
        s = f"{num / 1e8:,.4f}".rstrip("0").rstrip(".")
        return f"{s} 亿{coin}"
    if num >= 1e4:
        s = f"{num / 1e4:,.4f}".rstrip("0").rstrip(".")
        return f"{s} 万{coin}"
    s = f"{num:,.2f}".rstrip("0").rstrip(".")
    return f"{s} {coin}"


def _extract_enterprise_badges(tag: Mapping[str, Any]) -> List[str]:
    badges: List[str] = []
    flag_map = (
        ("hasStock", "上市企业"),
        ("isTopEnterprise", "行业头部企业"),
        ("isUnicornEnterprise", "独角兽企业"),
        ("isHighTechEnterprise", "高新技术企业"),
        ("isGazelleEnterprise", "瞪羚企业"),
    )
    for k, lbl in flag_map:
        if tag.get(k) in (1, "1", True) and lbl not in badges:
            badges.append(lbl)
    for cls in (tag.get("enterpriseClassification") or []):
        s = str(cls or "").strip()
        if s and s not in badges:
            badges.append(s)
    return badges


def _build_probe_summary(
    enterprise: str,
    base_raw: Any,
    holder_raw: Any,
    mortgage_raw: Any,
    litigation_raw: Any,
) -> Dict[str, Any]:
    from risk_time_split import analyze_risk_bundle_dual

    base = _as_res(base_raw) if isinstance(base_raw, Mapping) else {}
    if isinstance(base, Mapping) and base.get("_error"):
        base = {}
    info = base.get("base_info") if isinstance(base.get("base_info"), Mapping) else (base if isinstance(base, Mapping) else {})
    tag = base.get("tag") if isinstance(base.get("tag"), Mapping) else {}
    desc_obj = base.get("desc") if isinstance(base.get("desc"), Mapping) else {}
    desc_text = str(desc_obj.get("desc") or "").strip()

    h_obj = _as_res(holder_raw) if isinstance(holder_raw, Mapping) else {}
    if isinstance(h_obj, Mapping) and h_obj.get("_error"):
        h_obj = {}
    holders = h_obj.get("holderList") if isinstance(h_obj.get("holderList"), list) else _first_list(h_obj)
    stock_holders = h_obj.get("stockHolderList") if isinstance(h_obj.get("stockHolderList"), list) else []

    lt = _as_res(litigation_raw) if isinstance(litigation_raw, Mapping) else {}
    if isinstance(lt, Mapping) and lt.get("_error"):
        lt = {}
    lp = lt.get("profile") if isinstance(lt.get("profile"), Mapping) else (lt if isinstance(lt, Mapping) else {})

    mort_obj = _as_res(mortgage_raw) if isinstance(mortgage_raw, Mapping) else {}
    if isinstance(mort_obj, Mapping) and mort_obj.get("_error"):
        mort_obj = {}
    mortgages = _first_list(mort_obj)

    dual = analyze_risk_bundle_dual(
        litigation_profile=lp if lp else None,
        chattel_mortgage=mort_obj if mortgages else None,
    )
    dims = dual.get("dimensions") or {}
    enf_d = dims.get("enforcement") or {}
    jd_d = dims.get("judgments") or {}
    kt_d = dims.get("court_hearings") or {}

    # Also inspect court announcements split from dual items
    ca_cur = sum(int(x.get("count") or 0) for x in (dual.get("current_items") or []) if "法院公告" in str(x.get("category") or ""))
    ca_hist = sum(int(x.get("count") or 0) for x in (dual.get("historical_items") or []) if "法院公告" in str(x.get("category") or ""))

    ind = info.get("industry") if isinstance(info.get("industry"), Mapping) else {}
    ind_parts = [str(ind.get(k) or "").strip() for k in ("firstIndustry", "secondIndustry", "thirdIndustry", "fourthIndustry") if str(ind.get(k) or "").strip()]
    industry_chain = " > ".join(ind_parts) if ind_parts else "-"

    business_tags = [str(x).strip() for x in (tag.get("businessTags") or []) if str(x).strip()]
    badges = _extract_enterprise_badges(tag)

    top_holders_list: List[Dict[str, str]] = []
    src_holders = stock_holders if stock_holders else holders
    for h in src_holders[:8]:
        if not isinstance(h, Mapping):
            continue
        hn = str(h.get("holderName") or h.get("name") or h.get("stockHolderName") or "").strip()
        hr = str(h.get("ratio") or h.get("shareRatio") or h.get("payRatio") or "-").strip()
        if hn:
            top_holders_list.append({"name": hn, "ratio": hr or "-"})

    paid_raw = info.get("payAmountCount") or info.get("actualCapital") or info.get("paidCapital")
    reg_raw = info.get("regCapital") or info.get("regCapitalValue")

    probed = bool(info or holders or stock_holders or lp or mortgages)
    return {
        "probed": probed,
        "enterprise": enterprise,
        "reg_capital": _fmt_money(reg_raw),
        "paid_capital": _fmt_money(paid_raw),
        "found_time": str(info.get("foundTime") or "-")[:10] if info.get("foundTime") else "-",
        "oper_status": str(info.get("operStatus") or tag.get("operStatus") or "-"),
        "enterprise_type": str(info.get("enterpriseType") or "-"),
        "industry_chain": industry_chain,
        "legal_rep": str(info.get("legalRepresentative") or "-"),
        "social_credit_code": str(info.get("socialCreditCode") or "-"),
        "address": str(info.get("address") or "-"),
        "desc": desc_text,
        "badges": badges,
        "business_tags": business_tags,
        "financing_series_tag": str(tag.get("financingSeries") or "-"),
        "holder_count": len(holders),
        "stock_holder_count": len(stock_holders),
        "top_holders": top_holders_list,
        "mortgage_count": len(mortgages),
        "executed_count": _to_int(lp.get("enforcementTotal") or lp.get("executedCount")),
        "executed_current": _to_int(enf_d.get("current")),
        "executed_historical": _to_int(enf_d.get("historical")),
        "executed_latest_current": str(enf_d.get("latest_current") or ""),
        "executed_latest_historical": str(enf_d.get("latest_historical") or ""),
        "dishonest_count": _to_int(lp.get("edTotal") or lp.get("dishonestCount")),
        "limited_count": _to_int(lp.get("limitedTotal") or lp.get("limitHighCount")),
        "judgment_count": _to_int(lp.get("jdTotal")),
        "judgment_current": _to_int(jd_d.get("current")),
        "judgment_historical": _to_int(jd_d.get("historical")),
        "court_count": _to_int(lp.get("caKaitingTotal") or lp.get("courtCount")),
        "court_current": _to_int(kt_d.get("current")),
        "court_historical": _to_int(kt_d.get("historical")),
        "announcement_count": _to_int(lp.get("caTotal")),
        "announcement_current": ca_cur,
        "announcement_historical": ca_hist,
        "lian_count": _to_int(lp.get("caLianTotal")),
        "risk_verdict": str(dual.get("verdict") or "-"),
        "risk_dual_track": dual,
    }


def probe_operation_capital_vs_risk(enterprise: str) -> Dict[str, Any]:
    """Single-MCP capital base, enterprise profile & dual-track litigation/mortgage probe."""
    if not enterprise or enterprise == "-":
        return {"probed": False}
    try:
        from common import call_tool_once
        import mcp_client

        def _call(tool: str, args: Dict[str, Any]) -> Any:
            try:
                return call_tool_once(mcp_client.call_tool, tool, args)
            except Exception:
                return {"_error": "调用失败"}

        base_raw = _call("operation_insight_enterprise_base_info", {"keyword": enterprise})
        holder_raw = _call("operation_insight_enterprise_holder_info", {"keyword": enterprise})
        mortgage_raw = _call("operation_insight_chattel_mortgage", {"matchKeyword": enterprise, "keywordType": "name"})
        litigation_raw = _call("operation_insight_litigation_risk_profile", {"matchKeyword": enterprise, "keywordType": "name"})
        return _build_probe_summary(enterprise, base_raw, holder_raw, mortgage_raw, litigation_raw)
    except Exception:
        return {"probed": False}
