# scislop-scan

面向高校教师与科研团队的 **学术论文 AI Slop 量化预筛与真实性体检技能（Agent Skill + 独立命令行工具）**。

> **定位与边界**：`scislop-scan` 仅用于在收到学生初稿、组会报告、毕业论文章节或投稿前自查时，快速生成多维度量化指标、风险分级（`CLEAR / WATCH / ALERT`）和建议核对的问题清单。**不包含任何审稿意见生成、打分或同行评审功能**；自动化探测结果不直接作为学术不端认定依据，所有高风险线索均需结合原始实验代码、日志与文献原文核实。

---

## 核心能力

1. **零全文污染的工程与结构扫描（`scripts/slop-probe.py`）**：
   - **PDF 工程指纹**：提取 Producer / Creator / CreationDate / 字体生态 / 位图数量与多稿交叉时间戳（`cross_paper`）。
   - **SciSlop 结构指标**：跨节 4-gram 复读率（`macro_redundancy`）、内指互引密度（`endophoric_ref_per_1k`）、孤岛小节比（`orphan_section_ratio`）与孤立引用比（`citation_isolation_ratio`）。
   - **PPS 机器改写短语筛查**：内置 75 条高置信 Tortured Phrases 离线词表（跨领域人类论文校准零误报）。
   - **统计数学自洽校验**：复算常见 $t / F / \chi^2 / r$ 检验与 $p$ 值、配对效应量 $d_z = t/\sqrt{n}$ 及受限小样本 GRIM 粒度自洽。
   - **隐藏注入与隐写扫描**：检测白字、微字号（`< 4.5pt`）、页边裁剪区外文字、零宽字符与 Unicode Tag、非 OCR 的不可见渲染 / 隐藏 OCG 图层以及 PDF Info / XMP 元数据注入。
2. **纯 Python 公开源参考文献核验（`scripts/citation-audit.py`）**：
   - 无需任何 API Key 或 Node.js 运行时，直接调用 **OpenAlex + Crossref + arXiv** 公开接口逐条验证文献存在性、年份偏差（`YEAR_MISMATCH`）及撤稿状态（`RETRACTED`）。
3. **只读隔离与防误杀工作流（`SKILL.md` + `agents/scislop-auditor.md`）**：
   - 主对话仅跑量化脚本拿简报；仅在命中 `WATCH / ALERT` 或高风险文献时条件派发只读子代理定向查看告警页码与图件，兼顾效率、防提示词注入隔离与抗误杀（四查正向反证）。

---

## 安装方式（任选其一）

### 方式 A：Skills CLI 一键安装（推荐）

```bash
npx skills add morningD/scislop-scan
```

### 方式 B：克隆仓库 + 一键全局软链（多 Agent 工具通用）

同时软链到 `~/.agents/skills/`、`~/.claude/skills/` 与 `~/.config/opencode/skills/`，一次安装即可在 **Antigravity、Claude Code、OpenCode、Codex、Cursor** 中共用：

```bash
git clone https://github.com/morningD/scislop-scan.git ~/.agents/skills/scislop-scan
cd ~/.agents/skills/scislop-scan
./install.sh              # 如需同时安装独立只读子代理，执行 ./install.sh --with-agent
```

### 方式 C：纯命令行使用（无需 AI Agent）

仅需 Python 3.9+；建议安装 `pymupdf`（跨平台零额外配置）或 `poppler`：

```bash
pip install pymupdf
```

---

## 快速上手

### 1. 对单篇或多篇学生论文运行定量预筛

```bash
# 完整定量体检简报（传入多篇可顺带对比编译时间戳与字体重合度）
python3 scripts/slop-probe.py draft1.pdf draft2.pdf --summary

# 输出 JSON 供脚本化处理
python3 scripts/slop-probe.py draft1.pdf > report.json

# 纯文本模式（如直接检查提取出的 .txt）
python3 scripts/slop-probe.py --text-only paper.txt --summary
```

示例输出：

```text
[CLEAR] student_draft.pdf | words=7820 figs=7 bitmaps=10 refs~31 ±=69 stop=0.362 p1=3.4/1k endo=8.1 redund=0.14 cite_iso=0.22 stat=3/3
[ALERT] suspicious_draft.pdf | words=5120 figs=1 bitmaps=0 refs~11 ±=0 stop=0.271 p1=0.0/1k endo=1.1 redund=0.41 cite_iso=0.78 stat=1/2
        flags: empirical_no_bitmaps, zero_variance_with_seeds, low_refs, high_macro_redundancy, stat_inconsistency
        [STAT_INCON] [...]
```

### 2. 核验参考文献存在性与撤稿状态

```bash
# 核验前 25 条文献并打印汇总（或用 --all 检查全量）
python3 scripts/citation-audit.py draft1.pdf --max-refs 25 --summary
```

### 3. 在 AI 编程/科研助手中直接触发

安装完成后，直接在对话中发送类似指令即可自动触发本 skill：
- “帮我用 scislop-scan 检查一下这份学生论文 `draft.pdf` 的量化指标和引用真实性。”
- “批量扫描这个文件夹里的几篇论文初稿，看看有没有 AI slop 预警或统计矛盾。”

### 4. 可选扩展：付费数据库全文深度对比

当核查出现疑似“引用真实论文但篡改或错用基线实验数字”且原文献受限于 IEEE / ACM / ScienceDirect 付费墙时：
- 如果你的环境中已安装 **`get-paper`** skill，`scislop-scan` 会自动提示并优先调用它拉取原文；
- 未安装时工具完全独立可用，仅给出 DOI 与公开链接；如需自动抓取高校订购数据库全文作深层交叉验证，可按需搭配开源项目 [ECNU-literature-quick-access](https://github.com/morningD/ECNU-literature-quick-access)。

---

## 目录结构

```text
scislop-scan/
├── SKILL.md                      # 跨平台标准 Skill 协议（主会话硬隔离 + 条件派发只读核查）
├── agents/
│   └── scislop-auditor.md        # 可选只读子代理定义（防 PDF 正文或注入内容污染主对话）
├── scripts/
│   ├── slop-probe.py             # 全维量化探针（支持 poppler 与 PyMuPDF 自动回退）
│   ├── citation-audit.py         # 纯 Python 公开源参考文献与撤稿审计（OpenAlex/Crossref/arXiv）
│   └── tortured_phrases.json     # 75 条高置信机器改写短语库
├── references/
│   └── indicator-guide.md        # 指标物理含义、阈值校准依据与防误杀四查指南
├── install.sh                    # 多工具全局软链安装脚本
└── LICENSE                       # MIT License
```

---

## 参考与致谢

本工具中的部分结构指标、统计核查思路与公开词表设计参考了公开学术社区研究与工具：
- SciSlop（结构冗余、内指互引与引用孤立性等科研结构特征视角）
- Problematic Paper Screener（PPS Tortured Phrases 机器改写特征）
- statcheck / GRIM（检验统计量与小数样本粒度自洽复算思想）
- OpenAlex、Crossref、arXiv 公开学术元数据服务

---

## License

[MIT](./LICENSE)
