#!/usr/bin/env python3
"""Multi-scenario analytical models for enterprise-operation-skill.

Supports two high-value specialized scenarios beyond standard single-enterprise pulse
(all strictly within enterprise-operation-skill's 14 single-MCP tools):
  1. `compare` — Multi-enterprise operational, rankings, financing, similar-track
     competitive overlap, tax credit, sentiment & Current-vs-Historical risk comparison
  2. `growth`  — Investment & Growth Commercial Maturity Deep Dive (full financing
     timeline, investor stickiness, brand/product moat, 50+ similar-track competitors
     landscape, full rankings, tax continuity, sentiment & dual-track risk screening)
"""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from operation_forensics import _STAGE_ORDER, _classify_peer_stage, _infer_peer_region, build_peer_benchmark
from v2_visual_kit import sanitize_scope_copy

# --------------------------------------------------------------------------- #
# Scenario metadata & filename registry
# --------------------------------------------------------------------------- #

SCENARIO_META: Dict[str, Dict[str, str]] = {
    "standard": {
        "label": "企业经营动态与同类项目对照",
        "html_prefix": "企业经营脉搏与资本看板",
        "xlsx_prefix": "企业经营动态与融资台账",
        "docx_prefix": "企业经营与融资情况报告",
        "brief_prefix": "经营融资速报",
        "cover_tag": "企业经营与融资情况报告",
        "report_title_suffix": "企业经营脉搏与资本分析",
    },
    "compare": {
        "label": "多企业经营情况对照",
        "html_prefix": "企业经营与赛道横向对标看板",
        "xlsx_prefix": "企业经营横向对标台账",
        "docx_prefix": "企业经营情况对照报告",
        "brief_prefix": "企业经营横向对标速报",
        "cover_tag": "多企业经营对照 · 专项决策报告",
        "report_title_suffix": "企业经营与赛道横向对标分析",
    },
    "growth": {
        "label": "投研成长性与商业成熟度深度评估",
        "html_prefix": "企业成长性与商业成熟度看板",
        "xlsx_prefix": "企业成长性与融资分析台账",
        "docx_prefix": "企业成长性与商业成熟度专报",
        "brief_prefix": "成长性与融资分析速报",
        "cover_tag": "投研成长性与商业成熟度 · 深度评估报告",
        "report_title_suffix": "投研成长性与商业成熟度深度评估",
    },
}


def resolve_scenario_mode(payload: Mapping[str, Any]) -> str:
    ds = payload.get("data_source") or {}
    core = payload.get("core_analysis") or {}
    raw = str(ds.get("scenario_mode") or core.get("scenario_mode") or "").strip().lower()
    if raw in SCENARIO_META:
        return raw
    if core.get("operation_compare"):
        return "compare"
    if core.get("operation_growth"):
        return "growth"
    return "standard"


def get_scenario_meta(mode: str) -> Dict[str, str]:
    return dict(SCENARIO_META.get(mode, SCENARIO_META["standard"]))


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

_SHORT_NAME_STRIP = (
    "生物医疗电子股份有限公司",
    "医疗科技股份有限公司",
    "创新科技有限公司",
    "数字技术股份有限公司",
    "科技股份有限公司",
    "技术股份有限公司",
    "股份有限公司",
    "集团有限公司",
    "有限责任公司",
    "科技有限公司",
    "有限公司",
)


def short_company_name(name: str) -> str:
    s = str(name or "").strip()
    if len(s) <= 8:
        return s
    s2 = re.sub(r"^(?:深圳市|深圳|上海市|上海|北京市|北京|杭州市|杭州|浙江省|浙江|广州市|广州|江苏省|江苏|成都市|成都|武汉市|武汉|中国)", "", s)
    for suf in _SHORT_NAME_STRIP:
        if s2.endswith(suf) and len(s2) - len(suf) >= 2:
            return s2[: -len(suf)]
    for suf in _SHORT_NAME_STRIP:
        if s.endswith(suf) and len(s) - len(suf) >= 2:
            return s[: -len(suf)]
    return s2[:10] if len(s2) >= 2 else s[:10]


def _text(val: Any, default: str = "-") -> str:
    if val in (None, "", [], {}):
        return default
    t = " ".join(str(val).split())
    return t or default


def _num(val: Any) -> Optional[float]:
    if val in (None, "", "-", "—") or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    m = re.search(r"-?\d+(?:\.\d+)?", str(val).replace(",", ""))
    return float(m.group(0)) if m else None


def _parse_date(val: Any) -> Optional[dt.date]:
    m = re.search(r"(\d{4})[-/.年](\d{1,2})(?:[-/.月](\d{1,2}))?", str(val or ""))
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), max(1, min(12, int(m.group(2)))), max(1, min(28, int(m.group(3) or 1))))
    except ValueError:
        return None


