#!/usr/bin/env python3
"""Multi-format V2 deliverables for enterprise-operation-skill scenarios (`compare`, `growth`) + Word DOCX for all modes.

Produces synchronized deliverables reusing institutional design tokens, offline ECharts SVG
pre-rendering, and batched 2x Retina Playwright rasterization for editable Word (.docx):
  1. Single Flagship Dual-Mode HTML (Interactive Board + native @media print A4/PDF)
  2. Multi-Sheet Excel Workbook (.xlsx)
  3. Editable Word Report (.docx) with full-bleed cover & embedded 2x Retina charts
  4. Executive IM Markdown Brief (.md)
"""
from __future__ import annotations

from report_wording import wording

import html as _html
import io
import json
import pathlib
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
import openpyxl

from deliver_operation_workbook import _banner, _SEC_FONT, _table
from operation_scenarios import get_scenario_meta, resolve_scenario_mode
from risk_time_split import render_risk_dual_track_html
from static_charts import embed_static_charts
from v2_visual_kit import (
    DOMAIN_GLOSSARY,
    V2_ENHANCE_CSS,
    _extract_caliber,
    get_domain_glossary,
    highlight_conclusion_html,
    highlight_conclusion_markdown,
    sanitize_scope_copy,
)


def _get_scenario_glossary(mode: str, *, deep_on: bool = True) -> List[Tuple[str, str]]:
    items = list(_SCENARIO_GLOSSARY.get(mode) or [])
    if deep_on:
        return items
    return [(t, d) for t, d in items if t != "近期与历史风险记录"]

# --------------------------------------------------------------------------- #
# Scenario-specific Glossaries
# --------------------------------------------------------------------------- #

_SCENARIO_GLOSSARY: Dict[str, List[Tuple[str, str]]] = {
    "compare": [
        ("全量分页榜单与相似项目", "汇总公开榜单与同类项目。采集不完整的项目在对应汇总表注明已获取数量。"),
        ("共同列入的同类项目", "按所属企业和项目名称归并各企业的同类项目列表，列出共同出现的项目。"),
        ("五维经营实力雷达（相对得分）", "以参与对标企业中各维度的最高值为 100 分进行相对归一化计算的综合对照视图，反映对标组内部强弱分布，不代表全行业绝对排名。"),
        ("近期与历史风险记录", "严格以近 12 个月及当前存续态（优先核验层）与 12 个月前/已结历史记录（背景参考层）分列司法与抵押信息，避免新旧风险混为一谈。"),
        ("消极舆情绝对单列", "负面舆情严格按原始计数独立呈现并与 12 个月趋势联动，不以积极声量直接净额抵消。"),
        ("税务资质持续年限", "按公开税务一般纳税人/信用认定记录中最早生效日期起算至报告日，衡量企业规范纳税经营的连续稳定性。"),
    ],
    "growth": [
        ("商业成熟度定性", "经营阶段参考成立年限、人员规模、上榜及融资时间。现金流及营收另以正式披露核对。"),
        ("投资机构重复参与", "统计投资机构在不同轮次公开出现的次数，同系机构是否为同一投资主体需查原公告。"),
        ("同类项目对照", "聚合全量同类项目的融资阶段分布（已上市/新三板、战投并购、C轮及以上、A/B轮、早期）与地域集群，为投研估值与竞争壁垒提供参照系。"),
        ("非上市公开营业额口径偏差", "非上市企业的公开营业额区间为算法估算值，若与万人级人员规模、亿美元级融资或顶级榜单显著背离，须标注为估算口径偏差，严禁作真实营收估值依据。"),
        ("近期与历史风险记录", "严格区分近 12 个月新增被执行/裁判/公告/当年开庭与 12 个月前历史旧案；高研发科技企业涉诉需进一步核验原被告及知产维权属性。"),
        ("消极舆情拐点监测", "按月统计近 12 个月正面和负面报道，单列负面报道量并标注最多的月份。"),
    ],
}


# --------------------------------------------------------------------------- #
# Interactive Table & Chart Bootstrap JS
# --------------------------------------------------------------------------- #

_INTERACTIVE_JS = r"""
function filterTableRows(inputId, bodyId, selId, selCol){
  var q = (document.getElementById(inputId) ? document.getElementById(inputId).value : '').trim().toLowerCase();
  var sv = (selId && document.getElementById(selId)) ? document.getElementById(selId).value : '';
  var tbody = document.getElementById(bodyId);
  if(!tbody) return;
  var filtering = !!(q || sv);
  var shown = 0;
  tbody.querySelectorAll('tr').forEach(function(tr){
    if(tr.classList.contains('empty-row')) return;
    var okQ = !q || tr.textContent.toLowerCase().indexOf(q) >= 0;
    var okS = true;
    if(sv && typeof selCol === 'number'){
      var td = tr.children[selCol];
      okS = td ? td.textContent.trim().indexOf(sv) >= 0 : false;
    }
    var okFold = filtering || tr.getAttribute('data-expanded') === '1' || !tr.classList.contains('row-extra');
    var vis = okQ && okS && okFold;
    tr.style.display = vis ? 'table-row' : 'none';
    if(vis) shown++;
  });
  var pill = document.getElementById(bodyId + '_cnt');
  if(pill) pill.textContent = '当前显示 ' + shown + ' 条';
}

function toggleFoldRows(bodyId, btn){
  var tbody = document.getElementById(bodyId);
  if(!tbody) return;
  var nextOpen = btn.getAttribute('data-open') !== '1';
  btn.setAttribute('data-open', nextOpen ? '1' : '0');
  tbody.querySelectorAll('tr.row-extra').forEach(function(tr){
    tr.setAttribute('data-expanded', nextOpen ? '1' : '0');
    tr.style.display = nextOpen ? 'table-row' : 'none';
  });
  var tot = btn.getAttribute('data-total') || '';
  var lim = btn.getAttribute('data-limit') || '20';
  btn.textContent = nextOpen ? ('收起至前 ' + lim + ' 条') : ('展开全部 ' + tot + ' 条');
  var vis = 0;
  tbody.querySelectorAll('tr').forEach(function(tr){
    if(!tr.classList.contains('empty-row') && window.getComputedStyle(tr).display !== 'none') vis++;
  });
  var pill = document.getElementById(bodyId + '_cnt');
  if(pill) pill.textContent = '当前显示 ' + vis + ' 条';
}

function exportScenarioCsv(tableId, filename){
  var tbl = document.getElementById(tableId);
  if(!tbl) return;
  var rows = [];
  tbl.querySelectorAll('tr').forEach(function(tr){
    if(tr.classList.contains('empty-row')) return;
    var cols = [];
    tr.querySelectorAll('th,td').forEach(function(cell){
      var t = (cell.textContent || '').replace(/\s+/g, ' ').trim().replace(/"/g, '""');
      cols.push('"' + t + '"');
    });
    if(cols.length) rows.push(cols.join(','));
  });
  var blob = new Blob(['\uFEFF' + rows.join('\n')], {type: 'text/csv;charset=utf-8;'});
  var a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(function(){ URL.revokeObjectURL(a.href); a.remove(); }, 300);
}

(function(){
  if(typeof echarts === 'undefined' || typeof handaasChartOption !== 'function') return;
  var charts = [];
  document.querySelectorAll('.chart-frame').forEach(function(frame){
    var c = frame.querySelector('.chart-canvas');
    if(!c) return;
    try{
      var spec = JSON.parse(c.getAttribute('data-spec') || 'null');
      var opt = handaasChartOption(spec);
      if(!opt) return;
      var inst = echarts.init(c);
      inst.setOption(opt);
      frame.setAttribute('data-chart-state', 'ready');
      charts.push(inst);
    }catch(e){}
  });
  if(charts.length){
    window.addEventListener('resize', function(){
      charts.forEach(function(ch){ try{ ch.resize(); }catch(e){} });
    });
  }
})();
"""


def _esc(val: Any) -> str:
    return _html.escape(str(val if val is not None else "-"), quote=True)


def _sec_head_html(num: str, title: str, subtitle: str = "", badge: str = "") -> str:
    sub_html = f'<p class="bv-sec-sub">{_esc(subtitle)}</p>' if subtitle else ""
    badge_html = f'<span class="v2-badge">{_esc(badge)}</span>' if badge else ""
    return (
        '<div class="bv-sec-head"><div>'
        f'<div class="bv-sec-title-row"><span class="bv-sec-num">{_esc(num)}</span><h2 class="bv-sec-h2">{_esc(title)}</h2></div>'
        f'{sub_html}'
        f'</div>{badge_html}</div>'
    )


def _caliber_bento_html(cf: Mapping[str, Any]) -> str:
    pts = [str(p).strip() for p in (cf.get("attention_points") or []) if str(p or "").strip()]
    attn_cards = "".join(
        f'<div class="bv-attn-item"><span class="bv-attn-num">{i:02d}</span><span>{highlight_conclusion_html(pt)}</span></div>'
        for i, pt in enumerate(pts, start=1)
    )
    attn_html = (
        '<div class="bv-cal-attn"><div class="bv-cal-k">需要注意的点</div>'
        f'<div class="bv-attn-grid">{attn_cards}</div></div>'
        if attn_cards else ""
    )
    return (
        '<div class="bv-bento-caliber">'
        '<div class="bv-cal-top">'
        f'<div class="bv-cal-box"><div class="bv-cal-k">数据范围</div><div class="bv-cal-v">{highlight_conclusion_html(cf.get("data_scope") or "-")}</div></div>'
        f'<div class="bv-cal-box ref"><div class="bv-cal-k">参考依据</div><div class="bv-cal-v">{highlight_conclusion_html(cf.get("reference_basis") or "-")}</div></div>'
        '</div>'
        f'{attn_html}'
        '</div>'
    )


def _hygiene_section_html(hyg: Mapping[str, Any]) -> str:
    raw_c = int(hyg.get("raw_records") or hyg.get("raw_count") or 0)
    cln_c = int(hyg.get("clean_records") or hyg.get("clean_count") or 0)
    ded_c = int(hyg.get("dedup_removed") or 0)
    ano_c = int(hyg.get("anomaly_count") or 0)
    funnel = (
        '<div class="bv-funnel">'
        f'<div class="bv-fcard"><div class="bv-flbl">原始采集记录</div><div class="bv-fval">{raw_c} 条</div></div>'
        f'<div class="bv-fcard ok"><div class="bv-flbl">清洗有效可用</div><div class="bv-fval">{cln_c} 条</div></div>'
        f'<div class="bv-fcard info"><div class="bv-flbl">去重归并拦截</div><div class="bv-fval">{ded_c} 条</div></div>'
        f'<div class="bv-fcard warn"><div class="bv-flbl">校准/标注异常</div><div class="bv-fval">{ano_c} 处</div></div>'
        '</div>'
    )
    findings = list(hyg.get("findings_and_actions") or [])
    cards = "".join(
        '<article class="bv-issue-card">'
        f'<div class="bv-issue-head"><span class="bv-issue-title">{_esc(it.get("问题类型") or "数据核查")}</span><span class="bv-issue-badge">已核查处理</span></div>'
        f'<div class="bv-issue-find"><strong>发现情况：</strong>{highlight_conclusion_html(it.get("发现情况") or "-")}</div>'
        f'<div class="bv-issue-fix"><strong>处理方式：</strong>{highlight_conclusion_html(it.get("处理方式") or "-")}</div>'
        '</article>'
        for it in findings
    )
    return funnel + f'<div class="bv-issue-grid">{cards}</div>'


def _glossary_html(glossary: Sequence[Tuple[str, str]]) -> str:
    items = "".join(
        f'<div class="bv-gloss-item"><div class="bv-gloss-term">{_esc(term)}</div><div class="bv-gloss-def">{_esc(defn)}</div></div>'
        for term, defn in glossary
    )
    return f'<div class="bv-gloss-grid">{items}</div>'


def _chart_card_html(title: str, subtitle: str, spec: Mapping[str, Any]) -> str:
    spec_json = _html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    sub = f'<div class="chart-sub">{_esc(subtitle)}</div>' if subtitle else ""
    return (
        '<div class="chart-card">'
        f'<div class="panel-title"><span>{_esc(title)}</span><span class="badge">矢量图表</span></div>'
        f'{sub}'
        f'<div class="chart-canvas" data-chart="{_esc(spec.get("type", "bar"))}" data-spec="{spec_json}"></div>'
        '</div>'
    )


def _exec_strip_html(cards: Sequence[Mapping[str, Any]], gen_date: str, pill: str) -> str:
    parts: List[str] = []
    for c in cards[:4]:
        tone = str(c.get("tone") or "navy")
        cls = f"exec-card tone-{tone}" if tone in ("accent", "warn", "ok") else "exec-card"
        parts.append(
            f'<article class="{cls}">'
            f'<div class="exec-head"><span class="exec-tag">{_esc(c.get("tag", "主要发现"))}</span>'
            f'<strong class="exec-title">{_esc(c.get("title", ""))}</strong></div>'
            f'<div class="exec-body">{highlight_conclusion_html(c.get("body", ""))}</div>'
            '</article>'
        )
    return (
        '<section class="exec-strip" id="v2-exec">'
        '<div class="exec-strip-head">'
        f'<span class="exec-strip-pill">{_esc(pill)}</span>'
        f'<span class="exec-strip-meta">数据生成日期：{_esc(gen_date)} ｜ 公开记录汇总</span>'
        '</div>'
        f'<div class="exec-grid">{"".join(parts)}</div>'
        '</section>'
    )


def _scenario_html_shell(
    *,
    title: str,
    subject_name: str,
    hero_sub: str,
    hero_pill: str,
    nav_links: Sequence[Tuple[str, str]],
    body_html: str,
    gen_date: str,
) -> str:
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""
    nav_html = (
        '<nav class="v2-quicknav" aria-label="板块快速导航"><div class="v2-quicknav-in">'
        '<span style="font-size:11.5px;font-weight:700;color:var(--muted);">板块直达：</span>'
        + "".join(f'<a class="v2-qlink" href="{h}">{_esc(l)}</a>' for h, l in nav_links)
        + '</div></nav>'
    )
    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(subject_name)} · {_esc(title)}</title>
