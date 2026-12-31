#!/usr/bin/env python3
"""L3 + L4 Deep Operation & Capital Forensics for enterprise-operation-skill."""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from typing import Any, Dict, List, Mapping, Optional


def _parse_date(val: Any) -> Optional[dt.date]:
    m = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(val or ""))
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


_STAGE_ORDER = (
    "已上市/新三板",
    "并购/战略投资",
    "C轮及以上(后期)",
    "A/B轮(成长期)",
    "早期(天使/种子)",
    "未披露/其他",
)

_STAGE_PRIORITY = {name: idx for idx, name in enumerate(_STAGE_ORDER)}

_CITY_REGION_PATTERNS = (
    "北京", "上海", "深圳", "广州", "苏州", "杭州", "南京", "无锡", "成都", "武汉",
    "天津", "重庆", "长沙", "西安", "珠海", "佛山", "东莞", "厦门", "福州", "合肥",
    "济南", "青岛", "郑州", "常州", "南通", "嘉兴", "宁波", "绍兴", "温州", "金华",
    "沈阳", "大连", "长春", "哈尔滨", "昆明", "贵阳", "南宁", "海口", "石家庄", "太原",
    "南昌", "兰州", "银川", "西宁", "乌鲁木齐", "中山", "惠州", "汕头", "江门", "泰州",
    "镇江", "扬州", "徐州", "盐城", "湖州", "台州", "烟台", "潍坊", "威海", "淄博",
    "广东", "江苏", "浙江", "山东", "四川", "福建", "安徽", "湖南", "湖北", "河南",
    "河北", "辽宁", "吉林", "黑龙江", "陕西", "山西", "江西", "广西", "云南", "贵州",
    "海南", "甘肃", "青海", "宁夏", "新疆", "内蒙古", "香港", "台湾",
)


def _classify_peer_stage(raw_round: Any) -> str:
    txt = str(raw_round or "").strip()
    if not txt or txt in ("-", "—", "未披露", "不详", "未知", "暂无"):
        return "未披露/其他"
    u = txt.upper()
    if any(k in txt for k in ("上市", "新三板", "科创板", "创业板", "主板", "港股", "美股", "定向增发", "定增", "基石")) or "IPO" in u:
        if "PRE-IPO" in u:
            return "C轮及以上(后期)"
        return "已上市/新三板"
    if any(k in txt for k in ("并购", "收购", "战略", "股权转让", "股权融资", "债权")):
        return "并购/战略投资"
    if any(k in u for k in ("PRE-IPO", "C轮", "C+", "D轮", "D+", "E轮", "E+", "F轮", "G轮")):
        return "C轮及以上(后期)"
    if any(k in u for k in ("A轮", "A+", "PRE-A", "B轮", "B+", "PRE-B")):
        return "A/B轮(成长期)"
    if any(k in txt for k in ("种子", "天使")):
        return "早期(天使/种子)"
    return "未披露/其他"


def _infer_peer_region(company_name: Any) -> str:
    txt = str(company_name or "").strip()
    if not txt or txt in ("-", "—"):
        return "未显式标注"
    # Prefer parenthetical city/region e.g. 路肯(上海)医疗科技有限公司
    m = re.search(r"[（(]([^()（）]{2,6})[)）]", txt)
    if m:
        inside = m.group(1)
        for token in _CITY_REGION_PATTERNS:
            if token in inside:
                return token
    # Otherwise check prefix (first 6 chars) first, then full name
    head = txt[:6]
    for token in _CITY_REGION_PATTERNS:
        if token in head:
            return token
    for token in _CITY_REGION_PATTERNS:
        if token in txt:
            return token
    return "未显式标注"


