<div align="center">

<img src="assets/logo.svg" alt="scislop-scan logo" width="128" height="128" />

# scislop-scan

**面向高校教师、科研团队与研究者的学术论文 AI Slop 量化体检与真实性审计工具（Agent Skill + 独立 CLI）**

</div>

> *A quantitative, explainable PDF audit skill and CLI tool for detecting AI-generated "slop", fabricated citations, statistical inconsistencies, tortured phrases, and hidden prompt injections in academic manuscripts.*

---

## 目录

- [1. 为什么做 scislop-scan？](#1-为什么做-scislop-scan)
- [2. 核心评估体系（前置安全门禁 + 五维百分制量表）](#2-核心评估体系前置安全门禁--五维百分制量表)
- [3. 安装指南](#3-安装指南)
- [4. 使用指南](#4-使用指南)
- [5. 完整分析报告输出样例](#5-完整分析报告输出样例)
- [6. 实测效果对比（5 类典型稿件基准测试）](#6-实测效果对比5-类典型稿件基准测试)
- [7. 可选扩展：配套安装 get-paper skill 解锁更多能力](#7-可选扩展配套安装-get-paper-skill-解锁更多能力)
- [8. 防误杀原则与常见问题（FAQ）](#8-防误杀原则与常见问题faq)
- [9. 仓库结构与致谢](#9-仓库结构与致谢)

---

## 1. 为什么做 scislop-scan？

面对学生提交的论文初稿、组会调研报告或拟投稿件，导师和作者最怕两类极端问题：
1. **传统的“AI 检测率百分比”黑盒不可靠**：纯文本概率分类器对非母语学术写作、LaTeX 提取断行与正常润色存在极高误报，根本无法定位“哪里不对、找学生问什么”。
2. **整篇 PDF 直接丢给大模型容易失效**：全文不仅撑爆上下文，还会因 PDF 中的隐藏文字、浅色蜜罐水印或模板话术干扰大模型判断。

**`scislop-scan` 的核心设计**：
- **零全文污染的硬隔离**：所有定量指标先由本地确定性 Python 脚本提取，主会话只读汇总表格与异常线索；仅在命中高风险时才由只读子代理定向查看告警页码。
- **有理有据的 100 分制健康度评分**：不给玄学“AI 概率”，而是通过 **前置安全门禁（Security Gate）+ 5 大可核查维度（满分 100 分，Grade A–F）** 逐项打分、列出实测数值、标明 Red Flags，并输出**可直接与学生逐条核对的问题清单**。
- **纯检测边界**：**只做学术质量与真实性定量预警，不包含任何评审打分或代写评语功能**；任何低分或红旗仅作核查线索，不作学术不端定罪依据。

---

## 2. 核心评估体系（前置安全门禁 + 五维百分制量表）

### 前置安全门禁（Security Gate · 不计分，检出即触发 `ALERT`）

- **核查机制**：扫描白字（`white_text`）、微字号（`tiny_text`）、页边裁剪区外文字（`offpage_text`）、零宽字符隐写（`zero_width_chars`）、非 OCR 不可见渲染图层/OCG、PDF 元数据注入（`metadata_injection`）以及恶意提示词模式；多篇批量提交时同步交叉核对 `cross_paper`（Producer、字体子集前缀重叠与编译时间戳）。
- **设计原则**：文档安全不参与 100 分加权，防止空壳水文凭“未藏注入”白拿基础分；一旦检出隐藏向量立即触发 `SECURITY_GATE_ALERT` 高危警报并人工辨别是否属于会议系统官方 Canary 水印。

### 五大评分维度（满分 100 分，双轨拆解：实证 60 · 行文 40）

| 评估维度 | 满分 | 所属轨道 | 核心实测指标 | 重点核查的问题 |
| :--- | :---: | :---: | :--- | :--- |
| **1. 语言自然度与原创措辞** | **25** | 行文与原创 | `tortured_phrases`, `prose_slop` (LLM 热词/分词尾巴/否定对偶/连字符堆叠), `stopword_ratio` | 是否命中洗稿替换短语，或呈现高浓度现代 LLM 学术润色腔（支持 `PROSE_SLOP_WARNING` 与双轨拆解） |
| **2. 实验与图件完备度** | **20** | 实证与真实性 | `distinct_figures`, `bitmap_count`, `qualitative_mentions`, `±`, `seeds` | 实证论文是否有图有位图（支持纯理论/矢量图豁免）、声称多种子实验却全篇零方差 |
| **3. 统计与数值自洽性** | **20** | 实证与真实性 | `stat_consistency` ($t/F/\chi^2/r/d_z$, GRIM), `abstract_num_count` | 报告的检验统计量与自由度、$p$ 值、配对效应量或小样本整数均值是否数学矛盾 |
| **4. 文献真实性与规范性** | **20** | 实证与真实性 | OpenAlex / Crossref / arXiv 核验 (`VERIFIED`, `YEAR_MISMATCH`, `UNVERIFIED`, `RETRACTED`) | 是否存在大模型编造的“幽灵文献”、引用已撤稿论文、显著年份错配或引用过稀 |
| **5. 结构连贯与非冗余性** | **15** | 行文与原创 | `macro_redundancy`, `endophoric_ref_per_1k`, `orphan_section_ratio`, `citation_isolation_ratio` | 跨一级章节是否反复“换壳空转复读”、图/表/公式与正文是否脱节、引文是否块状孤立堆砌 |

### 总分与风险等级映射

- **Grade A（90–100 · `CLEAR`）**：可观测指标全部健康，未见明显风险。
- **Grade B（75–89 · `CLEAR` / `MINOR NOTES`）**：整体稳健，有少量轻微提示项可供作者完善。
- **Grade C（60–74 · `WATCH`）**：存在待核查结构或引文疑点，建议按清单核对原始记录。
- **Grade D（40–59 · `ALERT`）**：多项独立指标异常，建议导师重点约谈核查代码与数据。
- **Grade F（0–39 · `CRITICAL ALERT`）**：命中严重红旗或多项核心证据缺失，建议暂停投稿逐项核实。

> 离线模式下可传 `--no-cite` 跳过联网文献核验：此时“文献真实性与规范性”标 `N/A`，总分按其余 **80 分线性折算为 100 分** 并在报告中明示。

---

## 3. 安装指南

### 前置依赖

- **Python 3.9+**（脚本全核心仅用 Python 标准库 `urllib`、`xml`、`difflib`、`json`）
- **PDF 解析后端（二选一，推荐安装 PyMuPDF 实现跨平台零配置运行）**：
  - **推荐（macOS / Linux / Windows 通用）**：
    ```bash
    pip install pymupdf
    ```
  - **可选（Linux / macOS 系统命令行工具 `poppler`）**：
    - macOS: `brew install poppler`
    - Ubuntu / Debian: `sudo apt-get install poppler-utils`
  - **无 Node.js 依赖**：参考文献核验脚本已完全使用纯 Python 公开 API，无需安装 Node.js 或申请任何 API Key。如需更高 OpenAlex 并发配额减少 `429` 限流，可按需配置 `OPENALEX_API_KEY`（支持逗号/换行分隔多个 Key 轮询）或 `~/.config/scislop-scan/openalex_keys.txt`（已装 `get-paper` 时自动复用 `~/.config/get-paper/openalex_keys.txt`）。

---

### 安装方式 A：Skills CLI 一键安装（支持 Claude Code / Antigravity / Codex / Cursor 等）

```bash
npx skills add morningD/scislop-scan
```

### 安装方式 B：Git 克隆 + 多工具全局软链（推荐本机同时使用多个 AI 助手的用户）

仓库内置 `install.sh`，运行一次即可自动软链到 `~/.agents/skills/`、`~/.claude/skills/` 与 `~/.config/opencode/skills/`：

```bash
git clone https://github.com/morningD/scislop-scan.git ~/.agents/skills/scislop-scan
cd ~/.agents/skills/scislop-scan

# 安装全局 Skill 软链
./install.sh

# （可选）同时安装独立只读深挖子代理 agents/scislop-auditor.md 到 ~/.claude/agents/
./install.sh --with-agent
```

### 安装方式 C：纯命令行免 Agent 使用

如果不使用任何 AI 编程/科研助手，直接克隆仓库后即可在终端运行 `scripts/scan.py`，把生成的 Markdown 报告直接转发给学生即可。

> **可选配套推荐**：如需在发现可疑引用或 baseline 对比数据时，让 AI 助手直接自动下载 IEEE / ACM / Springer 等付费库原文做深度核对，可配套安装 [`get-paper` skill](https://github.com/morningD/ECNU-literature-quick-access) 解锁全文核查能力（详见 [第 7 节](#7-可选扩展配套安装-get-paper-skill-解锁更多能力)）。

---

## 4. 使用指南

### 场景 1：在 AI 助手中直接调用

安装好 Skill 后，在 **Claude Code、Antigravity、OpenCode、Codex 或 Cursor** 中用自然语言发送指令即可自动触发五阶段审计流程：

- **单篇论文检查**：
  > “用 `scislop-scan` 帮我体检一下学生发的这篇初稿 `paper_draft.pdf`，给出评分表和核查问题清单。”
- **整个文件夹批量排查**：
  > “用 `scislop-scan` 扫描 `~/Downloads/组会论文/` 里的所有 PDF，比较一下是否有同源模板和引用问题。”
- **纯理论 / 综述论文（避免误扣位图分）**：
  > “这是一篇纯理论推导文章 `theory.pdf`，请用 `scislop-scan` 按 theory 类型帮我做投稿前自查。”

---

### 场景 2：命令行一键全自动打分与报告生成（`scripts/scan.py`）

`scan.py` 自动完成“前置安全门禁 + PDF 探测 + 公开库文献核验 + 五维百分制打分 + 报告渲染”：

```bash
# 1. 单篇 PDF 体检并输出完整 Markdown 报告
python3 scripts/scan.py path/to/student_draft.pdf

# 2. 扫描整个文件夹中的所有 PDF（自动触发多稿交叉对比）并将报告保存为 Markdown
python3 scripts/scan.py path/to/submissions_dir/ --out audit_report.md

# 3. 核验全部参考文献（默认每篇核验前 25 条）
python3 scripts/scan.py paper.pdf --all-refs --workers 4

# 4. 纯理论或综述论文（显式豁免位图与定性实验图扣分）
python3 scripts/scan.py theory_paper.pdf --paper-type theory

# 5. 无外网或内网离线环境（跳过联网引用核验，其余 80 分自动折算为 100 分）
python3 scripts/scan.py paper.pdf --no-cite

# 6. 输出结构化 JSON 供二次处理或下游脚本接入
python3 scripts/scan.py paper.pdf --json > audit.json
```

---

### 场景 3：底层单脚本独立用法（进阶）

如果你只需要单独提取底层信号或单独审计参考文献，也可以直接调用两个底层脚本：

```bash
# 仅跑 PDF 工程/文本/SciSlop/统计/注入探测（毫秒级，零网络请求）
python3 scripts/slop-probe.py paper1.pdf paper2.pdf --summary

# 支持纯文本模式检查提取后的 txt
python3 scripts/slop-probe.py --text-only extracted.txt --summary

# 仅跑参考文献公开库核验（OpenAlex + Crossref + arXiv）
python3 scripts/citation-audit.py paper.pdf --all --summary

# 支持纯文本参考文献清单核验
python3 scripts/citation-audit.py --text-only refs.txt --all --summary
```

---

## 5. 完整分析报告输出样例

运行 `python3 scripts/scan.py sample_submission.pdf`（或由 AI 助手执行 Phase 4）将产出如下格式的结构化体检报告：

```markdown
## SciSlop 论文质量与 AI Slop 体检报告

### Summary
- 扫描文档数：1 篇（检测时间：2026-12-09T11:10:00，论文类型设定：`auto`）
- 平均健康度评分：**62/100**（最高 62 / 最低 62）
- 风险分布：`CLEAR` 0 篇 · `WATCH` 1 篇 · `ALERT` 0 篇（前置安全门禁触发：`0` 篇）
- 引用核验模式：每篇至多前 25 条（OpenAlex + Crossref + arXiv）

### 1. sample_submission.pdf
**Score: 62/100 (Grade: C · WATCH)**
> **Security Gate: `PASS`** — 未见隐藏提示词注入或异常隐形图层 · pages=10, fonts=18
> 双轨拆解：实证与真实性 **38/60 (63%)** · 行文与原创度 **24/40 (60%)**

| 评估维度 | 得分 | 关键实测指标 | 扣分/状态依据 |
| :--- | :---: | :--- | :--- |
| 语言自然度与原创措辞 | 13/25 | `tortured=0, ai_w=1.8/1k, part=2.2/1k, neg=1.9/1k, hyph=19.4/1k, stop=0.331` | LLM润色热词偏高；逗号分词结果尾与否定对偶模板偏高 |
| 实验与图件完备度 | 15/20 | `figs=4, bitmaps=2, qual=1, ±=0, seeds=3` | 提及多轮/随机种子(seeds=3)但全文 ±=0 |
| 统计与数值自洽性 | 8/20 | `stat=1/2, incon=1, abs_nums=6` | 检测到 1/2 处检验统计量数学矛盾: t(28)=1.42 reported p=0.012 (recomputed=0.167) |
| 文献真实性与规范性 | 15/20 | `refs=24, audited=24, VER=21, YM=1, UNV=1, RET=0, NON=1` | 1/24 条未能高置信匹配(#17)；1 条存在>=2年年份偏差(#9) |
| 结构连贯与非冗余性 | 11/15 | `redund=0.36, endo=2.1/1k, orphan=0.30, cite_iso=0.58` | 跨节 4-gram 复读偏高(redund=0.36>=0.35) |

**Red Flags（红旗熔断项）**
- `STAT_INCONSISTENCY: 检出 1 处统计学/GRIM 数学矛盾`

**四查正向反证（防误杀校准）**
- 统计自洽性：发现 1 处矛盾需核实
- 负面或非显著结果：待人工翻阅实验与消融章节核实（排查是否如实报告非显著或劣势设定）
- 局限性诚实声明：待人工核实 Limitations/Assumptions 章节声明边界
- 引用与基准活跃度：已联网核验 24 条（VERIFIED=21, UNVERIFIED=1, RETRACTED=0）

**建议与作者/学生逐条核对清单**
1. **[统计自洽]** 回原文复算不一致统计式（`t(28)=1.42, p=0.012`，理论双尾 `p=0.167`），核实是否为笔误、单侧检验还是原始数据有误。
2. **[实验与图件]** 正文提及多次随机种子运行(`seeds=3`)却未报告 `±` 方差或标准差，建议向学生索要多种子原始训练日志。
3. **[文献核验]** 核对未验证条目 `#17` 与年份偏差条目 `#9`，确认是否为拼写截断、预印本年份混用或大模型幻觉引用。
4. **[结构冗余]** 跨节复读率达 `0.36`，建议核查第 4–5 节是否存在反复套用导言结论却缺少机制细节展开的段落。
```

---

## 6. 实测效果对比（5 类典型稿件基准测试）

以下为使用当前版本默认参数（`--max-refs 25 --workers 2`；样本 E 为离线 `--no-cite`）对 5 类真实学术稿件的横向实测结果（未公开与盲审稿件均已匿名化处理）：

| 稿件类型（匿名样本） | 综合评分 | 安全门禁 | 实证轨得分 | 行文轨得分 | 关键实测触发特征 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **样本 A**：常规实证长文（23 页） | **88/100** (`B · CLEAR`) | `PASS` | 50/60 (83%) | 38/40 (95%) | 语言 25/25，实验 20/20（11 图 / 32 位图，图内缩略微字已自动豁免） |
| **样本 B**：实证扎实但 LLM 润色腔重（18 页） | **74/100** (`C · WATCH`) | `PASS` | 50/60 (83%) | 24/40 (60%) | 语言 11/25，触发 `PROSE_SLOP_WARNING`（`ai_w=1.82/1k`, `part=2.43/1k`, `neg=2.03/1k`） |
| **样本 C**：缺实验图件初稿（10 页） | **73/100** (`C · WATCH`) | `PASS` | 33/60 (55%) | 40/40 (100%) | 语言 25/25，实验 4/20（摘要含 4 处实验数字但正文仅 1 图且 0 位图） |
| **样本 D**：高风险 AI Slop 对照稿（6 页） | **45/100** (`D · ALERT`) | `PASS` | 20/60 (33%) | 25/40 (62%) | 触发 `MULTI_LAYER_SLOP_RESONANCE` + `PROSE_SLOP_WARNING`（1 图 / 0 位图 / 8 条文献 / 连字符 `47.32/1k` / `stop=0.257`） |
| **样本 E**：含隐藏白字/微字指令稿件（离线 `--no-cite`，12 页） | **79/100** (`B · ALERT`) | **`ALERT`** | 37/40 (92%) | 26/40 (65%) | 触发 `SECURITY_GATE_ALERT`（检出 `injection_phrases + white_text + tiny_text 2.5pt` 并截出片段供辨别平台水印） |

**实测对比解读**：
1. **精准区分“润色腔重”与“空壳水文”**：对比样本 B（实证 83% / 行文 60%）与样本 D（实证 33% / 行文 62%），双轨拆解避免把“实验扎实但 AI 润色过度”的稿件误判为学术造假；
2. **低误报与零漏报并重**：样本 A 内嵌多张缩略排版图未触发微字误报，样本 E 的 `2.5pt` 白色隐藏指令则被前置门禁直接红灯拦截；
3. **快速发现半成品/缺图初稿**：样本 C 行文满分但实证轨仅 55%，自动提醒导师核查缺失的实验图件与章节。

---

## 7. 可选扩展：配套安装 get-paper skill 解锁更多能力

- **默认独立可用**：`scislop-scan` 在无任何外部插件的情况下即可完成全部五维定量扫描，并输出可核查的 DOI 与公开元数据链接。
- **装上 `get-paper` 后解锁的进阶能力**：当环境中同时安装了 [`get-paper` skill](https://github.com/morningD/ECNU-literature-quick-access) 时，`scislop-scan` 会在 Phase 5 深度排查阶段自动探测并协同调用，解锁以下能力：
  1. **自动拉取付费数据库参考文献原文**：遇到仅靠摘要/元数据无法定夺的疑点引文时，按 DOI / 标题直接下载 IEEE Xplore、ACM DL、Springer、ScienceDirect 等付费库 PDF 全文核对；
  2. **核查“引用全真但数值/主张失实”**：自动下载关键 baseline 原文对照实验表格与数据集设置，快速识别“引用文献真实存在，但把对方在其他数据集上的指标挪用过来”或语义空转问题；
  3. **公开渠道优先 + 校园代理无缝衔接**：先走 arXiv / ACL Anthology / AAAI / 开源仓库 OA 直下，遇付费墙自动通过校园 WebVPN 代理拉取并校验 PDF 完整性（原生支持华东师大 ECNU，并附带其他高校适配说明）。

### 安装配套 `get-paper` skill

```bash
git clone https://github.com/morningD/ECNU-literature-quick-access.git
cd ECNU-literature-quick-access
bash get-paper/setup.sh
```

> Windows 用户可运行 `powershell -ExecutionPolicy Bypass -File get-paper\setup.ps1`。完整配置说明与支持数据库列表见 👉 [morningD/ECNU-literature-quick-access](https://github.com/morningD/ECNU-literature-quick-access)。

---

## 8. 防误杀原则与常见问题（FAQ）

1. **纯理论或纯数学论文被提示 `bitmaps=0` 怎么办？**
   请使用 `--paper-type theory`（或 `--paper-type survey`）。即使在 `auto` 模式下，如果 AI 助手发现论文属于纯理论证明或纯矢量图（TikZ / PGFPlots），也会按 `references/indicator-guide.md` 豁免对应扣分。
2. **为什么检测出 `white_text` / `tiny_text` 隐藏提示词，但论文看着很正常？**
   部分国际会议和评审平台（如部分 OpenReview / ACM track）会在盲审 PDF 分发页脚自动注入极小浅色防 AI 评审水印（canary 词）。`scislop-scan` 会如实截取命中片段提醒用户确认，遇到官方平台水印应予以豁免，不要误责作者或学生。
3. **扫描版 PDF（OCR 生成）会被误报为隐藏不可见文字层吗？**
   不会。脚本已对整页覆盖式 OCR 文字层做了内置豁免（`invisible_render_or_ocg` 仅对局部可疑隐形渲染或隐藏 OCG 图层触发）。
4. **`citation-audit.py` 报告某条经典文献 `YEAR_MISMATCH` 是不是一定错了？**
   不一定。常见原因包括：作者引用了 arXiv 预印本年份（如 2018）而数据库登记了正式期刊刊出年份（如 2020），或反之；报告中会并列展示“原文年份”与“数据库匹配年份”供一眼分辨。
5. **能只靠 `stopword_ratio` 低判断学生用了 AI 吗？**
   绝对不能。部分领域高密度写作、表格说明文字占比高也会拉低停用词比。因此本工具坚持 **前置门禁 + 五维组合指纹 + 四查正向反证**，单一语言特征不构成预警。

---

## 9. 仓库结构与致谢

```text
scislop-scan/
├── SKILL.md                      # 5 阶段审计协议与 Agent Skill 入口
├── agents/
│   └── scislop-auditor.md        # 独立只读隔离深挖子代理定义
├── scripts/
│   ├── scan.py                   # 统一分析、Security Gate + 5 维百分制打分与完整 Markdown/JSON 报告生成器
│   ├── slop-probe.py             # 全维工程/结构/统计/注入定量探针（支持 poppler 与 PyMuPDF）
│   ├── citation-audit.py         # 纯 Python 公开源参考文献与撤稿核验（OpenAlex / Crossref / arXiv）
│   └── tortured_phrases.json     # 75 条高置信机器同义词改写短语库
├── references/
│   ├── scoring-rubric.md         # 100 分制评分细则、Grade A-F 标准与 Red Flags 熔断规则
│   ├── report-template.md        # 单篇与批量体检报告模板
│   └── indicator-guide.md        # 七层指标原理解读、行业豁免与四查防误杀指南
├── install.sh                    # 一键全局软链安装脚本（支持 --with-agent）
├── README.md
└── LICENSE                       # MulanPSL-2.0 License
```

### 参考与致谢

本工具的检测指标体系与统计复核方法借鉴了多项公开学术研究与开源基础设施：
- **SciSlop**：科研结构冗余（Macro-Redundancy）、内指互引与引用孤立性等结构指标视角
- **Problematic Paper Screener (PPS)**：高置信机器改写短语（Tortured Phrases）筛查思路
- **statcheck & GRIM**：心理学/实证科学检验统计量与均值粒度数学自洽校验方法
- **OpenAlex / Crossref / arXiv**：免费开放的全球学术元数据与撤稿索引接口

---

## License

[MulanPSL-2.0](./LICENSE)（木兰宽松许可证，第 2 版）