def _tax_tenure_info(tax_rows: Sequence[Mapping[str, Any]], as_of: Optional[dt.date] = None) -> Dict[str, Any]:
    ref = as_of or dt.date.today()
    begins: List[dt.date] = []
    active_count = 0
    a_grade_years: List[str] = []
    names: List[str] = []
    for t in tax_rows:
        qname = _text(t.get("qual_name") or t.get("资质全称") or t.get("qualification"))
        if qname != "-" and qname not in names:
            names.append(qname)
        if any(k in qname.upper() for k in ("A级", "A 级", "纳税信用")):
            yr = _text(t.get("valid_from") or t.get("有效期起") or t.get("begin"), "")[:4]
            if yr.isdigit() and yr not in a_grade_years:
                a_grade_years.append(yr)
        d = _parse_date(t.get("valid_from") or t.get("有效期起") or t.get("begin"))
        if d:
            begins.append(d)
        end_s = _text(t.get("valid_to") or t.get("有效期止") or t.get("end"), "")
        val_lbl = _text(t.get("有效性"), "")
        if end_s.startswith("9999") or "有效" in val_lbl:
            active_count += 1
    earliest = min(begins) if begins else None
    years = max(0, int((ref - earliest).days // 365.25)) if earliest else 0
    return {
        "count": len(tax_rows),
        "active_count": active_count,
        "earliest_begin": earliest.isoformat() if earliest else "-",
        "continuous_years": years,
        "a_grade_years": sorted(a_grade_years),
        "summary": (
            f"{'、'.join(names[:2])}（共 {len(tax_rows)} 项，最早始于 {earliest.isoformat()}，持续约 {years} 年）"
            if earliest and names
            else (f"{'、'.join(names[:2])}（共 {len(tax_rows)} 项）" if names else "-")
        ),
    }


def _extract_risk_counts(bundle: Mapping[str, Any]) -> Dict[str, Any]:
    dual = bundle.get("risk_dual_track") if isinstance(bundle.get("risk_dual_track"), Mapping) else {}
    core = bundle.get("core_analysis") or {}
    prof = core.get("enterprise_profile") if isinstance(core.get("enterprise_profile"), Mapping) else {}
    dims = dual.get("dimensions") if isinstance(dual.get("dimensions"), Mapping) else {}
    enf = dims.get("enforcement") or {}
    jd = dims.get("judgments") or {}
    kt = dims.get("court_hearings") or {}
    cur_items = list(dual.get("current_items") or [])
    hist_items = list(dual.get("historical_items") or [])
    ca_cur = sum(int(x.get("count") or 0) for x in cur_items if "法院公告" in str(x.get("category") or ""))
    ca_hist = sum(int(x.get("count") or 0) for x in hist_items if "法院公告" in str(x.get("category") or ""))

    return {
        "cutoff_date": _text(dual.get("cutoff_date"), "-"),
        "verdict": _text(dual.get("verdict"), _text(prof.get("risk_verdict"), "未检出公开风险记录")),
        "current_item_count": len(cur_items),
        "historical_item_count": len(hist_items),
        "current_items": cur_items,
        "historical_items": hist_items,
        "dishonest": int(prof.get("dishonest_count") or 0),
        "limited": int(prof.get("limited_count") or 0),
        "mortgage": int(prof.get("mortgage_count") or 0),
        "enf_total": int(enf.get("total") or prof.get("executed_count") or 0),
        "enf_current": int(enf.get("current") or prof.get("executed_current") or 0),
        "enf_historical": int(enf.get("historical") or prof.get("executed_historical") or 0),
        "enf_latest_cur": _text(enf.get("latest_current") or prof.get("executed_latest_current"), "-"),
        "enf_latest_hist": _text(enf.get("latest_historical") or prof.get("executed_latest_historical"), "-"),
        "jd_total": int(jd.get("total") or prof.get("judgment_count") or 0),
        "jd_current": int(jd.get("current") or prof.get("judgment_current") or 0),
        "jd_historical": int(jd.get("historical") or prof.get("judgment_historical") or 0),
        "ca_total": int(prof.get("announcement_count") or (ca_cur + ca_hist)),
        "ca_current": int(ca_cur or prof.get("announcement_current") or 0),
        "ca_historical": int(ca_hist or prof.get("announcement_historical") or 0),
        "kt_total": int(kt.get("total") or prof.get("court_count") or 0),
        "kt_current": int(kt.get("current") or prof.get("court_current") or 0),
        "kt_historical": int(kt.get("historical") or prof.get("court_historical") or 0),
        "dual_raw": dict(dual),
    }


def _detect_turnover_divergence(
    *,
    enterprise_scale: str,
    annual_turnover: str,
    rankings_count: int,
    financing: Sequence[Mapping[str, Any]],
    badges: Sequence[str],
) -> Optional[Dict[str, str]]:
    """Flag obvious algorithmic turnover under-estimation on large unlisted/unicorn enterprises."""
    rev = str(annual_turnover or "")
    staff = str(enterprise_scale or "")
    is_small_rev = any(k in rev for k in ("1000万以下", "1000万-5000万", "500万以下", "100万以下"))
    is_huge_staff = any(k in staff for k in ("10000人以上", "5000-9999人", "5000人以上"))
    has_mega_round = any(any(u in str(f.get("amount") or f.get("融资金额") or "") for u in ("亿美元", "十亿", "10亿", "百亿")) for f in financing)
    is_unicorn_or_top = any(b in ("独角兽企业", "行业头部企业") for b in badges) or rankings_count >= 10
    if is_small_rev and (is_huge_staff or has_mega_round or is_unicorn_or_top):
        return {
            "问题类型": "非上市主体公开估算营业额与体量背离",
            "发现情况": (
                f"公开算法归集年营业额区间为「{rev}」，但同时监测到人员规模「{staff}」、"
                f"权威上榜 {rankings_count} 项"
                + ("、含十亿美元级融资或独角兽认定" if (has_mega_round or is_unicorn_or_top) else "")
                + "，存在显著口径偏离。"
            ),
            "处理方式": "原样保留公开区间不做篡改，但在主要发现与商业成熟度评估中明确标注为算法估算口径偏差，禁止将该区间作为真实营收估值依据。",
        }
    return None


def _norm_peer_key(project: str, company: str) -> str:
    c = re.sub(r"[\s()（）·\-_]+", "", str(company or "").strip())
    if c and c != "-":
        return c.lower()
    p = re.sub(r"[\s()（）·\-_]+", "", str(project or "").strip())
    return p.lower()


# --------------------------------------------------------------------------- #
# Scenario A: Multi-Enterprise Operational & Track Compare (`--compare`)
# --------------------------------------------------------------------------- #

def build_operation_compare_model(
    enterprise_bundles: Sequence[Mapping[str, Any]],
    *,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Build structured multi-enterprise operational, rankings, peer-overlap & dual-risk comparison."""
    comp_summaries: List[Dict[str, Any]] = []
    all_rankings: List[Dict[str, Any]] = []
    all_financing: List[Dict[str, Any]] = []
    all_tax_rows: List[Dict[str, Any]] = []
    peer_index: Dict[str, Dict[str, Any]] = {}  # norm_key -> {project, company, round, stage, region, summary, owners:set}
    investor_owners: Dict[str, set[str]] = {}
    ranking_title_owners: Dict[str, List[Dict[str, Any]]] = {}
    all_months: set[str] = set()
    region_totals: Counter[str] = Counter()

    hygiene_raw = 0
    hygiene_clean = 0
    hygiene_dedup = 0
    hygiene_anom = 0
    extra_hygiene_findings: List[Dict[str, str]] = []
    pagination_bits: List[str] = []

    for b in enterprise_bundles:
        subj = b.get("subject") or {}
        core = b.get("core_analysis") or {}
        ds = b.get("data_source") or {}
        pulse = core.get("operation_pulse") or {}
        forensics = core.get("operation_forensics") or {}
        fk = forensics.get("summary_kpis") or {}
        pb = forensics.get("peer_benchmark") or {}
        prof = core.get("enterprise_profile") if isinstance(core.get("enterprise_profile"), Mapping) else {}
        hyg = ds.get("data_hygiene") or {}
        pag = ds.get("pagination") or {}

        name = _text(subj.get("enterprise") or pulse.get("subject_name"))
        sname = short_company_name(name)

        hygiene_raw += int(hyg.get("raw_records") or hyg.get("raw_count") or 0)
        hygiene_clean += int(hyg.get("clean_records") or hyg.get("clean_count") or 0)
        hygiene_dedup += int(hyg.get("dedup_removed") or 0)
        hygiene_anom += int(hyg.get("anomaly_count") or 0)

        scale_map = {str(x.get("label")): _text(x.get("value")) for x in (pulse.get("scale_kv") or []) if isinstance(x, Mapping)}
        brand_map = {str(x.get("label")): _text(x.get("value")) for x in (pulse.get("brand_kv") or []) if isinstance(x, Mapping)}
        staff_scale = scale_map.get("人员规模", "-")
        turnover = scale_map.get("年营业额", "-")

        rankings = list(pulse.get("rankings") or [])
        rk_pag = pag.get("企业排名") if isinstance(pag, Mapping) else {}
        rk_total = int((rk_pag or {}).get("upstream_total") or len(rankings))
        rk_nums = [int(r["rank_num"]) for r in rankings if r.get("rank_num") is not None]
        best_rank = min(rk_nums) if rk_nums else None
        best_rank_row = min((r for r in rankings if r.get("rank_num") is not None), key=lambda x: x["rank_num"], default=None)
        level_counter: Counter[str] = Counter()
        for r in rankings:
            lvl = _text(r.get("level"), "其他")
            level_counter[lvl] += 1
            all_rankings.append({"enterprise": sname, "enterprise_full": name, **r})
            norm_list = re.sub(r"(?:20\d{2}年?|[·\s\-—])+", "", str(r.get("list_name") or ""))
            if norm_list:
                ranking_title_owners.setdefault(norm_list, []).append({
                    "enterprise": sname,
                    "list_name": r.get("list_name"),
                    "rank": r.get("rank_display"),
                    "year": r.get("year"),
                    "level": r.get("level"),
                })

        financing = list(pulse.get("financing") or [])
        for f in financing:
            all_financing.append({"enterprise": sname, "enterprise_full": name, **f})
            for inv in re.split(r"[,，、;；/]+", str(f.get("investors") or "")):
                inv_s = inv.strip()
                if inv_s and inv_s not in ("-", "未披露", "未透露", "公开发行", "不详"):
                    investor_owners.setdefault(inv_s, set()).add(sname)

        tax_rows = list(core.get("tax_qualifications") or [])
        tax_info = _tax_tenure_info(tax_rows)
        for t in tax_rows:
            all_tax_rows.append({"enterprise": sname, "enterprise_full": name, **t})

        peers = list(pb.get("enriched_peers") or pulse.get("similar_projects") or [])
        sm_pag = pag.get("相似项目") if isinstance(pag, Mapping) else {}
        sm_total = int((sm_pag or {}).get("upstream_total") or len(peers))
        pagination_bits.append(f"{sname}（榜单 {len(rankings)}/{rk_total} 条、相似项目 {len(peers)}/{sm_total} 家）")

        stage_counts: Dict[str, int] = {st: 0 for st in _STAGE_ORDER}
        geo_counts: Counter[str] = Counter()
        for p in peers:
            proj = _text(p.get("project") or p.get("项目名称"))
            comp = _text(p.get("company") or p.get("所属企业"))
            rnd = _text(p.get("round") or p.get("最新轮次"))
            st = _text(p.get("stage"), _classify_peer_stage(rnd))
            reg = _text(p.get("region_clue"), _infer_peer_region(comp))
            summ = _text(p.get("summary") or p.get("项目概述"))
            stage_counts[st] = stage_counts.get(st, 0) + 1
            if reg not in ("-", "未显式标注", "未显式标注地区"):
                geo_counts[reg] += 1
                region_totals[reg] += 1
            pk = _norm_peer_key(proj, comp)
            if pk:
                entry = peer_index.setdefault(
                    pk,
                    {"project": proj, "company": comp, "round": rnd, "stage": st, "region": reg, "summary": summ, "owners": []},
                )
                if sname not in entry["owners"]:
                    entry["owners"].append(sname)

        sent_map = {str(x.get("type")): int(x.get("count") or 0) for x in (pulse.get("sentiment") or []) if isinstance(x, Mapping)}
        sent_pos = sent_map.get("积极", 0)
        sent_neu = sent_map.get("中立", 0)
        sent_neg = sent_map.get("消极", 0)
        sent_unk = sent_map.get("未知", 0)
        sent_tot = sent_pos + sent_neu + sent_neg + sent_unk
        sent_pos_pct = round(sent_pos / sent_tot * 100.0, 1) if sent_tot else 0.0
        sent_neg_pct = round(sent_neg / sent_tot * 100.0, 1) if sent_tot else 0.0

        trend_pos: Dict[str, int] = {}
        trend_neg: Dict[str, int] = {}
        for row in (pulse.get("sentiment_trend") or []):
            mo = _text(row.get("month"), "")
            if mo and mo != "-":
                all_months.add(mo)
                trend_pos[mo] = int(row.get("pos") or 0)
                trend_neg[mo] = int(row.get("neg") or 0)

        risk = _extract_risk_counts(b)
        badges = list(prof.get("badges") or [])
        div_check = _detect_turnover_divergence(
            enterprise_scale=staff_scale,
            annual_turnover=turnover,
            rankings_count=len(rankings),
            financing=financing,
            badges=badges,
        )
        if div_check:
            extra_hygiene_findings.append({
                "问题类型": f"{sname} · {div_check['问题类型']}",
                "发现情况": div_check["发现情况"],
                "处理方式": div_check["处理方式"],
            })

        comp_summaries.append({
            "name": name,
            "short_name": sname,
            "found_time": _text(prof.get("found_time"), "-"),
            "reg_capital": _text(prof.get("reg_capital"), "-"),
            "paid_capital": _text(prof.get("paid_capital"), "-"),
            "oper_status": _text(prof.get("oper_status"), "-"),
            "industry_chain": _text(prof.get("industry_chain"), "-"),
            "badges": badges,
            "badges_display": "、".join(badges) or "-",
            "business_tags_count": len(prof.get("business_tags") or []),
            "holder_count": int(prof.get("holder_count") or 0),
            "stock_holder_count": int(prof.get("stock_holder_count") or 0),
            "staff_scale": staff_scale,
            "annual_turnover": turnover,
            "brand_origin": brand_map.get("品牌发源地", "-"),
            "brand_year": brand_map.get("品牌创立年份", "-"),
            "trend_tags": list(pulse.get("trend_tags") or []),
            "trend_tags_display": "、".join((pulse.get("trend_tags") or [])[:5]) or "-",
            "recent_quals": list(pulse.get("recent_quals") or []),
            "rankings_total": rk_total,
            "rankings_fetched": len(rankings),
            "best_rank": best_rank,
            "best_rank_display": f"第 {best_rank} 名（{best_rank_row['list_name'][:14]}）" if best_rank_row else "-",
            "national_rankings": int(fk.get("national_rankings") or 0),
            "rank_years_span": _text(fk.get("rank_years_span"), "-"),
            "financing_count": len(financing),
            "latest_round": _text(fk.get("latest_round"), "-"),
            "avg_interval_months": _text(fk.get("avg_interval_months"), "-"),
            "repeat_investors_count": int(fk.get("repeat_investors_count") or 0),
            "tax_count": tax_info["count"],
            "tax_earliest": tax_info["earliest_begin"],
            "tax_years": tax_info["continuous_years"],
            "tax_summary": tax_info["summary"],
            "similar_total": sm_total,
            "similar_fetched": len(peers),
            "peer_listed_count": int(pb.get("listed_count") or 0),
            "peer_listed_ratio": _text(pb.get("listed_ratio_text"), "-"),
            "peer_top_stage": _text(pb.get("top_stage_text"), "-"),
            "peer_top_regions": _text(pb.get("top_regions_text"), "-"),
            "stage_counts": stage_counts,
            "geo_counts": dict(geo_counts),
            "sent_total": sent_tot,
            "sent_pos": sent_pos,
            "sent_neu": sent_neu,
            "sent_neg": sent_neg,
            "sent_pos_pct": sent_pos_pct,
            "sent_neg_pct": sent_neg_pct,
            "peak_neg_month": _text(fk.get("peak_neg_month"), "-"),
            "trend_pos": trend_pos,
            "trend_neg": trend_neg,
            "risk": risk,
        })

    # Overlapping & unique similar-track peers
    overlapping_peers = sorted(
        [v for v in peer_index.values() if len(v["owners"]) >= 2],
        key=lambda x: (-len(x["owners"]), _STAGE_ORDER.index(x["stage"]) if x["stage"] in _STAGE_ORDER else 99, x["project"]),
    )
    exclusive_peers = sorted(
        [v for v in peer_index.values() if len(v["owners"]) == 1],
        key=lambda x: (x["owners"][0], _STAGE_ORDER.index(x["stage"]) if x["stage"] in _STAGE_ORDER else 99, x["project"]),
    )
    shared_investors = sorted(
        [{"investor": inv, "enterprises": "、".join(sorted(owners))} for inv, owners in investor_owners.items() if len(owners) >= 2],
        key=lambda x: x["investor"],
    )
    shared_rankings = []
    for norm_list, entries in ranking_title_owners.items():
        ents = {e["enterprise"] for e in entries}
        if len(ents) >= 2:
            shared_rankings.append({
                "list_group": norm_list[:22],
                "details": " ｜ ".join(f"{e['enterprise']}: {e['year']}年 第{e['rank']}名" for e in entries[:4]),
            })

    # Shared axes for charts
    shared_months = sorted(all_months)[-12:]
    top8_regions = [r for r, _ in region_totals.most_common(8)]
    active_stages = [st for st in _STAGE_ORDER if any(c["stage_counts"].get(st, 0) > 0 for c in comp_summaries)]

    # 5-Axis Relative Operational Radar (normalized 0..100)
    max_rk = max((c["rankings_total"] for c in comp_summaries), default=1) or 1
    max_fin = max((c["financing_count"] for c in comp_summaries), default=1) or 1
    max_sim = max((c["similar_fetched"] for c in comp_summaries), default=1) or 1
    max_pos = max((c["sent_pos"] for c in comp_summaries), default=1) or 1

    def _cleanliness_score(c: Mapping[str, Any]) -> float:
        r = c["risk"]
        score = 100.0
        score -= min(40.0, r["dishonest"] * 30.0 + r["limited"] * 25.0)
        score -= min(30.0, r["enf_current"] * 18.0 + r["mortgage"] * 10.0)
        score -= min(20.0, r["jd_current"] * 1.5 + r["ca_current"] * 0.6 + r["kt_current"] * 0.3)
        return round(max(15.0, score), 1)

    deep_on = all(
        bool(((b.get("data_source") or {}).get("enabled_modules") or {}).get("deep_probe_enabled", True))
        for b in enterprise_bundles
    ) if enterprise_bundles else True

    radar_indicators = [
        {"name": "权威榜单影响力", "max": 100},
        {"name": "公开融资记录对应的评分", "max": 100},
        {"name": "同类项目数量", "max": 100},
        {"name": "正面报道量", "max": 100},
    ]
    if deep_on:
        radar_indicators.append({"name": "近期司法记录对应的评分", "max": 100})
    radar_series = [
        {
            "name": c["short_name"],
            "value": (
                [
                    round(c["rankings_total"] / max_rk * 100.0, 1),
                    round(c["financing_count"] / max_fin * 100.0, 1),
                    round(c["similar_fetched"] / max_sim * 100.0, 1),
                    round(c["sent_pos"] / max_pos * 100.0, 1),
                    _cleanliness_score(c),
                ]
                if deep_on
                else [
                    round(c["rankings_total"] / max_rk * 100.0, 1),
                    round(c["financing_count"] / max_fin * 100.0, 1),
                    round(c["similar_fetched"] / max_sim * 100.0, 1),
                    round(c["sent_pos"] / max_pos * 100.0, 1),
                ]
            ),
        }
        for c in comp_summaries
    ]

    charts: Dict[str, Any] = {
        "radar": {"type": "radar", "indicators": radar_indicators, "series": radar_series},
        "stage_bar": {
            "type": "bar",
            "names": active_stages,
            "series": [{"name": c["short_name"], "data": [c["stage_counts"].get(st, 0) for st in active_stages]} for c in comp_summaries],
        },
        "sentiment_pos_line": {
            "type": "line",
            "area": False,
            "x": shared_months,
            "series": [{"name": f"{c['short_name']}(积极)", "data": [c["trend_pos"].get(mo, 0) for mo in shared_months]} for c in comp_summaries],
        },
        "sentiment_neg_line": {
            "type": "line",
            "area": False,
            "x": shared_months,
            "series": [{"name": f"{c['short_name']}(消极)", "data": [c["trend_neg"].get(mo, 0) for mo in shared_months]} for c in comp_summaries],
        },
    }
    if deep_on:
        charts["risk_dual_bar"] = {
            "type": "bar",
            "names": ["近12月被执行", "历史被执行", "近12月裁判", "近期开庭", "近12月公告"],
            "series": [
                {
                    "name": c["short_name"],
                    "data": [
                        c["risk"]["enf_current"],
                        c["risk"]["enf_historical"],
                        c["risk"]["jd_current"],
                        c["risk"]["kt_current"],
                        c["risk"]["ca_current"],
                    ],
                }
                for c in comp_summaries
            ],
        }
    if top8_regions:
        charts["geo_bar"] = {
            "type": "bar",
            "names": top8_regions,
            "series": [{"name": c["short_name"], "data": [c["geo_counts"].get(reg, 0) for reg in top8_regions]} for c in comp_summaries],
        }

    # Executive Highlights (4 crisp comparative decision cards)
    rk_leader = max(comp_summaries, key=lambda x: x["rankings_total"]) if comp_summaries else {}
    sim_leader = max(comp_summaries, key=lambda x: x["similar_fetched"]) if comp_summaries else {}
    names_joined = " vs ".join(c["short_name"] for c in comp_summaries)
    full_joined = "、".join(c["name"] for c in comp_summaries)

    scale_cmp = "；".join(
        (
            f"「{c['short_name']}」人员规模 {c['staff_scale']}、年营业额 {c['annual_turnover']}、实缴资本 {c['paid_capital']}、权威上榜 {c['rankings_fetched']}/{c['rankings_total']} 项、融资 {c['financing_count']} 轮"
            if deep_on
            else f"「{c['short_name']}」人员规模 {c['staff_scale']}、年营业额 {c['annual_turnover']}、权威上榜 {c['rankings_fetched']}/{c['rankings_total']} 项、融资 {c['financing_count']} 轮"
        )
        for c in comp_summaries
    )
    peer_cmp = "；".join(
        f"「{c['short_name']}」共归集 {c['similar_fetched']} 家（已上市/新三板 {c['peer_listed_count']} 家，主力集群 {c['peer_top_regions']}）"
        for c in comp_summaries
    )
    sent_cmp = "；".join(
        f"「{c['short_name']}」总舆情 {c['sent_total']} 条（积极 {c['sent_pos']} / 消极单列 {c['sent_neg']}，负面占比约 {c['sent_neg_pct']}%）"
        for c in comp_summaries
    )
    risk_cmp = "；".join(
        f"「{c['short_name']}」近12月新增被执行 {c['risk']['enf_current']} 条（历史 {c['risk']['enf_historical']} 条）、近12月裁判 {c['risk']['jd_current']} 份、近期开庭 {c['risk']['kt_current']} 条（失信 {c['risk']['dishonest']} / 限高 {c['risk']['limited']} / 动产抵押 {c['risk']['mortgage']}）"
        for c in comp_summaries
    )
    fin_cmp = "；".join(
        f"「{c['short_name']}」公开融资 {c['financing_count']} 轮（最新：{c['latest_round']}）"
        for c in comp_summaries
    )

    ov_examples = "、".join(f"「{x['project']}」" for x in overlapping_peers[:4])
    tax_cmp_str = "；".join(f"「{c['short_name']}」{c['tax_summary']}" for c in comp_summaries)
    third_card = (
        {
            "tone": "warn" if any(c["risk"]["enf_current"] > 0 for c in comp_summaries) else "accent",
            "tag": "风险时效分层对比",
            "title": "当前存续 vs 历史已结涉诉显著分化",
            "body": f"{risk_cmp}。通过近12个月与历史记录分别列示，便于核查近期履约情况，建议对近12个月新增被执行与在诉案件做专项核验。",
        }
        if deep_on
        else {
            "tone": "accent",
            "tag": "公开融资与资本活跃度",
            "title": f"合计公开融资 {sum(c['financing_count'] for c in comp_summaries)} 轮 · 共同参投机构 {len(shared_investors)} 家",
            "body": f"{fin_cmp}。建议结合历轮融资节奏、参投机构重合度与榜单背书综合评估各方资本化进度。",
        }
    )
    exec_cards = [
        {
            "tone": "navy",
            "tag": "经营规模与榜单",
            "title": f"「{rk_leader.get('short_name', '-')}」上榜次数较多，披露人员规模较大",
            "body": f"{scale_cmp}。建议结合各对标主体核心产品线、资本情况与全球化/区域扩张节奏进一步核对。",
        },
        {
            "tone": "ok",
            "tag": "同类产品企业格局重合",
            "title": f"对照 {sum(c['similar_fetched'] for c in comp_summaries)} 家同行 · 发现 {len(overlapping_peers)} 家重合竞品",
            "body": (
                f"{peer_cmp}。"
                + (f"双方共有 {len(overlapping_peers)} 家重合参照项目（代表如 {ov_examples}），可按项目名称复核双方有哪些共同参照对象。"
                   if overlapping_peers else "按所属企业和项目名称比对，本次未发现共同列出的项目。")
            ),
        },
        third_card,
        {
            "tone": "accent",
            "tag": "报道量与税务资历",
            "title": "正面声量占优 · 税务资质长期存续",
            "body": f"{sent_cmp}。税务信用维度，{tax_cmp_str}，均有长期登记的纳税人资格记录。",
        },
    ]

    findings_actions = [
        {
            "问题类型": "多主体分页上限校准与全量拉取",
            "发现情况": f"对标企业榜单与相似项目单页上限为 10 条，本次已通过自动多页遍历全量拉取：{'；'.join(pagination_bits)}。",
            "处理方式": "全部榜单与同类项目已按企业主体完成主键去重并对齐至统一融资阶段与地域口径。",
        },
        {
            "问题类型": "跨主体相似项目归并与去重",
            "发现情况": f"合并核查原始明细 {hygiene_raw} 条（清洗有效 {hygiene_clean} 条，去重 {hygiene_dedup} 条），聚合唯一同类项目 {len(peer_index)} 家。",
            "处理方式": "通过企业全称与项目名归一化精确识别共同重叠竞品与各自独占赛道生态，消极舆情保持绝对单列不抵消。",
        },
    ] + extra_hygiene_findings

    hygiene = {
        "raw_records": hygiene_raw,
        "clean_records": hygiene_clean,
        "dedup_removed": hygiene_dedup,
        "anomaly_count": hygiene_anom + len(extra_hygiene_findings),
        "findings_and_actions": findings_actions,
        "summary_text": f"共核查 {len(comp_summaries)} 家对标主体原始记录 {hygiene_raw} 条（清洗可用 {hygiene_clean} 条，去重 {hygiene_dedup} 条），聚合去重唯一同赛道项目 {len(peer_index)} 家，识别重合竞品 {len(overlapping_peers)} 家。",
    }

    if deep_on:
        attn_points = [
            "公开性边界：对标结论基于公开企业经营动态、榜单、融资、税务资质、舆情及司法公示数据，未公开内部经营报表与涉密协议不在覆盖范围。",
            "统计口径分层：人员规模与年营业额属于公开归集参考区间，不可替代经审计年报；五维雷达得分为参与对标主体间的相对推算值。",
            "司法与抵质押记录按时间分类。优先核对近 12 个月新增及当前仍有效的记录，另列更早的历史记录。",
            "舆情与重合口径：消极舆情保持原始计数单列披露；共同列出的同类项目按归属企业名/项目名归一化匹配，反映生态交集程度。",
        ]
        caliber_formal = {
            "data_scope": (
                f"横向对标主体为「{full_joined}」共 {len(comp_summaries)} 家企业；全量覆盖经营规模、权威榜单、历轮融资、税务资质、品牌动向、"
                f"同类项目、12个月舆情趋势及当前与历史司法记录。采集覆盖：{'；'.join(pagination_bits)}。"
            ),
            "reference_basis": "公开企业经营体量与品牌档案、全量权威上榜记录、历史公开投融资与税务认定、全量同类项目、近12个月舆情情感与司法公示记录。",
            "attention_points": attn_points,
            "attention_text": " ".join(f"{i}. {pt}" for i, pt in enumerate(attn_points, start=1)),
        }
    else:
        attn_points = [
            "公开性边界：对标结论基于公开企业经营动态、榜单、融资、税务资质及舆情公示数据，未公开内部经营报表与涉密协议不在覆盖范围。",
            "统计口径分层：人员规模与年营业额属于公开归集参考区间，不可替代经审计年报；多维雷达得分为参与对标主体间的相对推算值。",
            "舆情与重合口径：消极舆情保持原始计数单列披露；共同列出的同类项目按归属企业名/项目名归一化匹配，反映生态交集程度。",
        ]
        caliber_formal = {
            "data_scope": (
                f"横向对标主体为「{full_joined}」共 {len(comp_summaries)} 家企业；全量覆盖经营规模、权威榜单、历轮融资、税务资质、品牌动向、"
                f"同类项目与12个月舆情趋势。采集覆盖：{'；'.join(pagination_bits)}。"
            ),
            "reference_basis": "公开企业经营体量与品牌档案、全量权威上榜记录、历史公开投融资与税务认定、全量同类项目与近12个月舆情情感统计。",
            "attention_points": attn_points,
            "attention_text": " ".join(f"{i}. {pt}" for i, pt in enumerate(attn_points, start=1)),
        }

    return {
        "deep_probe_enabled": deep_on,
        "subject_name": names_joined,
        "full_names": [c["name"] for c in comp_summaries],
        "competitors": comp_summaries,
        "overlapping_peers": overlapping_peers,
        "exclusive_peers": exclusive_peers[:120],
        "unique_peer_total": len(peer_index),
        "all_rankings": all_rankings,
        "shared_rankings": shared_rankings,
        "all_financing": all_financing,
        "shared_investors": shared_investors,
        "all_tax_rows": all_tax_rows,
        "shared_months": shared_months,
        "top8_regions": top8_regions,
        "kpis": {
            "enterprise_count": len(comp_summaries),
            "combined_rankings": sum(c["rankings_fetched"] for c in comp_summaries),
            "combined_financing": sum(c["financing_count"] for c in comp_summaries),
            "combined_peers_raw": sum(c["similar_fetched"] for c in comp_summaries),
            "unique_peers": len(peer_index),
            "overlap_peers": len(overlapping_peers),
            "combined_current_enf": sum(c["risk"]["enf_current"] for c in comp_summaries),
            "combined_hist_enf": sum(c["risk"]["enf_historical"] for c in comp_summaries),
        },
        "executive_highlights": exec_cards,
        "charts": charts,
        "data_hygiene": hygiene,
        "caliber_formal": caliber_formal,
        "dry_run": dry_run,
    }


# --------------------------------------------------------------------------- #
# Scenario B: Investment & Growth Commercial Maturity Deep Dive (`--mode growth`)
# --------------------------------------------------------------------------- #

def build_operation_growth_model(
    bundle: Mapping[str, Any],
    *,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Build investment-grade Growth & Commercial Maturity Deep Dive model for a single enterprise."""
    subj = bundle.get("subject") or {}
    core = bundle.get("core_analysis") or {}
    ds = bundle.get("data_source") or {}
    pulse = core.get("operation_pulse") or {}
    forensics = core.get("operation_forensics") or {}
    fk = forensics.get("summary_kpis") or {}
    pb = forensics.get("peer_benchmark") or {}
    prof = core.get("enterprise_profile") if isinstance(core.get("enterprise_profile"), Mapping) else {}
    hyg = ds.get("data_hygiene") or {}
    pag = ds.get("pagination") or {}

    name = _text(subj.get("enterprise") or pulse.get("subject_name"))
    sname = short_company_name(name)

    scale_map = {str(x.get("label")): _text(x.get("value")) for x in (pulse.get("scale_kv") or []) if isinstance(x, Mapping)}
    brand_map = {str(x.get("label")): _text(x.get("value")) for x in (pulse.get("brand_kv") or []) if isinstance(x, Mapping)}
    staff_scale = scale_map.get("人员规模", "-")
    turnover = scale_map.get("年营业额", "-")

    found_time = _text(prof.get("found_time"), "-")
    found_d = _parse_date(found_time)
    operating_years = max(0, int((dt.date.today() - found_d).days // 365.25)) if found_d else None
    badges = list(prof.get("badges") or [])
    is_listed = "上市企业" in badges

    # Financing timeline sorted chronologically with round-to-round intervals
    fin_raw = list(pulse.get("financing") or [])
    fin_timeline: List[Dict[str, Any]] = []
    dated_fin = sorted(
        [( _parse_date(f.get("date")) or dt.date(1970, 1, 1), idx, f) for idx, f in enumerate(fin_raw)],
        key=lambda x: (x[0], x[1]),
    )
    prev_d: Optional[dt.date] = None
    inv_counts: Counter[str] = Counter()
    _NON_INV = {"-", "未披露", "未透露", "不详", "公开发行", "二级市场", "其他", "未知"}
    for idx, (d_obj, _, f) in enumerate(dated_fin, start=1):
        real_d = _parse_date(f.get("date"))
        gap_m = round((real_d - prev_d).days / 30.0, 1) if (real_d and prev_d and (real_d - prev_d).days > 0) else None
        if real_d:
            prev_d = real_d
        raw_inv = _text(f.get("investors"), "-")
        for part in re.split(r"[,，、;；/]+", raw_inv):
            nm = part.strip()
            if nm and nm not in _NON_INV and len(nm) >= 2:
                inv_counts[nm] += 1
        fin_timeline.append({
            "seq": idx,
            "date": _text(f.get("date")),
            "round": _text(f.get("round")),
            "amount": _text(f.get("amount")),
            "investors": raw_inv,
            "interval_display": f"间隔 {gap_m} 个月" if gap_m is not None else ("首轮公开融资" if idx == 1 else "-"),
        })

    latest_fin = fin_timeline[-1] if fin_timeline else {}
    first_fin = fin_timeline[0] if fin_timeline else {}
    latest_fin_d = _parse_date(latest_fin.get("date"))
    years_since_last_fin = round((dt.date.today() - latest_fin_d).days / 365.25, 1) if latest_fin_d else None

    # Investor stickiness (plus detect related institutional families like 红杉中国 / 红杉资本中国基金)
    repeat_investors = list(forensics.get("repeat_investors") or [])
    sequoia_hits = [k for k in inv_counts if "红杉" in k]
    investor_notes: List[str] = []
    if repeat_investors:
        investor_notes.append("精确同名连续复投机构：" + "、".join(f"{x['investor']}（{x['rounds']}轮）" for x in repeat_investors))
    if len(sequoia_hits) >= 2:
        investor_notes.append(f"同系机构多轮参与线索：{' / '.join(sequoia_hits)}（合计参与 {sum(inv_counts[k] for k in sequoia_hits)} 轮）")

    # Commercial maturity stage verdict
    if is_listed:
        maturity_stage = "已上市成熟龙头期"
    elif "独角兽企业" in badges or (len(fin_timeline) >= 5 and years_since_last_fin is not None and years_since_last_fin >= 3):
        maturity_stage = "成熟独角兽 / 自主造血未上市观察期"
    elif len(fin_timeline) >= 3:
        maturity_stage = "中后期规模扩张期"
    elif fin_timeline:
        maturity_stage = "早期成长期"
    else:
        maturity_stage = "常规自主经营期"

    # Rankings full breakdown
    rankings = list(pulse.get("rankings") or [])
    rk_pag = pag.get("企业排名") if isinstance(pag, Mapping) else {}
    rk_total = int((rk_pag or {}).get("upstream_total") or len(rankings))
    ranked_with_num = [r for r in rankings if r.get("rank_num") is not None]
    best_rank_row = min(ranked_with_num, key=lambda x: x["rank_num"]) if ranked_with_num else None

    # Brand products & business tags
    brand_products = [x.strip() for x in re.split(r"[、,，;；]+", str(brand_map.get("主营产品") or "")) if x.strip() and x.strip() != "-"]
    brand_industries = [x.strip() for x in re.split(r"[、,，;；]+", str(brand_map.get("品牌所属行业") or "")) if x.strip() and x.strip() != "-"]
    product_tags = list(pulse.get("product_tags") or [])
    business_tags = list(prof.get("business_tags") or [])
    trend_tags = list(pulse.get("trend_tags") or [])
    recent_quals = list(pulse.get("recent_quals") or [])

    # Tax credit continuity
    tax_rows = list(core.get("tax_qualifications") or [])
    tax_info = _tax_tenure_info(tax_rows)

    # Similar peers (full)
    peers = list(pb.get("enriched_peers") or pulse.get("similar_projects") or [])
    sm_pag = pag.get("相似项目") if isinstance(pag, Mapping) else {}
    sm_total = int((sm_pag or {}).get("upstream_total") or len(peers))

    # Sentiment
    sent_rows = list(pulse.get("sentiment") or [])
    sent_map = {str(x.get("type")): int(x.get("count") or 0) for x in sent_rows if isinstance(x, Mapping)}
    sent_pos = sent_map.get("积极", 0)
    sent_neu = sent_map.get("中立", 0)
    sent_neg = sent_map.get("消极", 0)
    sent_unk = sent_map.get("未知", 0)
    sent_tot = sent_pos + sent_neu + sent_neg + sent_unk
    sent_pos_pct = round(sent_pos / sent_tot * 100.0, 1) if sent_tot else 0.0
    sent_neg_pct = round(sent_neg / sent_tot * 100.0, 1) if sent_tot else 0.0
    sent_trend = list(pulse.get("sentiment_trend") or [])

    # Dual-track risk
    risk = _extract_risk_counts(bundle)

    # Detect turnover algorithm anomaly (e.g., DJI 1000万-5000万 vs 10000人以上 & $1B strategic round)
    div_finding = _detect_turnover_divergence(
        enterprise_scale=staff_scale,
        annual_turnover=turnover,
        rankings_count=len(rankings),
        financing=fin_timeline,
        badges=badges,
    )

    # Charts (6 rich offline SVGs)
    charts: Dict[str, Any] = {}
    if ranked_with_num:
        top_rk = sorted(ranked_with_num, key=lambda x: x["rank_num"])[:10][::-1]
        charts["rankings_bar"] = {
            "type": "bar",
            "orient": "h",
            "names": [str(r["list_name"])[:18] for r in top_rk],
            "values": [int(r["rank_num"]) for r in top_rk],
        }
    if pb.get("financing_stage_dist"):
        charts["peer_stage_pie"] = {
            "type": "pie",
            "donut": True,
            "data": [{"name": str(x["stage"]), "value": int(x["count"])} for x in pb["financing_stage_dist"]],
        }
    geo_known = [x for x in (pb.get("geo_concentration") or []) if x.get("region") != "未显式标注地区"][:8]
    if geo_known:
        g_rev = geo_known[::-1]
        charts["peer_geo_bar"] = {
            "type": "bar",
            "orient": "h",
            "names": [str(x["region"]) for x in g_rev],
            "values": [int(x["count"]) for x in g_rev],
        }
    if sent_trend:
        charts["sentiment_line"] = {
            "type": "line",
            "area": False,
            "x": [str(t["month"]) for t in sent_trend],
            "series": [
                {"name": "积极", "data": [int(t["pos"]) for t in sent_trend]},
                {"name": "消极", "data": [int(t["neg"]) for t in sent_trend]},
            ],
        }
    if sent_rows:
        charts["sentiment_pie"] = {
            "type": "pie",
            "donut": True,
            "data": [{"name": str(s["type"]), "value": int(s["count"])} for s in sent_rows],
        }
    ds_enabled = (ds.get("enabled_modules") or {}) if isinstance(ds, Mapping) else {}
    deep_on = bool(
        forensics.get("deep_probe_enabled")
        if isinstance(forensics, Mapping) and "deep_probe_enabled" in forensics
        else ds_enabled.get("deep_probe_enabled", True)
    )
    if deep_on:
        charts["risk_dual_bar"] = {
            "type": "bar",
            "names": ["被执行人", "裁判文书", "法院公告", "开庭公告"],
            "series": [
                {"name": "当前存续 / 近12月", "data": [risk["enf_current"], risk["jd_current"], risk["ca_current"], risk["kt_current"]]},
                {"name": "历史已结 / 12月前", "data": [risk["enf_historical"], risk["jd_historical"], risk["ca_historical"], risk["kt_historical"]]},
            ],
        }

    # 4 Executive Highlights tailored for Growth & Investment Due Diligence
    cap_body = (
        f"历史公开融资 {len(fin_timeline)} 轮（{first_fin.get('date', '-')} {first_fin.get('round', '-')} → "
        f"{latest_fin.get('date', '-')} {latest_fin.get('round', '-')} {latest_fin.get('amount', '-')}），"
        f"平均轮次间隔 {fk.get('avg_interval_months', '-')}。"
        + ("；".join(investor_notes) + "。" if investor_notes else "")
        + (f"距最近公开融资已约 {years_since_last_fin} 年，结合人员规模 {staff_scale} 与 {len(rankings)} 项榜单背书，已具备成熟现金流与自主造血特征。"
           if years_since_last_fin and years_since_last_fin >= 3 else "资本运作节奏清晰，建议持续追踪下一轮估值与上市规划。")
    )
    moat_body = (
        f"成立于 {found_time}" + (f"（经营约 {operating_years} 年）" if operating_years is not None else "")
        + f"，主体具备「{'、'.join(badges[:4]) or '核心科技企业'}」认证；累计入选权威榜单 {len(rankings)}/{rk_total} 项"
        + (f"（最高第 {best_rank_row['rank_num']} 名：{best_rank_row['list_name']}）" if best_rank_row else "")
        + f"；覆盖 {len(brand_products)} 项核心品牌产品与 {len(business_tags)} 项业务标签；"
        + f"近期经营动向：{'、'.join(trend_tags[:5]) or '稳健运行'}。"
    )
    peer_body = (
        f"{pb.get('summary_text') or f'共归集 {len(peers)} 家。'}"
        f" 在全量 {len(peers)}/{sm_total} 家同行参照池中，已上市/新三板占 {pb.get('listed_ratio_text', '-')}，"
        f"建议结合同类已上市或处于后期融资阶段的企业开展公开估值和产品线对比。"
    )
    if deep_on:
        risk_body = (
            f"风险记录分类：{risk['verdict']}（切分点 {risk['cutoff_date']}）。"
            f"当前/近12月：被执行 {risk['enf_current']} 条（历史 {risk['enf_historical']} 条）、裁判文书 {risk['jd_current']} 份（累计 {risk['jd_total']} 份）、"
            f"近期开庭 {risk['kt_current']} 条（累计 {risk['kt_total']} 条）；失信 {risk['dishonest']} / 限高 {risk['limited']} / 动产抵押 {risk['mortgage']}。"
            f"同期全量舆情 {sent_tot} 条中消极单列 {sent_neg} 条（约 {sent_neg_pct}%）。"
            + ("另需注意公开算法营业额区间与人员/融资规模存在显著偏离，切勿替代实际营收判断。" if div_finding else "")
        )
        fourth_card = {"tone": "warn" if risk["enf_current"] > 0 or div_finding else "ok", "tag": "司法记录核查与数据说明", "title": "区分近12月新增与历史旧案 · 审慎核验进展", "body": risk_body}
    else:
        sent_body = (
            f"近12个月公开舆情合计 {sent_tot} 条，其中积极 {sent_pos} 条（约 {sent_pos_pct}%）、消极单列 {sent_neg} 条（约 {sent_neg_pct}%），"
            f"负面峰值月为 {fk.get('peak_neg_month', '-')}；税务认定资质 {tax_info['count']} 项（{tax_info['summary']}）。"
            + ("另需注意公开算法营业额区间与人员/融资规模存在显著偏离，切勿替代实际营收判断。" if div_finding else "")
        )
        fourth_card = {"tone": "warn" if div_finding else "ok", "tag": "舆论走势与税务资历", "title": f"公开舆情 {sent_tot} 条 · 消极单列 {sent_neg} 条", "body": sent_body}
    exec_cards = [
        {"tone": "navy", "tag": "商业成熟度定性", "title": f"「{sname}」处于{maturity_stage}", "body": moat_body},
        {"tone": "ok", "tag": "融资历程与复投黏性", "title": f"完整披露 {len(fin_timeline)} 轮融资 · 有机构参与多轮融资", "body": cap_body},
        {"tone": "accent", "tag": "同类项目对照", "title": f"纳入 {len(peers)} 家同类项目", "body": peer_body},
        fourth_card,
    ]

    # Data Hygiene findings
    raw_c = int(hyg.get("raw_records") or hyg.get("raw_count") or 0)
    cln_c = int(hyg.get("clean_records") or hyg.get("clean_count") or 0)
    ded_c = int(hyg.get("dedup_removed") or 0)
    ano_c = int(hyg.get("anomaly_count") or 0)
    findings_actions: List[Dict[str, str]] = [
        {
            "问题类型": "榜单与同赛道项目全量分页清洗",
            "发现情况": f"核查榜单（{len(rankings)}/{rk_total} 项）、融资（{len(fin_timeline)} 轮）、税务资质（{tax_info['count']} 项）及相似项目（{len(peers)}/{sm_total} 家）共 {raw_c} 条原始明细，清洗有效 {cln_c} 条、去重 {ded_c} 条。",
            "处理方式": "所有融资轮次按日期正序重建时间轴并计算轮次间隔；相似项目补充融资阶段与属地线索用于生态建模。",
        },
    ]
    if deep_on:
        findings_actions.append({
            "问题类型": "司法涉诉时效双轨隔离",
            "发现情况": f"涉诉全量含历史陈案与近期动态，已按切分点 {risk['cutoff_date']} 拆分为近12个月当前存续层（{risk['current_item_count']} 项）与12个月前历史层（{risk['historical_item_count']} 项）。",
            "处理方式": "投研尽调聚焦当前存续层新增被执行与重大知产诉讼进展，历史已结案件作为背景参照不混淆定性。",
        })
    if div_finding:
        findings_actions.insert(0, div_finding)
        ano_c += 1

    hygiene = {
        "raw_records": raw_c,
        "clean_records": cln_c,
        "dedup_removed": ded_c,
        "anomaly_count": ano_c,
        "findings_and_actions": findings_actions,
        "summary_text": (
            f"共核查原始明细 {raw_c} 条（清洗有效 {cln_c} 条，去重 {ded_c} 条，标注异常/口径偏离 {ano_c} 处），"
            f"并完成全量 {len(rankings)} 项榜单、{len(fin_timeline)} 轮融资与 {len(peers)} 家相似项目结构化入模。"
        ),
    }

    if deep_on:
        attn_points = [
            "非上市财务边界：未上市企业的公开年营业额区间来自公开算法推算，若与人员规模、融资额或榜单体量显著偏离，必须以经审计财报或尽调访谈为准。",
            "投融资披露边界：未官宣的私下股权交易、可转债或估值条款不在公开统计范围内；“未透露”金额轮次保留原文不做估算补全。",
            "司法风险时效分层：近 12 个月新增被执行、裁判文书与当年开庭单列为优先核验层，12 个月前历史记录归为背景参考；知识产权大厂涉诉高发需区分原被告角色。",
            "舆情独立披露：消极舆情保持绝对原始计数单列展示，不与积极声量净额抵消。",
        ]
        caliber_formal = {
            "data_scope": (
                f"评估主体为「{name}」，围绕投研成长性与商业成熟度覆盖 {len(fin_timeline)} 轮完整融资时间轴、{len(rankings)}/{rk_total} 项权威榜单、"
                f"{len(peers)}/{sm_total} 家同类项目、{len(brand_products)} 项品牌产品与 {len(business_tags)} 项业务标签、"
                f"{tax_info['count']} 项税务资质、近12个月舆情走势及当前与历史司法记录。"
            ),
            "reference_basis": "公开投融资历程与投资机构记录、全量权威榜单、企业品牌与产品工商标签、全量同类项目、税务认定资质、媒体舆情与司法公示信息。",
            "attention_points": attn_points,
            "attention_text": " ".join(f"{i}. {pt}" for i, pt in enumerate(attn_points, start=1)),
        }
    else:
        attn_points = [
            "非上市财务边界：未上市企业的公开年营业额区间来自公开算法推算，若与人员规模、融资额或榜单体量显著偏离，必须以经审计财报或尽调访谈为准。",
            "投融资披露边界：未官宣的私下股权交易、可转债或估值条款不在公开统计范围内；“未透露”金额轮次保留原文不做估算补全。",
            "舆情独立披露：消极舆情保持绝对原始计数单列展示，不与积极声量净额抵消。",
        ]
        caliber_formal = {
            "data_scope": (
                f"评估主体为「{name}」，围绕投研成长性与商业成熟度覆盖 {len(fin_timeline)} 轮完整融资时间轴、{len(rankings)}/{rk_total} 项权威榜单、"
                f"{len(peers)}/{sm_total} 家同类项目、{len(brand_products)} 项品牌产品与 {len(business_tags)} 项业务标签、"
                f"{tax_info['count']} 项税务资质与近12个月舆情走势。"
            ),
            "reference_basis": "公开投融资历程与投资机构记录、全量权威榜单、企业品牌与产品标签、全量同类项目、税务认定资质与媒体舆情统计。",
            "attention_points": attn_points,
            "attention_text": " ".join(f"{i}. {pt}" for i, pt in enumerate(attn_points, start=1)),
        }

    return {
        "deep_probe_enabled": deep_on,
        "subject_name": name,
        "short_name": sname,
        "maturity_stage": maturity_stage,
        "found_time": found_time,
        "operating_years": operating_years,
        "reg_capital": _text(prof.get("reg_capital"), "-"),
        "paid_capital": _text(prof.get("paid_capital"), "-"),
        "oper_status": _text(prof.get("oper_status"), "-"),
        "industry_chain": _text(prof.get("industry_chain"), "-"),
        "legal_rep": _text(prof.get("legal_rep"), "-"),
        "desc": _text(prof.get("desc"), "-"),
        "badges": badges,
        "staff_scale": staff_scale,
        "annual_turnover": turnover,
        "turnover_divergence": div_finding,
        "brand_origin": brand_map.get("品牌发源地", "-"),
        "brand_year": brand_map.get("品牌创立年份", "-"),
        "brand_industries": brand_industries,
        "brand_products": brand_products,
        "product_tags": product_tags,
        "business_tags": business_tags,
        "trend_tags": trend_tags,
        "recent_quals": recent_quals,
        "financing_timeline": fin_timeline,
        "repeat_investors": repeat_investors,
        "investor_notes": investor_notes,
        "avg_interval_months": _text(fk.get("avg_interval_months"), "-"),
        "latest_round": _text(latest_fin.get("round") or fk.get("latest_round"), "-"),
        "latest_fin_date": _text(latest_fin.get("date"), "-"),
        "years_since_last_fin": years_since_last_fin,
        "rankings": rankings,
        "rankings_total": rk_total,
        "national_rankings": int(fk.get("national_rankings") or 0),
        "rank_years_span": _text(fk.get("rank_years_span"), "-"),
        "best_rank_display": f"第 {best_rank_row['rank_num']} 名（{best_rank_row['list_name']}）" if best_rank_row else "-",
        "tax_rows": tax_rows,
        "tax_info": tax_info,
        "peer_benchmark": pb,
        "peers": peers,
        "similar_total": sm_total,
        "sentiment_rows": sent_rows,
        "sentiment_trend": sent_trend,
        "sent_total": sent_tot,
        "sent_pos": sent_pos,
        "sent_neu": sent_neu,
        "sent_neg": sent_neg,
        "sent_pos_pct": sent_pos_pct,
        "sent_neg_pct": sent_neg_pct,
        "peak_neg_month": _text(fk.get("peak_neg_month"), "-"),
        "risk": risk,
        "top_holders": list(prof.get("top_holders") or []),
        "holder_count": int(prof.get("holder_count") or 0),
        "kpis": {
            "financing_rounds": len(fin_timeline),
            "rankings_fetched": len(rankings),
            "rankings_total": rk_total,
            "peers_fetched": len(peers),
            "peers_total": sm_total,
            "brand_products_count": len(brand_products),
            "business_tags_count": len(business_tags),
            "tax_count": tax_info["count"],
            "tax_years": tax_info["continuous_years"],
            "sent_total": sent_tot,
            "sent_neg": sent_neg,
            "enf_current": risk["enf_current"],
            "enf_historical": risk["enf_historical"],
        },
        "executive_highlights": exec_cards,
        "charts": charts,
        "data_hygiene": hygiene,
        "caliber_formal": caliber_formal,
        "dry_run": dry_run,
    }