def build_peer_benchmark(similar_projects: List[Mapping[str, Any]], *, latest_subject_round: str = "-") -> Dict[str, Any]:
    """Aggregate all returned similar_projects into a structured peer benchmark summary."""
    peers = [dict(p) for p in (similar_projects or []) if isinstance(p, Mapping)]
    total = len(peers)
    if total == 0:
        return {
            "total_peers": 0,
            "financing_stage_dist": [],
            "geo_concentration": [],
            "top_peers": [],
            "enriched_peers": [],
            "listed_count": 0,
            "listed_ratio_text": "0%",
            "strategic_or_late_count": 0,
            "growth_ab_count": 0,
            "known_geo_count": 0,
            "geo_top3_share_text": "-",
            "top_stage_text": "-",
            "top_regions_text": "-",
            "summary_text": "当前未返回同赛道相似项目样本。",
        }

    stage_counter: Counter[str] = Counter()
    stage_examples: Dict[str, List[str]] = {}
    geo_counter: Counter[str] = Counter()
    geo_examples: Dict[str, List[str]] = {}
    enriched: List[Dict[str, Any]] = []

    for idx, p in enumerate(peers):
        proj = str(p.get("project") or p.get("项目名称") or "-").strip()
        comp = str(p.get("company") or p.get("所属企业") or "-").strip()
        rnd = str(p.get("round") or p.get("最新轮次") or "-").strip()
        summ = str(p.get("summary") or p.get("项目概述") or "-").strip()
        stage = _classify_peer_stage(rnd)
        region = _infer_peer_region(comp)
        stage_counter[stage] += 1
        if proj and proj != "-" and len(stage_examples.setdefault(stage, [])) < 3:
            stage_examples[stage].append(proj)
        geo_counter[region] += 1
        if proj and proj != "-" and len(geo_examples.setdefault(region, [])) < 3:
            geo_examples[region].append(proj)
        enriched.append({
            "project": proj,
            "company": comp,
            "round": rnd,
            "stage": stage,
            "region_clue": region,
            "summary": summ,
            "_orig_idx": idx,
        })

    stage_dist = [
        {
            "stage": st,
            "count": stage_counter[st],
            "share_text": f"约 {stage_counter[st] / total * 100:.1f}%",
            "examples": "、".join(stage_examples.get(st, [])) or "-",
        }
        for st in _STAGE_ORDER
        if stage_counter.get(st, 0) > 0
    ]

    known_geo_items = [(k, v) for k, v in geo_counter.most_common() if k != "未显式标注"]
    known_geo_total = sum(v for _, v in known_geo_items)
    geo_dist = [
        {
            "region": reg,
            "count": cnt,
            "share_text": f"约 {cnt / known_geo_total * 100:.1f}%" if known_geo_total else "-",
            "examples": "、".join(geo_examples.get(reg, [])) or "-",
        }
        for reg, cnt in known_geo_items[:12]
    ]
    if geo_counter.get("未显式标注", 0) > 0:
        unk_n = geo_counter["未显式标注"]
        geo_dist.append({
            "region": "未显式标注地区",
            "count": unk_n,
            "share_text": f"占全样本约 {unk_n / total * 100:.1f}%",
            "examples": "、".join(geo_examples.get("未显式标注", [])) or "-",
        })

    geo_top3_cnt = sum(v for _, v in known_geo_items[:3])
    geo_top3_share = f"约 {geo_top3_cnt / known_geo_total * 100:.1f}%" if known_geo_total else "-"
    top_regions_text = "、".join(f"{k}({v}家)" for k, v in known_geo_items[:4]) or "企业名未显式标注地区"

    listed_n = stage_counter.get("已上市/新三板", 0)
    strat_late_n = stage_counter.get("并购/战略投资", 0) + stage_counter.get("C轮及以上(后期)", 0)
    ab_n = stage_counter.get("A/B轮(成长期)", 0)
    top_stage_row = max(stage_dist, key=lambda x: x["count"]) if stage_dist else {"stage": "-", "count": 0, "share_text": "-"}
    top_stage_text = f"{top_stage_row['stage']}（{top_stage_row['count']} 家，{top_stage_row['share_text']}）"

    # Prioritize mature/listed/strategic/late-stage peers as top benchmarks, preserving original order as tie-breaker
    ranked_peers = sorted(
        enriched,
        key=lambda x: (_STAGE_PRIORITY.get(x["stage"], 99), x["_orig_idx"]),
    )
    top_peers = [
        {k: v for k, v in item.items() if k != "_orig_idx"}
        for item in ranked_peers[:12]
    ]
    clean_enriched = [
        {k: v for k, v in item.items() if k != "_orig_idx"}
        for item in enriched
    ]

    summary_text = (
        f"共归集 {total} 家相似项目：已上市/新三板 {listed_n} 家（约 {listed_n / total * 100:.1f}%）、"
        f"并购/战投及后期 {strat_late_n} 家、成长期A/B轮 {ab_n} 家；"
        f"地域集聚（按企业名属地线索，可识别 {known_geo_total}/{total} 家）以 {top_regions_text} 为主（Top3 合计占可识别样本 {geo_top3_share}）。"
    )
    return {
        "total_peers": total,
        "financing_stage_dist": stage_dist,
        "geo_concentration": geo_dist,
        "top_peers": top_peers,
        "enriched_peers": clean_enriched,
        "listed_count": listed_n,
        "listed_ratio_text": f"约 {listed_n / total * 100:.1f}%",
        "strategic_or_late_count": strat_late_n,
        "growth_ab_count": ab_n,
        "known_geo_count": known_geo_total,
        "geo_top3_share_text": geo_top3_share,
        "top_stage_text": top_stage_text,
        "top_regions_text": top_regions_text,
        "subject_latest_round": latest_subject_round,
        "summary_text": summary_text,
    }


