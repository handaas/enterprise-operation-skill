"""Current wording for the authored parts of saved reports."""
from __future__ import annotations

import re
from typing import Any


_REVISIONS = (
    ('企业经营与赛道横向对标报告', '企业经营情况对照报告'),
    ('体量与权威背书对标', '经营规模与榜单'),
    ('上榜与体量厚度领先', '上榜次数较多，披露人员规模较大'),
    ('对标企业经营实力、资本底座与舆情、经营与司法记录', '企业经营规模、实缴资本、报道与司法记录'),
    ('榜单与荣誉含金量对比明细表', '榜单及所获荣誉明细'),
    ('透视资本化节奏、共同机构背书及纳税人信用资历', '融资轮次、共同参投机构与税务资质'),
    ('共同参投机构背书', '共同参投机构'),
    ('机构复投背书明确', '有机构参与多轮融资'),
    ('同赛道生态与竞品基准', '同类项目对照'),
    ('榜单含金量分层', '榜单级别'),
    ('区分国家级专精特新/独角兽/上市百强等高含金量背书与一般性行业荣誉，避免榜单堆砌失真。', '按发布机构和评选范围区分国家级认定与行业榜单。'),
    ('榜单含金量', '榜单级别'),
    ('工商资本底座核验', '工商登记资本核对'),
    ('资本底座', '资本情况'),
    ('高风险关注（存在当前存续或近12月实质红线风险）', '请核查当前有效或近 12 个月新增的记录'),
    ('当前清洁 · 仅存历史记录（近12月无新增实质风险，历史风险已过窗口或已移出）', '本次仅查到历史记录'),
    ('低风险清洁（当前及历史公开维度均未见异常或涉诉记录）', '本次查询范围内未发现相关记录'),
    ('中度关注（存在近12月一般涉诉/公告动态，需核验进展）', '近 12 个月有涉诉或公告记录，需核对进展'),
    ('穿透全量 ', '纳入 '),
    ('穿透 ', '对照 '),
    ("资本融资厚度", "公开融资记录对应的评分"),
    ("权威榜单影响力", "公开榜单记录对应的评分"),
    ('风险时效双轨：司法与抵质押记录严格以近 12 个月及当前存续态为优先核验层，12 个月前记录归为历史背景参考，避免新旧风险混为一谈。', '司法与抵质押记录按时间分类。优先核对近 12 个月新增及当前仍有效的记录，另列更早的历史记录。'),
    ('按月追踪近 12 个月正面与负面声量波动并标定负面峰值月，单列消极计数，辅助投前声誉排雷。', '按月统计近 12 个月正面和负面报道，单列负面报道量并标注最多的月份。'),
    ('历史陈案双轨切分，可清晰区分当下履约动态与早期已结旧案', '历史记录分别列示，便于核查近期履约情况'),
    ('核心榜单排名、同赛道格局、舆情走势与司法时效分层图谱', '榜单排名、同类项目、报道走势与司法记录'),
    ('经营体量、报道量、行业榜单及同赛道融资与地域分布', '经营规模、报道量、行业榜单及同类项目融资与地域分布'),
    ('构成直接生态重叠带，建议重点跟进重合生态伙伴。', '可按项目名称复核双方有哪些共同参照对象。'),
    ('同赛道直接重合与各方独占核心对手', '双方共同列出和各自单独列出的项目'),
    ('多企业经营实力与赛道格局横向对标', '多企业经营情况对照'),
    ('估值锚点与产品生态壁垒对比', '估值与产品差异对照'),
    ('企业经营动态与同赛道对标', '企业经营动态与同类项目对照'),
    ('家相似项目融资阶段分布', '家的融资阶段分布'),
    ('同赛道融资与地域分布', '同类项目融资与地域分布'),
    ('双轨风控与口径预警', '司法记录核查与数据说明'),
    ('双方在同赛道共有', '双方共有'),
    ('核心横向研判结论', '企业对照要点'),
    ('风险时效双轨定性', '近期与历史司法记录'),
    ('同赛道相似竞品', '同类项目'),
    ('同赛道参照项目', '同类项目'),
    ('同赛道重合项目', '共同列出的同类项目'),
    ('多维结构化研判', '公开记录汇总'),
    ('当前风控清洁度', '近期司法记录对应的评分'),
    ('归集同类项目', '共归集'),
    ('同赛道格局', '同类项目分布'),
    ('同赛道重合', '同类项目重合'),
    ('同赛道归集', '共归集'),
    ('投融资研判', '融资分析'),
    ('研判维度', '分析主题'),
    ('核心研判', '主要发现'),
    ('双轨排雷', '司法记录核查'),
    ('按观察窗口内各自然月分别检索公开赛道资讯总量构成的月度曲线，可有效规避单次大跨度检索的平台返回上限截断，真实还原周期波峰与回落。', '按自然月分别统计公开报道。月份未完整覆盖或查询达到上限时，在曲线旁注明。'),
    ('将各对标主体返回的同赛道相似项目按所属企业与项目名归一化匹配，定位双方共同面对的直接重叠生态与差异化赛道边界。', '按所属企业和项目名称归并各企业的同类项目列表，列出共同出现的项目。'),
    ('榜单与同赛道相似项目接口采用单页 10 条上限自动多页遍历采集，完整汇总对标主体的历史荣誉与同行参照池。', '汇总公开榜单与同类项目。采集不完整的项目在对应汇总表注明已获取数量。'),
    ('风险时效分层研判（当前存续/近12个月 vs 历史已结）', '当前与历史司法风险'),
    ('资本荣誉光环与司法风险底盘，防范高增长叙事掩盖隐性违约', '融资、上榜和司法记录，并按案号核对近期执行事项'),
    ('风险时效分层排雷（当前近12月 vs 历史已结）', '当前与历史风险记录'),
    ('经营动向、融资历程与司法风险时效双轨交叉核对', '经营、融资与司法记录对照'),
    ('企业经营脉搏与资本动向 · 专项研判报告', '企业经营与融资情况报告'),
    ('司法风险时效双轨分层与共同关联生态矩阵', '司法记录与共同提及主体'),
    ('司法风险时效双轨分层与动态经营标签对比', '近期及历史司法记录与经营动向'),
    ('经营指标全景对照与双轨风险', '经营指标与司法记录对照'),
    ('风险预警与司法底盘时效分层', '近期及历史司法记录'),
    ('同赛道已上市与后期标杆企业', '同类已上市或处于后期融资阶段的企业'),
    ('企业经营与赛道横向对标专报', '企业经营情况对照报告'),
    ('企业经营动态与资本研判专报', '企业经营与融资情况报告'),
    ('经营动向与资本事件共振验证', '经营与融资事件核对'),
    ('多企业经营对标与赛道格局', '多企业经营对照'),
    ('当前/历史双轨司法风险', '当前与历史司法记录'),
    ('赛道舆情与产业动态专报', '行业报道与产业动态报告'),
    ('司法风险时效双轨分层', '当前与历史司法记录'),
    ('同赛道后期/上市对手', '同类已上市或处于后期融资阶段的企业'),
    ('经营与风控交叉核对', '经营与司法记录对照'),
    ('经营与风控交叉印证', '经营与司法记录对照'),
    ('经营与风控客观事实', '经营与司法记录'),
    ('同赛道相似项目去重', '同类项目（去重）'),
    ('同赛道生态基准对标', '同类项目对照'),
    ('关联专题相关性提纯', '关联专题筛选'),
    ('跨企业共同关联实体', '多家企业报道共同提及的主体'),
    ('风险时效双轨分层', '近期与历史风险记录'),
    ('风险时效分层排雷', '风险记录核查'),
    ('诉讼双轨风险分层', '诉讼记录分类'),
    ('风险双轨横向对标', '风险记录对照'),
    ('舆情风控全景矩阵', '舆情、经营与司法记录'),
    ('风险时效分层研判', '风险记录分类'),
    ('风险时效双轨口径', '风险记录分类口径'),
    ('经营/风控底盘', '经营及司法记录'),
    ('舆情与经营风控', '舆情、经营与司法记录'),
    ('风控清洁度得分', '司法记录对应的评分'),
    ('同赛道相似项目', '同类项目'),
    ('同赛道重合竞品', '共同列入的同类项目'),
    ('同赛道生态广度', '同类项目数量'),
    ('跨通道折叠提纯', '跨来源去重'),
    ('监测研判关注点', '后续核查事项'),
    ('双轨司法风险', '当前与历史司法记录'),
    ('双轨司法研判', '司法记录核查'),
    ('司法风控记录', '司法记录'),
    ('赛道公开资讯', '此主题公开报道'),
    ('主导赛道报道', '为样本中最常见的报道主题'),
    ('样本提纯计算', '样本去重计算'),
    ('共同关联实体', '共同提及主体'),
    ('全量舆情汇总', '舆情总条数'),
    ('舆情与风控', '舆情与司法记录'),
    ('同赛道竞品', '同类产品企业'),
    ('同赛道同行', '同类企业'),
    ('同赛道归集', '归集同类项目'),
    ('追踪赛道为', '观察主题为'),
    ('相关性提纯', '按主题筛选'),
    ('双轨研判', '风险记录类别'),
    ('双轨司法', '司法'),
    ('双轨风险', '近期及历史风险'),
    ('经营风控', '经营及司法记录'),
    ('赛道资讯', '行业资讯'),
    ('赛道主题', '观察主题'),
    ('赛道热度', '报道量'),
    ('赛道规模', '相关报道规模'),
    ('折叠提纯', '合并同题报道'),
    ('动向共振', '经营动向对照'),
    ('战略研判', '经营分析'),
    ('商业研判', '经营分析'),
    ('深化研判', '进一步核对'),
    ('舆情排雷', '舆情复核'),
    ('舆情声量', '报道量')
)

