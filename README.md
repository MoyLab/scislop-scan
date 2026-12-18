<div align="center">

<img src="assets/logo.svg" alt="scislop-scan logo" width="128" height="128" />

# scislop-scan

**开源、可解释、纯本地优先的学术论文 AI Slop 体检与真实性审计工具（Agent Skill + 独立 CLI）**

**简体中文** | [English](./README_EN.md)

[![CI](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml/badge.svg)](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml)
[![License: MulanPSL-2.0](https://img.shields.io/badge/License-MulanPSL--2.0-blue.svg)](./LICENSE)
[![Release](https://img.shields.io/badge/Release-v2.0.1-blue.svg)](https://github.com/MoyLab/scislop-scan/releases)

[核心亮点](#核心亮点与边界) · [30 秒上手](#30-秒快速上手) · [报告效果](#报告输出效果一览) · [工作原理](#工作原理与评估体系) · [评测对比](#评测结果与横向对比) · [文档导航](#文档导航按角色快速直达)

</div>

---

黑盒检测器只输出一句 **“AI 率 83%”**，既**不指具体句段**、又容易**误伤规范列举**，还要**上传未投稿件到云端**。`scislop-scan` 通过 **纯本地毫秒级探测 + 透明白盒模型 + 按需深度语义审计**，直接给出可发给学生/作者逐条修改的定位清单。

## 核心亮点与边界

| 核心能力 | 说明（不依赖云端黑盒检测器） |
| :--- | :--- |
| 🛡️ **前置安全门禁** | 独立排查白字隐写、极小微字、零宽字符、非 OCR 隐形图层与元数据提示词注入；内置图内黑字与整页扫描 OCR 豁免 |
| ⚖️ **双轨 100 分制解耦** | 严格分离 **实证真实性（60 分）** 与 **行文自然度（40 分）**，绝不把语法润色混同于数据造假 |
| 🧠 **白盒离线叙事引擎** | **NDLD**：7 维抗年代漂移特征 + 3 维人类写作反证 + 截断贝叶斯模型，附悬空指代与缩写重复检查 |
| 🧩 **v2 深度语义审计** | 可选只读子代理串联 **`logic_ast`**（句级逻辑跳步）、**`method_grounding`**（方法承诺与符号落地）、**`claim_evidence`**（主张与实验表一致） |
| 📄 **双解析引擎与防护** | 默认零依赖本地 PyMuPDF/pdftotext + **`.txt` 双栏混排保护**；遇到复杂公式/实验表可切换 **`--pdf-backend mineru`**（免 Token 轻量接口，>20 页自动裁剪正文 + SHA-256 缓存） |
| 🔢 **统计复算与三源文献** | 重算 $t / F / \chi^2 / r / d_z$ 参数检验与 GRIM 均值校验；**OpenAlex + Crossref + arXiv** 三源并发查引，限流不按假引扣分 |

| 它能帮你做什么 | 它绝不做什么 |
| :--- | :--- |
| ✅ 组会稿/投稿前自查、批量预筛、定位伪引与统计笔误 | ❌ **不替代人工同行评审，不撰写审稿意见（Peer Review）** |
| ✅ 精准定位逻辑断裂句号、方法缺实现小节、表内数值矛盾 | ❌ **不凭单一语言得分下“学术不端 / 代写”定论** |
| ✅ 默认断网本地运行，零隐私外传、零强制 API 费用 | ❌ **不把未发表手稿强制上传给第三方黑盒 AI 检测器** |

---

## 30 秒快速上手

### 第 1 步：准备环境与一键安装

需要 **Python 3.9+** 与 `pip install pymupdf`（或系统安装 `poppler`，无需 Node.js、无需 API Key）：

```bash
# 方式 A：Skills CLI 一键安装（Claude Code / Antigravity / OpenCode / Codex / Cursor 等）
npx skills add MoyLab/scislop-scan

# 方式 B：Git 克隆 + 全局软链（--with-agent 同步部署只读审计子代理）
git clone https://github.com/MoyLab/scislop-scan.git ~/.agents/skills/scislop-scan
cd ~/.agents/skills/scislop-scan && ./install.sh --with-agent
```

### 第 2 步：CLI 命令行或对话开跑

**方式一 · 命令行独立运行（主评分 + v2 深度切片 CLI）**

```bash
# 1. 第一道防线：100 分制全面体检（默认本地解析 + 联网查引）
python3 scripts/scan.py path/to/paper.pdf
python3 scripts/scan.py path/to/dir/ --out report.md
python3 scripts/scan.py theory.pdf --paper-type theory --no-cite

# 2. 第二道防线（v2 按需）：逻辑切片 / 方法落地 / 实验提取 & 一键合流报告
python3 scripts/modules/logic_ast/cli.py slice paper.pdf --out /tmp/sl.json
python3 scripts/modules/claim_evidence/cli.py extract paper.pdf \
  --pdf-backend mineru --out /tmp/ce.json
python3 scripts/scan.py paper.pdf --logic-json /tmp/la.json --claim-json /tmp/ce_res.json
```

**方式二 · 在 AI 助手中对话触发（作为 Agent Skill）**

- *“用 `scislop-scan` 体检 `draft.pdf`，重点看文献真伪和 AI 腔。”*
- *“这篇引言看着顺但感觉怪怪的，跑一遍 `logic_ast` 句子逻辑审计。”*
- *“用 `--pdf-backend mineru` 核查一下方法承诺和实验表数据是否对得上。”*

> **按需扩展**：若环境中已安装 [`get-paper`](https://github.com/morningD/ECNU-literature-quick-access)，遇疑点引文可自动拉取 IEEE / ACM / Springer 全文对比，详情见 [进阶指南](./docs/guide-and-faq.md#3-可选扩展配套安装-get-paper-skill-解锁全文深度核查)。

**方式三 · Web UI / MCP 服务（可选，第三方接入）**

```bash
pip install -r webapp/requirements.txt
python webapp/app.py   # 页面 http://127.0.0.1:7860 ；MCP 端点 /gradio_api/mcp/
```

默认纯本地扫描、零 API Key；扫描件 OCR 与 LLM 深度审计为可选能力，在页面的“设置 · LLM / OCR”里配置协议 / 地址 / API Key / 模型，或通过 MCP 参数按次传入。支持一键打包成 Hugging Face Space（`python webapp/prepare_space.py`）。详见 [Web UI 与 MCP 指南](./webapp/README.md)。

---

## 报告输出效果一览

**10 秒看懂报告三步法**：先看 **安全门禁与红旗熔断项**（防注入与硬伤）→ 再看 **实证轨(/60) vs 行文轨(/40)** 决定是补实验还是修文字 → 最后按 **逐条核对清单** 点对点修改。

<details>
<summary>点击展开完整诊断报告真实输出样例（<code>sample_submission.pdf · 62/100 WATCH</code>）</summary>

> ### SciSlop 论文质量与 AI Slop 体检报告（Summary）
> - 扫描文档数：1 篇（`auto`） · 综合评分：**62/100**（`Grade: C · WATCH` · 安全门禁：`PASS`）
> - 双轨拆解：实证与真实性 **38/60 (63%)** · 行文与原创度 **24/40 (60%)**
>
> | 评估维度 | 得分 | 关键实测指标 | 扣分/状态依据 |
> | :--- | :---: | :--- | :--- |
> | 语言自然度与原创措辞 | 13/25 | `tortured=0, ai_w=1.8/1k, ndld=HIGH(0.88)` | NDLD HIGH（流畅润色腔）；润色热词与否定对偶偏高 |
> | 实验与图件完备度 | 15/20 | `figs=4, bitmaps=2, ±=0, seeds=3` | 提及 `seeds=3` 但全文零 `±` 方差 |
> | 统计与数值自洽性 | 8/20 | `stat=1/2, incon=1` | 统计矛盾：`t(28)=1.42`, reported `p=0.012` (重算 `0.167`) |
> | 文献真实性与规范性 | 15/20 | `refs=24, VER=21, YM=1, UNV=1, RET=0` | `#17` 未能高置信匹配，`#9` 存在 `>=2` 年年份偏差 |
> | 结构连贯与非冗余性 | 11/15 | `redund=0.36, orphan=0.30` | 跨节 4-gram 复读偏高 (`0.36>=0.35`) |
>
> - **逐条核对清单**：回查 `t(28)=1.42` 原始 p 值 · 向作者索要多种子原始日志 · 核对 `#17` 与 `#9` · 精简第 4–5 节重复段落

</details>

---

## 工作原理与评估体系

```mermaid
flowchart LR
    PDF["论文输入 (.pdf / .txt / .md)"] --> L1
    PDF --> L2

    subgraph L1["第一道防线 · 纯本地离线快检 + 100 分制主评分 (默认全开)"]
        direction LR
        P1["slop-probe.py<br/>安全门禁 · 统计重算 · 图件 · 词表"] --> ND["ndld.py (白盒叙事引擎)<br/>7 风险 + 3 保护 · 截断贝叶斯"]
        P1 --> SC["scan.py<br/>双轨 100 分制 & 四查反证"]
        ND --> SC
        CA["citation-audit.py<br/>OpenAlex + Crossref + arXiv"] --> SC
    end

    subgraph L2["第二道防线 · v2 可选深度语义审计 (scripts/modules/)"]
        direction LR
        EXT["base.py<br/>local PyMuPDF / 可选 mineru_extractor"] --> SP["section_partitioner<br/>全篇分节 & .txt 混排防误杀"]
        SP --> LA["logic_ast<br/>LLVM 两阶段命题审计"]
        SP --> MG["method_grounding<br/>Intro 承诺 vs Method 落地"]
        SP --> CE["claim_evidence<br/>主张 vs 实验/HTML表核验"]
    end

    L1 --> RPT["体检报告 + 句号/小节/表格级修改清单"]
    L2 --> RPT
```

| 评估维度 | 满分 | 所属轨道 | 核心检测内容 |
| :--- | :---: | :---: | :--- |
| **1. 语言自然度与原创措辞** | **25** | 行文轨 (40) | 机器同义改写词库（PPS）、白盒叙事引擎（NDLD）、LLM 润色腔与停用词比 |
| **2. 实验与图件完备度** | **20** | 实证轨 (60) | 独立插图、位图、`±` 方差与随机种子（纯理论/综述自动豁免） |
| **3. 统计与数值自洽性** | **20** | 实证轨 (60) | $t / F / \chi^2 / r / d_z$ 参数检验重算、均值小数粒度校验（GRIM） |
| **4. 文献真实性与规范性** | **20** | 实证轨 (60) | 三源联合查重、年份偏差与撤稿（自动跳过非论文条目，限流不扣分） |
| **5. 结构连贯与非冗余性** | **15** | 行文轨 (40) | 跨节 4-gram 复读率、正文图表互引密度、孤岛章节比与孤立引用比 |

> **防误杀机制要点**：白盒叙事引擎（NDLD）采用**7 维抗年代漂移特征 + 3 维人类学术写作保护反证（括号技术旁注、句长错落度、第一人称表达）**与**截断贝叶斯融合**，避免单一特征极值或行业常用词误伤正常录用论文；完整数学推导与手算算例见 [开发者参考手册](./docs/developer-guide.md)。

---

## 评测结果与横向对比

### 1. 跨会议基准（1,284 篇）vs 商业闭源参照

数据覆盖 **ICLR (2020–2027)、NeurIPS、CoRL、ICML、COLM、EMNLP、TMLR** 等会议，**不把商用黑盒检测器输出作为训练真值**（公开溯源清单见 [`benchmark_v4_public_manifest.csv`](./docs/benchmark_v4_public_manifest.csv)，完整消融见 [评测报告](./docs/benchmark-and-methodology.md)）：

| 评测切片 / 对照 | **scislop-scan (离线引擎)** | Pangram *(商业参照)* | 核心意义 |
| :--- | :---: | :---: | :--- |
| **5 折交叉验证** (`ROC-AUC`, `n=672`) | **0.9913** | **1.0000** | 纯本地毫秒级推理逼近云端 SOTA |
| **独立盲测区分度** (132 人类 vs 211 问题稿) | **0.9893** *(纯真值)* | **1.0000** | 零上传费用与零隐私泄露 |
| **纯人类论文高危误报率** (`FPR@HIGH`) | **0.0%** (0/132) | **0.0%** (0/132) | 高危零误杀，轻度复核误报仅 **`6.1%`** |
| **现代顶会录用论文复核预警率** (150 篇) | **25.3%** | **1.3%** *(>=0.30)* | 控制现代顶会风格误报 |
| **写作崩塌退稿 vs 现代录用** (`AUC`) | **0.5904** | **0.7965** | 对“读不懂/逻辑混乱”退稿具备清晰区分力 |

### 2. v2 深度语义审计实测提升（vs v1）

| 实测集与任务 | v1（仅离线快检 / 默认解析） | **v2（+ 深度语义模块 / 可选 MinerU）** | 实质改进效果 |
| :--- | :--- | :--- | :--- |
| **12 篇未见双盲对照**（6 写作崩塌 vs 6 现代录用） | `v1` 对 3 篇现代顶会触发高危误报（对照组 FPR `50.0%`） | `logic_ast`（含 `.txt` 双栏保护）放行 6/6 现代好论文（**FPR `0.0%` · 精确率 `100%`**）；级联抓出低分漏报稿实证漏洞 | 纠偏现代顶会误杀，同时精准定位断层句号 |
| **4 篇双栏/公式密集 PDF A/B** | 默认解析漏切标题致经典双栏论文误报 `2/2`；`v1` 仅评拼凑 AI 稿 `78/100 B 级 (0 红旗)` | 启用 `--pdf-backend mineru` 将经典双栏误报**清零（`0/2`）**，单篇最高还原 `123` 公式与 `55` 行 HTML 表；直接穿透 B 级漏报稿，定位 **缺小节 / 未引用符号 / 指标反劣基线** | 彻底打通“表层光滑但正文空洞”深度盲区 |

<details>
<summary>点击展开 5 类典型稿件端到端实测明细（常规长文 / 强润色 / 缺图 / 高危 Slop / 白字注入）</summary>

| 稿件类型（匿名样本） | 综合评分 | 安全门禁 | 实证轨 | 行文轨 | 关键实测发现 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **样本 A**：常规实证长文（23 页） | **88/100** (正常) | 通过 | 50/60 (83%) | 38/40 (95%) | 语言满分，实验 20/20（11 图 / 32 位图，图内缩略微字已豁免） |
| **样本 B**：实证扎实但润色腔重（18 页） | **74/100** (复核) | 通过 | 50/60 (83%) | 24/40 (60%) | 语言 11/25，仅提示行文待去 AI 味精修（实证稳健） |
| **样本 C**：缺实验图件初稿（10 页） | **73/100** (复核) | 通过 | 33/60 (55%) | 40/40 (100%) | 行文满分，但实验仅 4/20（摘要含 4 处实验数字而正文仅 1 图 0 位图） |
| **样本 D**：高风险 AI Slop 对照稿（6 页） | **45/100** (高危) | 通过 | 20/60 (33%) | 25/40 (62%) | 语言、实证图件与引用规范多层共振异常（1 图 0 位图 / 仅 8 篇文献） |
| **样本 E**：含隐藏白字指令稿件（12 页） | **79/100** (高危) | **报警** | 37/40 (92%) | 26/40 (65%) | 触发安全门禁高危警报（检出隐藏提示词语句 + 2.5pt 白色微字） |

</details>

---

## 文档导航（按角色快速直达）

- **👤 日常使用者（导师 / 研究生 / 研究者）**：[CLI 进阶用法与防误杀 FAQ](./docs/guide-and-faq.md) · [100 分制评分量表](./references/scoring-rubric.md) · [探针指标释义与四查指南](./references/indicator-guide.md)
- **🔬 方法论与 Benchmark 复现者**：[离线评测与 Pangram 横向对比报告](./docs/benchmark-and-methodology.md) · [公开评测溯源清单 CSV (1,212 篇)](./docs/benchmark_v4_public_manifest.csv)
- **🛠️ 二次开发者与架构研究者**：[工程架构与指标规范手册（Developer Reference）](./docs/developer-guide.md) · [模块化底座、`logic_ast` 与全篇纵深审计设计文档](./docs/logic-ast-design.md)

<details>
<summary>点击展开完整仓库目录树与方法致谢</summary>

```text
scislop-scan/
├── SKILL.md                             # 5 阶段审计协议与 v2 深度模块工作流
├── agents/                              # 只读校准、logic_ast、方法落地与实验闭环子代理规范
├── scripts/
│   ├── scan.py                          # 统一探测、门禁+五维评分与报告生成
│   ├── slop-probe.py                    # 工程/结构/统计/注入定量探针
│   ├── ndld.py / ndld_model_v06.json    # 离线截断贝叶斯叙事检测与冻结 KDE 参数
│   ├── citation-audit.py                # 纯 Python 文献核验（OpenAlex/Crossref/arXiv）
│   ├── tortured_phrases.json            # 高置信机器同义词改写词表
│   └── modules/                         # 统一模块化契约、全篇分节器、三大深度模块与可选 MinerU 插件（6 个内置模块）
├── webapp/                              # 可选 Web UI / MCP 服务（Gradio + Gradio MCP）
├── references/                          # 评分标准、报告模板与指标指引
├── docs/                                # 开发者手册、v2 深度设计文档、Benchmark 报告与 FAQ
├── assets/logo.svg                      # Swiss Ink Logo
├── tests/                               # 纯标准库回归与防呆自检套件（CI 自动验证）
├── install.sh                           # 全局软链安装脚本
└── LICENSE                              # MulanPSL-2.0
```

- **研究借鉴与致谢**：吸收了 **SciSlop**、**Problematic Paper Screener (PPS)**、**statcheck & GRIM** 等开源研究思想，并依托 **OpenAlex / Crossref / arXiv** 及可选 **MinerU** 公共生态。

</details>

## 参与贡献与许可协议

欢迎提交 Issue 或 Pull Request！新增语言特征前请查阅 [开发者参考手册第 6 章](./docs/developer-guide.md#63-新增或调优特征的四步准入工作流与源码注册清单)，并运行 `python3 -m unittest discover -s tests -v` 确保全量测试通过。本项目基于 [MulanPSL-2.0](./LICENSE) 开源。