def build_operation_forensics(
    model: Mapping[str, Any],
    *,
    probe_result: Optional[Mapping[str, Any]] = None,
    deep_probe_enabled: bool = True,
    dry_run: bool = False,
) -> Dict[str, Any]:
    financing = list(model.get("financing") or [])
    rankings = list(model.get("rankings") or [])
    sent_trend = list(model.get("sentiment_trend") or [])
    similar_projects = list(model.get("similar_projects") or [])

    # L3: Financing cadence & repeat investor stickiness
    dated_fin = sorted(
        [(d, f) for f in financing for d in [_parse_date(f.get("date"))] if d is not None],
        key=lambda x: x[0],
    )
    intervals: List[int] = [
        (dated_fin[i][0] - dated_fin[i - 1][0]).days
        for i in range(1, len(dated_fin))
        if (dated_fin[i][0] - dated_fin[i - 1][0]).days > 0
    ]
    avg_interval_months = round((sum(intervals) / len(intervals)) / 30.0, 1) if intervals else None
    latest_round = dated_fin[-1][1].get("round", "-") if dated_fin else (financing[0].get("round", "-") if financing else "-")

    _NON_INVESTOR_TOKENS = {"-", "未披露", "不详", "公开发行", "二级市场", "社会公众", "公众股东", "其他", "未知", "公开募股", "战略投资者", "不公开"}
    inv_counter: Counter[str] = Counter()
    for f in financing:
        raw_inv = str(f.get("investors") or "")
        for part in re.split(r"[,，、;；/]+", raw_inv):
            nm = part.strip()
            if nm and nm not in _NON_INVESTOR_TOKENS and len(nm) >= 2:
                inv_counter[nm] += 1
    repeat_investors = [{"investor": k, "rounds": v} for k, v in inv_counter.most_common(8) if v >= 2]

    # L3: Ranking prestige & recency
    rank_years = sorted({str(r.get("year") or "")[:4] for r in rankings if str(r.get("year") or "")[:4].isdigit()})
    national_ranks = sum(1 for r in rankings if any(k in str(r.get("level") or r.get("list_name") or "") for k in ("国家", "全国", "中国", "世界", "全球", "500强")))

    # L3: Sentiment negative spike inflection
    neg_months = [(str(t.get("month") or "-"), int(t.get("neg") or 0)) for t in sent_trend]
    peak_neg_month, peak_neg_val = max(neg_months, key=lambda x: x[1]) if neg_months else ("-", 0)
    total_neg = sum(v for _, v in neg_months)

    # Capital vs Risk divergence cross-check (Current vs Historical dual-track)
    l4_cross: List[Dict[str, str]] = []
    if deep_probe_enabled:
        if dry_run and not probe_result:
            probe_result = {
                "probed": True,
                "reg_capital": "1 亿人民币",
                "paid_capital": "1 亿人民币",
                "holder_count": 6,
                "stock_holder_count": 0,
                "mortgage_count": 1,
                "executed_count": 2,
                "executed_current": 0,
                "executed_historical": 2,
                "dishonest_count": 0,
                "limited_count": 0,
                "judgment_count": 12,
                "judgment_current": 1,
                "judgment_historical": 11,
                "court_count": 5,
                "court_current": 1,
                "court_historical": 4,
                "risk_verdict": "近 12 个月有涉诉或公告记录，需核对进展",
            }
        pr = dict(probe_result or {})
        if pr.get("probed"):
            mort = int(pr.get("mortgage_count") or 0)
            ex = int(pr.get("executed_count") or 0)
            ex_cur = int(pr.get("executed_current") or 0)
            ex_hist = int(pr.get("executed_historical") or 0)
            sx = int(pr.get("dishonest_count") or 0)
            lim = int(pr.get("limited_count") or 0)
            kt = int(pr.get("court_count") or 0)
            kt_cur = int(pr.get("court_current") or 0)
            jd = int(pr.get("judgment_count") or 0)
            jd_cur = int(pr.get("judgment_current") or 0)
            sh_cnt = int(pr.get("stock_holder_count") or 0)
            holder_txt = f"工商股东 {pr.get('holder_count', 0)} 名" + (f" / 流通股东 {sh_cnt} 名" if sh_cnt else "")
            l4_cross.append({
                "dimension": "工商登记资本核对",
                "signal": f"注册资本 {pr.get('reg_capital', '-')}｜实缴 {pr.get('paid_capital', '-')}｜{holder_txt}",
                "severity": "提示参考",
                "note": "对比公开融资轮次与工商注册/实缴资本结构，核查资本到位率与股权治理底座。",
            })
            div_sev = "高关注" if (sx > 0 or lim > 0 or ex_cur > 0) else ("中关注" if (mort > 0 or jd_cur > 0 or kt_cur > 0) else "提示参考")
            verdict = str(pr.get("risk_verdict") or "常规关注")
            l4_cross.append({
                "dimension": "当前存续 vs 历史司法/抵质押背离校验",
                "signal": (
                    f"{verdict}｜失信 {sx} / 限高 {lim} / 动产抵押 {mort} 笔｜"
                    f"被执行 近12月 {ex_cur} 条（历史 {ex_hist} / 累计 {ex}）｜"
                    f"裁判文书 近12月 {jd_cur} 份（累计 {jd}）｜开庭公告 近期 {kt_cur} 条（累计 {kt}）"
                ),
                "severity": div_sev,
                "note": "严格区分近12个月当前存续风险与12个月前历史陈案，避免单一热度指标或历史旧案误判当下履约状态。",
            })

    scale_map = {str(x.get("label") or ""): str(x.get("value") or "-") for x in (model.get("scale_kv") or []) if isinstance(x, Mapping)}
    staff_txt = scale_map.get("人员规模") or "-"
    rev_txt = scale_map.get("年营业额") or "-"
    scale_parts = [p for p in (f"人员规模 {staff_txt}" if staff_txt != "-" else "", f"年营业额 {rev_txt}" if rev_txt != "-" else "") if p]
    scale_summary = "、".join(scale_parts) if scale_parts else "-"
    tax_rows = list(model.get("tax_quals") or [])
    tax_names: List[str] = []
    for t in tax_rows:
        nm = str(t.get("qual_name") or t.get("资质全称") or t.get("grade") or t.get("name") or "").strip()
        if nm and nm != "-" and nm not in tax_names:
            tax_names.append(nm)
    tax_grade = ("、".join(tax_names[:2]) + (f"（共 {len(tax_rows)} 项）" if len(tax_rows) > 2 else "")) if tax_names else (f"{len(tax_rows)} 项" if tax_rows else "-")

    peer_benchmark = build_peer_benchmark(similar_projects, latest_subject_round=str(latest_round))

    summary_kpis: Dict[str, Any] = {
        "financing_count": len(financing),
        "financing_rounds": len(financing),
        "avg_interval_months": f"{avg_interval_months} 个月" if avg_interval_months is not None else "-",
        "latest_round": latest_round,
        "repeat_investors_count": len(repeat_investors),
        "ranking_count": len(rankings),
        "national_rankings": national_ranks,
        "scale_summary": scale_summary,
        "tax_grade": tax_grade,
        "rank_years_span": f"{rank_years[0]}–{rank_years[-1]}" if len(rank_years) >= 2 else (rank_years[0] if rank_years else "-"),
        "peak_neg_month": f"{peak_neg_month}（{peak_neg_val} 条）" if peak_neg_val > 0 else "无负面峰值",
        "total_neg_12m": total_neg,
        "similar_peers_count": peer_benchmark.get("total_peers", 0),
        "peer_listed_count": peer_benchmark.get("listed_count", 0),
        "peer_top_region": peer_benchmark.get("top_regions_text", "-"),
        "peer_top_stage": peer_benchmark.get("top_stage_text", "-"),
    }
    if deep_probe_enabled:
        summary_kpis["l4_checks"] = len(l4_cross)

    return {
        "deep_probe_enabled": bool(deep_probe_enabled),
        "dry_run": bool(dry_run),
        "methodology": "融资节奏、复投机构、榜单级别、同赛道相似项目对标与负面拐点拆解" + ("，并结合工商与司法记录核对。" if deep_probe_enabled else "。"),
        "summary_kpis": summary_kpis,
        "repeat_investors": repeat_investors,
        "peer_benchmark": peer_benchmark,
        "l4_cross_checks": l4_cross,
    }