_EDITORIAL_FIELDS = {"evidence", "interpretation", "conclusion", "sentence", "body", "feature", "topic", "tag"}


def wording(text: str) -> str:
    for old, new in _REVISIONS:
        text = text.replace(old, new)
    return re.sub(r'同赛道 (\d+) 家的融资阶段分布', r'\1 家同类项目的融资阶段分布', text)


def revise_report_copy(report: dict[str, Any]) -> None:
    for key in ("title", "abstract", "summary"):
        if isinstance(report.get(key), str):
            report[key] = wording(report[key])
    if isinstance(report.get("executive_summary"), list):
        report["executive_summary"] = [
            wording(line) if isinstance(line, str) else line for line in report["executive_summary"]
        ]
    caliber = report.get("caliber")
    if isinstance(caliber, dict):
        for key in ("data_scope", "reference_basis", "limit"):
            if isinstance(caliber.get(key), str):
                caliber[key] = wording(caliber[key])
    for group in ("metrics", "executive_highlights", "insights", "data_insights"):
        rows = report.get(group)
        if not isinstance(rows, list):
            continue
        fields = {"label", "hint"} if group == "metrics" else _EDITORIAL_FIELDS | {"title"}
        for row in rows:
            if isinstance(row, dict):
                for key in fields:
                    if isinstance(row.get(key), str):
                        row[key] = wording(row[key])

    core = report.get("core_analysis") or {}
    for key in ("operation_compare", "operation_growth"):
        _revise_scenario_copy(core.get(key) or {})
    for key in ("operation_growth", "operation_forensics"):
        model = core.get(key) or {}
        _revise_fields(model.get("peer_benchmark") or {}, "summary_text")
    forensics = core.get("operation_forensics") or {}
    _revise_fields(forensics, "methodology")
    for row in forensics.get("l4_cross_checks") or []:
        _revise_fields(row, "dimension", "signal")
    for row in forensics.get("synthesized_conclusions") or []:
        _revise_fields(row, "layer", "headline", "action", "summary_line")
    for row in (core.get("operation_pulse") or {}).get("kpis") or []:
        _revise_fields(row, "hint")
    for key in ("operation_compare", "operation_growth"):
        radar = (((core.get(key) or {}).get("charts") or {}).get("radar") or {})
        for indicator in radar.get("indicators") or []:
            _revise_fields(indicator, "name")


def _revise_fields(row: dict[str, Any], *fields: str) -> None:
    for key in fields:
        if isinstance(row.get(key), str):
            row[key] = wording(row[key])


def _revise_scenario_copy(model: dict[str, Any]) -> None:
    for row in model.get("executive_highlights") or []:
        _revise_fields(row, "tag", "title", "body")
    caliber = model.get("caliber_formal") or {}
    _revise_fields(caliber, "data_scope", "reference_basis", "attention_text")
    if isinstance(caliber.get("attention_points"), list):
        caliber["attention_points"] = [wording(text) for text in caliber["attention_points"]]
