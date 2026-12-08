# 企业经营动态、投融资节奏与同赛道对标（`enterprise-operation-skill`）

面向投研、大客户拓展与产业研究团队，梳理企业人员规模、年营业额参考区间、权威榜单、历轮融资与连续复投机构、税务资质及舆情动态，并自动聚合全量同赛道相似项目生成融资阶段与地域基准对标，输出交互网页看板、A4 PDF 报告、Excel 经营融资台账、文字速报与 `data.json`。

## 一句话安装

```bash
pip install -r enterprise-operation-skill/requirements.txt

# （可选）配置远端经营 MCP 服务地址与令牌；未配置时自动连接本地 handaas-mcp-server
export ENTERPRISE_OPERATION_MCP_URL="https://mcp.handaas.com/operation_insight/operation_insight_bigdata"
export ENTERPRISE_OPERATION_MCP_TOKEN="<你的专属令牌>"
```

> **令牌安全提示**：专属 `ENTERPRISE_OPERATION_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，请勿写入 URL、代码仓库、日志或对话记录中，如发生泄露请立即轮换。

## 使用方法

### 1. 离线样例快速验证

```bash
python3 enterprise-operation-skill/scripts/collect_data.py \
  --enterprise "示例医疗科技股份有限公司" --dry-run \
  --output-dir enterprise-operation-skill/output/v2/dry_demo --build
```

### 2. 真实企业经营动态与同赛道基准对标

```bash
python3 enterprise-operation-skill/scripts/collect_data.py \
  --enterprise "深圳迈瑞生物医疗电子股份有限公司" \
  --output-dir enterprise-operation-skill/output/v2/oper_case \
  --build --pdf
```

### 3. 交付质量检查

```bash
python3 enterprise-operation-skill/scripts/verify_gate.py --dir enterprise-operation-skill/output/v2/oper_case
```
