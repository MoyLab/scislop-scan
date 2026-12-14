<div align="center">

<img src="assets/logo.svg" alt="scislop-scan logo" width="128" height="128" />

# scislop-scan

**开源、可解释、纯本地优先的学术论文 AI Slop 体检与真实性审计工具（Agent Skill + 独立 CLI）**

**简体中文** | [English](./README_EN.md)

[![CI](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml/badge.svg)](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml)
[![License: MulanPSL-2.0](https://img.shields.io/badge/License-MulanPSL--2.0-blue.svg)](./LICENSE)
[![Release](https://github.com/MoyLab/scislop-scan/releases)](https://github.com/MoyLab/scislop-scan/releases)

[核心亮点](#核心亮点与边界) · [30 秒上手](#30-秒快速上手) · [报告效果](#报告输出效果一览) · [工作原理](#工作原理与评估体系) · [评测对比](#评测结果与横向对比) · [文档导航](#文档导航按角色快速直达)

</div>

---

## 为什么需要 `scislop-scan`？

在指导研究生论文、组会预审或投稿前自查时，只输出一句 **“AI 率 83%”** 的黑盒商业检测器往往无济于事：

1. **只给百分比、不指位置**：看不出究竟是摘要逻辑断层、方法缺实验图、还是只用大模型润色过语法；
2. **容易误伤规范写作**：遇到法律/合规三元组枚举或软件工程常见 `RQ1:` 小标题，单靠词频阈值极易误报；
3. **存在隐私外传风险**：尚未投稿的手稿需要先上传至第三方云端服务器并持续付费。

`scislop-scan` 采取**确定性工程探针 + 透明白盒概率模型 + 在线文献校验**的三层组合：在 **纯本地离线毫秒级完成文章解析与行文诊断（零外传、免 API Key）** 的同时，给出可直接发给学生/作者逐条修改的问题位置、原句证据与数学复算依据。

---

## 核心亮点与边界

- 🛡️ **前置安全门禁（不并入总分平均）**：独立扫描白字隐写、极小微字、页边外文字、零宽字符、非 OCR 隐形图层与 PDF 元数据提示词注入；命中即触发 `SECURITY_GATE_ALERT`，同时对**矢量图纯黑微字**和**整页扫描 OCR 层**内置豁免，大幅压低误报。
- ⚖️ **实证真实性（60 分）与行文自然度（40 分）严格双轨解耦**：实验扎实但润色腔较重的稿件，仍会在实证轨拿高分、仅在行文轨标注 `PROSE_SLOP_WARNING`（建议去 AI 味精修），绝不把润色误报成学术造假。
- 🧠 **白盒离线叙事引擎 NDLD v0.6**：超越表面热词堆砌，采用 7 维去漂移叙事/修辞信号 + 3 维人类学术写作保护反证（`tech_aside_k`、`sent_len_iqr`、`first_person_k`）与非对称 Bounded-LLR Bayes，附带悬空 `this` / 未定义概念安全网及零扣分 **Writing Hygiene**（正文缩写重复定义自查、冗余导读词提示）。
- 🔢 **统计复算与三源文献真伪核验**：基于 `statcheck` 思路重算 $t / F / \chi^2 / r / d_z$ 参数检验与受限 GRIM 均值粒度；并发通过 **OpenAlex + Crossref + arXiv** 三源级联校验参考文献真伪与年份一致度，限流或超时自动归为 `LOOKUP_FAILED` 不按假引扣分。
- 🔒 **100% 标准库优先 · 双形态可用**：核心脚本仅用 Python 3.9+ 标准库即可运行；既可作为独立 CLI 批量扫描，也可一键安装为 AI 编程/科研助手的 **Agent Skill** 对话调用。
- 📋 **四查正向反证防误杀**：输出统计自洽性、负面/非显著结果、局限性声明、引用活性四项校准核查与可执行修正清单。

| 它能帮你做什么 | 它绝不做什么 |
| :--- | :--- |
| ✅ 组会稿/投稿前自查、批量预筛、定位可疑伪引与统计笔误 | ❌ **不替代人工同行评审，不撰写审稿意见（Peer Review）** |
| ✅ 揪出 LLM 生成常见病（逻辑断层、悬空指代、正文重复展开缩写） | ❌ **不凭单一语言得分下“学术不端 / 代写”定论** |
| ✅ 输出带页码/句段/参考文献编号的可执行修改建议清单 | ❌ **不把未发表手稿全文上传给第三方商用 AI 检测服务器** |

---

## 30 秒快速上手

### 第 1 步：准备环境

- **Python 3.9+**（纯标准库即可运行，**无 Node.js 依赖**，**免 API Key**；大批量文献核验可选配置 OpenAlex Key 池加速，见 [进阶指南](./docs/guide-and-faq.md#2-openalex-api-key-池与-polite-pool-配置可选)）
- **PDF 解析后端（推荐 `pymupdf`，或安装 `poppler`）**：
  ```bash
  pip install pymupdf          # 跨平台推荐（免系统级包管理）
  # 或 macOS: brew install poppler / Ubuntu: sudo apt-get install poppler-utils
  ```

### 第 2 步：一键安装

- **方式 A · Skills CLI 安装（推荐，适配 Claude Code / Antigravity / OpenCode / Codex / Cursor 等）**：
  ```bash
  npx skills add MoyLab/scislop-scan
  ```
- **方式 B · Git 克隆 + 全局软链（可选 `--with-agent` 同步部署只读深挖子代理）**：
  ```bash
  git clone https://github.com/MoyLab/scislop-scan.git ~/.agents/skills/scislop-scan
  cd ~/.agents/skills/scislop-scan && ./install.sh --with-agent
  ```

### 第 3 步：CLI 命令行或对话直接开跑

<table>
<tr>
<th>方式一：命令行独立运行（推荐用于批量与自动化）</th>
<th>方式二：在 AI 助手中对话触发（作为 Skill）</th>
</tr>
<tr>
<td>

```bash
# 单篇全面体检（输出 Markdown 报告）
python3 scripts/scan.py path/to/paper.pdf

# 批量扫描目录（含跨稿同源检查）并导出文件
python3 scripts/scan.py path/to/dir/ --out report.md

# 纯理论 / 综述论文（豁免位图与定性曲线扣分）
python3 scripts/scan.py theory.pdf --paper-type theory

# 离线模式（跳过联网引用核验，80 分线性折算为 100 分）
python3 scripts/scan.py paper.pdf --no-cite
```

</td>
<td>

安装 Skill 后，直接把 PDF 路径丢给助手并描述需求即可：

- *“用 `scislop-scan` 体检一下这篇论文初稿 `draft.pdf`，重点看文献真伪和行文 AI 腔。”*
- *“批量扫描 `submissions/` 目录里所有 PDF，导出中文修改建议清单给学生。”*
- *“这篇是纯理论证明，帮我按 `theory` 模式跑一遍 `scislop-scan`。”*

</td>
</tr>
</table>

> **可选配套扩展**：本工具默认完全独立可用。若环境中同时安装了 [`get-paper` skill](https://github.com/morningD/ECNU-literature-quick-access)，遇疑点引用时可自动拉取 IEEE / ACM / Springer / ScienceDirect 付费库全文核对 baseline 数值与设置，详情见 [进阶指南](./docs/guide-and-faq.md#3-可选扩展配套安装-get-paper-skill-解锁全文深度核查)。

---

## 报告输出效果一览

运行 `python3 scripts/scan.py sample_submission.pdf` 后，输出一份结构清晰的诊断报告：

> ### SciSlop 论文质量与 AI Slop 体检报告（Summary）
> - 扫描文档数：1 篇（论文类型设定：`auto`） · 平均健康度评分：**62/100**（`WATCH` 1 篇 · 安全门禁触发：`0` 篇）
> - 引用核验模式：每篇至多前 25 条（OpenAlex + Crossref + arXiv）
>
> #### 1. `sample_submission.pdf`
> **Score: 62/100 (Grade: C · WATCH)**
> > **Security Gate: `PASS`** — 未见隐藏提示词注入或异常隐形图层 · pages=10, fonts=18
> > 双轨拆解：实证与真实性 **38/60 (63%)** · 行文与原创度 **24/40 (60%)**
>
> | 评估维度 | 得分 | 关键实测指标 | 扣分/状态依据 |
> | :--- | :---: | :--- | :--- |
> | 语言自然度与原创措辞 | 13/25 | `tortured=0, ai_w=1.8/1k, part=2.2/1k, neg=1.9/1k, hyph=19.4/1k, stop=0.331, ndld=HIGH(0.88)` | NDLD叙事分析 HIGH(`p=0.88`, 流畅润色腔); 润色热词/分词尾/否定对偶偏高 |
> | 实验与图件完备度 | 15/20 | `figs=4, bitmaps=2, qual=1, ±=0, seeds=3` | 提及多轮/随机种子(`seeds=3`)但全文 `±=0` |
> | 统计与数值自洽性 | 8/20 | `stat=1/2, incon=1, abs_nums=6` | 检测到 1/2 处统计矛盾: `t(28)=1.42`, reported `p=0.012` (recomputed `0.167`) |
> | 文献真实性与规范性 | 15/20 | `refs=24, audited=24, VER=21, YM=1, UNV=1, RET=0, NON=1, LF=0` | 1/24 条未能高置信匹配(`#17`); 1 条存在 `>=2` 年年份偏差(`#9`) |
> | 结构连贯与非冗余性 | 11/15 | `redund=0.36, endo=2.1/1k, orphan=0.30, cite_iso=0.58` | 跨节 4-gram 复读偏高(`redund=0.36>=0.35`) |
>
> - **Red Flags（红旗熔断项）**：`STAT_INCONSISTENCY: 检出 1 处统计学/GRIM 数学矛盾`
> - **四查正向反证（防误杀校准）**：统计自洽性（发现 1 处矛盾需核实） · 负面结果（待翻阅实验章节） · 局限声明（待核实） · 引用活性（`VERIFIED=21, UNVERIFIED=1, RETRACTED=0`）
> - **逐条核对清单**：
>   1. **[统计自洽]** 回原文复算不一致统计式（`t(28)=1.42, p=0.012`，理论双尾 `p=0.167`），核实是否笔误或原始数据异常；
>   2. **[实验与图件]** 提及 `seeds=3` 却全文零 `±` 方差，向作者索要多种子原始训练日志；
>   3. **[文献核验]** 核对 `#17` 与 `#9`，确认是否为拼写截断、预印本年份差异或虚构引用；
>   4. **[结构冗余]** 跨节复读率达 `0.36`，核查第 4–5 节是否存在模板化空转重复段落。

### 如何 10 秒看懂这份报告？

1. **先看 `Security Gate` 与 `Red Flags`**：有隐藏注入或 `STAT_INCONSISTENCY` / `RETRACTED` / `TORTURED_PHRASES` 红旗优先核实；
2. **再看“双轨拆解”**：如果**实证轨（/60）很高、仅行文轨（/40）扣分**，说明研究大概率扎实，按清单让作者精修叙事与去掉套话即可；
3. **最后按“逐条核对清单”点对点排雷**：直接定位到具体 `#17` 文献、统计表达式或复读章节，无需盲目全篇通读。

---

## 工作原理与评估体系

```mermaid
flowchart LR
    PDF["学术论文 PDF"] --> Probe["scripts/slop-probe.py<br/>版面 · 安全门禁 · 统计/GRIM · PPS · 结构"]
    PDF --> Cite["scripts/citation-audit.py<br/>OpenAlex + Crossref + arXiv 三源核验"]
    Probe --> NDLD["scripts/ndld.py (NDLD v0.6)<br/>叙事切片 + 非对称 Bounded-LLR + Writing Hygiene"]
    Probe --> Scan["scripts/scan.py<br/>覆盖率地板 + 安全门禁 + 双轨五维 100 分制"]
    Cite --> Scan
    NDLD --> Scan
    Scan --> Out["Markdown 体检报告 & JSON 明细"]
```

| 评估维度 | 满分 | 所属轨道 | 核心实测指标 |
| :--- | :---: | :---: | :--- |
| **1. 语言自然度与原创措辞** | **25** | 行文轨 (40) | PPS 机器改写短语、**NDLD v0.6 叙事引擎**、`prose_slop`、停用词比（NDLD 与 `prose_slop` 取较大值不叠加，封顶 15 分） |
| **2. 实验与图件完备度** | **20** | 实证轨 (60) | 独立 Figure 数、位图数、`±` 方差与随机种子声明（`--paper-type theory/survey` 自动豁免） |
| **3. 统计与数值自洽性** | **20** | 实证轨 (60) | $t / F / \chi^2 / r / d_z$ 参数检验重算、受限 GRIM 均值粒度检查 |
| **4. 文献真实性与规范性** | **20** | 实证轨 (60) | 三源核验状态机（`VERIFIED`, `YEAR_MISMATCH`, `UNVERIFIED`, `RETRACTED`, `NON_PAPER_REF`, `LOOKUP_FAILED`） |
| **5. 结构连贯与非冗余性** | **15** | 行文轨 (40) | 跨节 4-gram 复读率、内指互引密度、双向孤岛章节比、无论证孤立引用比 |

- **NDLD v0.6 是如何避免误杀现代人类论文的？**  
  旧版词频方案把 `comprehensive / systematically / paradigm / leverage` 等如今学者也常用的词汇一并纳入统计，导致现代顶会录用论文误报率高达 `50.7%`。NDLD v0.6 将特征重构为 **7 维去漂移风险特征**（句中冒号揭示、相邻句语义断层、三连并列、分词结果尾、否定对偶、去噪高特异润色词、流水账开篇）+ **3 维人类学术写作保护反证**（技术括号旁注 `tech_aside_k`、句长四分位距 `sent_len_iqr`、主体第一人称 `first_person_k`），通过**非对称 Bounded-LLR Bayes** 截断单维长尾 Outlier（如法律/合规三元组枚举），把现代顶会录用论文的误报率直接腰斩。详细公式与手算示例见 [开发者参考手册](./docs/developer-guide.md)。

*Grade 映射：`A (90–100 · CLEAR)` · `B (75–89)` · `C (60–74 · WATCH)` · `D (40–59 · ALERT)` · `F (0–39 · CRITICAL ALERT)`；不足 300 词或无法解析返回 `N/A`。*

---

## 评测结果与横向对比

### 1. CS Benchmark v4（1,284 篇跨会议论文）交叉验证与商用检测器对比

覆盖 **ICLR (2020–2027)、NeurIPS、CoRL、ICML、COLM、EMNLP、TMLR** 及多种自动化科研生成器，严格**不以黑盒检测器标签充当训练真值**（1,212 篇公开溯源清单见 [`docs/benchmark_v4_public_manifest.csv`](./docs/benchmark_v4_public_manifest.csv)）：

| 评测切片 / 对照 | NDLD v0.5 | **NDLD v0.6** | Pangram v4.1 *(云端商业参照)* | 说明与细节 |
| :--- | :---: | :---: | :---: | :--- |
| **5-Fold 独立真值 CV `ROC-AUC`** (`n=672`) | 0.9889 | **0.9913** | **1.0000** *(固定模型直测)* | 零污染人类 (`<=2022`) vs 已知 AI / 审稿显式指控；NDLD `TPR@FPR<=5% = 96.6%`，Pangram `TPR@>=0.30 = 99.2%` |
| **Benchmark v4 盲测 `ROC-AUC`** (`132/211`) | 0.9802 | **0.9867** *(Full)*<br>**0.9893** *(Indep)* | **1.0000** | 本地标准库毫秒级离线推理，近乎追平闭源神经 SOTA |
| **零污染人类 `FPR@HIGH`** | **0.0%** | **0.0%** (0/132) | **0.0%** (0/132) | 高危警报零误杀；NDLD `FPR@REV = 6.1%`（v0.5 为 `11.4%`） |
| **现代顶会 Accept (150 篇) `FPR@REV`** | **50.7%** | **25.3%** | **1.3%** *(>=0.30)* | NDLD 现代录用论文误报率腰斩；Pangram 另有 `16.7%` (25/150) 检出 `>=0.05` 轻度润色 |
| **审稿人痛点 `T2 写作崩塌 vs Modern Accept`** | 0.4964 | **0.5904** | **0.7965** | 对 ICLR 审稿人痛批写作崩塌稿件 (`n=170`) 的区分度显著回升 |

> **如何理解与商业闭源检测器的差异与互补？**
> - 上表中 **5-Fold** 对固定权重云端商业模型不做重训，故为同 672 篇全覆盖下的直接推理基准（5 折均值为 `1.0000±0.0000`）；`Modern Accept (150)` 上商用 API 按统一 `>=0.30` 阈值命中 `2/150 (1.3%)`，而在 `>=0.05` 轻量阈值下有 `16.7%` 反映出现代顶会客观存在的轻度润色比例。
> - **核心定位差异**：商业检测器具备极高细粒度神经精度，但属付费云端黑盒且仅给分段 AI/Human 标签；`scislop-scan` 是**零上传隐私风险、零费用、1 秒出结果**的白盒预筛与教学整改引擎——不仅对齐学术写作结构，还补齐了商业文本检测器不覆盖的 **Security Gate、统计重算、参考文献三源核验与可读性重构清单**。详见 [评测方法论与 Pangram 横向对比报告](./docs/benchmark-and-methodology.md)。

### 2. 5 类典型稿件端到端实测对比

使用默认参数（`--max-refs 25 --workers 2`；样本 E 为 `--no-cite`）对 5 类真实稿件的脱敏实测结果：

| 稿件类型（匿名样本） | 综合评分 | 安全门禁 | 实证轨 | 行文轨 | 关键触发特征 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **样本 A**：常规实证长文（23 页） | **88/100** (`B · CLEAR`) | `PASS` | 50/60 (83%) | 38/40 (95%) | 语言 25/25，实验 20/20（11 图 / 32 位图，图内缩略微字已豁免） |
| **样本 B**：实证扎实但润色腔重（18 页） | **74/100** (`C · WATCH`) | `PASS` | 50/60 (83%) | 24/40 (60%) | 语言 11/25，命中 `PROSE_SLOP_WARNING`（实证稳健，仅行文待去 AI 味） |
| **样本 C**：缺实验图件初稿（10 页） | **73/100** (`C · WATCH`) | `PASS` | 33/60 (55%) | 40/40 (100%) | 行文满分，但实验仅 4/20（摘要含 4 处实验数字而正文仅 1 图 0 位图） |
| **样本 D**：高风险 AI Slop 对照稿（6 页） | **45/100** (`D · ALERT`) | `PASS` | 20/60 (33%) | 25/40 (62%) | 触发 `MULTI_LAYER_SLOP_RESONANCE` + `PROSE_SLOP_WARNING`（1 图 0 位图 / 8 文献） |
| **样本 E**：含隐藏白字指令稿件（12 页） | **79/100** (`B · ALERT`) | **`ALERT`** | 37/40 (92%) | 26/40 (65%) | 触发 `SECURITY_GATE_ALERT`（检出 `injection_phrases + white_text + tiny_text 2.5pt`） |

---

## 文档导航（按角色快速直达）

- **👤 日常使用者（导师 / 研究生 / 研究者）**：
  - [CLI 进阶用法、OpenAlex Key 池、`get-paper` 联动与防误杀 FAQ](./docs/guide-and-faq.md)
  - [五维 100 分制评分量表、红旗熔断与理论稿豁免细则](./references/scoring-rubric.md)
  - [探针指标释义与“四查”正向反证指南](./references/indicator-guide.md)
- **🔬 方法论与 Benchmark 复现者**：
  - [NDLD v0.6 跨会议评测方法论、消融实验与 Pangram 对比报告](./docs/benchmark-and-methodology.md)
  - [CS Benchmark v4 公开论文溯源清单（1,212 篇 CSV）](./docs/benchmark_v4_public_manifest.csv)
- **🛠️ 二次开发者与模型迭代者**：
  - [工程架构与指标规范参考手册（Developer Reference）](./docs/developer-guide.md) — 完整 API 契约、双路径切片管线、10+3+2 特征规范卡、Bounded-LLR 公式、可复现手算算例及新特征四步准入流

<details>
<summary>点击展开完整仓库目录树与方法致谢</summary>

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
│   └── tortured_phrases.json            # 高置信机器同义词改写词表
├── references/                          # 评分标准、报告模板与指标指引
├── docs/
│   ├── developer-guide.md               # 工程架构与指标规范参考手册
│   ├── benchmark-and-methodology.md     # NDLD v0.6 原理、Benchmark v4 交叉验证与 Pangram 对比
│   ├── benchmark_v4_public_manifest.csv # 1,212 篇公开评测论文溯源清单
│   └── guide-and-faq.md                 # 进阶指南与防误杀 FAQ
├── assets/logo.svg                      # Swiss Ink Logo
├── tests/                               # 纯标准库回归单元测试（29 项）
├── install.sh                           # 全局软链安装脚本
├── README.md / README_EN.md
└── LICENSE                              # MulanPSL-2.0
```

- **研究借鉴与致谢**：部分探针设计吸收了 **SciSlop**（结构冗余与内指/孤立比）、**Problematic Paper Screener (PPS)**（Tortured Phrases）、**statcheck & GRIM**（参数检验统计自洽与均值粒度验证）的开源工作，并依托 **OpenAlex / Crossref / arXiv** 公共学术索引。

</details>

## 参与贡献与许可协议

欢迎提交 Issue（误报反馈、新会议风格案例）或 Pull Request！如果计划贡献新的语言特征，请先查阅 [开发者参考手册第 6 章](./docs/developer-guide.md#63-新增或调优特征的四步准入工作流与源码注册清单)，确保通过格式漂移检验、年代漂移体检与 `python3 -m unittest discover -s tests -v` 全量测试。

本项目基于 [MulanPSL-2.0](./LICENSE)（木兰宽松许可证，第 2 版）开源。