<style>
:root {{
  --bg:#f4f7fb; --card:#ffffff; --ink:#0f172a; --muted:#64748b;
  --navy:#0f3a6e; --accent:#0284c7; --border:#dbe5f0; --badge:#e8f2fc; --badge-fg:#0b4f94;
}}
body.theme-dark {{
  --bg:#09111f; --card:#101c30; --ink:#e2e8f0; --muted:#94a3b8;
  --navy:#1d4ed8; --accent:#38bdf8; --border:#1e304d; --badge:#172b4d; --badge-fg:#93c5fd;
}}
*{{box-sizing:border-box;}}
html{{scroll-behavior:smooth;}}
body{{margin:0;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;background:var(--bg);color:var(--ink);line-height:1.55;}}
.topbar{{background:linear-gradient(120deg,#082040,#0f4c81 62%,#0284c7);color:#fff;padding:20px 26px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:14px;}}
.topbar-title-row{{display:flex;align-items:center;gap:10px;flex-wrap:wrap;}}
.topbar h1{{margin:0;font-size:20.5px;letter-spacing:.2px;}}
.hero-pill{{background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.32);color:#fff;padding:2px 10px;border-radius:999px;font-size:11px;font-weight:700;}}
.sub{{font-size:12px;opacity:.9;margin-top:5px;}}
.actions{{display:flex;gap:8px;flex-wrap:wrap;}}
.btn{{border:1px solid rgba(255,255,255,.35);background:rgba(255,255,255,.12);color:#fff;padding:7px 12px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn:hover{{background:rgba(255,255,255,.24);}}
.btn-primary{{background:#ffffff;color:#0b2952;border-color:#ffffff;font-weight:700;}}
.btn-mini{{border:1px solid var(--border);background:var(--bg);color:var(--ink);padding:4px 10px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn-mini:hover{{background:var(--navy);color:#fff;border-color:var(--navy);}}
.wrap{{max-width:1380px;margin:0 auto;padding:18px 20px 44px;display:flex;flex-direction:column;gap:16px;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;}}
.kpi{{background:var(--bg);border:1px solid var(--border);border-top:3px solid var(--navy);border-radius:10px;padding:13px 15px;}}
.kpi .label{{font-size:12px;color:var(--muted);font-weight:600;}}
.kpi .val{{font-size:20px;font-weight:800;color:var(--navy);margin:4px 0;font-variant-numeric:tabular-nums;}}
body.theme-dark .kpi .val{{color:var(--accent);}}
.kpi .hint{{font-size:11.5px;color:var(--muted);line-height:1.45;}}
.chart-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;}}
@media (max-width:920px){{.chart-grid{{grid-template-columns:1fr;}}}}
.chart-card,.card{{background:var(--card);border:1px solid var(--border);border-radius:11px;padding:16px 18px;scroll-margin-top:56px;}}
.panel-title{{font-weight:700;color:var(--navy);font-size:14px;margin-bottom:8px;border-bottom:2px solid var(--border);padding-bottom:6px;display:flex;justify-content:space-between;align-items:center;gap:8px;}}
body.theme-dark .panel-title{{color:var(--accent);}}
.chart-sub{{font-size:11.5px;color:var(--muted);margin:-2px 0 8px;}}
.chart-canvas{{width:100%;height:300px;}}
.card-head-row{{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px;}}
.filter-bar{{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:10px;}}
.filter-bar input[type="search"],.filter-bar select{{padding:6px 10px;border:1px solid var(--border);border-radius:6px;background:var(--card);color:var(--ink);font-size:12.5px;}}
.filter-bar input[type="search"]{{min-width:240px;}}
.cnt-pill{{font-size:11.5px;color:var(--muted);margin-left:auto;}}
.tags-wrap{{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 10px;}}
table{{width:100%;border-collapse:collapse;font-size:12.5px;}}
th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;font-weight:600;white-space:nowrap;}}
td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
tbody tr:nth-child(even){{background:rgba(148,163,184,.05);}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11px;font-weight:600;white-space:nowrap;}}
.pill-ok{{display:inline-block;padding:2px 8px;border-radius:999px;background:#dcfce7;color:#166534;font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-warn{{display:inline-block;padding:2px 8px;border-radius:999px;background:#fef3c7;color:#92400e;font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-risk{{display:inline-block;padding:2px 8px;border-radius:999px;background:#fee2e2;color:#b91c1c;font-size:11px;font-weight:700;white-space:nowrap;}}
.row-extra{{display:none;}}tr.row-extra[data-expanded="1"],tr.row-extra[data-open="1"]{{display:table-row;}}
.num-col{{text-align:right;font-variant-numeric:tabular-nums;font-weight:600;white-space:nowrap;}}
.dual-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:14px;margin-top:10px;}}
{V2_ENHANCE_CSS}
@media print{{
  .row-extra{{display:table-row !important;}}
  .chart-grid{{grid-template-columns:repeat(2,minmax(0,1fr)) !important;gap:10px !important;}}
  .chart-frame{{height:240px !important;}}
}}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <div class="topbar-title-row">
      <h1>{_esc(subject_name)} · {_esc(title)}</h1>
      <span class="hero-pill">{_esc(hero_pill)}</span>
    </div>
    <div class="sub">{_esc(hero_sub)}</div>
  </div>
  <div class="actions">
    <button class="btn" onclick="document.body.classList.toggle('theme-dark')">深浅切换</button>
    <button class="btn btn-primary" onclick="window.print()">打印 / 导出 PDF</button>
  </div>
</header>
{nav_html}
<main class="wrap">
{body_html}
<footer class="v2-print-footer">{_esc(subject_name)} · {_esc(title)}（A4 规范打印视图） · 生成日期 {_esc(gen_date)}</footer>
</main>
<script>{vendor_js}</script>
<script>{_INTERACTIVE_JS}</script>
</body>
</html>"""
    if 'class="chart-canvas"' in doc:
        return embed_static_charts(doc, vendor_path)
    return doc


# --------------------------------------------------------------------------- #
# 1A. Compare Scenario HTML Renderer
# --------------------------------------------------------------------------- #

def render_compare_cockpit_html(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("operation_compare") or {}
    comps: List[Dict[str, Any]] = list(m.get("competitors") or [])
    overlaps: List[Dict[str, Any]] = list(m.get("overlapping_peers") or [])
    exclusives: List[Dict[str, Any]] = list(m.get("exclusive_peers") or [])
    all_ranks: List[Dict[str, Any]] = list(m.get("all_rankings") or [])
    all_fin: List[Dict[str, Any]] = list(m.get("all_financing") or [])
    all_tax: List[Dict[str, Any]] = list(m.get("all_tax_rows") or [])
    kpis = m.get("kpis") or {}
    charts = m.get("charts") or {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    sname = str(m.get("subject_name") or (payload.get("subject") or {}).get("enterprise") or "企业经营横向对标")

    sec = 0

    def _sh(title: str, sub: str = "", badge: str = "") -> str:
        nonlocal sec
        sec += 1
        return _sec_head_html(f"{sec:02d}", title, sub, badge)

    blocks: List[str] = []
    blocks.append(_exec_strip_html(m.get("executive_highlights") or [], gen_date, "核心横向对标研判摘要"))

    # 01 Caliber
    blocks.append(
        '<section class="card" id="sec-caliber">'
        + _sh("口径与边界", "明确对标企业范围、全量分页覆盖、风险时效分层与使用边界", "数据范围 · 参考依据 · 注意事项")
        + _caliber_bento_html(m.get("caliber_formal") or {})
        + '</section>'
    )

    # 02 Data Issues & Hygiene
    blocks.append(
        '<section class="card" id="sec-hygiene">'
        + _sh("数据问题发现以及处理方式", sanitize_scope_copy((m.get("data_hygiene") or {}).get("summary_text") or ""), "透明披露 · 自动净化")
        + _hygiene_section_html(m.get("data_hygiene") or {})
        + '</section>'
    )

    # 03 Dual-Track Risk Head-to-Head
    risk_tr = "".join(
        f'<tr><td><strong>{_esc(c["short_name"])}</strong><div style="font-size:11px;color:var(--muted);">切分点：{_esc(c["risk"]["cutoff_date"])}</div></td>'
        f'<td><span class="{"pill-risk" if c["risk"]["enf_current"] > 0 else ("pill-warn" if c["risk"]["jd_current"] > 0 else "pill-ok")}">{_esc(c["risk"]["verdict"])}</span></td>'
        f'<td class="num-col">{c["risk"]["enf_current"]} / {c["risk"]["enf_historical"]}</td>'
        f'<td class="num-col">{c["risk"]["jd_current"]} / {c["risk"]["jd_total"]}</td>'
        f'<td class="num-col">{c["risk"]["ca_current"]} / {c["risk"]["ca_total"]}</td>'
        f'<td class="num-col">{c["risk"]["kt_current"]} / {c["risk"]["kt_total"]}</td>'
        f'<td class="num-col">{c["risk"]["dishonest"]} / {c["risk"]["limited"]} / {c["risk"]["mortgage"]}</td></tr>'
        for c in comps
    ) or '<tr class="empty-row"><td colspan="7" style="color:var(--muted);">暂无风险对比记录。</td></tr>'

    dual_cards = "".join(
        f'<div><div style="font-size:13px;font-weight:800;color:var(--navy);margin-bottom:4px;">{_esc(c["name"])}</div>'
        + (render_risk_dual_track_html(c["risk"].get("dual_raw") or {}) or '<div style="font-size:12px;color:var(--muted);padding:10px;border:1px solid var(--border);border-radius:8px;">当前及历史公开维度均未检出异常或涉诉记录。</div>')
        + '</div>'
        for c in comps
    )
    deep_on = bool(
        m.get("deep_probe_enabled")
        if "deep_probe_enabled" in m
        else ((ds.get("enabled_modules") or {}).get("deep_probe_enabled", True))
    )
    if deep_on:
        blocks.append(
            '<section class="card" id="sec-risk">'
            + _sh("风险时效分层对比（当前存续 / 近12月 vs 历史已结）", "横向对照各主体近12个月新增实质风险与12个月前历史陈案，严禁新旧混谈", "当前风险 · 历史风险双轨")
            + '<table><thead><tr><th>对标主体</th><th>综合风险分层定性</th><th>被执行(近12月/历史)</th><th>裁判文书(近12月/累计)</th><th>法院公告(近12月/累计)</th><th>开庭公告(近期/累计)</th><th>失信/限高/动产抵押</th></tr></thead>'
            + f'<tbody>{risk_tr}</tbody></table>'
            + f'<div class="dual-grid">{dual_cards}</div>'
            + '</section>'
        )

    # 04 Panoramic Matrix + 6 Visual Charts
    rk_breakdown_hint = " ｜ ".join(f"{c['short_name']} {c['rankings_fetched']}项" for c in comps)
    kpi4_html = (
        f'<div class="kpi"><div class="label">近12月新增被执行 / 历史</div><div class="val">{kpis.get("combined_current_enf", 0)} / {kpis.get("combined_hist_enf", 0)} 条</div><div class="hint">合计失信 {sum(c["risk"]["dishonest"] for c in comps)} / 限高 {sum(c["risk"]["limited"] for c in comps)} / 抵押 {sum(c["risk"]["mortgage"] for c in comps)}</div></div>'
        if deep_on
        else f'<div class="kpi"><div class="label">公开融资轮次合计</div><div class="val">{kpis.get("combined_financing", 0)} 轮</div><div class="hint">覆盖参与对标企业全量历史公开融资</div></div>'
    )
    kpi_html = (
        '<div class="kpi-grid">'
        f'<div class="kpi"><div class="label">参与对标企业</div><div class="val">{kpis.get("enterprise_count", len(comps))} 家</div><div class="hint">{" ｜ ".join(c["short_name"] for c in comps)}</div></div>'
        f'<div class="kpi"><div class="label">全量权威榜单合计</div><div class="val">{kpis.get("combined_rankings", 0)} 项</div><div class="hint">{_esc(rk_breakdown_hint)}</div></div>'
        f'<div class="kpi"><div class="label">同类项目穿透</div><div class="val">{kpis.get("combined_peers_raw", 0)} 家（去重 {kpis.get("unique_peers", 0)}）</div><div class="hint">共同重叠生态竞品 {kpis.get("overlap_peers", 0)} 家</div></div>'
        f'{kpi4_html}'
        '</div>'
    )
    matrix_tr = "".join(
        f'<tr><td><strong>{_esc(c["name"])}</strong><div style="font-size:11px;color:var(--muted);">成立：{_esc(c["found_time"])} ｜ 发源地：{_esc(c["brand_origin"])} ｜ 标签：{_esc(c["badges_display"])}</div></td>'
        f'<td>{_esc(c["staff_scale"])}<div style="font-size:11px;color:var(--muted);">营业额：{_esc(c["annual_turnover"])}</div></td>'
        + (f'<td>{_esc(c["paid_capital"])}<div style="font-size:11px;color:var(--muted);">注册：{_esc(c["reg_capital"])}</div></td>' if deep_on else "")
        + f'<td class="num-col">{c["rankings_fetched"]}/{c["rankings_total"]} 项<div style="font-size:11px;color:var(--muted);">{_esc(c["best_rank_display"])}</div></td>'
        f'<td class="num-col">{c["financing_count"]} 轮<div style="font-size:11px;color:var(--muted);">最新：{_esc(c["latest_round"])}</div></td>'
        f'<td class="num-col">{c["similar_fetched"]}/{c["similar_total"]} 家<div style="font-size:11px;color:var(--muted);">上市标杆 {c["peer_listed_count"]} 家</div></td>'
        f'<td>{_esc(c["tax_count"])} 项<div style="font-size:11px;color:var(--muted);">始于 {_esc(c["tax_earliest"])}（约 {c["tax_years"]} 年）</div></td>'
        f'<td class="num-col">{c["sent_pos"]} / <span style="color:#b91c1c;">{c["sent_neg"]}</span><div style="font-size:11px;color:var(--muted);">负面约 {c["sent_neg_pct"]}%</div></td></tr>'
        for c in comps
    ) or '<tr class="empty-row"><td colspan="8" style="color:var(--muted);">暂无对标企业记录。</td></tr>'

    chart_cards = [
        _chart_card_html("五维经营实力相对雷达图" if deep_on else "四维经营实力相对雷达图", "按对标组最高值归一化（相对推算，满分100）", charts.get("radar") or {}),
        _chart_card_html("同类项目融资阶段结构对比", "全量拉取各主体同类项目横向比较", charts.get("stage_bar") or {}),
    ]
    if deep_on and charts.get("risk_dual_bar"):
        chart_cards.append(_chart_card_html("司法风险时效分层横向对比", "区分近12月新增与12月前历史记录", charts.get("risk_dual_bar") or {}))
    chart_cards.extend([
        _chart_card_html("近12个月积极舆情月度走势对比", "按自然月对比正面声量波动", charts.get("sentiment_pos_line") or {}),
        _chart_card_html("近12个月消极舆情独立走势对比", "负面舆情严格单列对比，不做抵消", charts.get("sentiment_neg_line") or {}),
    ])
    if charts.get("geo_bar"):
        chart_cards.append(_chart_card_html("同类项目地域集聚对比 TOP 8", "按同行企业名属地线索聚合", charts["geo_bar"]))

    cap_th = "<th>实缴 / 注册资本</th>" if deep_on else ""
    blocks.append(
        '<section class="card" id="sec-matrix">'
        + _sh("全景经营指标矩阵与多维可视化对标", "覆盖经营体量、资本情况、榜单厚度、同赛道生态、税务资历与舆情走势", "全量实采 · 横向对标")
        + kpi_html
        + '<div class="card-head-row" style="margin-top:14px;"><div class="panel-title" style="margin:0;border:0;padding:0;"><span>核心经营指标横向对照表</span></div>'
        + f'<button class="btn-mini" onclick="exportScenarioCsv(\'cmpMatrixTbl\',\'经营对标矩阵_{_esc(sname)}.csv\')">导出 CSV</button></div>'
        + f'<table id="cmpMatrixTbl"><thead><tr><th>对标主体与资质标签</th><th>人员规模 / 营业额</th>{cap_th}<th>权威榜单</th><th>公开融资</th><th>同类企业</th><th>税务资质</th><th>舆情(积极/消极)</th></tr></thead>'
        + f'<tbody>{matrix_tr}</tbody></table>'
        + f'<div class="chart-grid" style="margin-top:14px;">{"".join(chart_cards)}</div>'
        + '</section>'
    )

    # 05 Rankings & Financing & Tax Credit Comparison
    rk_opts = "".join(f'<option value="{_esc(c["short_name"])}">仅看 {_esc(c["short_name"])}</option>' for c in comps)
    rk_tr = "".join(
        f'<tr><td><span class="badge">{_esc(r["enterprise"])}</span></td><td><strong>{_esc(r["list_name"])}</strong></td>'
        f'<td>{_esc(r["list_type"])}</td><td class="num-col">{_esc(r["rank_display"])}</td>'
        f'<td>{_esc(r["year"])}</td><td>{_esc(r["level"])}</td><td>{_esc(r["issuer"])}</td></tr>'
        for r in all_ranks
    ) or '<tr class="empty-row"><td colspan="7" style="color:var(--muted);">暂无上榜明细记录。</td></tr>'

    fin_tr = "".join(
        f'<tr><td><span class="badge">{_esc(f["enterprise"])}</span></td><td style="white-space:nowrap;">{_esc(f["date"])}</td>'
        f'<td><strong>{_esc(f["round"])}</strong></td><td>{_esc(f["amount"])}</td><td>{_esc(f["investors"])}</td></tr>'
        for f in all_fin
    ) or '<tr class="empty-row"><td colspan="5" style="color:var(--muted);">暂无公开融资记录。</td></tr>'

    tax_tr = "".join(
        f'<tr><td><span class="badge">{_esc(t["enterprise"])}</span></td><td><strong>{_esc(t.get("资质全称"))}</strong></td>'
        f'<td><code>{_esc(t.get("纳税人识别号"))}</code></td><td>{_esc(t.get("有效期起"))} ~ {_esc(t.get("有效期止"))}</td>'
        f'<td><span class="pill-ok">{_esc(t.get("有效性"))}</span></td></tr>'
        for t in all_tax
    ) or '<tr class="empty-row"><td colspan="5" style="color:var(--muted);">暂无税务认定记录。</td></tr>'

    shared_inv_note = (
        '<div style="margin:8px 0;padding:8px 12px;border-radius:8px;background:var(--bg);border:1px solid var(--border);font-size:12px;">'
        '<strong>共同参与投资机构：</strong>'
        + "；".join(f"{x['investor']}（{x['enterprises']}）" for x in (m.get("shared_investors") or []))
        + '</div>'
        if m.get("shared_investors") else ""
    )

    blocks.append(
        '<section class="card" id="sec-ranks">'
        + _sh("全量权威榜单、融资历程与税务资质对照", f"完整归集 {len(all_ranks)} 项榜单、{len(all_fin)} 轮公开融资与 {len(all_tax)} 项税务认定", "权威背书 · 资本情况")
        + '<div class="card-head-row"><div class="panel-title" style="margin:0;border:0;padding:0;">'
        + f'<span>权威榜单全量明细（共 {len(all_ranks)} 项）</span></div>'
        + f'<button class="btn-mini" onclick="exportScenarioCsv(\'cmpRankTbl\',\'对标企业全量榜单_{_esc(sname)}.csv\')">导出 CSV</button></div>'
        + '<div class="filter-bar">'
        + '<input id="rkFilter" type="search" placeholder="筛选榜单名称、级别或发布单位..." oninput="filterTableRows(\'rkFilter\',\'rkBody\',\'rkCompSel\',0)">'
        + f'<select id="rkCompSel" onchange="filterTableRows(\'rkFilter\',\'rkBody\',\'rkCompSel\',0)"><option value="">全部企业</option>{rk_opts}</select>'
        + f'<span class="cnt-pill" id="rkBody_cnt">当前显示 {len(all_ranks)} 条</span></div>'
        + '<table id="cmpRankTbl"><thead><tr><th>企业</th><th>榜单名称</th><th>榜单类型</th><th>排名</th><th>年份</th><th>级别</th><th>发布单位</th></tr></thead>'
        + f'<tbody id="rkBody">{rk_tr}</tbody></table>'
        + f'<div class="panel-title" style="margin-top:16px;"><span>历轮融资对比明细（共 {len(all_fin)} 轮）</span></div>'
        + shared_inv_note
        + '<table><thead><tr><th>企业</th><th>融资时间</th><th>融资轮次</th><th>融资金额</th><th>投资方</th></tr></thead>'
        + f'<tbody>{fin_tr}</tbody></table>'
        + f'<div class="panel-title" style="margin-top:16px;"><span>税务信用与一般纳税人资质对照（共 {len(all_tax)} 项）</span></div>'
        + '<table><thead><tr><th>企业</th><th>资质全称</th><th>纳税人识别号</th><th>有效期</th><th>状态</th></tr></thead>'
        + f'<tbody>{tax_tr}</tbody></table>'
        + '</section>'
    )

    # 06 Similar-Track Overlap & Full Competitive Landscape
    ov_tr = "".join(
        f'<tr><td><strong>{_esc(o["project"])}</strong></td><td>{_esc(o["company"])}</td>'
        f'<td><span class="pill-warn">{" ∩ ".join(o["owners"])}</span></td>'
        f'<td><span class="badge">{_esc(o["stage"])} / {_esc(o["round"])}</span></td>'
        f'<td>{_esc(o["region"])}</td><td>{_esc(o["summary"])}</td></tr>'
        for o in overlaps
    ) or '<tr class="empty-row"><td colspan="6" style="color:var(--muted);">双方在同类项目池中未出现完全同名重合项目（细分赛道差异化显著）。</td></tr>'

    ex_limit = 20
    ex_parts: List[str] = []
    for idx, p in enumerate(exclusives):
        ec = ' class="row-extra"' if idx >= ex_limit else ""
        ex_parts.append(
            f'<tr{ec}><td><span class="badge">{_esc(p["owners"][0])}</span></td>'
            f'<td><strong>{_esc(p["project"])}</strong></td><td>{_esc(p["company"])}</td>'
            f'<td>{_esc(p["stage"])} / {_esc(p["round"])}</td>'
            f'<td>{_esc(p["region"])}</td><td>{_esc(p["summary"])}</td></tr>'
        )
    ex_tr = "".join(ex_parts) or '<tr class="empty-row"><td colspan="6" style="color:var(--muted);">暂无差异化同行项目。</td></tr>'
    ex_btn = (
        f'<button class="btn-mini" data-open="0" data-total="{len(exclusives)}" data-limit="{ex_limit}" '
        f'onclick="toggleFoldRows(\'peerExBody\',this)">展开全部 {len(exclusives)} 条</button>'
        if len(exclusives) > ex_limit else ""
    )

    blocks.append(
        '<section class="card" id="sec-peers">'
        + _sh("同类产品企业格局重合与差异化生态池", f"聚合双方全量 {kpis.get('combined_peers_raw', 0)} 条相似项目（去重 {kpis.get('unique_peers', 0)} 家），精准区分重叠阵地与专属细分生态", f"重合 {len(overlaps)} 家")
        + '<div class="card-head-row"><div class="panel-title" style="margin:0;border:0;padding:0;">'
        + f'<span>共同重叠同类产品企业清单（共 {len(overlaps)} 家）</span></div>'
        + f'<button class="btn-mini" onclick="exportScenarioCsv(\'ovPeerTbl\',\'共同列入的同类项目_{_esc(sname)}.csv\')">导出 CSV</button></div>'
        + '<table id="ovPeerTbl"><thead><tr><th>项目名称</th><th>所属企业</th><th>重合主体</th><th>融资阶段 / 轮次</th><th>属地线索</th><th>项目概述</th></tr></thead>'
        + f'<tbody>{ov_tr}</tbody></table>'
        + '<div class="card-head-row" style="margin-top:16px;"><div class="panel-title" style="margin:0;border:0;padding:0;">'
        + f'<span>各方差异化同类项目池（共 {len(exclusives)} 家）</span></div>'
        + f'<div style="display:flex;gap:6px;">{ex_btn}<button class="btn-mini" onclick="exportScenarioCsv(\'exPeerTbl\',\'同赛道差异化竞品_{_esc(sname)}.csv\')">导出 CSV</button></div></div>'
        + '<div class="filter-bar">'
        + '<input id="peerFilter" type="search" placeholder="筛选项目名、企业名、阶段或地区..." oninput="filterTableRows(\'peerFilter\',\'peerExBody\',\'peerOwnerSel\',0)">'
        + f'<select id="peerOwnerSel" onchange="filterTableRows(\'peerFilter\',\'peerExBody\',\'peerOwnerSel\',0)"><option value="">全部归属主体</option>{rk_opts}</select>'
        + f'<span class="cnt-pill" id="peerExBody_cnt">当前显示 {min(len(exclusives), ex_limit)} 条</span></div>'
        + '<table id="exPeerTbl"><thead><tr><th>关联主体</th><th>项目名称</th><th>所属企业</th><th>融资阶段 / 轮次</th><th>属地线索</th><th>项目概述</th></tr></thead>'
        + f'<tbody id="peerExBody">{ex_tr}</tbody></table>'
        + '</section>'
    )

    # 07 Glossary
    blocks.append(
        '<section class="card" id="sec-glossary">'
        + _sh("指标口径与专业术语注释", "统一多主体对标口径定义，辅助投研与战略决策团队准确解读", "术语注释")
        + _glossary_html(_get_scenario_glossary("compare", deep_on=deep_on))
        + '</section>'
    )

    nav_links = [
        ("#v2-exec", "主要发现"),
        ("#sec-caliber", "口径与边界"),
        ("#sec-hygiene", "数据清洗"),
        *([("#sec-risk", "近期及历史风险")] if deep_on else []),
        ("#sec-matrix", "全景与图表"),
        ("#sec-ranks", "榜单与融资"),
        ("#sec-peers", "同类项目分布"),
        ("#sec-glossary", "术语注释"),
    ]
    return _scenario_html_shell(
        title="企业经营与赛道横向对标看板",
        subject_name=sname,
        hero_sub=f"生成时间：{gen_date} ｜ 数据模式：{'样例演练' if ds.get('dry_run') else '公开数据实采'} ｜ 对标主体：{'、'.join(m.get('full_names') or [])}",
        hero_pill="多企业横向对标",
        nav_links=nav_links,
        body_html="\n".join(blocks),
        gen_date=gen_date,
    )


# --------------------------------------------------------------------------- #
# 1B. Growth Scenario HTML Renderer (`--mode growth`)
# --------------------------------------------------------------------------- #

def render_growth_cockpit_html(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("operation_growth") or {}
    kpis = m.get("kpis") or {}
    charts = m.get("charts") or {}
    pb = m.get("peer_benchmark") or {}
    risk = m.get("risk") or {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    name = str(m.get("subject_name") or (payload.get("subject") or {}).get("enterprise") or "目标企业")
    sname = str(m.get("short_name") or name)

    sec = 0

    def _sh(title: str, sub: str = "", badge: str = "") -> str:
        nonlocal sec
        sec += 1
        return _sec_head_html(f"{sec:02d}", title, sub, badge)

    def _chips(items: Sequence[str], cls: str = "badge") -> str:
        if not items:
            return '<span style="color:var(--muted);font-size:12px;">暂无公开标签记录</span>'
        return "".join(f'<span class="{cls}">{_esc(x)}</span>' for x in items)

    blocks: List[str] = []
    blocks.append(_exec_strip_html(m.get("executive_highlights") or [], gen_date, "投研成长性与商业成熟度主要发现"))

    # 01 Caliber
    blocks.append(
        '<section class="card" id="sec-caliber">'
        + _sh("口径与边界", "明确投研深度评估范围、公开估算边界与风险分层口径", "数据范围 · 参考依据 · 注意事项")
        + _caliber_bento_html(m.get("caliber_formal") or {})
        + '</section>'
    )

    # 02 Data Issues & Hygiene
    blocks.append(
        '<section class="card" id="sec-hygiene">'
        + _sh("数据问题发现以及处理方式", sanitize_scope_copy((m.get("data_hygiene") or {}).get("summary_text") or ""), "透明披露 · 偏差提示")
        + _hygiene_section_html(m.get("data_hygiene") or {})
        + '</section>'
    )

    # 03 Dual-Track Risk Screening
    deep_on = bool(
        m.get("deep_probe_enabled")
        if "deep_probe_enabled" in m
        else ((ds.get("enabled_modules") or {}).get("deep_probe_enabled", True))
    )
    if deep_on:
        dual_html = render_risk_dual_track_html(risk.get("dual_raw") or {}) or '<div style="font-size:12.5px;color:var(--muted);">当前及历史公开维度未检出异常或涉诉记录。</div>'
        risk_dim_rows = [
            ("被执行人", risk.get("enf_current", 0), risk.get("enf_historical", 0), risk.get("enf_total", 0), f"近12月最新 {risk.get('enf_latest_cur', '-')} / 历史最新 {risk.get('enf_latest_hist', '-')}"),
            ("裁判文书", risk.get("jd_current", 0), risk.get("jd_historical", 0), risk.get("jd_total", 0), "高研发科技企业需核验原被告及知产维权占比"),
            ("法院公告", risk.get("ca_current", 0), risk.get("ca_historical", 0), risk.get("ca_total", 0), "区分送达/开庭公告与实质败诉"),
            ("开庭公告", risk.get("kt_current", 0), risk.get("kt_historical", 0), risk.get("kt_total", 0), "按案号年份与开庭日期归类近期/历史"),
            ("失信 / 限高 / 动产抵押", f"{risk.get('dishonest', 0)} / {risk.get('limited', 0)} / {risk.get('mortgage', 0)}", 0, risk.get("dishonest", 0) + risk.get("limited", 0) + risk.get("mortgage", 0), "一票否决级红线与核心资产抵质押状态"),
        ]
        risk_tr = "".join(
            f'<tr><td><strong>{_esc(r[0])}</strong></td><td class="num-col">{_esc(r[1])}</td>'
            f'<td class="num-col">{_esc(r[2])}</td><td class="num-col">{_esc(r[3])}</td><td>{_esc(r[4])}</td></tr>'
            for r in risk_dim_rows
        )
        blocks.append(
            '<section class="card" id="sec-risk">'
            + _sh("风险记录核查（当前存续 / 近12月 vs 历史已结）", "严格剥离历史旧案，聚焦近12个月新增被执行与活跃诉讼进展", "当前风险 · 历史风险双轨")
            + dual_html
            + '<table style="margin-top:12px;"><thead><tr><th>风险维度</th><th>当前存续 / 近12月</th><th>历史已结 / 12月前</th><th>累计公开披露</th><th>投研核验提示</th></tr></thead>'
            + f'<tbody>{risk_tr}</tbody></table>'
            + '</section>'
        )

    # 04 Commercial Maturity, Financing Timeline & Product Moat
    kpi_html = (
        '<div class="kpi-grid">'
        f'<div class="kpi"><div class="label">商业成熟度定性</div><div class="val" style="font-size:15.5px;">{_esc(m.get("maturity_stage"))}</div><div class="hint">成立 {_esc(m.get("found_time"))}（约 {m.get("operating_years", "-")} 年）｜{_esc(m.get("staff_scale"))}</div></div>'
        f'<div class="kpi"><div class="label">公开融资历程</div><div class="val">{kpis.get("financing_rounds", 0)} 轮</div><div class="hint">最新：{_esc(m.get("latest_round"))}（{_esc(m.get("latest_fin_date"))}）｜平均间隔 {_esc(m.get("avg_interval_months"))}</div></div>'
        f'<div class="kpi"><div class="label">权威榜单 / 同赛道参照</div><div class="val">{kpis.get("rankings_fetched", 0)} 榜 / {kpis.get("peers_fetched", 0)} 家</div><div class="hint">国家级/全球级榜单 {m.get("national_rankings", 0)} 项｜最高 {_esc(m.get("best_rank_display"))}</div></div>'
        f'<div class="kpi"><div class="label">产品生态 / 税务连续年限</div><div class="val">{kpis.get("brand_products_count", 0)} 产品 / 约 {kpis.get("tax_years", 0)} 年</div><div class="hint">业务标签 {kpis.get("business_tags_count", 0)} 项｜税务资质 {kpis.get("tax_count", 0)} 项</div></div>'
        '</div>'
    )
    fin_tr = "".join(
        f'<tr><td class="num-col">{f["seq"]}</td><td style="white-space:nowrap;"><code>{_esc(f["date"])}</code></td>'
        f'<td><span class="badge">{_esc(f["round"])}</span></td><td><strong>{_esc(f["amount"])}</strong></td>'
        f'<td>{_esc(f["interval_display"])}</td><td>{_esc(f["investors"])}</td></tr>'
        for f in (m.get("financing_timeline") or [])
    ) or '<tr class="empty-row"><td colspan="6" style="color:var(--muted);">当前未返回公开融资历程。</td></tr>'

    inv_note_html = (
        '<div style="margin:10px 0;padding:10px 12px;border-radius:8px;background:var(--bg);border-left:4px solid var(--accent);font-size:12px;">'
        + "<br>".join(highlight_conclusion_html(n) for n in (m.get("investor_notes") or []))
        + '</div>'
        if m.get("investor_notes") else ""
    )
    tax_tr = "".join(
        f'<tr><td><strong>{_esc(t.get("资质全称"))}</strong></td><td>{_esc(t.get("纳税人名称"))}</td>'
        f'<td><code>{_esc(t.get("纳税人识别号"))}</code></td><td>{_esc(t.get("有效期起"))} ~ {_esc(t.get("有效期止"))}</td>'
        f'<td><span class="pill-ok">{_esc(t.get("有效性"))}</span></td></tr>'
        for t in (m.get("tax_rows") or [])
    ) or '<tr class="empty-row"><td colspan="5" style="color:var(--muted);">暂无税务认定资质记录。</td></tr>'

    blocks.append(
        '<section class="card" id="sec-maturity">'
        + _sh("商业成熟度、全量融资时间轴与产品护城河", f"主体工商注册资本 {_esc(m.get('reg_capital'))} ｜ 行业：{_esc(m.get('industry_chain'))}", "成长曲线 · 护城河")
        + kpi_html
        + '<div class="card-head-row" style="margin-top:14px;"><div class="panel-title" style="margin:0;border:0;padding:0;">'
        + f'<span>全量公开融资时间轴（按时间正序 · 共 {kpis.get("financing_rounds", 0)} 轮）</span></div>'
        + f'<button class="btn-mini" onclick="exportScenarioCsv(\'growthFinTbl\',\'融资时间轴_{_esc(sname)}.csv\')">导出 CSV</button></div>'
        + '<table id="growthFinTbl"><thead><tr><th>轮序</th><th>融资日期</th><th>融资轮次</th><th>融资金额</th><th>轮次节奏</th><th>参投机构</th></tr></thead>'
        + f'<tbody>{fin_tr}</tbody></table>'
        + inv_note_html
        + '<div class="panel-title" style="margin-top:14px;"><span>主体认证、品牌产品矩阵与近期经营动向</span></div>'
        + '<div style="font-size:12px;color:var(--muted);">主体资质与荣誉认定：</div>'
        + f'<div class="tags-wrap">{_chips((m.get("badges") or []) + (m.get("recent_quals") or []), "pill-ok")}</div>'
        + '<div style="font-size:12px;color:var(--muted);">近期经营动向信号（人员/中标/租约）：</div>'
        + f'<div class="tags-wrap">{_chips(m.get("trend_tags") or [], "pill-warn")}</div>'
        + f'<div style="font-size:12px;color:var(--muted);">核心品牌产品线（共 {len(m.get("brand_products") or [])} 项）：</div>'
        + f'<div class="tags-wrap">{_chips(m.get("brand_products") or [])}</div>'
        + f'<div style="font-size:12px;color:var(--muted);">业务与技术标签（展示前 30 / 共 {len(m.get("business_tags") or [])} 项）：</div>'
        + f'<div class="tags-wrap">{_chips((m.get("business_tags") or [])[:30])}</div>'
        + '<div class="panel-title" style="margin-top:14px;"><span>税务信用与纳税资质连续性</span></div>'
        + '<table><thead><tr><th>资质全称</th><th>纳税人名称</th><th>税号</th><th>有效期</th><th>状态</th></tr></thead>'
        + f'<tbody>{tax_tr}</tbody></table>'
        + '</section>'
    )

    # 05 Visual Charts Grid (Rankings, Peer Stage, Peer Geo, Sentiment Pie/Line, Dual Risk)
    chart_cards: List[str] = []
    if charts.get("rankings_bar"):
        chart_cards.append(_chart_card_html("核心权威榜单排名（数值越小越靠前）", f"共入选 {kpis.get('rankings_fetched', 0)}/{kpis.get('rankings_total', 0)} 项榜单", charts["rankings_bar"]))
    if charts.get("peer_stage_pie"):
        chart_cards.append(_chart_card_html(f"同类项目共 {kpis.get('peers_fetched', 0)} 家的融资阶段分布", "反映赛道资本化成熟度与竞争梯队", charts["peer_stage_pie"]))
    if charts.get("peer_geo_bar"):
        chart_cards.append(_chart_card_html("同类项目地域集聚 TOP 8", "按同行企业名称行政区划线索聚合", charts["peer_geo_bar"]))
    if charts.get("sentiment_line"):
        chart_cards.append(_chart_card_html("近12个月舆情月度走势（积极 vs 消极）", f"负面峰值月：{m.get('peak_neg_month', '-')}", charts["sentiment_line"]))
    if charts.get("sentiment_pie"):
        chart_cards.append(_chart_card_html("全量舆情情感结构分布", f"总计 {m.get('sent_total', 0)} 条，消极单列 {m.get('sent_neg', 0)} 条（约 {m.get('sent_neg_pct', 0)}%）", charts["sentiment_pie"]))
    if deep_on and charts.get("risk_dual_bar"):
        chart_cards.append(_chart_card_html("司法涉诉时效分层（当前近12月 vs 历史已结）", "严防历史陈案掩盖当下真实履约状态", charts["risk_dual_bar"]))

    blocks.append(
        '<section class="card" id="sec-charts">'
        + _sh(
            "六维可视化图谱：榜单地位、赛道生态、舆情与双轨风控" if deep_on else "多维可视化图谱：榜单地位、赛道生态与舆情走势",
            "全部图表支持交互悬停并已内置离线静态矢量图",
            f"{len(chart_cards)} 幅核心图谱",
        )
        + f'<div class="chart-grid">{"".join(chart_cards)}</div>'
        + '</section>'
    )

    # 06 Full Authoritative Rankings Table
    rk_all = list(m.get("rankings") or [])
    rk_tr = "".join(
        f'<tr><td><strong>{_esc(r["list_name"])}</strong></td><td>{_esc(r["list_type"])}</td>'
        f'<td class="num-col"><span class="badge">{_esc(r["rank_display"])}</span></td>'
        f'<td>{_esc(r["year"])}</td><td>{_esc(r["level"])}</td><td>{_esc(r["issuer"])}</td></tr>'
        for r in rk_all
    ) or '<tr class="empty-row"><td colspan="6" style="color:var(--muted);">暂无上榜记录。</td></tr>'
    blocks.append(
        '<section class="card" id="sec-ranks">'
        + _sh(f"权威榜单全量明细（共 {len(rk_all)}/{kpis.get('rankings_total', len(rk_all))} 项）", f"上榜年份跨度：{m.get('rank_years_span', '-')} ｜ 国家级/全球级 {m.get('national_rankings', 0)} 项", "全量拉取")
        + '<div class="card-head-row"><div class="filter-bar" style="margin:0;flex:1;">'
        + '<input id="grkFilter" type="search" placeholder="筛选榜单名称、年份、级别或发布单位..." oninput="filterTableRows(\'grkFilter\',\'grkBody\',null,0)">'
        + f'<span class="cnt-pill" id="grkBody_cnt">当前显示 {len(rk_all)} 条</span></div>'
        + f'<button class="btn-mini" onclick="exportScenarioCsv(\'grkTbl\',\'全量榜单明细_{_esc(sname)}.csv\')">导出 CSV</button></div>'
        + '<table id="grkTbl"><thead><tr><th>榜单名称</th><th>榜单类型</th><th>排名</th><th>发布年份</th><th>级别</th><th>发布单位</th></tr></thead>'
        + f'<tbody id="grkBody">{rk_tr}</tbody></table>'
        + '</section>'
    )

    # 07 Full 57-Peer Competitive Landscape
    peers = list(m.get("peers") or [])
    p_limit = 20
    p_parts: List[str] = []
    stages_seen = sorted({str(p.get("stage") or "-") for p in peers if p.get("stage")})
    for idx, p in enumerate(peers):
        ec = ' class="row-extra"' if idx >= p_limit else ""
        p_parts.append(
            f'<tr{ec}><td><strong>{_esc(p.get("project"))}</strong></td><td>{_esc(p.get("company"))}</td>'
            f'<td><span class="badge">{_esc(p.get("stage"))}</span></td><td>{_esc(p.get("round"))}</td>'
            f'<td>{_esc(p.get("region_clue"))}</td><td>{_esc(p.get("summary"))}</td></tr>'
        )
    p_tr = "".join(p_parts) or '<tr class="empty-row"><td colspan="6" style="color:var(--muted);">暂无同类项目。</td></tr>'
    st_opts = "".join(f'<option value="{_esc(st)}">仅看 {_esc(st)}</option>' for st in stages_seen)
    p_btn = (
        f'<button class="btn-mini" data-open="0" data-total="{len(peers)}" data-limit="{p_limit}" '
        f'onclick="toggleFoldRows(\'gpBody\',this)">展开全部 {len(peers)} 条</button>'
        if len(peers) > p_limit else ""
    )
    blocks.append(
        '<section class="card" id="sec-peers">'
        + _sh(f"同类项目共 {len(peers)}/{kpis.get('peers_total', len(peers))} 家相似竞品全量图谱", str(pb.get("summary_text") or ""), f"上市标杆 {pb.get('listed_count', 0)} 家")
        + '<div class="card-head-row"><div></div>'
        + f'<div style="display:flex;gap:6px;">{p_btn}<button class="btn-mini" onclick="exportScenarioCsv(\'gpTbl\',\'同类产品企业全量_{_esc(sname)}.csv\')">导出 CSV</button></div></div>'
        + '<div class="filter-bar">'
        + '<input id="gpFilter" type="search" placeholder="筛选竞品项目、所属企业、地区或简介..." oninput="filterTableRows(\'gpFilter\',\'gpBody\',\'gpStageSel\',2)">'
        + f'<select id="gpStageSel" onchange="filterTableRows(\'gpFilter\',\'gpBody\',\'gpStageSel\',2)"><option value="">全部融资阶段</option>{st_opts}</select>'
        + f'<span class="cnt-pill" id="gpBody_cnt">当前显示 {min(len(peers), p_limit)} 条</span></div>'
        + '<table id="gpTbl"><thead><tr><th>相似项目</th><th>所属企业</th><th>融资阶段分组</th><th>最新轮次</th><th>属地线索</th><th>项目概述</th></tr></thead>'
        + f'<tbody id="gpBody">{p_tr}</tbody></table>'
        + '</section>'
    )

    # 08 Glossary
    blocks.append(
        '<section class="card" id="sec-glossary">'
        + _sh("指标口径与专业术语注释", "投研成长性评估专有口径说明", "术语注释")
        + _glossary_html(_get_scenario_glossary("growth", deep_on=deep_on))
        + '</section>'
    )

    nav_links = [
        ("#v2-exec", "主要发现"),
        ("#sec-caliber", "口径与边界"),
        ("#sec-hygiene", "数据清洗"),
        *([("#sec-risk", "司法记录核查")] if deep_on else []),
        ("#sec-maturity", "融资与护城河"),
        ("#sec-charts", "六维图谱" if deep_on else "多维图谱"),
        ("#sec-ranks", "全量榜单"),
        ("#sec-peers", "同类产品企业"),
        ("#sec-glossary", "术语注释"),
    ]
    return _scenario_html_shell(
        title="企业成长性与商业成熟度看板",
        subject_name=name,
        hero_sub=f"生成时间：{gen_date} ｜ 数据模式：{'样例演练' if ds.get('dry_run') else '公开数据实采'} ｜ 阶段定性：{m.get('maturity_stage', '-')}",
        hero_pill="投研成长性深度评估",
        nav_links=nav_links,
        body_html="\n".join(blocks),
        gen_date=gen_date,
    )


# --------------------------------------------------------------------------- #
# 2. Multi-Sheet Excel Workbooks (`compare` & `growth`)
# --------------------------------------------------------------------------- #

def _append_caliber_sheet(
    wb: openpyxl.Workbook,
    *,
    title_prefix: str,
    cf: Mapping[str, Any],
    hyg: Mapping[str, Any],
    glossary: Sequence[Tuple[str, str]],
) -> None:
    ws = wb.create_sheet("口径与术语注释")
    r = _banner(ws, 3, f"{title_prefix} · 数据口径与专业术语注释", "全部统计严格基于公开实采数据并保留原始披露精度")
    ws.cell(r, 1, "一、口径与边界").font = _SEC_FONT
    r = _table(
        ws, r + 1,
        ["口径项", "详细说明", "执行原则"],
        [
            ["数据范围", sanitize_scope_copy(cf.get("data_scope") or "-"), "按分页上限全量归集"],
            ["参考依据", sanitize_scope_copy(cf.get("reference_basis") or "-"), "权威公开公示口径"],
            ["需要注意的点", sanitize_scope_copy(cf.get("attention_text") or "-"), "审慎阅读与业务复核"],
        ],
        [20, 68, 24], wrap_cols={2, 3},
    )
    ws.cell(r, 1, "二、指标口径与专业术语注释").font = _SEC_FONT
    _table(ws, r + 1, ["专业术语 / 指标", "口径定义与解读提示", "分类"], [[t, d, "口径注释"] for t, d in glossary], [26, 72, 14], wrap_cols={2}, center_cols={3})
    ws.freeze_panes = "A5"


def build_compare_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    core = payload.get("core_analysis") or {}
    m = core.get("operation_compare") or {}
    comps = list(m.get("competitors") or [])
    sname = str(m.get("subject_name") or "企业经营横向对标")

    wb = openpyxl.Workbook()
    # Sheet 1: 对标总览与核心结论
    ws1 = wb.active
    ws1.title = "对标总览与核心结论"
    r = _banner(ws1, 8, f"{sname} · 多企业经营情况对照总览", "涵盖经营体量、资本情况、全量榜单、同类企业、税务资历、舆情与近期及历史风险")
    ws1.cell(r, 1, "一、对标企业核心指标矩阵").font = _SEC_FONT
    r = _table(
        ws1, r + 1,
        ["对标企业", "人员规模", "年营业额区间", "实缴资本", "全量榜单", "融资轮次", "同类企业", "消极舆情(单列)"],
        [[c["name"], c["staff_scale"], c["annual_turnover"], c["paid_capital"], f"{c['rankings_fetched']}/{c['rankings_total']}", f"{c['financing_count']} 轮", f"{c['similar_fetched']}/{c['similar_total']}", f"{c['sent_neg']} 条（约 {c['sent_neg_pct']}%）"] for c in comps],
        [30, 14, 14, 18, 12, 12, 14, 18], center_cols={5, 6, 7},
    )
    ws1.cell(r, 1, "二、企业对照要点").font = _SEC_FONT
    _table(
        ws1, r + 1,
        ["分析主题", "结论标题", "核心依据与行动建议"],
        [[c.get("tag", "-"), c.get("title", "-"), sanitize_scope_copy(c.get("body", "-"))] for c in (m.get("executive_highlights") or [])],
        [22, 32, 72], wrap_cols={2, 3},
    )
    ws1.freeze_panes = "A5"

    # Sheet 2: 榜单与融资历程对比
    ws2 = wb.create_sheet("榜单与融资历程对比")
    r2 = _banner(ws2, 7, f"{sname} · 权威榜单全量明细与融资历程对比", f"合并归集 {len(m.get('all_rankings') or [])} 项榜单与 {len(m.get('all_financing') or [])} 轮公开融资")
    ws2.cell(r2, 1, "一、全量权威榜单明细").font = _SEC_FONT
    r2 = _table(
        ws2, r2 + 1,
        ["企业", "榜单名称", "榜单类型", "排名", "年份", "级别", "发布单位"],
        [[x["enterprise"], x["list_name"], x["list_type"], x["rank_display"], x["year"], x["level"], x["issuer"]] for x in (m.get("all_rankings") or [])],
        [14, 30, 18, 10, 10, 12, 26], wrap_cols={2, 7}, center_cols={1, 4, 5, 6},
    )
    ws2.cell(r2, 1, "二、历史公开融资历程").font = _SEC_FONT
    _table(
        ws2, r2 + 1,
        ["企业", "融资日期", "融资轮次", "融资金额", "投资方"],
        [[x["enterprise"], x["date"], x["round"], x["amount"], x["investors"]] for x in (m.get("all_financing") or [])],
        [14, 14, 14, 18, 52], wrap_cols={5}, center_cols={1, 2, 3},
    )
    ws2.freeze_panes = "A5"

    # Sheet 3: 同类产品企业格局与重合
    ws3 = wb.create_sheet("同类产品企业格局与重合")
    overlaps = list(m.get("overlapping_peers") or [])
    exclusives = list(m.get("exclusive_peers") or [])
    r3 = _banner(ws3, 6, f"{sname} · 同类项目格局与重合竞品（去重 {m.get('unique_peer_total', 0)} 家）", f"共同重叠竞品 {len(overlaps)} 家 ｜ 差异化项目 {len(exclusives)} 家")
    ws3.cell(r3, 1, "一、共同重叠同类产品企业清单").font = _SEC_FONT
    r3 = _table(
        ws3, r3 + 1,
        ["项目名称", "所属企业", "重合主体", "融资阶段", "属地线索", "项目概述"],
        [[o["project"], o["company"], " ∩ ".join(o["owners"]), f"{o['stage']} / {o['round']}", o["region"], o["summary"]] for o in overlaps],
        [20, 28, 18, 22, 12, 46], wrap_cols={2, 6}, center_cols={3, 5},
        empty_msg="双方在同类项目池中未出现同名重合项目。",
    )
    ws3.cell(r3, 1, "二、各方差异化同赛道项目池").font = _SEC_FONT
    _table(
        ws3, r3 + 1,
        ["关联主体", "项目名称", "所属企业", "融资阶段", "属地线索", "项目概述"],
        [[e["owners"][0], e["project"], e["company"], f"{e['stage']} / {e['round']}", e["region"], e["summary"]] for e in exclusives],
        [14, 20, 28, 22, 12, 46], wrap_cols={3, 6}, center_cols={1, 5},
    )
    ws3.freeze_panes = "A5"

    # Sheet 4: 税务动向与舆情对比
    ws4 = wb.create_sheet("税务动向与舆情对比")
    r4 = _banner(ws4, 5, f"{sname} · 税务信用资质与近12个月舆情趋势对比", "消极舆情保持独立计数，不与积极声量抵消")
    ws4.cell(r4, 1, "一、税务认定资质清单").font = _SEC_FONT
    r4 = _table(
        ws4, r4 + 1,
        ["企业", "资质全称", "纳税人识别号", "有效期", "有效性"],
        [[t["enterprise"], t.get("资质全称"), t.get("纳税人识别号"), f"{t.get('有效期起')} ~ {t.get('有效期止')}", t.get("有效性")] for t in (m.get("all_tax_rows") or [])],
        [14, 26, 22, 26, 18], center_cols={1, 5},
    )
    ws4.cell(r4, 1, "二、近12个月月度舆情对照（积极 / 消极单列）").font = _SEC_FONT
    s_headers = ["月份"] + [f"{c['short_name']}(积极)" for c in comps] + [f"{c['short_name']}(消极)" for c in comps]
    s_rows = [
        [mo] + [c["trend_pos"].get(mo, 0) for c in comps] + [c["trend_neg"].get(mo, 0) for c in comps]
        for mo in (m.get("shared_months") or [])
    ]
    _table(ws4, r4 + 1, s_headers, s_rows, [14] + [16] * (2 * len(comps)), center_cols={1})
    ws4.freeze_panes = "A5"

    cmp_deep = bool(m.get("deep_probe_enabled", ((payload.get("data_source") or {}).get("enabled_modules") or {}).get("deep_probe_enabled", True)))
    if cmp_deep:
        # Sheet 5: 近期及历史风险时效对比
        ws5 = wb.create_sheet("近期及历史风险时效对比")
        r5 = _banner(ws5, 7, f"{sname} · 当前存续/近12月 vs 历史已结近期及历史风险对比", "严格按12个月时间窗口分层，优先核验当前存续与近12个月新增记录")
        ws5.cell(r5, 1, "一、各主体近期及历史风险汇总").font = _SEC_FONT
        r5 = _table(
            ws5, r5 + 1,
            ["企业", "综合分层定性", "被执行(近12月/历史)", "裁判文书(近12月/累计)", "法院公告(近12月/累计)", "开庭公告(近期/累计)", "失信/限高/抵押"],
            [[c["name"], c["risk"]["verdict"], f"{c['risk']['enf_current']} / {c['risk']['enf_historical']}", f"{c['risk']['jd_current']} / {c['risk']['jd_total']}", f"{c['risk']['ca_current']} / {c['risk']['ca_total']}", f"{c['risk']['kt_current']} / {c['risk']['kt_total']}", f"{c['risk']['dishonest']} / {c['risk']['limited']} / {c['risk']['mortgage']}"] for c in comps],
            [28, 34, 18, 18, 18, 18, 16], wrap_cols={2}, center_cols={3, 4, 5, 6, 7},
        )
        ws5.cell(r5, 1, "二、分项明细（当前 vs 历史）").font = _SEC_FONT
        d_rows: List[List[Any]] = []
        for c in comps:
            for it in (c["risk"].get("current_items") or []):
                d_rows.append([c["short_name"], "当前存续 / 近12月", it.get("category"), it.get("count"), it.get("label")])
            for it in (c["risk"].get("historical_items") or []):
                d_rows.append([c["short_name"], "历史已结 / 12月前", it.get("category"), it.get("count"), it.get("label")])
        _table(ws5, r5 + 1, ["企业", "时效层级", "风险类别", "条数", "核查详情"], d_rows, [14, 20, 22, 10, 60], wrap_cols={5}, center_cols={1, 2, 4})
        ws5.freeze_panes = "A5"

    # Sheet 6: 口径清洗与术语注释
    _append_caliber_sheet(wb, title_prefix=sname, cf=m.get("caliber_formal") or {}, hyg=m.get("data_hygiene") or {}, glossary=_get_scenario_glossary("compare", deep_on=cmp_deep))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path


def build_growth_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    core = payload.get("core_analysis") or {}
    m = core.get("operation_growth") or {}
    name = str(m.get("subject_name") or "目标企业")
    pb = m.get("peer_benchmark") or {}
    risk = m.get("risk") or {}

    wb = openpyxl.Workbook()
    # Sheet 1: 成长性与商业成熟度总览
    ws1 = wb.active
    ws1.title = "成长性与商业成熟度总览"
    r = _banner(ws1, 3, f"{name} · 投研成长性与商业成熟度深度评估总览", f"阶段定性：{m.get('maturity_stage', '-')} ｜ 成立：{m.get('found_time', '-')}")
    ws1.cell(r, 1, "一、核心成长性指标").font = _SEC_FONT
    r = _table(
        ws1, r + 1,
        ["指标维度", "当前观测值", "口径与说明"],
        [
            ["商业成熟度定性", m.get("maturity_stage"), f"成立 {m.get('found_time')}（经营约 {m.get('operating_years', '-')} 年）"],
            ["人员规模 / 公开营业额区间", f"{m.get('staff_scale')} / {m.get('annual_turnover')}", "非上市算法营业额区间如与体量偏离需结合审计财报核验"],
            ["注册资本 / 实缴资本", f"{m.get('reg_capital')} / {m.get('paid_capital')}", f"主体认定：{'、'.join(m.get('badges') or []) or '-'}"],
            ["公开融资历程", f"{len(m.get('financing_timeline') or [])} 轮（最新：{m.get('latest_round')}）", f"最新融资日期 {m.get('latest_fin_date')}，平均轮次间隔 {m.get('avg_interval_months')}"],
            ["权威榜单 / 同赛道参照", f"{len(m.get('rankings') or [])}/{m.get('rankings_total', 0)} 项 / {len(m.get('peers') or [])}/{m.get('similar_total', 0)} 家", f"最高排名：{m.get('best_rank_display')}"],
            ["产品矩阵 / 税务资历", f"{len(m.get('brand_products') or [])} 项产品 / {(m.get('tax_info') or {}).get('count', 0)} 项税务", (m.get("tax_info") or {}).get("summary", "-")],
            ["报道量（消极单列）", f"总 {m.get('sent_total', 0)} 条（积极 {m.get('sent_pos', 0)} / 消极 {m.get('sent_neg', 0)}）", f"负面占比约 {m.get('sent_neg_pct', 0)}%｜峰值月 {m.get('peak_neg_month')}"],
            ["近期与历史司法记录", risk.get("verdict", "-"), f"近12月被执行 {risk.get('enf_current', 0)} 条（历史 {risk.get('enf_historical', 0)} 条），失信 {risk.get('dishonest', 0)} / 限高 {risk.get('limited', 0)} / 抵押 {risk.get('mortgage', 0)}"],
        ],
        [26, 34, 62], wrap_cols={2, 3},
    )
    ws1.cell(r, 1, "二、四维核心投研研判").font = _SEC_FONT
    _table(
        ws1, r + 1,
        ["分析主题", "结论标题", "核心依据与建议"],
        [[c.get("tag", "-"), c.get("title", "-"), sanitize_scope_copy(c.get("body", "-"))] for c in (m.get("executive_highlights") or [])],
        [22, 32, 72], wrap_cols={2, 3},
    )
    ws1.freeze_panes = "A5"

    # Sheet 2: 融资历程与复投机构
    ws2 = wb.create_sheet("融资历程与复投机构")
    r2 = _banner(ws2, 6, f"{name} · 全量融资时间轴与品牌产品护城河", f"共 {len(m.get('financing_timeline') or [])} 轮公开融资 ｜ {len(m.get('brand_products') or [])} 项品牌产品")
    ws2.cell(r2, 1, "一、全量融资历程（按时间正序）").font = _SEC_FONT
    r2 = _table(
        ws2, r2 + 1,
        ["轮序", "融资日期", "融资轮次", "融资金额", "轮次间隔", "参投机构"],
        [[f["seq"], f["date"], f["round"], f["amount"], f["interval_display"], f["investors"]] for f in (m.get("financing_timeline") or [])],
        [8, 14, 14, 18, 18, 48], wrap_cols={6}, center_cols={1, 2, 3, 5},
    )
    ws2.cell(r2, 1, "二、复投机构与品牌产品标签集").font = _SEC_FONT
    meta_rows = [
        ["连续复投机构", f"{len(m.get('repeat_investors') or [])} 家", "；".join(m.get("investor_notes") or []) or "暂无精确同名复投记录"],
        ["主体荣誉与认证", f"{len(m.get('badges') or [])} 项", "、".join(m.get("badges") or []) or "-"],
        ["近期经营动向", f"{len(m.get('trend_tags') or [])} 项", "、".join(m.get("trend_tags") or []) or "-"],
        ["核心品牌产品", f"{len(m.get('brand_products') or [])} 项", "、".join(m.get("brand_products") or []) or "-"],
        ["业务技术标签", f"{len(m.get('business_tags') or [])} 项", "、".join((m.get("business_tags") or [])[:40]) or "-"],
    ]
    _table(ws2, r2 + 1, ["分类", "数量", "内容明细"], meta_rows, [20, 14, 82], wrap_cols={3}, center_cols={2})
    ws2.freeze_panes = "A5"

    # Sheet 3: 权威榜单与税务资质
    ws3 = wb.create_sheet("权威榜单与税务资质")
    r3 = _banner(ws3, 6, f"{name} · 权威榜单全量明细（{len(m.get('rankings') or [])}/{m.get('rankings_total', 0)}）与税务资质", f"国家级/全球级榜单 {m.get('national_rankings', 0)} 项")
    ws3.cell(r3, 1, "一、权威榜单全量明细").font = _SEC_FONT
    r3 = _table(
        ws3, r3 + 1,
        ["榜单名称", "榜单类型", "排名", "年份", "级别", "发布单位"],
        [[x["list_name"], x["list_type"], x["rank_display"], x["year"], x["level"], x["issuer"]] for x in (m.get("rankings") or [])],
        [32, 18, 10, 10, 12, 28], wrap_cols={1, 6}, center_cols={3, 4, 5},
    )
    ws3.cell(r3, 1, "二、税务信用与纳税资质").font = _SEC_FONT
    _table(
        ws3, r3 + 1,
        ["资质全称", "纳税人名称", "税号", "有效期起", "有效期止", "状态"],
        [[t.get("资质全称"), t.get("纳税人名称"), t.get("纳税人识别号"), t.get("有效期起"), t.get("有效期止"), t.get("有效性")] for t in (m.get("tax_rows") or [])],
        [24, 28, 22, 14, 14, 16], center_cols={4, 5, 6},
    )
    ws3.freeze_panes = "A5"

    # Sheet 4: 同类产品企业格局(全量)
    ws4 = wb.create_sheet("同类产品企业格局(全量)")
    r4 = _banner(ws4, 6, f"{name} · 同类项目共 {len(m.get('peers') or [])} 家相似竞品格局基准", str(pb.get("summary_text") or ""))
    ws4.cell(r4, 1, "一、融资阶段与地域集聚汇总").font = _SEC_FONT
    r4 = _table(
        ws4, r4 + 1,
        ["融资阶段分组", "同行家数", "占比推算", "代表项目"],
        [[x["stage"], x["count"], x["share_text"], x["examples"]] for x in (pb.get("financing_stage_dist") or [])],
        [24, 12, 16, 56], wrap_cols={4}, center_cols={2, 3},
    )
    ws4.cell(r4, 1, "二、全量同类项目明细").font = _SEC_FONT
    _table(
        ws4, r4 + 1,
        ["项目名称", "所属企业", "融资阶段分组", "最新轮次", "属地线索", "项目概述"],
        [[p.get("project"), p.get("company"), p.get("stage"), p.get("round"), p.get("region_clue"), p.get("summary")] for p in (m.get("peers") or [])],
        [20, 28, 18, 14, 12, 48], wrap_cols={2, 6}, center_cols={3, 4, 5},
    )
    ws4.freeze_panes = "A5"

    gr_deep = bool(m.get("deep_probe_enabled", ((payload.get("data_source") or {}).get("enabled_modules") or {}).get("deep_probe_enabled", True)))
    # Sheet 5: 舆情趋势与近期及历史风险
    ws5 = wb.create_sheet("舆情趋势与近期及历史风险" if gr_deep else "舆情月度趋势")
    r5 = _banner(
        ws5,
        4,
        f"{name} · 近12个月舆情走势与当前/历史近期及历史风险排雷" if gr_deep else f"{name} · 近12个月舆情月度走势",
        f"切分点：{risk.get('cutoff_date', '-')} ｜ {wording(str(risk.get('verdict', '-')))}" if gr_deep else "消极舆情保持独立计数，不与积极声量抵消",
    )
    if gr_deep:
        ws5.cell(r5, 1, "一、风险时效分层明细（当前存续/近12月 vs 历史已结）").font = _SEC_FONT
        dual_rows = [
            ["当前存续 / 近12月", it.get("category"), it.get("count"), it.get("label")]
            for it in (risk.get("current_items") or [])
        ] + [
            ["历史已结 / 12月前", it.get("category"), it.get("count"), it.get("label")]
            for it in (risk.get("historical_items") or [])
        ]
        r5 = _table(ws5, r5 + 1, ["时效层级", "风险类别", "涉及条数", "核查详情"], dual_rows, [22, 24, 12, 64], wrap_cols={4}, center_cols={1, 3})
        ws5.cell(r5, 1, "二、近12个月舆情月度走势（积极 vs 消极单列）").font = _SEC_FONT
    else:
        ws5.cell(r5, 1, "一、近12个月舆情月度走势（积极 vs 消极单列）").font = _SEC_FONT
    _table(
        ws5, r5 + 1,
        ["月份", "积极舆情", "消极舆情(单列)", "备注"],
        [[t["month"], t["pos"], t["neg"], "独立计数不抵消"] for t in (m.get("sentiment_trend") or [])],
        [16, 14, 16, 36], center_cols={1, 2, 3},
    )
    ws5.freeze_panes = "A5"

    # Sheet 6: 口径清洗与术语注释
    _append_caliber_sheet(wb, title_prefix=name, cf=m.get("caliber_formal") or {}, hyg=m.get("data_hygiene") or {}, glossary=_get_scenario_glossary("growth", deep_on=gr_deep))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# 3. Editable Institutional Word (.docx) Renderer (all 3 modes)
# --------------------------------------------------------------------------- #

_NAVY = "0B3768"
_COVER_GOLD = "D4AF6A"
_COVER_GOLD_LIGHT = "E2C17A"
_ACCENT = "0369A1"
_SLATE = "334155"
_MUTED = "64748B"
_INK = "0F172A"
_RISK = "B91C1C"
_WARN = "B45309"
_UP = "047857"

_TONE_STYLE = {
    "navy": (_NAVY, "E8F1FA"),
    "accent": (_ACCENT, "E8F1FA"),
    "warn": (_WARN, "FEF3C7"),
    "ok": (_UP, "ECFDF5"),
}


def _dclean(val: Any, default: str = "-") -> str:
    if val in (None, "", [], {}):
        return default
    txt = sanitize_scope_copy(val)
    txt = re.sub(r"\*\*(.*?)\*\*", r"\1", txt).replace("**", "")
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt or default


def _set_shading(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(old)
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{fill_hex}"/>')
    tc_pr.append(shd)


def _set_margins(cell, *, top: int = 65, bottom: int = 65, left: int = 95, right: int = 95) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:tcMar")):
        tc_pr.remove(old)
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _set_tbl_borders(table, border_color: str = "CBD5E1") -> None:
    tbl_pr = table._tbl.tblPr
    for old in tbl_pr.findall(qn("w:tblBorders")):
        tbl_pr.remove(old)
    tbl_pr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{_NAVY}"/>'
        '<w:left w:val="none"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{_NAVY}"/>'
        '<w:right w:val="none"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        '</w:tblBorders>'
    ))


def _style_run(run, *, size: float = 9.0, bold: bool = False, color: str = _INK) -> None:
    run.font.name = "PingFang SC"
    r_pr = run._r.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    for attr in ("ascii", "hAnsi", "eastAsia"):
        r_fonts.set(qn(f"w:{attr}"), "PingFang SC")
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def _add_sec_heading(doc: docx.Document, title: str, subtitle: str = "") -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(11)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _style_run(p.add_run(title), size=11.5, bold=True, color=_NAVY)
    p._p.get_or_add_pPr().append(parse_xml(
        f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="8" w:space="3" w:color="{_NAVY}"/></w:pBdr>'
    ))
    if subtitle:
        sp = doc.add_paragraph()
        sp.paragraph_format.space_before = Pt(0)
        sp.paragraph_format.space_after = Pt(4)
        sp.paragraph_format.keep_with_next = True
        _style_run(sp.add_run(_dclean(subtitle, "")), size=8.4, color=_MUTED)


def _add_callout(doc: docx.Document, title: str, body: str, *, tone: str = "navy") -> None:
    bd_hex, bg_hex = _TONE_STYLE.get(tone, _TONE_STYLE["navy"])
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    tbl._tbl.tblPr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="none"/><w:bottom w:val="none"/><w:right w:val="none"/>'
        f'<w:left w:val="single" w:sz="24" w:space="0" w:color="{bd_hex}"/>'
        '</w:tblBorders>'
    ))
    row = tbl.rows[0]
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    c = row.cells[0]
    c.width = Cm(17.0)
    _set_shading(c, bg_hex)
    _set_margins(c, top=80, bottom=80, left=130, right=115)
    p0 = c.paragraphs[0]
    p0.paragraph_format.space_before = Pt(0)
    p0.paragraph_format.space_after = Pt(3)
    _style_run(p0.add_run(_dclean(title, "")), size=9.4, bold=True, color=bd_hex)
    p1 = c.add_paragraph()
    p1.paragraph_format.space_before = Pt(0)
    p1.paragraph_format.space_after = Pt(0)
    _style_run(p1.add_run(_dclean(body, "-")), size=8.7, color=_SLATE)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def _add_styled_table(
    doc: docx.Document,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    widths_cm: Sequence[float],
    *,
    empty_note: str = "暂无相关记录。",
) -> None:
    if not rows:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        _style_run(p.add_run(f"• {empty_note}"), size=8.6, color=_MUTED)
        return
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _set_tbl_borders(tbl)
    hr = tbl.rows[0]
    hr._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    hr._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    for i, h in enumerate(headers):
        c = hr.cells[i]
        c.width = Cm(widths_cm[i])
        _set_shading(c, _NAVY)
        _set_margins(c, top=70, bottom=70, left=85, right=85)
        c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = c.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        _style_run(p.add_run(str(h)), size=8.6, bold=True, color="FFFFFF")
    for r_i, vals in enumerate(rows):
        row = tbl.rows[r_i + 1]
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        bg = "F8FBFF" if r_i % 2 == 1 else "FFFFFF"
        for c_i, val in enumerate(vals):
            c = row.cells[c_i]
            c.width = Cm(widths_cm[c_i])
            _set_shading(c, bg)
            _set_margins(c, top=55, bottom=55, left=85, right=85)
            p = c.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            txt = _dclean(val, "-")
            _style_run(p.add_run(txt), size=8.3, bold=(c_i == 0), color=_INK if txt != "-" else _MUTED)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def _build_cover_bg_svg() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 1188" width="840" height="1188">'
        '<defs>'
        '<linearGradient id="bgTop" x1="0" y1="0" x2="0.85" y2="1">'
        '<stop offset="0%" stop-color="#102F57"/><stop offset="55%" stop-color="#0B2444"/><stop offset="100%" stop-color="#081B35"/>'
        '</linearGradient>'
        '<linearGradient id="bgBot" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#071931"/><stop offset="100%" stop-color="#051123"/>'
        '</linearGradient>'
        '</defs>'
        '<rect x="0" y="0" width="840" height="720" fill="url(#bgTop)"/>'
        '<circle cx="760" cy="190" r="340" fill="none" stroke="#60A5FA" stroke-opacity="0.08" stroke-width="1.5"/>'
        '<circle cx="760" cy="190" r="250" fill="none" stroke="#D4AF6A" stroke-opacity="0.10" stroke-width="1.2"/>'
        '<rect x="0" y="720" width="840" height="468" fill="url(#bgBot)"/>'
        '<rect x="0" y="719" width="840" height="2.2" fill="#D4AF6A"/>'
        '<rect x="0" y="0" width="216" height="22" fill="#D4AF6A"/>'
        '<rect x="216" y="0" width="624" height="22" fill="#1A6FD1"/>'
        '<rect x="0" y="1170" width="216" height="18" fill="#D4AF6A"/>'
        '<rect x="216" y="1170" width="624" height="18" fill="#1A6FD1"/>'
        '</svg>'
    )


def _extract_chart_svgs(cockpit_html: str) -> List[Tuple[str, str, str, int]]:
    out: List[Tuple[str, str, str, int]] = []
    if not cockpit_html or "<svg" not in cockpit_html:
        return out
    pattern = re.compile(
        r'<div class="chart-card">[\s\S]*?<div class="panel-title">(?:<span>)?([^<]+)(?:</span>)?[\s\S]*?(<svg[\s\S]*?</svg>)'
    )
    for idx, m in enumerate(pattern.finditer(cockpit_html), start=1):
        title = _html.unescape(m.group(1)).replace("离线矢量图", "").replace("矢量图表", "").replace("ECharts", "").strip()
        out.append((f"chart_{idx}", title or f"核心图表 {idx}", m.group(2), 960))
    return out


from chart_evidence import bind_chart_sources, launch_chart_browser


@bind_chart_sources
def _rasterize_svgs(items: Sequence[Tuple[str, str, int]]) -> Dict[str, bytes]:
    if not items:
        return {}
    blocks: List[str] = []
    for idx, (key, svg, w_px) in enumerate(items):
        pad = "0" if key == "cover_bg" else "8px 10px"
        bg = "transparent" if key == "cover_bg" else "#ffffff"
        blocks.append(f'<div id="svg_{idx}" style="display:inline-block;background:{bg};padding:{pad};width:{int(w_px)}px;box-sizing:border-box;">{svg}</div>')
    doc_html = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        "body{margin:0;padding:10px;background:#ffffff;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;}"
        "svg{display:block;width:100%;height:auto;}</style></head><body>" + "".join(blocks) + "</body></html>"
    )
    png_map: Dict[str, bytes] = {}
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = launch_chart_browser(p)
            try:
                ctx = browser.new_context(viewport={"width": 1080, "height": 1400}, device_scale_factor=2)
                page = ctx.new_page()
                page.set_content(doc_html, wait_until="load")
                for idx, (key, _, _) in enumerate(items):
                    b = page.locator(f"#svg_{idx}").screenshot(type="png")
                    if b:
                        png_map[key] = b
            finally:
                browser.close()
    except Exception:
        return {}
    return png_map


def _attach_cover_bg(paragraph, bg_png: bytes) -> None:
    run = paragraph.add_run()
    run.add_picture(io.BytesIO(bg_png), width=Cm(21.0), height=Cm(29.7))
    drawing = run._r.find(qn("w:drawing"))
    if drawing is None:
        return
    inline = drawing.find(qn("wp:inline"))
    if inline is None:
        return
    anchor = parse_xml(
        f'<wp:anchor {nsdecls("wp")} distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="0" behindDoc="1" locked="0" layoutInCell="0" allowOverlap="1">'
        '<wp:simplePos x="0" y="0"/>'
        '<wp:positionH relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionH>'
        '<wp:positionV relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionV>'
        '</wp:anchor>'
    )
    extent = inline.find(qn("wp:extent"))
    if extent is not None:
        extent.set("cx", "7560000")
        extent.set("cy", "10692000")
        anchor.append(extent)
    anchor.append(parse_xml(f'<wp:effectExtent {nsdecls("wp")} l="0" t="0" r="0" b="0"/>'))
    anchor.append(parse_xml(f'<wp:wrapNone {nsdecls("wp")}/>'))
    for tag in ("wp:docPr", "wp:cNvGraphicFramePr", "a:graphic"):
        node = inline.find(qn(tag))
        if node is not None:
            anchor.append(node)
    drawing.remove(inline)
    drawing.append(anchor)


def _add_cover(doc: docx.Document, *, subject_name: str, cover_tag: str, subtitle: str, gen_date: str, dry_run: bool, bg_png: Optional[bytes], deep_on: bool = True) -> None:
    p_en = doc.add_paragraph()
    p_en.paragraph_format.space_before = Pt(4)
    p_en.paragraph_format.space_after = Pt(4)
    if bg_png:
        _attach_cover_bg(p_en, bg_png)
    _style_run(p_en.add_run("ENTERPRISE OPERATION & CAPITAL INTELLIGENCE"), size=8.6, color="86A9D2")

    p_cat = doc.add_paragraph()
    p_cat.paragraph_format.space_after = Pt(0)
    _style_run(p_cat.add_run(cover_tag), size=11.5, bold=True, color=_COVER_GOLD_LIGHT)

    p_rule = doc.add_paragraph()
    p_rule.paragraph_format.space_before = Pt(120)
    p_rule.paragraph_format.space_after = Pt(12)
    _style_run(p_rule.add_run("━━━━━━━━"), size=10.5, bold=True, color=_COVER_GOLD)

    p_main = doc.add_paragraph()
    p_main.paragraph_format.space_after = Pt(12)
    title_sz = 26.0 if len(subject_name) <= 16 else (21.5 if len(subject_name) <= 26 else 18.0)
    _style_run(p_main.add_run(subject_name), size=title_sz, bold=True, color="FFFFFF")

    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_after = Pt(16)
    _style_run(p_sub.add_run(subtitle), size=15.5, bold=True, color="D6E7FA")

    gap_pt = 155 if len(subject_name) <= 16 else 115
    p_gap = doc.add_paragraph()
    p_gap.paragraph_format.space_before = Pt(gap_pt)
    p_gap.paragraph_format.line_spacing = Pt(1)
    p_gap.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY

    meta_rows = [
        ("分析主体", subject_name),
        ("报告定位", cover_tag),
        ("数据形态", "离线样例演练数据" if dry_run else ("公开企业经营与司法公示实采" if deep_on else "公开企业经营与投融资实采")),
        ("生成日期", gen_date),
    ]
    for lk, lv in meta_rows:
        pm = doc.add_paragraph()
        pm.paragraph_format.space_before = Pt(2)
        pm.paragraph_format.space_after = Pt(2)
        _style_run(pm.add_run(f"{lk}："), size=9.4, bold=True, color="8FB2D9")
        _style_run(pm.add_run(_dclean(lv)), size=9.4, color="FFFFFF")

    doc.add_page_break()


def _add_figure(doc: docx.Document, caption: str, png_bytes: bytes) -> None:
    p_cap = doc.add_paragraph()
    p_cap.paragraph_format.space_before = Pt(6)
    p_cap.paragraph_format.space_after = Pt(2)
    p_cap.paragraph_format.keep_with_next = True
    _style_run(p_cap.add_run(caption), size=8.8, bold=True, color=_NAVY)
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_after = Pt(6)
    p_img.add_run().add_picture(io.BytesIO(png_bytes), width=Cm(15.6))


def build_operation_docx(payload: Mapping[str, Any], output_path: pathlib.Path, *, cockpit_html: str) -> pathlib.Path:
    mode = resolve_scenario_mode(payload)
    meta = get_scenario_meta(mode)
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    is_dry = bool(ds.get("dry_run"))
    ds_enabled = (ds.get("enabled_modules") or {}) if isinstance(ds, Mapping) else {}
    _op_forensics = core.get("operation_forensics") if isinstance(core.get("operation_forensics"), Mapping) else {}
    deep_on = bool(
        _op_forensics.get("deep_probe_enabled")
        if "deep_probe_enabled" in _op_forensics
        else ds_enabled.get("deep_probe_enabled", True)
    )

    doc = docx.Document()
    sec0 = doc.sections[0]
    sec0.page_width = Cm(21.0)
    sec0.page_height = Cm(29.7)
    sec0.top_margin = Cm(1.8)
    sec0.bottom_margin = Cm(1.8)
    sec0.left_margin = Cm(2.0)
    sec0.right_margin = Cm(2.0)
    sec0.different_first_page_header_footer = True

    extracted = _extract_chart_svgs(cockpit_html)
    batch: List[Tuple[str, str, int]] = [("cover_bg", _build_cover_bg_svg(), 1240)]
    for cid, _ctitle, svg_str, w_px in extracted[:6]:
        batch.append((cid, svg_str, w_px))
    png_map = _rasterize_svgs(batch)

    if mode == "compare":
        m = core.get("operation_compare") or {}
        sname = str(m.get("subject_name") or "企业经营横向对标")
        cmp_deep = bool(m.get("deep_probe_enabled", deep_on))
        _add_cover(doc, subject_name=sname, cover_tag=meta["cover_tag"], subtitle=meta["docx_prefix"], gen_date=gen_date, dry_run=is_dry, bg_png=png_map.get("cover_bg"), deep_on=cmp_deep)
        _style_run(sec0.header.paragraphs[0].add_run(f"{sname} · {meta['docx_prefix']}"), size=8.0, color=_MUTED)

        def _add_sub_h(txt: str) -> None:
            ps = doc.add_paragraph()
            ps.paragraph_format.space_before = Pt(6)
            ps.paragraph_format.space_after = Pt(3)
            ps.paragraph_format.keep_with_next = True
            _style_run(ps.add_run(txt), size=10.2, bold=True, color=_NAVY)

        comps = list(m.get("competitors") or [])
        if cmp_deep:
            _add_sec_heading(doc, "一、经营指标与司法记录对照", "严格切分近12个月当前存续风险与12个月前历史陈案")
            _add_sub_h("1.1 企业经营规模、实缴资本、报道与司法记录")
            _add_styled_table(
                doc,
                ["对标企业", "规模/营业额", "实缴资本", "榜单/融资", "同类企业", "消极舆情", "近12月被执行/历史"],
                [[c["short_name"], f"{c['staff_scale']} / {c['annual_turnover']}", c["paid_capital"], f"{c['rankings_fetched']}榜 / {c['financing_count']}轮", f"{c['similar_fetched']}家(上市{c['peer_listed_count']})", f"{c['sent_neg']}条({c['sent_neg_pct']}%)", f"{c['risk']['enf_current']} / {c['risk']['enf_historical']}条"] for c in comps],
                [2.4, 2.8, 2.3, 2.2, 2.5, 2.2, 2.6],
            )
            _add_sub_h("1.2 近期及历史司法记录与经营动向")
            risk_cmp_rows: List[List[str]] = []
            for c in comps:
                rk = c.get("risk") or {}
                cur_txt = "；".join(str(x.get("label") or "") for x in (rk.get("current_items") or [])[:3]) or "无当前存续或近12月新增风险"
                hist_txt = "；".join(str(x.get("label") or "") for x in (rk.get("historical_items") or [])[:3]) or "无12个月前历史司法风险"
                risk_cmp_rows.append([
                    c["short_name"],
                    wording(str(rk.get("verdict") or "-")),
                    cur_txt,
                    hist_txt,
                    c.get("trend_tags_display") or "-",
                ])
            _add_styled_table(
                doc,
                ["对标企业", "风险定性", "近12月/存续风险", "12个月前历史已结", "近期经营动态标签"],
                risk_cmp_rows,
                [2.0, 3.0, 4.4, 4.2, 3.4],
            )
        else:
            _add_sec_heading(doc, "一、核心经营指标横向对照", "涵盖经营规模、权威榜单、公开融资、同类企业与舆情表现")
            _add_sub_h("1.1 企业经营规模、榜单、融资与报道对照")
            _add_styled_table(
                doc,
                ["对标企业", "规模/营业额", "榜单/融资", "同类企业", "税务资质", "消极舆情"],
                [[c["short_name"], f"{c['staff_scale']} / {c['annual_turnover']}", f"{c['rankings_fetched']}榜 / {c['financing_count']}轮", f"{c['similar_fetched']}家(上市{c['peer_listed_count']})", f"{c['tax_count']}项", f"{c['sent_neg']}条({c['sent_neg_pct']}%)"] for c in comps],
                [2.6, 3.4, 2.8, 3.2, 2.2, 2.8],
            )
            _add_sub_h("1.2 近期经营动向标签对照")
            _add_styled_table(
                doc,
                ["对标企业", "近期经营动态标签"],
                [[c["short_name"], c.get("trend_tags_display") or "-"] for c in comps],
                [3.6, 13.4],
            )
        for idx, (cid, ctitle, _svg, _w) in enumerate(extracted[:6], start=1):
            if png_map.get(cid):
                _add_figure(doc, f"图 {idx}：{ctitle}", png_map[cid])

        # Chapter 2: Rankings & honor prestige comparison
        all_rankings = list(m.get("all_rankings") or [])
        shared_rankings = list(m.get("shared_rankings") or [])
        _add_sec_heading(doc, f"二、榜单及所获荣誉明细（共 {len(all_rankings)} 项）", "完整披露各方权威上榜记录与同榜单横向交锋位次")
        if shared_rankings:
            _add_sub_h(f"2.1 同榜单交锋对比（共 {len(shared_rankings)} 项重合系列）")
            _add_styled_table(
                doc,
                ["重合榜单系列", "各方上榜年份与位次对照"],
                [[sr.get("list_group"), sr.get("details")] for sr in shared_rankings],
                [5.0, 12.0],
            )
        _add_sub_h(f"2.2 全量权威榜单与荣誉入围明细（共 {len(all_rankings)} 项）")
        rk_rows: List[List[str]] = []
        seen_rk = set()
        for r_item in all_rankings:
            row_r = [
                _dclean(r_item.get("enterprise")),
                _dclean(r_item.get("list_name")),
                _dclean(r_item.get("list_type")),
                _dclean(r_item.get("rank_display")),
                _dclean(r_item.get("year")),
                f"{_dclean(r_item.get('level'))} / {_dclean(r_item.get('issuer'))}",
            ]
            if tuple(row_r) in seen_rk:
                continue
            seen_rk.add(tuple(row_r))
            rk_rows.append(row_r)
        _add_styled_table(
            doc,
            ["企业", "榜单名称", "榜单类型", "排名", "年份", "级别 / 发布机构"],
            rk_rows,
            [1.8, 4.6, 2.8, 1.3, 1.4, 5.1],
            empty_note="当前对标企业暂无公开权威榜单记录。",
        )

        # Chapter 3: Capital financing & tax qualification comparison
        all_fin = list(m.get("all_financing") or [])
        shared_inv = list(m.get("shared_investors") or [])
        all_tax = list(m.get("all_tax_rows") or [])
        _add_sec_heading(doc, f"三、资本融资历程与税务信用资质对照（融资 {len(all_fin)} 轮 / 税务 {len(all_tax)} 项）", "融资轮次、共同参投机构与税务资质")
        if shared_inv:
            _add_sub_h(f"3.1 共同参投机构（共 {len(shared_inv)} 家）")
            _add_styled_table(
                doc,
                ["共同参投机构", "共同投资对标主体"],
                [[si.get("investor"), si.get("enterprises")] for si in shared_inv],
                [6.0, 11.0],
            )
        if all_fin:
            _add_sub_h(f"3.2 历轮融资时间轴明细（共 {len(all_fin)} 轮）")
            fin_rows: List[List[str]] = []
            seen_fin = set()
            for f_item in all_fin:
                row_f = [
                    _dclean(f_item.get("enterprise")),
                    _dclean(f_item.get("date")),
                    _dclean(f_item.get("round")),
                    _dclean(f_item.get("amount")),
                    _dclean(f_item.get("investors")),
                ]
                if tuple(row_f) in seen_fin:
                    continue
                seen_fin.add(tuple(row_f))
                fin_rows.append(row_f)
            _add_styled_table(
                doc,
                ["企业", "融资日期", "融资轮次", "披露金额", "参投机构"],
                fin_rows,
                [2.0, 2.4, 2.4, 2.4, 7.8],
            )
        if all_tax:
            _add_sub_h(f"3.3 税务资质与一般纳税人资历（共 {len(all_tax)} 项）")
            tax_rows: List[List[str]] = []
            seen_tax = set()
            for t_item in all_tax:
                row_t = [
                    _dclean(t_item.get("enterprise")),
                    _dclean(t_item.get("资质全称")),
                    _dclean(t_item.get("有效期起")),
                    _dclean(t_item.get("有效期止")),
                    _dclean(t_item.get("有效性")),
                ]
                if tuple(row_t) in seen_tax:
                    continue
                seen_tax.add(tuple(row_t))
                tax_rows.append(row_t)
            _add_styled_table(
                doc,
                ["企业", "税务资质名称", "有效期起", "有效期止", "状态口径"],
                tax_rows,
                [2.2, 5.4, 2.6, 2.6, 4.2],
            )

        # Chapter 4: Overlapping & exclusive peer competition matrix
        overlaps = list(m.get("overlapping_peers") or [])
        exclusives = list(m.get("exclusive_peers") or [])
        _add_sec_heading(doc, f"四、同行竞争重叠与独占对手矩阵（重合 {len(overlaps)} 家 / 独占 {len(exclusives)} 家）", "按归属企业与项目名归一化识别双方共同列出和各自单独列出的项目")
        _add_sub_h(f"4.1 共同列入的同类项目清单（共 {len(overlaps)} 家）")
        ov_p_rows: List[List[str]] = []
        seen_op = set()
        for o in overlaps:
            summ = _dclean(o.get("summary"))
            if len(summ) > 95:
                from docx_report_kit import _fit_complete_clauses

                summ = _fit_complete_clauses(summ, max_chars=105, end_period=True)
            row_o = [
                _dclean(o.get("project")),
                _dclean(o.get("company")),
                " ∩ ".join(o.get("owners") or []),
                f"{_dclean(o.get('stage'))} / {_dclean(o.get('round'))}",
                _dclean(o.get("region")),
                summ,
            ]
            if tuple(row_o[:2]) in seen_op:
                continue
            seen_op.add(tuple(row_o[:2]))
            ov_p_rows.append(row_o)
        _add_styled_table(
            doc,
            ["项目名称", "所属企业", "重合主体", "融资阶段", "属地", "主营定位摘要"],
            ov_p_rows,
            [2.4, 4.2, 2.2, 2.6, 1.5, 4.1],
            empty_note="当前对标企业在同类项目池中未出现同名重合项目。",
        )

        # Balanced exclusive peer matrix (prioritize listed & later-stage peers across each competitor)
        stage_priority = {"已上市/新三板": 0, "并购/战略投资": 1, "C轮及以上(后期)": 2, "A/B轮(成长期)": 3, "早期(天使/种子)": 4}
        by_owner: Dict[str, List[Mapping[str, Any]]] = {}
        for ep in exclusives:
            owner_lbl = "、".join(ep.get("owners") or []) or "-"
            by_owner.setdefault(owner_lbl, []).append(ep)
        for ol in by_owner:
            by_owner[ol].sort(key=lambda x: (stage_priority.get(str(x.get("stage") or ""), 9), str(x.get("project") or "")))
        picked_ex: List[Mapping[str, Any]] = []
        seen_ep = set()
        per_owner_cap = max(12, 24 // max(1, len(by_owner)))
        ordered_owners = [c["short_name"] for c in comps] + [k for k in by_owner if k not in {c["short_name"] for c in comps}]
        for ol in ordered_owners:
            added_o = 0
            for ep in by_owner.get(ol, []):
                k_ep = (_dclean(ep.get("project")), _dclean(ep.get("company")))
                if k_ep in seen_ep:
                    continue
                seen_ep.add(k_ep)
                picked_ex.append(ep)
                added_o += 1
                if added_o >= per_owner_cap:
                    break
        _add_sub_h(f"4.2 各方独占代表性同行对手矩阵（精选前 {len(picked_ex)} / 共 {len(exclusives)} 家，优先收录上市及中后期项目）")
        ex_p_rows: List[List[str]] = []
        for ep in picked_ex:
            summ = _dclean(ep.get("summary"))
            if len(summ) > 90:
                from docx_report_kit import _fit_complete_clauses

                summ = _fit_complete_clauses(summ, max_chars=100, end_period=True)
            ex_p_rows.append([
                "、".join(ep.get("owners") or []) or "-",
                _dclean(ep.get("project")),
                _dclean(ep.get("company")),
                f"{_dclean(ep.get('stage'))} / {_dclean(ep.get('round'))}",
                _dclean(ep.get("region")),
                summ,
            ])
        _add_styled_table(
            doc,
            ["对标阵营", "项目名称", "所属企业", "融资阶段", "属地", "核心业务摘要"],
            ex_p_rows,
            [1.8, 2.4, 4.2, 2.8, 1.6, 4.2],
            empty_note="当前暂无独占同赛道项目记录。",
        )

        cf = m.get("caliber_formal") or {}
        _add_sec_heading(doc, "口径与边界", "数据范围、参考依据与注意事项")
        _add_styled_table(doc, ["口径项", "详细说明"], [["数据范围", cf.get("data_scope")], ["参考依据", cf.get("reference_basis")], ["需要注意的点", cf.get("attention_text")]], [3.4, 13.6])

        _add_sec_heading(doc, "指标口径与专业术语注释", "")
        _add_styled_table(doc, ["专业术语 / 指标", "口径定义与解读提示"], [[t, d] for t, d in _get_scenario_glossary("compare", deep_on=cmp_deep)], [4.2, 12.8])

    elif mode == "growth":
        m = core.get("operation_growth") or {}
        name = str(m.get("subject_name") or "目标企业")
        gr_deep = bool(m.get("deep_probe_enabled", deep_on))
        _add_cover(doc, subject_name=name, cover_tag=meta["cover_tag"], subtitle=meta["docx_prefix"], gen_date=gen_date, dry_run=is_dry, bg_png=png_map.get("cover_bg"), deep_on=gr_deep)
        _style_run(sec0.header.paragraphs[0].add_run(f"{name} · {meta['docx_prefix']}"), size=8.0, color=_MUTED)

        _cn_nums = ("一", "二", "三", "四", "五", "六")
        _g_sec = 0
        def _g_head(title: str, sub: str = "") -> None:
            nonlocal _g_sec
            _add_sec_heading(doc, f"{_cn_nums[_g_sec]}、{title}", sub)
            _g_sec += 1

        risk = m.get("risk") or {}
        if gr_deep:
            _g_head("当前与历史风险记录", f"阶段定性：{m.get('maturity_stage', '-')} ｜ 切分点：{risk.get('cutoff_date', '-')} ｜ {wording(str(risk.get('verdict', '-')))}")
            dual_rows = [["当前/近12月", x.get("category"), str(x.get("count")), x.get("label")] for x in (risk.get("current_items") or [])] + [["历史/12月前", x.get("category"), str(x.get("count")), x.get("label")] for x in (risk.get("historical_items") or [])]
            _add_styled_table(doc, ["时效层级", "风险类别", "条数", "详情说明"], dual_rows, [2.6, 3.4, 1.4, 9.6])

        _g_head("全量融资时间轴与代表榜单", f"融资 {len(m.get('financing_timeline') or [])} 轮 ｜ 榜单 {len(m.get('rankings') or [])}/{m.get('rankings_total', 0)} 项")
        _add_styled_table(
            doc,
            ["轮序", "融资日期", "轮次", "融资金额", "间隔", "参投机构"],
            [[str(f["seq"]), f["date"], f["round"], f["amount"], f["interval_display"], f["investors"]] for f in (m.get("financing_timeline") or [])],
            [1.1, 2.2, 2.0, 2.4, 2.5, 6.8],
        )
        _add_styled_table(
            doc,
            ["榜单名称", "类型", "排名", "年份", "级别", "发布单位"],
            [[x["list_name"], x["list_type"], x["rank_display"], x["year"], x["level"], x["issuer"]] for x in (m.get("rankings") or [])[:17]],
            [4.8, 2.8, 1.4, 1.4, 2.0, 4.6],
        )

        _g_head("核心可视化图谱", "榜单排名、同类项目、报道走势与司法记录" if gr_deep else "榜单排名、同类项目与报道走势")
        for idx, (cid, ctitle, _svg, _w) in enumerate(extracted[:6], start=1):
            if png_map.get(cid):
                _add_figure(doc, f"图 {idx}：{ctitle}", png_map[cid])

        pb = m.get("peer_benchmark") or {}
        _g_head(f"同类产品企业格局基准（共 {pb.get('total_peers', 0)} 家）", str(pb.get("summary_text") or ""))
        _add_styled_table(
            doc,
            ["融资阶段分组", "家数", "占比推算", "代表竞品"],
            [[x["stage"], str(x["count"]), x["share_text"], x["examples"]] for x in (pb.get("financing_stage_dist") or [])],
            [3.8, 1.6, 2.4, 9.2],
        )

        cf = m.get("caliber_formal") or {}
        _add_sec_heading(doc, "口径与边界", "数据范围、参考依据与注意事项")
        _add_styled_table(doc, ["口径项", "详细说明"], [["数据范围", cf.get("data_scope")], ["参考依据", cf.get("reference_basis")], ["需要注意的点", cf.get("attention_text")]], [3.4, 13.6])

        _add_sec_heading(doc, "指标口径与专业术语注释", "")
        _add_styled_table(doc, ["专业术语 / 指标", "口径定义与解读提示"], [[t, d] for t, d in _get_scenario_glossary("growth", deep_on=gr_deep)], [4.2, 12.8])

    else:  # standard
        pulse = core.get("operation_pulse") or {}
        forensics = core.get("operation_forensics") or {}
        pb = forensics.get("peer_benchmark") or {}
        name = str(pulse.get("subject_name") or (payload.get("subject") or {}).get("enterprise") or "目标企业")
        _add_cover(doc, subject_name=name, cover_tag=meta["cover_tag"], subtitle=meta["docx_prefix"], gen_date=gen_date, dry_run=is_dry, bg_png=png_map.get("cover_bg"), deep_on=deep_on)
        _style_run(sec0.header.paragraphs[0].add_run(f"{name} · {meta['docx_prefix']}"), size=8.0, color=_MUTED)

        _cn_nums = ("一", "二", "三", "四", "五", "六")
        _s_sec = 0
        def _s_head(title: str, sub: str = "") -> None:
            nonlocal _s_sec
            _add_sec_heading(doc, f"{_cn_nums[_s_sec]}、{title}", sub)
            _s_sec += 1

        dual = payload.get("risk_dual_track") if isinstance(payload.get("risk_dual_track"), Mapping) else {}
        if deep_on and dual and (dual.get("current_items") or dual.get("historical_items")):
            _s_head("风险时效分层（当前近12月 vs 历史已结）", f"切分点：{dual.get('cutoff_date', '-')} ｜ {wording(str(dual.get('verdict', '-')))}")
            drows = [["当前/近12月", x.get("category"), str(x.get("count")), x.get("label")] for x in (dual.get("current_items") or [])] + [["历史/12月前", x.get("category"), str(x.get("count")), x.get("label")] for x in (dual.get("historical_items") or [])]
            _add_styled_table(doc, ["时效层级", "风险类别", "条数", "核查详情"], drows, [2.6, 3.4, 1.4, 9.6])

        _s_head("核心量化指标与可视化图谱", "经营规模、报道量、行业榜单及同类项目融资与地域分布")
        _add_styled_table(
            doc,
            ["指标名称", "当前值", "口径说明"],
            [[k.get("label"), k.get("value"), k.get("hint")] for k in (pulse.get("kpis") or [])],
            [4.0, 4.2, 8.8],
        )
        for idx, (cid, ctitle, _svg, _w) in enumerate(extracted[:5], start=1):
            if png_map.get(cid):
                _add_figure(doc, f"图 {idx}：{ctitle}", png_map[cid])

        _s_head(f"权威榜单全量明细（共 {len(pulse.get('rankings') or [])} 项）", "")
        _add_styled_table(
            doc,
            ["榜单名称", "类型", "排名", "年份", "级别", "发布单位"],
            [[x["list_name"], x["list_type"], x["rank_display"], x["year"], x["level"], x["issuer"]] for x in (pulse.get("rankings") or [])],
            [4.8, 2.8, 1.4, 1.4, 2.0, 4.6],
        )

        fin_rows = list(pulse.get("financing") or [])
        tax_rows = list(pulse.get("tax_quals") or [])
        if fin_rows or tax_rows:
            _s_head(f"历轮融资历程与税务信用资质（融资 {len(fin_rows)} 轮 / 税务 {len(tax_rows)} 项）", "")
            if fin_rows:
                _add_styled_table(
                    doc,
                    ["融资日期", "轮次", "融资金额", "投资方"],
                    [[f.get("date"), f.get("round"), f.get("amount"), f.get("investors")] for f in fin_rows[:20]],
                    [2.4, 2.4, 2.8, 9.4],
                )
            if tax_rows:
                _add_styled_table(
                    doc,
                    ["税务认定资质", "纳税人名称", "纳税人识别号", "有效期"],
                    [[t.get("qual_name"), t.get("taxpayer"), t.get("tax_id"), f"{t.get('valid_from', '-')} ~ {t.get('valid_to', '-')}"] for t in tax_rows[:12]],
                    [4.2, 4.8, 3.6, 4.4],
                )

        if int(pb.get("total_peers") or 0) > 0:
            _s_head(f"同类项目基准对标（共 {pb.get('total_peers', 0)} 家）", str(pb.get("summary_text") or ""))
            _add_styled_table(
                doc,
                ["融资阶段分组", "家数", "占比推算", "代表项目"],
                [[x["stage"], str(x["count"]), x["share_text"], x["examples"]] for x in (pb.get("financing_stage_dist") or [])],
                [3.8, 1.6, 2.4, 9.2],
            )

        cal = _extract_caliber(payload)
        _add_sec_heading(doc, "口径与边界", "数据范围、参考依据与注意事项")
        _add_styled_table(
            doc,
            ["口径项", "详细说明"],
            [["数据范围", cal.get("data_scope")], ["参考依据", cal.get("reference_basis")], ["需要注意的点", cal.get("attention_text")]],
            [3.4, 13.6],
        )

        _add_sec_heading(doc, "指标口径与专业术语注释", "")
        _add_styled_table(doc, ["专业术语 / 指标", "口径定义与解读提示"], [[t, d] for t, d in get_domain_glossary(payload)], [4.2, 12.8])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# 4. Executive IM Markdown Brief Renderer (`compare` & `growth`)
# --------------------------------------------------------------------------- #

def render_scenario_brief_markdown(payload: Mapping[str, Any]) -> str:
    mode = resolve_scenario_mode(payload)
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"

    if mode == "compare":
        m = core.get("operation_compare") or {}
        sname = str(m.get("subject_name") or "企业经营横向对标")
        cf = m.get("caliber_formal") or {}
        hyg = m.get("data_hygiene") or {}
        comps = list(m.get("competitors") or [])
        overlaps = list(m.get("overlapping_peers") or [])
        lines: List[str] = [
            f"# 企业经营横向对标速报 · {sname}",
            "",
            "## 一、核心横向研判",
            "",
        ]
        for c in (m.get("executive_highlights") or [])[:4]:
            lines.append(f"- **【{c.get('tag', '-')}】{c.get('title', '-')}**：{highlight_conclusion_markdown(c.get('body', '-'))}")
        lines.extend([
            "",
            "## 二、口径与边界",
            "",
            f"- **数据范围**：{sanitize_scope_copy(cf.get('data_scope', '-'))}",
            f"- **参考依据**：{sanitize_scope_copy(cf.get('reference_basis', '-'))}",
            f"- **需要注意的点**：{sanitize_scope_copy(cf.get('attention_text', '-'))}",
            "",
            "## 三、核心量化指标横向对照",
            "",
            "| 对标企业 | 人员规模 / 营业额 | 实缴资本 | 全量榜单 | 公开融资 | 同类企业 | 税务资质 | 消极舆情(单列) |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ])
        for c in comps:
            lines.append(
                f"| **{c['short_name']}** | `{c['staff_scale']}` / `{c['annual_turnover']}` | `{c['paid_capital']}` | `{c['rankings_fetched']}/{c['rankings_total']} 项` | `{c['financing_count']} 轮` | `{c['similar_fetched']}/{c['similar_total']} 家` | `{c['tax_count']} 项（约 {c['tax_years']} 年）` | `{c['sent_neg']} 条（约 {c['sent_neg_pct']}%）` |"
            )
        # Also include payload metrics summary lines for strict cross-file metric consistency
        p_metrics = [x for x in (payload.get("metrics") or []) if isinstance(x, Mapping) and x.get("value") not in (None, "", "-")]
        if p_metrics:
            lines.append("")
            lines.append("- **汇总核心指标**：" + " ｜ ".join(f"{x['label']} `{x['value']}`" for x in p_metrics[:6]))
        lines.extend([
            "",
            "## 四、风险时效分层对比（当前存续/近12月 vs 历史已结）",
            "",
        ])
        for c in comps:
            r = c["risk"]
            lines.append(
                f"- **{c['short_name']}**（切分点 `{r['cutoff_date']}` · {r['verdict']}）："
                f"近12月被执行 `{r['enf_current']} 条`（历史 `{r['enf_historical']} 条`）、"
                f"近12月裁判 `{r['jd_current']} 份`（累计 `{r['jd_total']} 份`）、"
                f"近期开庭 `{r['kt_current']} 条`（累计 `{r['kt_total']} 条`）、失信 `{r['dishonest']}` / 限高 `{r['limited']}` / 动产抵押 `{r['mortgage']}`。"
            )
        lines.extend(["", f"## 五、共同列入的同类项目（共 {len(overlaps)} 家）", ""])
        if overlaps:
            for o in overlaps[:10]:
                lines.append(f"- **重合竞品**：`{o['project']}`（{o['company']}）｜{o['stage']} / {o['round']}｜{o['region']}")
        else:
            lines.append("- 双方同类项目池无同名重合项目，细分赛道呈现差异化错位布局。")
        lines.extend([
            "",
            "## 六、数据问题发现以及处理方式",
            "",
            f"- **核查总览**：{highlight_conclusion_markdown(hyg.get('summary_text', '-'))}",
        ])
        for fa in (hyg.get("findings_and_actions") or []):
            lines.append(f"- **{fa.get('问题类型', '-')}**：{fa.get('发现情况', '-')} → 处理方式：{fa.get('处理方式', '-')}")
        lines.extend(["", "## 七、指标口径与专业术语注释", ""])
        for t, d in _SCENARIO_GLOSSARY["compare"]:
            lines.append(f"- **{t}**：{d}")
        lines.extend(["", "---", f"注：完整交互式对比看板、矢量图表与可编辑台账请查看同目录 `.html`、`.pdf`、`.xlsx` 与 `.docx` 文件（生成日期：{gen_date}）。"])
        return "\n".join(lines).rstrip() + "\n"

    # growth
    m = core.get("operation_growth") or {}
    name = str(m.get("subject_name") or "目标企业")
    cf = m.get("caliber_formal") or {}
    hyg = m.get("data_hygiene") or {}
    risk = m.get("risk") or {}
    pb = m.get("peer_benchmark") or {}
    lines = [
        f"# 成长性与融资分析速报 · {name}",
        "",
        "## 一、投研成长性与商业成熟度主要发现",
        "",
    ]
    for c in (m.get("executive_highlights") or [])[:4]:
        lines.append(f"- **【{c.get('tag', '-')}】{c.get('title', '-')}**：{highlight_conclusion_markdown(c.get('body', '-'))}")
    lines.extend([
        "",
        "## 二、口径与边界",
        "",
        f"- **数据范围**：{sanitize_scope_copy(cf.get('data_scope', '-'))}",
        f"- **参考依据**：{sanitize_scope_copy(cf.get('reference_basis', '-'))}",
        f"- **需要注意的点**：{sanitize_scope_copy(cf.get('attention_text', '-'))}",
        "",
        "## 三、风险时效分层（当前存续/近12月 vs 历史已结）",
        "",
        f"- **综合研判**：{wording(str(risk.get('verdict', '-')))}（切分点 `{risk.get('cutoff_date', '-')}`）",
        "- **当前存续 / 近12月新增**：" + ("；".join(str(x.get("label")) for x in (risk.get("current_items") or [])) or "未检出新增实质风险"),
        "- **历史已结 / 12月前记录**：" + ("；".join(str(x.get("label")) for x in (risk.get("historical_items") or [])) or "未检出历史风险记录"),
        "",
        "## 四、核心量化指标一览",
        "",
        "| 指标 | 数值 | 口径说明 |",
        "| --- | --- | --- |",
    ])
    for pm in (payload.get("metrics") or [])[:12]:
        if isinstance(pm, Mapping) and pm.get("value") not in (None, "", "-"):
            lines.append(f"| **{pm.get('label')}** | `{pm.get('value')}` | {sanitize_scope_copy(pm.get('hint') or '-')} |")
    lines.extend(["", f"## 五、全量融资历程（共 {len(m.get('financing_timeline') or [])} 轮）与同赛道参照（{pb.get('total_peers', 0)} 家）", ""])
    for f in (m.get("financing_timeline") or []):
        lines.append(f"- `{f['date']}` **{f['round']}**｜金额 `{f['amount']}`｜{f['interval_display']}｜投资方：{f['investors']}")
    lines.append(f"- **同类项目分布**：{pb.get('summary_text', '-')}")
    lines.extend([
        "",
        "## 六、数据问题发现以及处理方式",
        "",
        f"- **核查总览**：{highlight_conclusion_markdown(hyg.get('summary_text', '-'))}",
    ])
    for fa in (hyg.get("findings_and_actions") or []):
        lines.append(f"- **{fa.get('问题类型', '-')}**：{fa.get('发现情况', '-')} → 处理方式：{fa.get('处理方式', '-')}")
    lines.extend(["", "## 七、指标口径与专业术语注释", ""])
    for t, d in _SCENARIO_GLOSSARY["growth"]:
        lines.append(f"- **{t}**：{d}")
    lines.extend(["", "---", f"注：完整交互式评估看板、矢量图表与可编辑台账请查看同目录 `.html`、`.pdf`、`.xlsx` 与 `.docx` 文件（生成日期：{gen_date}）。"])
    return "\n".join(lines).rstrip() + "\n"


# --------------------------------------------------------------------------- #
# 5. Orchestrator Entrypoint
# --------------------------------------------------------------------------- #

def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "企业分析")[:40]


def generate_scenario_deliverables(payload: Dict[str, Any], out_dir: pathlib.Path) -> List[Dict[str, str]]:
    """Generate V3 Word (.docx) deliverable for `compare` or `growth` scenario (chart SVGs rendered strictly in memory)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    mode = resolve_scenario_mode(payload)
    meta = get_scenario_meta(mode)
    subj = payload.get("subject") or {}
    core = payload.get("core_analysis") or {}
    if mode == "compare":
        raw_name = str((core.get("operation_compare") or {}).get("subject_name") or subj.get("enterprise") or "多企业对标")
        html_str = render_compare_cockpit_html(payload)
    else:  # growth
        raw_name = str((core.get("operation_growth") or {}).get("subject_name") or subj.get("enterprise") or "目标企业")
        html_str = render_growth_cockpit_html(payload)

    safe = _safe_filename(raw_name)
    docx_path = out_dir / f"{meta['docx_prefix']}_{safe}.docx"
    build_operation_docx(payload, docx_path, cockpit_html=html_str)

    deliverables = [
        {"kind": "docx", "title": f"{meta['docx_prefix']}（Word 专报）", "path": str(docx_path)},
    ]
    payload["deliverables"] = deliverables
    return deliverables
