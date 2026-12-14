<div align="center">

<img src="assets/logo.svg" alt="scislop-scan logo" width="128" height="128" />

# scislop-scan

**面向高校教师与研究者的学术论文 AI Slop 量化体检与真实性审计工具（Agent Skill + 独立 CLI）**

**简体中文** | [English](./README_EN.md)

[![CI](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml/badge.svg)](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml)
[![License: MulanPSL-2.0](https://img.shields.io/badge/License-MulanPSL--2.0-blue.svg)](./LICENSE)
[![Release](https://img.shields.io/github/v/release/MoyLab/scislop-scan)](https://github.com/MoyLab/scislop-scan/releases)

</div>

不给玄学“AI 率百分比”，而是由本地确定性脚本完成硬隔离扫描，结合 **前置安全门禁（Security Gate）+ 5 大定量维度（100 分制）+ 双轨拆解（实证 60 / 行文 40）**，直接定位具体异常指标、页码与待核对问题清单。**纯预筛预警，不含任何审稿撰写功能。**

---

## 1. 输出效果一览（报告样例）

运行 `python3 scripts/scan.py sample_submission.pdf` 后将直接产出如下体检报告（下面为真实渲染效果）：

---

> ### SciSlop 论文质量与 AI Slop 体检报告（Summary）
> - 扫描文档数：1 篇（论文类型设定：`auto`） · 平均健康度评分：**62/100**（`WATCH` 1 篇 · 安全门禁触发：`0` 篇）
> - 引用核验模式：每篇至多前 25 条（OpenAlex + Crossref + arXiv）

#### 1. `sample_submission.pdf`
**Score: 62/100 (Grade: C · WATCH)**
> **Security Gate: `PASS`** — 未见隐藏提示词注入或异常隐形图层 · pages=10, fonts=18
> 双轨拆解：实证与真实性 **38/60 (63%)** · 行文与原创度 **24/40 (60%)**

| 评估维度 | 得分 | 关键实测指标 | 扣分/状态依据 |
| :--- | :---: | :--- | :--- |
| 语言自然度与原创措辞 | 13/25 | `tortured=0, ai_w=1.8/1k, part=2.2/1k, neg=1.9/1k, hyph=19.4/1k, stop=0.331` | LLM润色热词偏高；逗号分词结果尾与否定对偶模板偏高 |
| 实验与图件完备度 | 15/20 | `figs=4, bitmaps=2, qual=1, ±=0, seeds=3` | 提及多轮/随机种子(seeds=3)但全文 ±=0 |
| 统计与数值自洽性 | 8/20 | `stat=1/2, incon=1, abs_nums=6` | 检测到 1/2 处统计矛盾: `t(28)=1.42`, reported `p=0.012` (recomputed `0.167`) |
| 文献真实性与规范性 | 15/20 | `refs=24, audited=24, VER=21, YM=1, UNV=1, RET=0, NON=1, LF=0` | 1/24 条未能高置信匹配(#17)；1 条存在>=2年年份偏差(#9) |
| 结构连贯与非冗余性 | 11/15 | `redund=0.36, endo=2.1/1k, orphan=0.30, cite_iso=0.58` | 跨节 4-gram 复读偏高(`redund=0.36>=0.35`) |

- **Red Flags（红旗熔断项）**：`STAT_INCONSISTENCY: 检出 1 处统计学/GRIM 数学矛盾`
- **四查正向反证（防误杀校准）**：统计自洽性（发现 1 处矛盾需核实） · 负面结果（待翻阅实验章节） · 局限声明（待核实） · 引用活性（`VERIFIED=21, UNVERIFIED=1, RETRACTED=0`）
- **逐条核对清单**：
  1. **[统计自洽]** 回原文复算不一致统计式（`t(28)=1.42, p=0.012`，理论双尾 `p=0.167`），核实是否笔误或原始数据异常；
  2. **[实验与图件]** 提及 `seeds=3` 却全文零 `±` 方差，向作者索要多种子原始训练日志；
  3. **[文献核验]** 核对 `#17` 与 `#9`，确认是否为拼写截断、预印本年份差异或虚构引用；
  4. **[结构冗余]** 跨节复读率达 `0.36`，核查第 4–5 节是否存在模板化空转重复段落。

---

## 2. 快速安装与使用

### 前置依赖

- **Python 3.9+**（纯标准库，**无 Node.js 依赖**，**免 API Key**；可选配置 OpenAlex Key 池以加速批量核验，见 [进阶指南](./docs/guide-and-faq.md#2-openalex-api-key-池与-crossref-polite-pool-配置可选)）
- **PDF 后端（推荐 `pymupdf`，或安装 `poppler`）**：`pip install pymupdf`（跨平台零配置；或 macOS `brew install poppler` / Ubuntu `sudo apt-get install poppler-utils`）

### 安装方式

- **方式 A · Skills CLI 一键安装**（支持 Claude Code / Antigravity / OpenCode / Codex / Cursor 等）：
  ```bash
  npx skills add MoyLab/scislop-scan
  ```
- **方式 B · Git 克隆 + 多工具全局软链**（可选加 `--with-agent` 安装只读隔离深挖子代理）：
  ```bash
  git clone https://github.com/MoyLab/scislop-scan.git ~/.agents/skills/scislop-scan
  cd ~/.agents/skills/scislop-scan && ./install.sh --with-agent
  ```

### 常用命令（也可直接在 AI 助手中对话触发）

```bash
# 单篇全面体检（输出完整 Markdown 报告）
python3 scripts/scan.py path/to/paper.pdf

# 批量扫描整目录（含跨稿同源检查）并保存报告
python3 scripts/scan.py path/to/submissions_dir/ --out audit_report.md

# 纯理论或综述论文（自动豁免位图与定性曲线扣分）
python3 scripts/scan.py theory_paper.pdf --paper-type theory

# 离线/无外网环境（跳过联网核验，其余 80 分线性折算为 100 分）
python3 scripts/scan.py paper.pdf --no-cite
```

> **可选配套解锁付费库原文**：本工具默认独立可用；若环境中同时安装了 [`get-paper` skill](https://github.com/morningD/ECNU-literature-quick-access)，遇疑点引用时可自动拉取 IEEE / ACM / Springer / ScienceDirect 原文核对 baseline 设置与数据，详情与安装见 [进阶指南](./docs/guide-and-faq.md#3-可选扩展配套安装-get-paper-skill-解锁全文深度核查)。

---

## 3. 评估体系速览

- **前置安全门禁（Security Gate · 不计入 100 分）**：扫白字、微字号（豁免图内缩略黑字）、页边外、零宽隐写、非 OCR 不可见层与元数据注入；检出即触发 `SECURITY_GATE_ALERT` 高危警报（不让问题稿白拿安全基础分），工具缺失时显式标记探测降级（`probe_partial`）。
- **覆盖率地板与容错**：0 字节或损坏 PDF 置为 `N/A (UNREADABLE · ALERT)`；不足 300 词或缺少结构/统计信号记 `N/A (INSUFFICIENT_TEXT · WATCH)`；网络限流或超时条目单独记为 `LOOKUP_FAILED`，不按“虚构文献”扣分。

| 评估维度 | 满分 | 所属轨道 | 核心实测指标 |
| :--- | :---: | :---: | :--- |
| **1. 语言自然度与原创措辞** | **25** | 行文轨 (40) | PPS 机器改写短语、**NDLD v0.6（非对称 Bounded-LLR Bayes 叙事检测）**、`prose_slop`、停用词比 |
| **2. 实验与图件完备度** | **20** | 实证轨 (60) | 独立 Figure 数、位图数、定性图关键词、`±` 方差与随机种子声明 |
| **3. 统计与数值自洽性** | **20** | 实证轨 (60) | $t / F / \chi^2 / r / d_z$ 参数检验重算、受限 GRIM 粒度核验 |
| **4. 文献真实性与规范性** | **20** | 实证轨 (60) | OpenAlex / Crossref / arXiv 核验（`VERIFIED`, `YM`, `UNV`, `RET`, `NON_PAPER`, `LOOKUP_FAILED`） |
| **5. 结构连贯与非冗余性** | **15** | 行文轨 (40) | 跨节 4-gram 复读率、内指互引密度、孤岛章节比、块状引用孤立比 |

- **NDLD v0.6 核心原理（可解释叙事逻辑与语言自然度引擎）**：从 1,284 篇跨会议 CS 论文中筛选 **7 维去漂移风险特征**（已与 `Risk 1:`/`RQ1:` 短标题解耦的 `prose_colon_k`、叙事断层 `jump`、三连并列 `rule_of_three_k`、逗号分词尾 `body_part_tail_k`、否定对偶 `body_neg_par_k`、去噪高特异润色词 `claude_style_strict_k`、模板开篇 `ta`）与 **3 维人类写作保护反证**（`tech_aside_k`、`sent_len_iqr`、`first_person_k`），采用**非对称 Bounded-LLR Bayes** 防止单维 Outlier 绑架并压低现代顶会误报，叠加零底噪悬空指代安全网与零扣分 **Writing Hygiene**。全部指标含义与公式解读见 [开发者指南与指标原理手册](./docs/developer-guide.md)。

*Grade 映射：`A (90–100 · CLEAR)` · `B (75–89)` · `C (60–74 · WATCH)` · `D (40–59 · ALERT)` · `F (0–39 · CRITICAL ALERT)`。详细评分细则见 [评分量表](./references/scoring-rubric.md)。*

---

## 4. 评测结果一览

### 4.1 CS Benchmark v4 交叉验证与横向对比（1,284 篇跨会议 CS 论文）

基于覆盖 **ICLR (2020–2027)、NeurIPS、CoRL、ICML、COLM、EMNLP、TMLR** 及多种 AI 科研生成器的 **CS Benchmark v4**（严格不把外部黑盒检测器标签当真值；1,212 篇公开溯源清单见 [benchmark_v4_public_manifest.csv](./docs/benchmark_v4_public_manifest.csv)）：

| 评测切片 / 对照 | NDLD v0.5 | **NDLD v0.6** | Pangram v4.1 *(云端商业参照)* | 说明与细节 |
| :--- | :---: | :---: | :---: | :--- |
| **5-Fold 独立真值 CV `ROC-AUC`** (`n=672`) | 0.9889 | **0.9913** | — | 零污染人类 vs 已知 AI / 审稿显式指控（`TPR@FPR<=5% = 96.6%`） |
| **Benchmark v4 盲测 `ROC-AUC`** (`132/211`) | 0.9802 | **0.9867** *(Full)*<br>**0.9893** *(Indep)* | **1.0000** | 本地标准库毫秒级离线推理，近乎追平闭源神经 SOTA |
| **零污染人类 `FPR@HIGH`** | **0.0%** | **0.0%** (0/132) | **0.0%** | 高危警报零误杀；`FPR@REV = 6.1%`（v0.5 为 `11.4%`） |
| **现代顶会 Accept (150 篇) `FPR@REV`** | **50.7%** | **25.3%** | *(商业参照)* | **现代录用论文误报率腰斩**（EMNLP23 `16.7%` · ICML25 `23.3%` · TMLR `20.0%`） |
| **审稿人痛点 `T2 写作崩塌 vs Modern Accept`** | 0.4964 | **0.5904** | — | 重新对齐人类审稿人对真实写作崩塌的区分能力 |

> 完整的 5-Fold 消融、9 域留一来源 LOSO 泛化及 Pangram v4.1 互补性分析，请参阅 [NDLD v0.6 评测方法论与横向对比报告](./docs/benchmark-and-methodology.md)。

### 4.2 5 类典型稿件端到端全维实测对比

使用默认参数（`--max-refs 25 --workers 2`；样本 E 为 `--no-cite`）对 5 类真实稿件的脱敏横向测试结果：

| 稿件类型（匿名样本） | 综合评分 | 安全门禁 | 实证轨 | 行文轨 | 关键触发特征 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **样本 A**：常规实证长文（23 页） | **88/100** (`B · CLEAR`) | `PASS` | 50/60 (83%) | 38/40 (95%) | 语言 25/25，实验 20/20（11 图 / 32 位图，图内缩略微字已豁免） |
| **样本 B**：实证扎实但润色腔重（18 页） | **74/100** (`C · WATCH`) | `PASS` | 50/60 (83%) | 24/40 (60%) | 语言 11/25，命中 `PROSE_SLOP_WARNING`（实证稳健，仅行文待去 AI 味） |
| **样本 C**：缺实验图件初稿（10 页） | **73/100** (`C · WATCH`) | `PASS` | 33/60 (55%) | 40/40 (100%) | 行文满分，但实验仅 4/20（摘要含 4 处实验数字而正文仅 1 图 0 位图） |
| **样本 D**：高风险 AI Slop 对照稿（6 页） | **45/100** (`D · ALERT`) | `PASS` | 20/60 (33%) | 25/40 (62%) | 触发 `MULTI_LAYER_SLOP_RESONANCE` + `PROSE_SLOP_WARNING`（1 图 0 位图 / 8 文献） |
| **样本 E**：含隐藏白字指令稿件（12 页） | **79/100** (`B · ALERT`) | **`ALERT`** | 37/40 (92%) | 26/40 (65%) | 触发 `SECURITY_GATE_ALERT`（检出 `injection_phrases + white_text + tiny_text 2.5pt`） |

---

## 5. 文档导航与仓库结构

| 文档 | 内容说明 |
| :--- | :--- |
| [docs/developer-guide.md](./docs/developer-guide.md) | **开发者与指标原理指南**：架构设计、全指标（如 `body_part_tail_k`/`tech_aside_k`）通俗解释、Bayes 引擎与迭代指南 |
| [docs/benchmark-and-methodology.md](./docs/benchmark-and-methodology.md) | **NDLD v0.6 方法论**、1,284 篇 Benchmark v4 双层交叉验证及与 Pangram 横向对比报告 |
| [docs/benchmark_v4_public_manifest.csv](./docs/benchmark_v4_public_manifest.csv) | 1,212 篇公开评测论文溯源清单（含来源数据集、链接与标签依据，已脱敏不含私有归档） |
| [docs/guide-and-faq.md](./docs/guide-and-faq.md) | 单脚本底层 CLI、OpenAlex API Key 池、`get-paper` 联动、防误杀 FAQ、开发与单测 |
| [references/scoring-rubric.md](./references/scoring-rubric.md) | 五维 100 分制扣分细则、覆盖率地板、Red Flags 硬熔断与豁免规则 |
| [references/indicator-guide.md](./references/indicator-guide.md) | 底层探针指标原理与四查防误杀校准指南 |
| [references/report-template.md](./references/report-template.md) | 标准报告输出模板 |

<details>
<summary>点击展开仓库目录树与方法致谢</summary>

```text
scislop-scan/
├── SKILL.md                             # 5 阶段审计协议与 Agent Skill 入口
├── agents/scislop-auditor.md            # 独立只读隔离深挖子代理
├── scripts/
│   ├── scan.py                          # 统一探测、门禁+五维评分与报告生成
│   ├── slop-probe.py                    # 工程/结构/统计/注入定量探针
│   ├── ndld.py                          # NDLD v0.6 非对称 Bounded-LLR Bayes 叙事检测 & Writing Hygiene
│   ├── ndld_model_v06.json              # 基于 Benchmark v4 独立训练集固化的 KDE 参数
│   ├── citation-audit.py                # 纯 Python 文献核验（OpenAlex/Crossref/arXiv）
│   └── tortured_phrases.json            # 75 条高置信机器同义词改写库
├── references/                          # 评分标准、报告模板与指标指引
├── docs/
│   ├── developer-guide.md               # 开发者指南、指标原理与二次开发说明
│   ├── benchmark-and-methodology.md     # NDLD v0.6 原理、Benchmark v4 交叉验证与 Pangram 对比
│   ├── benchmark_v4_public_manifest.csv # 1,212 篇公开评测论文溯源清单
│   └── guide-and-faq.md                 # 进阶指南与防误杀 FAQ
├── assets/logo.svg                      # Swiss Ink Logo
├── tests/                               # 标准库回归单元测试（29 项）
├── install.sh                           # 全局软链安装脚本
├── README.md / README_EN.md
└── LICENSE                              # MulanPSL-2.0
```

- **参考与致谢**：检测思路借鉴 **SciSlop**（结构冗余与内指/孤立比）、**Problematic Paper Screener (PPS)**（Tortured Phrases）、**statcheck & GRIM**（检验统计与均值粒度自洽）以及 **OpenAlex / Crossref / arXiv** 公开元数据服务。

</details>

## License

[MulanPSL-2.0](./LICENSE)（木兰宽松许可证，第 2 版）
