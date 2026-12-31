#!/usr/bin/env python3
"""Offline interactive Enterprise Operation Pulse, Rankings & Financing Timeline HTML generator."""
from __future__ import annotations

import html
import json
import pathlib
from typing import Any, Dict, List, Mapping

from operation_pulse_model import build_operation_pulse_model
from static_charts import embed_static_charts


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _chart_block(title: str, chart_type: str, spec: Dict[str, Any]) -> str:
    spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    return (
        '<div class="chart-card">'
        f'<div class="panel-title">{_esc(title)}</div>'
        f'<div class="chart-canvas" data-chart="{_esc(chart_type)}" data-spec="{spec_json}"></div>'
        '</div>'
    )


def render_operation_pulse_html(payload: Mapping[str, Any]) -> str:
    """Render standalone offline Enterprise Operation Pulse & Financing Timeline HTML."""
    core = payload.get("core_analysis") or {}
    model = core.get("operation_pulse") or build_operation_pulse_model(
        payload, dry_run=bool((payload.get("data_source") or {}).get("dry_run"))
    )
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""

    from operation_forensics import build_operation_forensics
    forensics = core.get("operation_forensics") or build_operation_forensics(
        model,
        deep_probe_enabled=bool(((payload.get("data_source") or {}).get("enabled_modules") or {}).get("deep_probe_enabled", True)),
        dry_run=bool((payload.get("data_source") or {}).get("dry_run")),
    )
    deep_on = bool(forensics.get("deep_probe_enabled", True))
    fkpis = forensics.get("summary_kpis") or {}
    pb = forensics.get("peer_benchmark") if isinstance(forensics.get("peer_benchmark"), Mapping) else {}

    charts: List[str] = []
    if model.get("sentiment"):
        charts.append(
            _chart_block(
                "舆情情感分布（消极严格单列）",
                "pie",
                {"type": "pie", "donut": True, "data": [{"name": s["type"], "value": s["count"]} for s in model["sentiment"]]},
            )
        )
    if model.get("sentiment_trend"):
        st = model["sentiment_trend"]
        charts.append(
            _chart_block(
                "近 12 个月舆情趋势（积极 vs 消极）",
                "line",
                {
                    "type": "line",
                    "area": False,
                    "x": [t["month"] for t in st],
                    "series": [
                        {"name": "积极", "data": [t["pos"] for t in st]},
                        {"name": "消极", "data": [t["neg"] for t in st]},
                    ],
                },
            )
        )
    ranks = [r for r in (model.get("rankings") or []) if r.get("rank_num") is not None]
    if ranks:
        top_rk = ranks[:8][::-1]
        charts.append(
            _chart_block(
                "行业上榜排名记录（数值越小越靠前）",
                "bar",
                {"type": "bar", "orient": "h", "names": [r["list_name"][:16] for r in top_rk], "values": [r["rank_num"] for r in top_rk]},
            )
        )
    if pb.get("financing_stage_dist"):
        charts.append(
            _chart_block(
                f"同类项目融资阶段分布（共 {pb.get('total_peers', 0)} 家）",
                "pie",
                {
                    "type": "pie",
                    "donut": True,
                    "data": [{"name": str(x["stage"]), "value": int(x["count"])} for x in pb["financing_stage_dist"]],
                },
            )
        )
    geo_known_chart = [x for x in (pb.get("geo_concentration") or []) if x.get("region") != "未显式标注地区"][:8]
    if geo_known_chart:
        g_rev = geo_known_chart[::-1]
        charts.append(
            _chart_block(
                "同类项目地域集聚 TOP8（按企业名属地线索）",
                "bar",
                {"type": "bar", "orient": "h", "names": [str(x["region"]) for x in g_rev], "values": [int(x["count"]) for x in g_rev]},
            )
        )
    if not charts:
        qr = (payload.get("data_source") or {}).get("quality_report") or {}
        cov = int(qr.get("coverage_pct") or 0)
        pop, tot = qr.get("populated_sections", 0), qr.get("total_sections", 0)
        charts.append(
            _chart_block(
                "经营维度证据覆盖度（缺失章节不推断经营正常）",
                "gauge",
                {"type": "gauge", "value": cov, "max": 100, "level": f"覆盖 {cov}%（{pop}/{tot} 节）"},
            )
        )
    charts_html = f'<div class="chart-grid">{"".join(charts)}</div>'

    kpi_html = "".join(
        f'<div class="kpi"><div class="kl">{_esc(k["label"])}</div>'
        f'<div class="kv">{_esc(k["value"])}</div>'
        f'<div class="kh">{_esc(k["hint"])}</div></div>'
        for k in model.get("kpis") or []
    )
    disc_html = '<div class="notice">' + "".join(f'<div>• {_esc(d)}</div>' for d in model.get("disclosures") or []) + "</div>"

    def _badges(items: List[str], cls: str = "badge") -> str:
        if not items:
            return '<span style="color:#64748b;font-size:13px;">未返回标签记录</span>'
        return "".join(f'<span class="{cls}">{_esc(x)}</span>' for x in items)

    fin_rows = "".join(
        f'<tr><td><code>{_esc(f["date"])}</code></td><td><span class="badge">{_esc(f["round"])}</span></td><td><strong>{_esc(f["amount"])}</strong></td><td>{_esc(f["investors"])}</td></tr>'
        for f in model.get("financing") or []
    ) or '<tr><td colspan="4" style="color:#64748b;">当前未返回融资历程记录。</td></tr>'

    tax_rows = "".join(
        f'<tr><td><strong>{_esc(t["qual_name"])}</strong></td><td>{_esc(t["taxpayer"])}</td><td><code>{_esc(t["tax_id"])}</code></td><td>{_esc(t["valid_from"])} ~ {_esc(t["valid_to"])}</td></tr>'
        for t in model.get("tax_quals") or []
    ) or '<tr><td colspan="4" style="color:#64748b;">当前未返回税务认定资质。</td></tr>'

    rank_all = list(model.get("rankings") or [])
    rank_rows_html = "".join(
        f'<tr><td><strong>{_esc(r["list_name"])}</strong></td><td>{_esc(r["list_type"])}</td>'
        f'<td><span class="badge">{_esc(r["rank_display"])}</span></td><td>{_esc(r["year"])}</td>'
        f'<td>{_esc(r["level"])}</td><td>{_esc(r["issuer"])}</td></tr>'
        for r in rank_all
    ) or '<tr><td colspan="6" style="color:#64748b;">当前未返回上榜记录。</td></tr>'

    ent_prof = core.get("enterprise_profile") if isinstance(core.get("enterprise_profile"), Mapping) else {}
    ent_badges = list(ent_prof.get("badges") or [])
    biz_tags = list(ent_prof.get("business_tags") or [])[:24]

    enriched_peers = list(pb.get("enriched_peers") or [])
    sim_rows = "".join(
        f'<tr><td><strong>{_esc(s["project"])}</strong></td><td>{_esc(s["company"])}</td>'
        f'<td><span class="badge">{_esc(s["round"])}</span></td><td>{_esc(s.get("stage", "-"))}</td>'
        f'<td>{_esc(s.get("region_clue", "-"))}</td><td>{_esc(s["summary"])}</td></tr>'
        for s in (enriched_peers if enriched_peers else model.get("similar_projects") or [])
    ) or '<tr><td colspan="6" style="color:#64748b;">当前未返回相似项目样本。</td></tr>'

    peer_bench_html = ""
    if int(pb.get("total_peers") or 0) > 0:
        stage_tr = "".join(
            f'<tr><td><strong>{_esc(x["stage"])}</strong></td><td>{_esc(x["count"])} 家</td><td><span class="badge">{_esc(x["share_text"])}</span></td><td>{_esc(x["examples"])}</td></tr>'
            for x in (pb.get("financing_stage_dist") or [])
        ) or '<tr><td colspan="4" style="color:#64748b;">暂无阶段分布记录。</td></tr>'
        geo_tr = "".join(
            f'<tr><td><strong>{_esc(x["region"])}</strong></td><td>{_esc(x["count"])} 家</td><td><span class="badge">{_esc(x["share_text"])}</span></td><td>{_esc(x["examples"])}</td></tr>'
            for x in (pb.get("geo_concentration") or [])[:8]
        ) or '<tr><td colspan="4" style="color:#64748b;">暂无地域分布记录。</td></tr>'
        peer_bench_html = (
            '<div class="card">'
            f'<div class="panel-title">同类项目基准对标（聚合全量已返 {pb.get("total_peers", 0)} 家同行）</div>'
            f'<div style="font-size:12.5px;color:var(--muted);margin-bottom:10px;">{_esc(pb.get("summary_text"))}</div>'
            '<div class="kpi-grid" style="margin-bottom:12px;">'
            f'<div class="kpi"><div class="kl">归集相似项目</div><div class="kv">{pb.get("total_peers", 0)} 家</div><div class="kh">自动聚合全量已返相似赛道样本</div></div>'
            f'<div class="kpi"><div class="kl">已上市 / 新三板标杆</div><div class="kv">{pb.get("listed_count", 0)} 家</div><div class="kh">占比 {_esc(pb.get("listed_ratio_text", "-"))}</div></div>'
            f'<div class="kpi"><div class="kl">主导融资阶段</div><div class="kv" style="font-size:16px;">{_esc(pb.get("top_stage_text", "-"))}</div><div class="kh">并购/战投及后期 {pb.get("strategic_or_late_count", 0)} 家</div></div>'
            f'<div class="kpi"><div class="kl">地域集聚 Top3 占比</div><div class="kv">{_esc(pb.get("geo_top3_share_text", "-"))}</div><div class="kh">{_esc(pb.get("top_regions_text", "-"))}</div></div>'
            '</div>'
            '<div class="chart-grid">'
            f'<div><div style="font-size:12.5px;font-weight:700;margin-bottom:6px;color:var(--navy);">融资阶段分布结构</div><table><thead><tr><th>阶段分组</th><th>家数</th><th>占比推算</th><th>代表项目</th></tr></thead><tbody>{stage_tr}</tbody></table></div>'
            f'<div><div style="font-size:12.5px;font-weight:700;margin-bottom:6px;color:var(--navy);">地域集聚分布（企业名属地线索）</div><table><thead><tr><th>地区线索</th><th>家数</th><th>占比推算</th><th>代表项目</th></tr></thead><tbody>{geo_tr}</tbody></table></div>'
            '</div>'
            '</div>'
        )

    l4_tbl_html = ""
    if deep_on and forensics.get("l4_cross_checks"):
        l4_rows_html = "".join(
            f'<tr><td><strong>{_esc(x["dimension"])}</strong></td><td><span class="badge-hot">{_esc(x["severity"])}</span></td><td>{_esc(x["signal"])}</td><td>{_esc(x["note"])}</td></tr>'
            for x in forensics["l4_cross_checks"]
        )
        l4_tbl_html = f'<table style="margin-top:10px;"><thead><tr><th>多维核验维度</th><th>关注级</th><th>客观信号</th><th>核验提示</th></tr></thead><tbody>{l4_rows_html}</tbody></table>'
    forensic_card_html = (
        '<div class="card">'
        f'<div class="panel-title">{"深度资本拆解与工商司法风险背离核验" if deep_on else "深度资本节奏与复投结构拆解"}</div>'
        '<div class="kpi-grid">'
        f'<div class="kpi"><div class="kl">平均融资间隔 / 最新轮次</div><div class="kv">{_esc(fkpis.get("avg_interval_months", "-"))}</div><div class="kh">最新轮次：{_esc(fkpis.get("latest_round", "-"))}</div></div>'
        f'<div class="kpi"><div class="kl">复投机构 / 高级榜单</div><div class="kv">{fkpis.get("repeat_investors_count", 0)} 家 / {fkpis.get("national_rankings", 0)} 项</div><div class="kh">上榜跨度：{_esc(fkpis.get("rank_years_span", "-"))}</div></div>'
        f'<div class="kpi"><div class="kl">近12月负面峰值月</div><div class="kv">{_esc(fkpis.get("peak_neg_month", "-"))}</div><div class="kh">近12月累计负面 {fkpis.get("total_neg_12m", 0)} 条</div></div>'
        '</div>'
        f'{l4_tbl_html}'
        '</div>'
    )

    extra_tags = (model.get("recent_quals") or []) + (model.get("product_tags") or []) + ent_badges + biz_tags
    # Deduplicate preserving order
    seen_et: set[str] = set()
    uniq_extra_tags: List[str] = []
    for tg in extra_tags:
        if tg and tg not in seen_et:
            seen_et.add(tg)
            uniq_extra_tags.append(tg)

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(model.get('subject_name'))} · 企业经营脉搏与资本动向看板</title>
<style>
:root{{--bg:#f4f7fb;--card:#fff;--ink:#0f172a;--muted:#475569;--navy:#0b3768;--accent:#0284c7;--border:#dbe3ef;--amber-bg:#fef3c7;--amber-fg:#92400e;--badge:#e8f1fa;--badge-fg:#0b3768;}}
body.theme-dark{{--bg:#0b1220;--card:#111a2e;--ink:#e2e8f0;--muted:#94a3b8;--navy:#1e3a5f;--accent:#38bdf8;--border:#24324d;--amber-bg:#3b2d12;--amber-fg:#fcd34d;--badge:#1b2c48;--badge-fg:#93c5fd;}}
*{{box-sizing:border-box;}}body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.55;}}
.topbar{{background:var(--navy);color:#fff;padding:18px 28px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;}}
.topbar h1{{margin:0;font-size:20px;}}.topbar .sub{{font-size:12px;opacity:.85;margin-top:4px;}}
.actions{{display:flex;gap:8px;}}.btn{{border:1px solid rgba(255,255,255,.3);background:rgba(255,255,255,.12);color:#fff;padding:6px 12px;border-radius:6px;cursor:pointer;font-size:12px;}}
.wrap{{max-width:1280px;margin:0 auto;padding:20px;display:flex;flex-direction:column;gap:16px;}}
.notice{{background:var(--amber-bg);color:var(--amber-fg);border-left:4px solid #d97706;padding:10px 14px;border-radius:8px;font-size:12.5px;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;}}
.kl{{font-size:12px;color:var(--muted);}}.kv{{font-size:21px;font-weight:700;color:var(--navy);margin:4px 0;}}body.theme-dark .kv{{color:var(--accent);}}.kh{{font-size:11.5px;color:var(--muted);}}
.chart-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:16px;}}
.chart-card,.card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:15px;}}
.panel-title{{font-weight:700;color:var(--navy);font-size:14px;margin-bottom:10px;border-bottom:2px solid var(--border);padding-bottom:6px;}}
body.theme-dark .panel-title{{color:var(--accent);}}
.chart-canvas{{width:100%;height:280px;}}
.tags-wrap{{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;}}
.badge{{display:inline-block;padding:3px 9px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:12px;}}
.badge-hot{{display:inline-block;padding:3px 9px;border-radius:999px;background:#fef3c7;color:#92400e;font-size:12px;}}
table{{width:100%;border-collapse:collapse;font-size:13px;}}th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;}}td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
@media print{{.actions{{display:none !important;}}}}
</style>
</head>
<body>
<div class="topbar">
  <div>
    <h1>{_esc(model.get('subject_name'))} · 企业经营脉搏与资本运作看板</h1>
    <div class="sub">生成时间：{_esc(model.get('generated_at'))} | {'涵盖全量榜单排名、融资轮次、近期动向、税务认定、近期及历史风险与舆情情感' if deep_on else '涵盖全量榜单排名、融资轮次、近期动向、税务认定与舆情情感'} | 离线自包含</div>
  </div>
  <div class="actions">
    <button class="btn" onclick="document.body.classList.toggle('theme-dark')">深浅切换</button>
    <button class="btn" onclick="window.print()">打印/导出 PDF</button>
  </div>
</div>
<div class="wrap">
  {disc_html}
  <div class="kpi-grid">{kpi_html}</div>
  {charts_html}
  {peer_bench_html}
  {forensic_card_html}
  <div class="card">
    <div class="panel-title">经营动向标签、主体认定资质与业务赛道</div>
    <div style="font-size:12px;color:var(--muted);margin-bottom:4px;">近期经营动向：</div>
    <div class="tags-wrap">{_badges(model.get('trend_tags') or [], 'badge-hot')}</div>
    <div style="font-size:12px;color:var(--muted);margin-bottom:4px;">主体荣誉、近期新获资质与核心业务产品标签：</div>
    <div class="tags-wrap">{_badges(uniq_extra_tags)}</div>
  </div>
  <div class="card"><div class="panel-title">企业权威榜单全量明细（共 {len(rank_all)} 项）</div><table><thead><tr><th>榜单名称</th><th>榜单类型</th><th>排名</th><th>发布年份</th><th>级别</th><th>发布单位</th></tr></thead><tbody>{rank_rows_html}</tbody></table></div>
  <div class="card"><div class="panel-title">融资历程时间线（共 {len(model.get('financing') or [])} 轮）</div><table><thead><tr><th>融资时间</th><th>轮次</th><th>金额</th><th>投资方</th></tr></thead><tbody>{fin_rows}</tbody></table></div>
  <div class="card"><div class="panel-title">税务认定资质与相似项目全量明细（共 {len(enriched_peers) if enriched_peers else len(model.get('similar_projects') or [])} 家）</div>
    <table><thead><tr><th>资质全称</th><th>纳税人名称</th><th>税号</th><th>有效期</th></tr></thead><tbody>{tax_rows}</tbody></table>
    <table style="margin-top:12px;"><thead><tr><th>相似项目</th><th>所属企业</th><th>最新轮次</th><th>融资阶段分组</th><th>属地线索</th><th>概述</th></tr></thead><tbody>{sim_rows}</tbody></table>
  </div>
</div>
<script>{vendor_js}</script>
<script>
(function(){{
  if(typeof echarts==='undefined'||typeof handaasChartOption!=='function')return;
  document.querySelectorAll('.chart-frame').forEach(function(frame){{
    var c=frame.querySelector('.chart-canvas');if(!c)return;
    try{{
      var opt=handaasChartOption(JSON.parse(c.getAttribute('data-spec')||'null'));
      if(!opt)return;
      var ch=echarts.init(c);ch.setOption(opt);
      frame.setAttribute('data-chart-state','ready');
    }}catch(e){{}}
  }});
}})();
</script>
</body>
</html>"""
    if 'class="chart-canvas"' in html_doc:
        return embed_static_charts(html_doc, vendor_path)
    return html_doc


def write_operation_pulse_html(payload: Mapping[str, Any], output_path: str | pathlib.Path) -> pathlib.Path:
    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_operation_pulse_html(payload), encoding="utf-8")
    return out
