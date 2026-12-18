# SciSlop Scan 工程架构与指标规范手册（Developer Reference）

> **适用版本**：`scislop-scan` `v2.1.1` / `NDLD v0.6`（模型配置 `T2_M5_alpha048`）  
> **目标读者**：希望深入理解检测引擎数学原理、集成 JSON 输出接口、复现离线评测或向引擎贡献新特征的工程开发者与计算语言学研究者。

这份手册参照 Diátaxis 技术文档架构编写，分为 **架构与契约（Ch.1）**、**预处理与切片管线（Ch.2）**、**NDLD v0.6 特征规范卡（Ch.3）**、**概率推理引擎与手算验证（Ch.4）**、**全链路探针与评分规范（Ch.5）** 及 **二次开发与 Schema（Ch.6）** 六个部分。文中涉及的函数名、正则表达式、阈值常量、JSON 键名及算例数值均直接对齐源码实现与生产模型参数。

---

## 阅读约定与三条架构红线

在阅读具体实现之前，先明确贯穿整个系统设计的三条不可变工程约束：

1. **实证真实性（60 分）与行文自然度（40 分）双轨解耦**：  
   论文是否捏造图表、统计数值是否数学矛盾、参考文献是否存在于公开学术索引，决定论文的实证可信度；行文是否含有模板化润色腔、句间逻辑断层或重复定义缩写，属于写作质量问题。`scan.py` 允许文风提示扣分（`linguistic_originality` + `structural_coherence`），但绝不把高 LLM 润色风险等价于学术不端。
2. **安全门禁（Security Gate）独立于加权平均分**：  
   白字隐写、极小浅色微字、页边外隐藏指令、零宽字符、非扫描 OCR 隐形渲染层与 PDF 元数据 Prompt Injection 一旦命中，直接触发 `SECURITY_GATE_ALERT`，不以“实验和引用分高”来冲抵风险。
3. **拒绝将闭源商业检测器作为训练 Ground Truth**：  
   `NDLD` 的训练正负样本严格来自时间线确认的 Pre-ChatGPT 人类论文与公开已知生成器 / 审稿人显式指控论文。闭源商业检测器的结果仅作为研发期残差对比的辅助视角，严禁反向蒸馏进模型参数中。

### 全局符号约定

| 符号 | 含义 |
| :--- | :--- |
| $N_{\text{body,txt}}$ | `strip_refs(raw_text)` 在**未清洗原文**上去参考文献/声明并单空格折叠后的正文词数（`bk` 分母底座） |
| $N_{\text{body,clean}}$ | `strip_refs(clean_pdf_text(raw_text))` 在**清洗后正文**上去参考文献/声明并单空格折叠后的正文词数（`bk_clean` 分母底座） |
| $N_{\text{raw}}$ | `_strip_refs_strict(clean_pdf_text(raw_text))` 保留换行结构截断参考文献后的正文词数（`bk_raw` 分母底座） |
| $N_{\text{narr}}, S_{\text{narr}}$ | `slice_narrative_section()` 截取的叙事区词数与过滤后有效句数（`narr_sents`，每句 $\ge 5$ 个英文词） |
| `/1k`（后缀 `_k`） | **带地板保护的千词归一化频次**：在 `ndld.py` 中，全文主体特征（`body_txt`/`body_clean`/`body_raw`）分母固定为 $\max(N, 200)$，叙事区特征（`vague`/`undef` 按有效句累计词数 `words_n`，`empty_promo_k` 按 `narr_txt` 词数）分母为 $\max(N_{\text{narr}}, 100)$；`slop-probe.py` 中 `prose_slop` 要求 `bw >= 200` 且分母下限 `100`，前 12,000 字符局部统计使用 $\max(n_{\text{tok}}, 1)$ |
| $\hat{p}(x_j \mid H), \hat{p}(x_j \mid A)$ | 人类分布（$H$, negative）与 AI/Slop 分布（$A$, positive）在单维特征 $j$ 上的 KDE 概率密度估计 |
| $[\tau_j^-, \tau_j^+]$ | 特征 $j$ 的非对称 Bounded-LLR 截断区间（`feature_bounds`） |

---

## 第 1 章 系统架构与模块数据契约

### 1.1 调用链路与依赖拓扑

`scislop-scan` 采用**纯 Python 标准库为核心、外部 PDF 工具为可选增强**的分层设计。在线核验（OpenAlex / Crossref / arXiv / HAL）集中在 `scripts/citation-audit.py`，其余离线探测与概率计算可在完全断网环境执行。

```mermaid
flowchart TD
    PDFIN["批量 / 单篇入口：PDF 路径或目录<br/>(scan.py 默认走第一道防线)"] --> DIS["scan.discover_pdfs()"]
    TXTIN["单模块离线/文本入口：--text-only &lt;txt&gt;<br/>(slop-probe.py / citation-audit.py)"] --> TM
    TXTIN --> PAR

    DIS --> PRB["slop-probe.probe_pdf()"]
    DIS --> CEX["citation-audit.extract_pdf_text()"]

    subgraph Offline["第一道防线 · 离线探测管线 (slop-probe.py + ndld.py)"]
        PRB --> EXT["Poppler (pdfinfo/pdffonts/pdfimages/pdftotext)<br/>失败时回退 _probe_pdf_with_fitz()"]
        PRB --> SEC["scan_prompt_injection() — 7 维安全门禁"]
        EXT --> TM["text_metrics()"]
        TM --> PPS["scan_tortured_phrases() + scan_prose_slop()"]
        TM --> STR["scislop_structural_metrics() + check_stat_consistency()"]
        TM --> ND["ndld.analyze_narrative_discourse() + ndld_model_v06.json"]
        EXT --> MF["modules/math_fingerprint.py<br/>7 项公式与形式化结构指纹"]
    end

    subgraph Online["联网文献核验管线 (citation-audit.py)"]
        CEX --> PAR["extract_ref_block() + parse_references()<br/>+ extract_paper_authors()"]
        PAR --> API["verify_one()：DOI -> arXiv -> HAL -> Title 级联"]
        PAR --> CPR["analyze_citation_profile()<br/>预印本自引与密集预印本簇风控"]
    end

    subgraph Deep["第二道防线 · 可选深度语义审计层 (scripts/modules/)"]
        DCTX["base.py: DocumentContext.from_path()<br/>(local PyMuPDF / 可选 mineru_extractor)"] --> PART["section_partitioner.py<br/>6 槽位全篇分节 + .txt 双栏混排检测"]
        PART --> LAST["logic_ast (slicer / parser / verifier / linter)"]
        PART --> MG["method_grounding v0.3 (extractor / auditor / verifier)"]
        PART --> CE["claim_evidence (extractor / auditor / verifier)"]
    end

    PRB --> CC["cross_compare() (多稿横向对比)"]
    PRB --> SCP["scan.score_paper()：五维 100 分制 + 双共振 + 四查反证"]
    API --> SCP
    CPR --> SCP
    ND --> SCP
    MF --> SCP
    SCP --> RND["render_markdown() / --json 输出（不改动 100 分制）"]
    LAST --> RND
    MG --> RND
    CE --> RND
```

### 1.2 四大核心脚本公开接口（Public API Contracts）

> **模块导入说明**：`slop-probe.py` 与 `citation-audit.py` 文件名含连字符，在外部 Python 脚本中不可直接 `import`，需参照 `scan.py` 通过标准库 `importlib.util.spec_from_file_location()` 动态加载。

#### 1. `scripts/slop-probe.py`
- **`probe_pdf(path: str) -> dict`**  
  优先调用 `pdfinfo` / `pdffonts` / `pdfimages` / `pdftotext`（单项子进程超时 60s）；若 poppler 不可用或返回非零退出码，则自动回退到 `_probe_pdf_with_fitz(path)`（PyMuPDF），并在 `probe_partial` 标注缺失维度。
  - 返回核心键：`path`, `errors`, `pdfinfo`, `fonts`, `font_count`, `bitmap_count`, `image_types`, `vector_figure_count`, `vector_figures`（`count` / `pages` / `available`，由 `scripts/vector_figures.py` 用 PyMuPDF drawings 聚类 + 题注关联得到，无 PyMuPDF 时 `available=false, count=0`）, `text_metrics`, `prompt_injection`, `probe_partial`。（`quick_flags` 由外部调用方如 `scan.py` 或 `slop-probe.main()` 调用后追加进结果字典。）
- **`text_metrics(text: str, is_pdf_text: bool = True) -> dict`**  
  接收全文文本，同步提取基础统计量、SciSlop 结构指标、PPS 机器改写词库、Prose Slop、统计式/GRIM 一致性与 `NDLD v0.6` 结果。
  - 返回核心键：`word_count`, `distinct_figures`, `plus_minus_count`, `std_mentions`, `ci_mentions`, `seeds_mentions`, `seed_context`, `bootstrap_mentions`, `qualitative_kw`, `em_dash_count`, `schematic_selfadmit`, `ref_count_est`, `sentence_count`, `sentence_len_mean`, `sentence_len_cv`, `stopword_ratio`, `long_word_ratio`, `first_person_per_1k`, `hyphen_compound_per_1k`, `boundary_phrases`, `numeric_token_per_1k`, `abstract_num_count`, `scislop_struct`, `tortured_phrases`, `prose_slop`, `stat_consistency`, `narrative_ndld`。
- **`quick_flags(p: dict) -> list[str]`** & **`cross_compare(results: list[dict]) -> dict | None`**  
  生成单篇快速工程标记（含安全门禁与工具异常标志），以及两篇及以上批量扫描时的跨稿比对摘要。

#### 2. `scripts/ndld.py`
- **`analyze_narrative_discourse(raw_text: str, model: dict | None = None) -> dict`**  
  `NDLD v0.6` 唯一推理入口。`model` 为 `None` 时自动加载同目录 `scripts/ndld_model_v06.json`。
  - **触发跳过条件与精简返回**：若输入为空、前 4,000 字符中 CJK 字符数 `> 120`、**未清洗原文 `raw_text`** 中英文单词总数 `total_alpha < 300`，或过滤后有效叙事句满足 `narr_words < 120` 或 `narr_sents < 6`（`narr_words` 仅累计有效叙事句中 $\ge 5$ 词句子的词数之和），则跳过推理，仅返回三键结构：
    ```json
    {
      "skipped": true,
      "skip_reason": "empty_text | non_english_primary | insufficient_text(<N>w<300) | insufficient_narrative(<W>w,<S>s)",
      "model_version": "ndld-v0.6"
    }
    ```
  - **正常返回 Schema**：
    ```json
    {
      "skipped": false,
      "model_version": "ndld-v0.6",
      "narr_words": 203,
      "narr_sents": 14,
      "risk_prob": 0.3515,
      "risk_tier": "REVIEW",
      "thresholds": {"review": 0.2921, "high": 0.7},
      "regimes": {"choppy_slop": 0.0, "fluent_polish": 0.3515, "ungrounded_draft": 0.0},
      "dominant_regime": {"key": "fluent_polish", "label_zh": "...", "prob": 0.3515},
      "features": { "...18 维全量特征浮点值（10 主模型 + 2 R3 + 4 历史兼容 + inv_ent + sent_len_uniformity）..." },
      "feature_llrs": { "...10 维主模型截断后 LLR 值..." },
      "human_protective": {
        "tech_aside_k": 0.0,
        "human_p50": 0.754,
        "is_high_human_aside": false,
        "sent_len_iqr": 7.0,
        "sent_len_iqr_p50": 15.0,
        "first_person_k": 29.229,
        "first_person_p50": 17.857
      },
      "top_drivers": [],
      "evidence_snippets": {},
      "actionable_advice": [],
      "acronym_hygiene": { "preused_in_prose": [], "redefined_in_body": [] },
      "metadiscourse_fillers": {},
      "rhetorical_hygiene": {}
    }
    ```
    > 注意区别：推理输出 `features` 含 **18** 维特征，而 `ndld_model_v06.json["human_ref"]` 存储其中 **16** 维的人类参考基线（不含 `inv_ent` 与 `sent_len_uniformity`）。

#### 3. `scripts/citation-audit.py`
- **`audit_text(raw_text: str, path: str, max_refs: int = 20, audit_all: bool = False, workers: int = 3, is_text_only: bool = False) -> dict`**  
  切分 `References` 区块、解析条目并并发向公开学术 API 发起校验。
  - 返回键：`path`, `total_refs_parsed`, `audited_count`, `elapsed_sec`, `counts`, `results`。
- **`verify_one(entry: dict) -> dict`**  
  单条文献校验状态机（详见第 5.3 节）。

#### 4. `scripts/scan.py`
- **`score_paper(probe_res: dict, cite_res: dict | None = None, paper_type: str = "auto") -> dict`**  
  汇总 `probe_pdf` 与 `audit_text` 结果，计算 5 维得分（满分 `25 + 20 + 20 + 20 + 15 = 100`）与可评维度折算分。
  - 核心返回键：`filename`, `paper_title`, `total_score`, `grade`（`>=90 A`, `>=75 B`, `>=60 C`, `>=40 D`, `<40 F`，不可评为 `N/A`）、`score_status`（如 `UNREADABLE` / `INSUFFICIENT_TEXT`）、`risk_level`（`CLEAR` / `WATCH` / `ALERT`）、`raw_score`, `raw_max`, `cite_audited`, `dual_track`, `dimensions`, `security_gate`, `red_flags`, `four_checks`, `narrative_ndld`, `action_items`。

---

## 第 2 章 PDF 提取、双路径清洗与叙事切片管线

学术 PDF 的文本抽取充斥着页眉页脚、边栏行号（如审稿版双栏每行一个 `001, 002`）、Small Caps 拆字（`R EFERENCES`）以及双栏跨栏断句。若直接在未清洗的原始字符串上跑词频统计，极易产生跨格式伪影。

### 2.1 双栏几何提取与 PDF 文本清洗

- **`citation-audit.py` 的行级几何提取**：`extract_pdf_text()` 优先用 PyMuPDF（`fitz`）提取带坐标文本框，过滤边栏孤立行号后按页宽 `mid_x` 拆出通栏标题与左右双栏并逐栏纵向拼接；仅在无 PyMuPDF 或提取为空时回退至 `pdftotext`。
- **`slop-probe.py` 的结构清洗 `_clean_pdf_lines()`**：
  1. 统计在全文出现 `>= 3` 次且长度在 `[4, 100]` 字符之间的非纯数字重复行（排除 `Table/Figure/Algorithm \d+`），视作重复页眉/页脚予以剔除；
  2. 剔除纯数字孤立行（`\d{1,4}`）和 `Page X of Y`；
  3. 仅对符合 `^[A-Z]\s+[A-Z]{3,}` 的行还原被拆开的 Small Caps 首字母空格（如 `R EFERENCES` -> `REFERENCES`）；
  4. 当独立数字行满足 `^\d{1,2}$` 且紧邻下一行满足 `^[A-Z][A-Za-z\s\-:]{3,65}$` 时，重新合并跨行劈开的章节编号（如 `1\nIntroduction` -> `1 Introduction`）。

### 2.2 NDLD 的多路径正文流架构

为了兼顾短语正则跨行对齐、原始换行标点识别与叙事聚焦，`ndld.py` 实际从输入同时派生出 **4 条**精确区分的正文流：

| 正文流 | 生成路径 | 截断逻辑 | 空格与分母口径 | 服务特征 |
| :--- | :--- | :--- | :--- | :--- |
| **`body_txt`** | `strip_refs(raw_text)` | 基于**未清洗原文**切去 `References/Bibliography` 及 `CUTOFF_RE`（`Acknowledgments / Appendix / Broader Impact / Ethics Statement`） | 压缩为单空格；分母 `bk = max(len, 200) / 1000` | `body_part_tail_k`, `body_neg_par_k`, `body_buzz_k` |
| **`body_clean`** | `strip_refs(cleaned)` | 先过 `clean_pdf_text(raw_text)` 清洗，再按同上规则切去参考文献与声明段 | 压缩为单空格；分母 `bk_clean = max(len, 200) / 1000` | `rule_of_three_k`, `claude_style_k`, `claude_style_strict_k` |
| **`body_raw`** *(及其单空格态 `body_one`)* | `_strip_refs_strict(cleaned)` | 在 `> 0.45 * len` 处切去 `References/Bibliography/Acknowledgments`；另有 `> 0.55 * len` 匹配 `[1] ... [2]` 的兜底文献段截断 | **`body_raw` 保留换行**；`prose_colon_k` 先折叠为 `body_one = re.sub(r"\s+", " ", body_raw)`；分母 `bk_raw = max(len, 200) / 1000` | `tech_aside_k`, `first_person_k`（走 `body_raw`）；`prose_colon_k`（走 `body_one`） |
| **`narr_txt`** | `slice_narrative_section(cleaned)` | 截取 Abstract 至方法论前叙事区（见 2.3 节） | 分母 `n_k_sent`（有效句词数地板 100）或 `nk`（`narr_txt` 词数地板 100） | `jump`, `ta`, `adj_jaccard_low_ratio`, `inv_ent`, `sent_len_iqr`, `sent_len_uniformity`, `vague`, `undef`, **`empty_promo_k`** |

> [!IMPORTANT]
> 为什么要限制 `> 0.45 * len`（及 `[1] ... [2]` 兜底 `> 0.55 * len`）？部分综述或导读会在引言前段出现 `"References in Section 5..."` 或目录项。强制位置约束可防止误把整篇正文当成参考文献一刀切光。

### 2.3 `slice_narrative_section()` 边界逻辑与 40% 回退

叙事特征从 `cleaned = clean_pdf_text(raw_text)` 中截取最集中阐述动机与文献梳理的**叙事区**：

1. **起点定位**：优先定位 `Abstract` 起始位置；若无显式 `Abstract` 标题，则回退至 `1. Introduction` 之前最多 1,200 字符处作为起点 `start`。
2. **终点搜索（从 `pos = start + 180` 起扫描）**：收集以下两类候选截断位置并取最小者 `min(candidates)`：
   - **方法论/实证关键字行（`end_kw_re`）**：`Methodology`、`Method`（注：正则仅匹配单数 `Method`，**不匹配复数 `Methods`**）、`Task and Method`、`Proposed Method / Framework / Approach / System`、`System Design / Overview / Architecture / Model`、`Framework`、`Architecture`、`Approach`、`Preliminaries`、`Problem Formulation`、`Evaluation`、`Experiments`、`Experimental Setup`、`References` 等，且候选行受 `3 <= len(line) <= 75` 且不以 `.` 结尾（或 `<= 65` 且命中特定前导词）约束；
   - **第 3 章起点（`sec3_re`）**：非 `Related Work / Background` 的 `3.` 开篇标题。
3. **40% 安全回退**：若上述终点标题均未匹配，则从 `start` 向后截取至文献区起点 `cap` 跨度的 **40%**：
   $$\text{end\_pos} = \text{start} + \lfloor (\text{cap} - \text{start}) \times 0.40 \rfloor$$
   确保不会把后半篇大量实验表格文字混入叙事句长与逻辑连贯度评估中。

---

## 第 3 章 NDLD v0.6 特征规范卡（Spec Cards）

`NDLD v0.6` 共向推理层输送 **10 维主模型特征**（7 维风险信号 + 3 维人类保护反证）、**1 组无监督安全网（R3，3 维）** 与 **2 项零扣分写作卫生指标**。全部人类参考分位数均统计自 `ndld_model_v06.json` 中的 `human_ref`（训练集 $n_{\text{neg}} = 159$ 篇人类基准论文）。

### 3.1 风险信号特征（进入 Bounded-LLR，共 7 维）

#### 1. `prose_colon_k` — 散文句中冒号揭示密度
- **写作问题**：典型 LLM “总—分”压缩句法——先抛一个泛化抽象结论，紧接冒号展开列举或定义。
- **正反样例**：
  - *触发样本（AI 常见）*：`This framework addresses three core challenges: scalability across clusters, heterogeneity of schemas, and fault tolerance.`
  - *豁免样本（人类 SE/系统论文常见）*：`Risk 1: Unauthorized data egress.`、`RQ1: How accurate is static analysis?`、`Step 2: Normalize token streams.`、`Fig. 1: System overview.`、`https://...`
- **计算口径与防误杀边界**：在单空格折叠后的 `body_one`（来自 `body_raw`）上运行 `PROSE_COLON_RE`，要求冒号左侧为 `15..180` 字符且 `>= 4` 词、右侧 `>= 3` 词。并通过 `NON_PROSE_PREFIX_RE`（匹配行尾 `https?`, `ftp`, `\bFig.?`, `\bTable`, `\bEq.?`, `\bSec.?`, `\bAlgorithm`, `\bListing` 或**末尾数字 `\d$`**）排除标签化冒号；正因末尾数字 `\d$` 与左侧长度/词数双门槛的协同过滤，`Risk 1:`、`RQ1:`、`Step 2:` 这类数字编号工程小标题得以自动豁免。分母为 `bk_raw`。
- **基线与截断区间**：人类 `P50 = 1.103`, `P90 = 2.218`, `Max = 3.920`（/1k）；`feature_bounds = [-1.30, +1.15]`。

#### 2. `jump` — 叙事区相邻句语义断层率
- **写作问题**：LLM 逐句拼装段落或按提纲扩写时，相邻两句经常切换探讨实体而省略过渡连接词或前指连接，读起来“每句话都通顺，但不知道两句话之间是什么逻辑关系”。
- **正反样例**：
  - *计为断层*：句 $t$ 讨论 `gradient clipping bounds`，句 $t+1$ 突然转写 `Distributed caches accelerate throughput.`，两句过滤后的实词集合均非空但交集极小，且句 $t+1$ 句首无过渡连接词或回指代词。
  - *不计断层*：句 $t+1$ 开头出现 `However, ...` / `Therefore, ...` / `This latency ...`，或两句共享核心领域实词（Jaccard $\ge 0.06$）。
- **计算口径与边界**：`split_sentences()` 预先过滤英文词数 `< 5` 的碎片短句；每句使用 `_content_words()` 正则 `[A-Za-z][a-z\-]{2,}` 提取去停用词实词集合（天然剔除 1–2 字母符号与全大写缩略词）。逐对 $(s_i, s_{i+1})$ 仅在 **`ca_w and cb_w`（两句实词集合均非空）**、Jaccard `< 0.06` 且 $s_{i+1}$ 句首无显式逻辑连接词与回指词时计为 1 次断层，最终取断层数占所有相邻句对数的比例（范围 `[0, 1]`）。
- **基线与截断区间**：人类 `P50 = 0.450`, `P90 = 0.571`, `Max = 0.744`；`feature_bounds = [-1.40, +1.40]`。

#### 3. `rule_of_three_k` — 三连并列修辞密度
- **写作问题**：大模型对句式对称性有强烈偏好，频繁堆砌三个同词性短语构成 `A, B, and C` 排比（如 `precision, recall, and adaptability`）。
- **计算口径与防误杀边界**：在清洗后的 `body_clean` 上用 `RULE_OF_THREE_RE` 匹配**全小写 1–3 词短语**加牛津逗号 `, and` 组成的对称三元结构，按 `bk_clean`（$\max(N_{\text{body,clean}}, 200)/1000$）归一化。对于法律/开源合规等人类正常大量枚举条款的极端 Outlier，依靠 Bounded-LLR 上界截断避免单维把文章直接推向 `HIGH`。
- **基线与截断区间**：人类 `P50 = 0.230`, `P90 = 1.042`, `Max = 4.411`（/1k）；`feature_bounds = [-1.20, +1.40]`。

#### 4. `body_part_tail_k` — 逗号现在分词结果尾密度
- **写作问题**：典型英文“生成/润色腔”尾缀——在完整主句结尾加逗号，用现在分词短语机械总结意义、影响或后果。
- **计算口径与收敛边界**：在**未清洗 `body_txt`**（`strip_refs(raw_text)`）上匹配 `,\s+(?:making|leaving|limiting|undermining|...|yielding|bridging|allowing|confirming)\b`，按 `bk`（$\max(N_{\text{body,txt}}, 200)/1000$）归一化。因现代经过正常润色的顶会论文亦存在轻度上升，v0.6 将其正向截断上界从 `+1.40` 收紧至 `+1.05`。
- **基线与截断区间**：人类 `P50 = 0.325`, `P90 = 1.125`, `Max = 3.034`（/1k）；`feature_bounds = [-1.30, +1.05]`。

#### 5. `body_neg_par_k` — 否定对偶模板密度
- **写作问题**：LLM 撰写“创新动机”和“方法对比”时，频繁机械使用“不是 A 而是 B / 不仅 A 而且 B”来人工制造文本张力。
- **计算口径与稳定性**：在**未清洗 `body_txt`** 上统计 `not only/merely/just ... but`、`rather than`、`instead of`、`neither ... nor` 频次，按 `bk` 归一化。在跨年代人类验证集中几乎零漂移（中位数稳定在 `0.42/1k` 左右）。
- **基线与截断区间**：人类 `P50 = 0.423`, `P90 = 1.154`, `Max = 1.957`（/1k）；`feature_bounds = [-1.20, +1.40]`。

#### 6. `claude_style_strict_k` — 去噪高特异 LLM 润色词密度
- **写作问题**：旧版 `claude_style_k` 词表包含 `comprehensive`、`systematically`、`paradigm`、`notably`、`leverage` 等现代人类学者也常写的词汇，导致近年顶会论文误报。v0.6 对词表执行严格去噪，仅保留人类实证基线 `P50 = 0.000` 的高特异 LLM 偏爱词。
- **匹配词表（`CLAUDE_STRICT_RE`）**：在 `body_clean` 上按 `bk_clean` 统计以下词根及其屈折后缀变化（`-s / -ed / -ing / -ly` 等）：  
  `operationalize`, `upshot`, `bridge the gap`, `interplay`, `nuanced`, `multifaceted`, `holistic`, `foster`, `underscore`, `bolster`, `seamless`, `intricate`, `pivotal`, `compelling`, `realm`, `myriad`, `elucidate`, `delineate`, `substantiate`, `delve`, `tapestry`, `cornerstone`, `indispensable`, `meticulously`, `paramount`。
- **基线与截断区间**：人类 `P50 = 0.000`, `P90 = 0.235`, `Max = 1.124`（/1k）；`feature_bounds = [-0.60, +1.30]`。

#### 7. `ta` — 模板开篇句占比
- **写作问题**：AI 编写 Related Work 时最常见的“报菜名式流水账”——连续数句采用“年份 + 作者/系统名 + 提出某工作”的固定句法，缺乏按技术路线聚类与优劣比较。
- **正反样例**：
  - *命中（`TIME_AUTHOR_WORK` / `SYSTEM_VERB`）*：`In 2023, Zhang et al. proposed ...` / `SystemX introduces a caching layer for ...`
  - *人类常见综述写法*：`Prior works fall into two camps: static analyzers that ... and dynamic profilers that ...`
- **计算口径**：将有效叙事句按句首句法槽位分类，统计命中 `TIME_AUTHOR_WORK` 与 `SYSTEM_VERB` 两类机械开篇占 $S_{\text{narr}}$ 的比例。
- **基线与截断区间**：人类 `P50 = 0.037`, `P90 = 0.087`, `Max = 0.157`；`feature_bounds = [-1.20, +1.20]`。

---

### 3.2 人类保护反证特征（非对称抗误杀层，共 3 维）

这 3 个维度刻意设计为**强负向保护、弱正向惩罚**：当人类作者自然展现出专业科研行文惯例时，模型大力对冲其他偶然偏高的修辞分；当指标偏低时，只贡献极小正向惩罚。**保护特征不列入最终 `top_drivers` 异常报警列表。**

| 特征标识 | 写作学直觉与观测依据 | 实现口径细节 | 人类 `P50 / P90 / Max` | `feature_bounds` |
| :--- | :--- | :--- | :---: | :---: |
| **`tech_aside_k`**<br>技术括号旁注密度 | 一线作者常在括号内实时锚定条件或跨节索引，而 AI 生成草稿极少主动插入跨节细节旁注。 | 统计 `body_raw` 中的 `(e.g., ...)`, `(i.e., ...)`, `(cf. ...)`, `(see Sec./Fig.)`, `(where ...)`, `(denoted by ...)` 及 `respectively` / `hereafter` / `assuming` 等旁注，分母 `bk_raw`。 | `0.754 / 2.632 / 6.081`<br>*(/1k 词)* | `[-1.50, +0.50]` |
| **`sent_len_iqr`**<br>叙事区句长四分位距 | 人类叙事在“极短结论句”与“复杂长机制句”间切换明显；LLM 输出句长往往均匀收敛。 | 基于 `narr_sents` 句词长分布计算 `IQR = Q75 - Q25`，分位数函数 `_qtile` 采用离散下标 `int(math.floor(q * len(s)))`。 | `15.0 / 20.0 / 27.0`<br>*(词)* | `[-1.20, +0.60]` |
| **`first_person_k`**<br>研究主体第一人称密度 | 真实科研团队常用 `we/our/ours` 对实验与权衡负责；审稿指控的 AI 稿高频出现无人称被动铺陈。 | `ndld.py` 使用 `FIRST_PERSON_RE = (?i)\b(?:we\|our\|ours)\b` 跑在全篇 `body_raw`（分母 `bk_raw`）；**区别于 `slop-probe.py` 的 `first_person_per_1k`**（匹配 `we/our/us/i/my`，且仅采样前 12,000 字符）。 | `17.857 / 26.089 / 40.081`<br>*(/1k 词)* | `[-1.50, +0.50]` |

---

### 3.3 R3 无监督悬空指代安全网（`ungrounded_draft`）

针对一类“刻意压低热词润色感、但语义指代极度空洞”的低质量草稿，NDLD 设立基于训练集 `human_ref` 分位数的单侧零底噪安全通道 $p_3$。该通道监控两个语言学指标并与 `ta` 联合触发：

- **`vague`（悬空裸指代与空壳名词，人类 `P50 = 1.110 / P90 = 2.290 / Max = 4.130` `/1k`）**：  
  在 `narr_sents` 上检测句首无限定修饰语的裸代词接动词句（如 `This shows ...`、`These demonstrate ...`）以及空壳指代名词短语（`these challenges / such issues / relevant actions / these elements`），按 `n_k_sent` 归一化。
- **`undef`（未定义定冠词概念，人类 `P50 = 0.000 / P90 = 0.600 / Max = 1.610` `/1k`）**：  
  在叙事区前半段 `intro_half = narr_sents[:max(8, int(len(narr_sents) * 0.5))]` 扫描首次出现的 8 类限定修饰短语：`the` + `{proposed, complete, existing, underlying, resulting, relevant, associated, concrete}` + 名词；跳过 `len(head) <= 3` 的短词后，**仅向前检查紧邻前 2 句** `intro_half[max(0, idx-2):idx]` 是否出现以 `head[:5]` 为词首前缀的铺垫词。未找到则计 1 次，最终按 `n_k_sent` 归一化并 `round(..., 2)`。

只有当 `vague`、`undef`、`ta` 联合超标越过阈值屏障 $z_{3,\max}^{\text{neg}} = 1.683333$ 时，$p_3$ 才脱离 `0.0` 抬起（公式见 4.3 节）。

---

### 3.4 零扣分写作卫生指标（Writing Hygiene）

以下三项仅输出在 JSON 返回的 `acronym_hygiene`、`metadiscourse_fillers` 与 `rhetorical_hygiene` 中作为精修建议，**绝对不参与 `risk_prob` 计算与 `scan.py` 评分扣分**：

1. **`acronym_hygiene.redefined_in_body`（正文缩写重复定义）**：  
   - **前置剥离**：先移除图表框短行与表格块，再切去 References，并切去 Abstract（摘要内允许自包含展开一次）。
   - **Schwartz-Hearst 反向对齐（`_align`）**：在剩余纯正文提取形如 `... (ACR)` 的候选，向前取最长 `len(acr) + 4` 词窗口，从右向左逐字符匹配首字母或词内顺序字符（跳过 `ACR_FUNC_WORDS`，过滤 `NON_ACRONYM` 常见非缩写，支持复数尾 `-s` 回退 `acr_clean[:-1]`；并在归并统计时将如 `LLMs` 等复数形式折叠至单数主体 `LLM`），要求匹配跨度 `2 <= span_len <= len(acr) + 3`。
   - **判定阈值**：同一缩略词在纯正文被反复定义 **$\ge 3$ 次**触发轻提醒，**$\ge 4$ 次**标记强提醒；`preused_in_prose` 因 CS 常识缩略词误报过高在 v0.6 已停用并固定返回 `[]`。
2. **`metadiscourse_fillers`（冗余元话语套话密度）**：  
   统计 `The rest of the paper is organized as follows`、`Section X answers the first question`、`We refer to this ... as` 等纯结构过渡空话的千词密度；仅当 **`count >= 3 and per_1k >= 0.8`** 时置 `flagged: true`（`human_p90 = 0.272`），`scan.py` 仅输出 `flagged` 为真的条目的精修提醒。
3. **`rhetorical_hygiene`（宏大意义修辞 & 系动词回避自查，`v2.1.1` 新增）**：  
   - `inflated_significance`：检测 `paradigm shift / underscores the importance / paves the way for / evolving landscape / testament to / setting the stage for` 等空洞宏大表达，仅当 **`count >= 2 and per_1k >= 0.35`** 时置 `flagged: true`（`Pre-2023 P90 = 0.0`）。
   - `copula_avoidance`：检测 `serves as / stands as / acts as / constitutes a crucial ... / boasts a` 等迂回回避 `is/are` 的表达式，仅当 **`count >= 4 and per_1k >= 0.8`** 时置 `flagged: true`（`Pre-2023 P90 = 0.187`）。
   - 947 篇本地全量语料实测显示二者在现代人类论文（`Modern_CS_2024_2027` 与 `Modern_Accept_txt`）触发率仅 **`0.0%–1.3%`**，仅在密集堆砌时触发并附带最多 3 条原文片段。

> **向后兼容保留特征（不入主模型，仍输出于 JSON `features` 供诊断与旧单测对照）**：  
> `adj_jaccard_low_ratio`（`P50=0.717, P90=0.848`）、`claude_style_k`（`P50=0.456, P90=1.234`）、`body_buzz_k`（`P50=0.294, P90=0.953`）、`empty_promo_k`（统计在 `narr_txt` 上，`P50=0.000, P90=0.527`）、`inv_ent` 与 `sent_len_uniformity`。

---

## 第 4 章 Bounded-LLR 概率推理引擎与手算验证

### 4.1 组均衡加权 Gaussian KDE 与 Silverman 带宽

`ndld_model_v06.json` 在 CS Benchmark v4 独立训练集（`train_neg = 159` 篇人类论文，`train_pos = 191` 篇 AI/Slop 论文）上离线拟合。由于不同来源的正样本规模极不均衡（`SciSlopBench_A4S_CS_Train = 87`, `SciSlopBench_FARS_Train = 71`, `ICLR2027_Explicit_AI_Train = 14`, `AI_Scientist_CS = 10`, `AI_Slop_ICLR = 9`）：

- **样本归一化权重约束**：$\sum_{i \in H} w_i = \sum_{i \in A} w_i = 1$。负样本等权 $w_i = 1/159$；正样本按来源组数 $G = 5$ 均等摊分权重 $w_i = \frac{1}{G \cdot n_g} = \frac{1}{5 \cdot n_g}$，避免 `A4S`/`FARS` 两大数据源垄断模型分布。
- **Silverman 核带宽与下限**：各特征 $j$ 分别基于各自平滑带宽 $h_j$ 估计加权 Gaussian KDE：
  $$h_j = \max\!\left(1.06 \cdot \hat{\sigma}_j \cdot \max(n, 10)^{-0.2} \cdot 1.15,\; h_{\min}\right),\quad h_{\min} = \begin{cases} 0.03 & \text{if } \max(\text{all\_v}) \le 1.2 \\ 0.15 & \text{otherwise} \end{cases}$$
- **加权 KDE 密度算式（`_weighted_kde_density`）**：
  $$\hat{p}(x_j \mid \cdot) = \max\!\left(10^{-5},\; \frac{1}{h_j\sqrt{2\pi}} \sum_{\substack{i \\ \frac{(x_j - x_{i,j})^2}{2h_j^2} < 35.0}} w_i \exp\!\left(-\frac{(x_j - x_{i,j})^2}{2h_j^2}\right)\right)$$
  （指数距离 $\ge 35.0$ 直接跳过以剪枝加速，且单边密度设地板 $10^{-5}$ 防止对数发散。）

### 4.2 非对称 Bounded-LLR、双向拉伸与 Regime 归因

给定 10 维主特征向量 $\mathbf{x} = (x_1, \dots, x_{10})$，计算过程严格分为三步：

1. **逐维截断对数似然比（Bounded LLR）**：
   $$\ell_j^{\text{raw}}(x_j) = \ln \frac{\hat{p}(x_j \mid A)}{\hat{p}(x_j \mid H)}, \qquad \tilde{\ell}_j(x_j) = \text{clip}\!\left(\ell_j^{\text{raw}}(x_j),\; \tau_j^-,\; \tau_j^+\right)$$
2. **$\alpha$ 拉伸主贝叶斯后验（$\alpha = 0.48$）**：
   $$z_{\text{bayes}} = \sum_{j=1}^{10} \tilde{\ell}_j(x_j), \qquad p_{\text{bayes}} = \sigma\!\left(\text{clip}(\alpha \cdot z_{\text{bayes}},\; -30.0,\; 30.0)\right) = \frac{1}{1 + \exp(-0.48 \cdot z_{\text{bayes}})}$$
3. **双风格 Regime 归因拆分（`choppy_slop` $p_1$ vs `fluent_polish` $p_2$）**：  
   将非保护特征的正向贡献 $\max(0, \tilde{\ell}_j)$ 分入两组：
   - **断层/模板流（`pos_c`）**：`jump` + `adj_jaccard_low_ratio`（若入模） + `body_neg_par_k`；
   - **流畅润色流（`pos_f`）**：`prose_colon_k` + `body_part_tail_k` + `rule_of_three_k` + `claude_style_strict_k` + `claude_style_k`（若入模） + `ta`。  
   若 $\text{pos\_c} + \text{pos\_f} > 0$，则按比例拆解 $p_{\text{bayes}}$：
   $$p_1 = p_{\text{bayes}} \cdot \frac{\text{pos\_c}}{\text{pos\_c} + \text{pos\_f}}, \qquad p_2 = p_{\text{bayes}} \cdot \frac{\text{pos\_f}}{\text{pos\_c} + \text{pos\_f}}$$
   （若两者皆为 `0`，则 $p_1 = p_2 = 0.5\, p_{\text{bayes}}$。）

### 4.3 R3 安全网显式公式与阈值定级

R3 无监督通道参数全部固化在模型 `r3` 节点中（`q90` 与 `scale` 分别为 `vague`: `2.29 / 1.23`，`undef`: `0.60 / 0.60`，`ta`: `0.087 / 0.05`；截断上限 `z_cap = 4.0`，人类极值阈值 `max_neg_z3 = 1.683333`，偏移 `c3 = 3.183333`，斜率 `slope = 1.2`，底噪 `floor = 0.141851`）：

$$z_{\text{tot}} = \sum_{f \in \{\text{vague},\, \text{undef},\, \text{ta}\}} \min\!\left(z_{\text{cap}},\; \max\!\left(0,\; \frac{x_f - q_{90,f}}{\text{scale}_f}\right)\right)$$
$$p_3 = \begin{cases} 0.0, & z_{\text{tot}} \le z_{3,\max}^{\text{neg}} \\ \text{clip}\!\left(\dfrac{\sigma\!\left(\text{slope} \cdot (z_{\text{tot}} - c_3)\right) - \text{floor}}{1 - \text{floor}},\; 0,\; 1\right), & z_{\text{tot}} > z_{3,\max}^{\text{neg}} \end{cases}$$

最终联合风险概率采用“独立补集乘法”融合，**先 `round(..., 4)` 再比较阈值定级**：
$$P_{\text{NDLD}} = \text{round}\!\left(1 - (1 - p_{\text{bayes}})(1 - p_3),\; 4\right)$$
- **`HIGH`**：$P_{\text{NDLD}} \ge 0.7000$
- **`REVIEW`**：$0.2921 \le P_{\text{NDLD}} < 0.7000$（`0.2921` 锁定训练集人类 `P97`）
- **`LOW`**：$P_{\text{NDLD}} < 0.2921$

`dominant_regime` 在 `{"choppy_slop": round(p1, 4), "fluent_polish": round(p2, 4), "ungrounded_draft": round(p3, 4)}` 中取最大者，用于生成对应中文写作建议，**不反向改写 `risk_prob`**。

---

### 4.4 可一键复现 Worked Example：单维 `12.400` 的 Outlier 为何不被炸成 `HIGH`？

> 在本地执行 `python3` 运行如下构造（在 `tests/test_ndld.HUMAN_TEXT` 末尾注入 14 遍三元组枚举；注：`tests/test_ndld.py` 中对应回归测试注入 12 遍），即可得到与下表小数点后四位完全一致的结果：
> ```python
> text = test_ndld.HUMAN_TEXT + (" This clause governs attribution, redistribution, and compliance across forks." * 14)
> res = ndld.analyze_narrative_discourse(text)
> ```

| 特征维 $j$ | 实测 $x_j$ | 核密度 $\hat{p}(x_j \mid H)$ / $\hat{p}(x_j \mid A)$ | 原始 $\ell_j^{\text{raw}}$ | 截断区间 $[\tau_j^-, \tau_j^+]$ | 截断后 $\tilde{\ell}_j$ |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `prose_colon_k` | `0.000` | `0.212626 / 0.052936` | `-1.3905` | `[-1.30, +1.15]` | **`-1.3000`** *(下界截断)* |
| `jump` | `0.565` | `2.213782 / 2.076123` | `-0.0642` | `[-1.40, +1.40]` | `-0.0642` |
| `rule_of_three_k` | **`12.400`** | **`0.000010` *(地板)* / `0.000370`** | **`+3.6116`** | `[-1.20, +1.40]` | **`+1.4000`** *(上界截断)* |
| `body_part_tail_k` | `0.000` | `0.424398 / 0.179079` | `-0.8628` | `[-1.30, +1.05]` | `-0.8628` |
| `body_neg_par_k` | `0.000` | `0.505089 / 0.298704` | `-0.5253` | `[-1.20, +1.40]` | `-0.5253` |
| `claude_style_strict_k` | `0.000` | `1.262791 / 0.991809` | `-0.2415` | `[-0.60, +1.30]` | `-0.2415` |
| `ta` | `0.042` | `9.198185 / 7.517696` | `-0.2017` | `[-1.20, +1.20]` | `-0.2017` |
| `tech_aside_k` *(保护)* | `0.000` | `0.349699 / 0.628066` | `+0.5856` | `[-1.50, +0.50]` | **`+0.5000`** *(上界截断)* |
| `sent_len_iqr` *(保护)* | `7.000` | `0.006281 / 0.043528` | `+1.9359` | `[-1.20, +0.60]` | **`+0.6000`** *(上界截断)* |
| `first_person_k` *(保护)* | `29.229` | `0.016936 / 0.009477` | `-0.5805` | `[-1.50, +0.50]` | `-0.5805` |

**逐行验算**：
1. 截断总和：$z_{\text{bayes}} = \sum \tilde{\ell}_j = \mathbf{-1.2760}$（若不做截断，仅 `rule_of_three_k` + `sent_len_iqr` 两维 `+5.5475` 就会把文章总分强行反转）。
2. 主后验：$p_{\text{bayes}} = \sigma(0.48 \times (-1.2760)) = \mathbf{0.3515}$。
3. 安全网核验：`vague = 0.0`, `undef = 0.0`, `ta = 0.042 < 0.087`，故 $z_{\text{tot}} = 0.0 \le 1.683333 \implies p_3 = \mathbf{0.0}$。
4. Regime 归因拆分：$\text{pos\_c} = 0.0000$（`jump` 与 `body_neg_par_k` 均为负），$\text{pos\_f} = 1.4000$（仅 `rule_of_three_k` 为正），因此：
   `choppy_slop = 0.0000`、`fluent_polish = 0.3515 * (1.4000 / 1.4000) = 0.3515`、`ungrounded_draft = 0.0000`。
5. 终局输出：`risk_prob = 0.3515`（定级 **`REVIEW`**，成功防止单一维度的合规枚举 Outlier 被炸成 `HIGH`）。

---

## 第 5 章 探针体系与五维评分引擎规范

### 5.1 Security Gate（7 类注入向量、判定门槛与双豁免）

`slop-probe.scan_prompt_injection()` 独立于得分之外扫描 7 个攻击面：`injection_phrases`、`white_text`、`tiny_text`、`offpage_text`、`zero_width_chars`、`invisible_render_or_ocg`、`metadata_injection`（注：`--text-only` 模式仅执行 `injection_phrases` 与 `zero_width_chars` 两项文本扫描）。

- **指令模板（`INJECTION_REGEX`）**：覆盖 **18** 个常见 Prompt Injection 句式分支（含 `ignore previous instructions`、`for llm/ai reviewers`、`give positive review`、`override/reveal system prompt` 等）。
- **视觉/坐标隐藏门槛（跳过 `< 6` 字符或纯数字/符号 span）**：
  - `white_text`：满足极浅色 `RGB >= 248`，且命中 `INJECTION_REGEX` 或满足 `(size <= 4.0 且 len >= 25)` 或 `(size > 4.0 且 len >= 80)`；
  - `offpage_text`：坐标越出页框 `> 5 pt`，且命中 `INJECTION_REGEX` 或文本满足 `>= 60` 字符且 `>= 9` 词；
  - `zero_width_chars`：发现任何 `U+E0000–U+E007F` Tag 字符（`>= 1` 即报警），或常见零宽字符 `0x200B/200C/200D/2060/FEFF` 总数 `>= 10` 或连续 `>= 3`。
- **双项工程抗误杀豁免**：
  1. **纯黑图内极微文字豁免**：`tiny_text` 仅在字号 `< 3.5 pt` 且命中 `INJECTION_REGEX`，或（字号 `< 2.8 pt`、`len >= 60` 且 `>= 9` 词，同时字号 `< 1.2 pt` **或**浅色 `RGB >= 180` **或**位于上下 `8%` 页边隐藏带）时报警。矢量流程图中的常规纯黑小字标注直接放行。
  2. **整页扫描件 OCR `3 Tr` 隐形层豁免**：仅当非整页高图像覆盖扫描件或包含 `INJECTION_REGEX` 时报警；当单张最大图像占页面积比 `img_cov >= 0.70` 且页面无常规 `0/2 Tr` 流混排、也无注入短语时，自动豁免 `3 Tr` OCR 图层。

### 5.2 `slop-probe.py` 探针阈值与依赖边界

- **PPS Tortured Phrases (`tortured_phrases.json`)**：离线检索 Problematic Paper Screener 高置信同义改写词库，每篇最多收录前 10 条上下文命中。
- **`prose_slop` 词法信号触发阈值（硬前置：`body_words >= 800`，分母 `n_k = max(bw / 1000, 0.1)`）**：
  - `ai_buzzwords_high`：`>= 1.0/1k` **且** `>= 4` 次
  - `participle_tail_high`：`>= 1.5/1k` **且** `>= 6` 次
  - `neg_parallelism_high`：`>= 1.5/1k` **且** `>= 5` 次
  - `mid_colon_or_semi_high`：`mid_colon >= 3.0/1k` **或** `semi >= 10.0/1k`（注：`scan.py` **故意不对该项单独扣分**）
  - `hyphen_stacking_high`：`>= 38.0/1k`
- **SciSlop 四大结构指标（`scislop_structural_metrics()`）**：
  1. `macro_redundancy`：跨主章节 4-gram 重叠复用率（`>= 0.35` 告警）。
  2. `endophoric_ref_per_1k`：全文内指互引（`Section / Figure / Table / Equation / Algorithm / Appendix`）千词密度。
  3. `orphan_section_ratio`：仅在 `mode == "headings"`、`sec_count >= 4`、`not dup_head` 且数字编号一级节 `>= 4` 时计算（否则为 `None`）；判定某章“**既未被其他章节引用、也未主动引用其他章节**”（双向孤立）。
  4. `citation_isolation_ratio`：针对**所有包含引文标记且词数 `>= 5` 的句子**（不限于句末，也不要求多篇堆叠），统计缺乏 `CITATION_ROLE_RE`（`unlike / outperform / extend / based on` 等论证对比动词）的句子占比（有效引文句 `< 5` 时返回 `None`）。
- **统计与 GRIM 一致性检查（`check_stat_consistency()`）**：  
  需要可选库 **`scipy.stats`**（环境未安装时返回 `{"available": false}` 不报异常，仅做跳过）。自动抓取并重算 $t, F, \chi^2, r, d_z$ 检验 $p$ 值，误差超限记为 `inconsistent`。**重要边界**：GRIM 均值粒度检查**仅**在显式 `Likert / single-item` 120 字符语境窗口、`5 <= N <= 99` 且出现两位小数均值时触发，命中后**仅记入 `grim_warnings` 而绝不计入 `inconsistent`**，故不会导致第 2 维扣分。

### 5.3 `citation-audit.py` 参考文献四源降级、状态码与预印本自引画像

- **API Key 池与 CLI 差异**：`_load_openalex_keys()` 按环境变量 `OPENALEX_API_KEY` -> `OPENALEX_KEYS_FILE` -> 默认本地路径文件**合并去重**加载 Key 池（支持多分隔符）并循环轮询；错误串经 `_sanitize_err()` 脱敏。`citation-audit.py` 独立运行时默认 `--max-refs 20`，`scan.py` 调用时默认 `--max-refs 25`。
- **解析增强与四源级联**：支持无编号 Author-Year 长作者行保护、跨行 URL 合并（`arxiv.org/abs/`、OpenReview）、含逗号/冒号附录标题 `REF_END_RE` 截断；遇到 `hal-\d+` 时新增 `lookup_hal()` 直连 HAL 公开接口（`api.archives-ouvertes.fr`）核验，并在匹配正式刊物词 `FORMAL_VENUE_RE` 前先行剥离 URL 域名以防 `hal.science` 误触。
- **标题猜测（`guess_title()`）与相似度**：第 1 级规则匹配**句点+年份+句点**体例（`\.\s*(?:19[6-9]\d|20[0-2]\d)[a-z]?\.\s+`）截取至 `In Proceedings / Journal / arXiv`；第 2 级提取双引号内标题；第 3 级保护 `C. / P. W. / et al. / pp. / vol.` 缩写句点后再切句。`title_similarity(a, b) = round(max(SequenceMatcher.ratio(), token_F1), 4)`。

| 状态码 / 风险 | 判定逻辑与保护边界 | 对 `citation_integrity` 得分影响 |
| :--- | :--- | :--- |
| **`NON_PAPER_REF`** | 命中 `non_paper_kw`（代码仓/许可证/标准等），**且同时满足**无 DOI、无 arXiv/HAL ID、无 `academic_venue_kw`、无 `vol_page_re` 且条目长度 `< 280` | **不扣分** |
| **`LOOKUP_FAILED`** | 仅命中瞬态传输层错误：`err:*`, `arxiv_err:*`, `arxiv_empty`, 或 HTTP `{403, 408, 429}` 及 `>= 500`（严密区分库端 `404/410`） | **不扣分**（若 `LOOKUP_FAILED * 2 >= audited` 禁止本维评 `PASS`） |
| **`RETRACTED`** | 公开索引明确标注为已撤稿文献 | **重扣 `-15`** |
| **`VERIFIED`** | 通过 DOI/arXiv/HAL 精准命中、`conf == "high"` 或 `title_similarity >= 0.85`，且 `abs(year_claimed - year_found) < 2` | **不扣分** |
| **`YEAR_MISMATCH`** | 文献核验匹配，但声称年份与索引年份偏差 `>= 2` 年 | **每条 `-2`（上限 `-4`）** |
| **`LOW_CONFIDENCE`** | 标题相似度落在 `[0.65, 0.85)` 模糊区间 | **每条 `-1`（上限 `-3`）** |
| **`UNVERIFIED`** | 四源均无命中（或 `title_similarity < 0.65`）且非瞬态错误 | **若有效核验数 `eff_audited <= 12` 每条 `-3`，否则 `-2`（上限 `-12`；`eff_audited = max(1, audited - non_p - lf)`）** |
| **`preprint_self_cite_risk`** | `analyze_citation_profile()` 命中：① 显式预印本自引 `>=3` 且占全篇 `>=12%`（或 `>=2` 且 `>=15%`）；② 单一第一作者预印本簇 `>=3` 且（`>=12%` 或含同年连号）；③ `total_academic >= 10` 且预印本占比 `>=65%` | **扣 `2` 分**并单列 `[预印本自引核查]` |

### 5.4 五维 100 分制、扣分细则与全篇定级规则

`scan.score_paper()` 对 `word_count < MIN_SCORABLE_WORDS (300)` 或解析报错的稿件触发保护地板（不打虚高分，置 `score_status` 为 `UNREADABLE` / `INSUFFICIENT_TEXT`，`total_score = None`）。对可评稿件，下表按 `20/20/20/15/25` 分项列明扣分细则（注：`scan.py` 输出 JSON `dimensions` 按 `dim_order` 排为 `25/20/20/20/15`）；**当任一维度不可评（如 `--no-cite`）时，从 `raw_max` 动态扣除该维满分，总分按 `round(raw_sum * 100 / raw_max)` 线性折算至 100 分（`raw_max == 0` 置 `N/A`）**：

| 评分维度（满分） | `PASS / WATCH / ALERT` 分档 | 关键扣分规则与已知边界 |
| :--- | :--- | :--- |
| **1. 实验与图件 (`empirical_assets`, 20)** | `>=16 PASS`<br>`>=10 WATCH`<br>`<10 ALERT` | 记 `eff_figs = max(distinct_figures, vector_figure_count)`：`bitmaps == 0` 且 `vector_figs == 0` 且命中 `zero_bitmaps_and_few_figures` 旗标（或 `figs > 0` / `seeds > 0`）扣 `10`；`eff_figs <= 2` 且 `qual == 0` 且（命中 `few_figures` 或 `words >= 2500`）扣 `6`（否则 `eff_figs <= 2` 扣 `2`）；`seeds_claim_vs_zero_variance`（或 `seeds > 0 & pm == 0`）扣 `5`。纯矢量图由 `vector_figures.py` 自动识别并计入 `eff_figs`，不再误扣零位图分。`--paper-type theory/survey` 当 `eff_figs >= 1 or words >= 1500` 得 `20` 否则 `18`。<br>*(已知源码错位备注：`scan.py` 当前读取 `tm.get("qualitative_mentions", 0)`，而 `slop-probe.py` 写入键为 `qualitative_kw`，致使该项在自动连跑时回落为 `0`)*。 |
| **2. 统计与数值自洽 (`stat_consistency`, 20)** | `>=16 PASS`<br>`>=10 WATCH`<br>`<10 ALERT` | `checked > 0` 且 `inconsistent == 0` 得满分 `20`；`inconsistent == 1` 直接 `8` 分；`inconsistent >= 2` 直接 `2` 分；`checked == 0` 时基准分 `17`，若命中 `seeds_claim_vs_zero_variance`（或实证稿 `seeds > 0 & pm == 0`）扣 `6`（得 `11`），否则若 `abstract_num_count >= 8 & pm == 0` 扣 `3`（得 `14`）。 |
| **3. 文献真实性 (`citation_integrity`, 20)** | `>=16 PASS`<br>`>=10 WATCH`<br>`<10 ALERT` | 除表 5.3 状态码与 `preprint_self_cite_risk`（`-2`）外，参考文献总数过少亦有惩罚：`parsed_cnt < 12 & page_cnt >= 4` 扣 `8`、否则 `parsed_cnt < 15` 扣 `5`、`15..19` 扣 `2`；`--no-cite` 直接剔除本维 `20` 分转按 `80` 分折算。 |
| **4. 结构与逻辑连贯 (`structural_coherence`, 15)** | `>=12 PASS`<br>`>=8 WATCH`<br>`<8 ALERT` | `macro_redundancy >= 0.45 / 0.35 / 0.28` 分别扣 `7 / 4 / 1`；`endo < 1.5 & words >= 2000` 扣 `3`；`orphan > 0.60` 扣 `2`；`cite_iso > 0.72` 扣 `2`；**`NDLD >= REVIEW` 且 `Math Fingerprint` 命中 $\ge 2$ 项（`double_resonance`）扣 `3` (`WATCH`) 或 `5` (`HIGH_HINT`)**。*(注：`duplicate_heading_detected` 目前仅在 `slop-probe.py` 用于屏蔽相关旗标，`scan.py` 第 4 维尚未接入该字段)*。 |
| **5. 语言自然度与原创措辞 (`linguistic_originality`, 25)** | `>=19 PASS`<br>`>=12 WATCH`<br>`<12 ALERT` | `tortured_phrases`（`>=3` 扣 `22`, `>=1` 扣 `15`）；`long_word_ratio > 0.25` 扣 `3`；`low_stopword_and_low_first_person` 扣 `6` 或 `stopword_ratio < 0.27 & words >= 1000` 扣 `3`；再叠加不超 15 分的 `combined_slop_pen`。 |

> [!TIP]
> **防双倍扣分与封顶算式（第 5 维核心规则）**：  
> `scan.py` 不允许 `NDLD` 与 `prose_slop` 叠加扣分，两者各自算罚后 **取较大值并封顶 15 分**：
> - **`ps_pen`** = `+5` (`ai_buzzwords_high`) `+4` (`participle_tail_high`) `+3` (`neg_parallelism_high`) `+4` (`hyphen_stacking_high`)
> - **`nd_pen`** = `round(10 + 5 * clamp((p_NDLD - 0.80) / 0.20, 0, 1))`（`HIGH` 档；注意当 `p_NDLD` 在 `[0.70, 0.80]` 时虽已是 `HIGH` 档，但 `nd_pen` 恒为 `10`）；`REVIEW` 档为 `3`（`p_NDLD >= 0.50`）或 `1`（`< 0.50`）
> - **`combined_slop_pen`** = $\min(15,\; \max(\text{nd\_pen},\; \text{ps\_pen}))$

**全篇 `risk_level` 判定与 `red_flags` 触发集合**：
- **`risk_level` 优先级树**：
  1. `has_parse_err` 或 `has_pi` $\implies$ **`ALERT`**；
  2. 否则 `total_score is None` $\implies$ **`WATCH`**；
  3. 否则 `total_score < 60` 或 `len(red_flags) >= 2` 或命中 `MULTI_LAYER_SLOP_RESONANCE` 红旗 $\implies$ **`ALERT`**；
  4. 否则 `total_score < 75` 或 `len(red_flags) == 1` 或 `prose_slop_warning` 或 **`math_double_resonance`** 或（非纯理论/综述且 `d1 <= 6`）或（非纯理论/综述且 `abs_nums >= 3 & figs <= 1 & bitmaps == 0`）$\implies$ **`WATCH`**；
  5. 其余情况 $\implies$ **`CLEAR`**。
- **`red_flags` 7 类前缀**：`SECURITY_GATE_ALERT`、`UNREADABLE_PDF`、`MISSING_EMPIRICAL_ASSETS`、`STAT_INCONSISTENCY`、`RETRACTED_CITATION`、`TORTURED_PHRASES`、`MULTI_LAYER_SLOP_RESONANCE`。

报告另随 `four_checks` 生成四查正向反证摘要（统计自洽性、负面或非显著结果、局限性诚实声明、引用与基准活跃度）及 `action_items` 清单，防止严谨学术文本被机械误伤。

---

## 第 6 章 二次开发、模型 Schema 与特征准入指南

### 6.1 仓库文件职责与测试矩阵

```text
scislop-scan/
├── agents/
│   ├── scislop-auditor.md       # 视觉/水印/四查隔离校准子代理
│   ├── logic-parser.md          # logic_ast Frontend：将切片编译为纯命题逻辑块 (BasicBlock)
│   ├── logic-verifier.md        # logic_ast Verifier：仅审纯命题骨架的独立对抗式审查子代理
│   ├── method-grounding-auditor.md  # method_grounding 核验子代理：检查 Intro 承诺在 Method 中的落地与符号定义
│   └── claim-evidence-auditor.md    # claim_evidence 核验子代理：检查 Abstract/Intro 主张与 Experiments 数据支撑
├── scripts/
│   ├── scan.py                  # 主控入口（支持 --paper-type / --no-cite / --logic-json / --method-json / --claim-json / --out / --json）
│   ├── slop-probe.py            # PDF 物理层、安全门禁、PPS 词表、SciSlop 结构与统计探针（支持 --text-only / --summary）
│   ├── ndld.py                  # NDLD v0.6 文本切分、10+3+2 特征提取、Bounded-LLR 引擎
│   ├── ndld_model_v06.json      # 冻结模型参数与人类参考基线
│   ├── citation-audit.py        # OpenAlex / Crossref / arXiv / HAL 四源核验 + 预印本自引簇分析（--text-only / --max-refs / --all / --workers / --summary / --json）
│   ├── tortured_phrases.json    # PPS 高置信机器同义词改写清单
│   └── modules/                 # 统一可插拔检测模块层（详见 logic-ast-design.md，共注册 6 个内置模块 + 公式指纹探针）
│       ├── base.py              # DocumentContext / Finding / ModuleResult / BaseModule / MODULE_REGISTRY
│       ├── math_fingerprint.py  # 7 项公式结构指纹（物理下标/孤立公式/展开链膨胀/教材腔等）与双共振判定
│       ├── mineru_extractor.py  # 可选 MinerU (mdize) PDF 插件（SHA-256 缓存 / 免 token 轻量接口 / v4 / 本地回退）
│       ├── legacy_adapters.py   # NDLDModule / ProbeModule / CitationModule 薄适配器
│       ├── section_partitioner.py   # 全篇排除式分节器（abstract/introduction/related_work/method/experiments/conclusion）
│       ├── logic_ast/           # 句子级微逻辑审计模块（slicer.py / schema.py / linter.py / cli.py）
│       ├── method_grounding/    # Method 承诺-公式-实现落地核验模块 v0.3（extractor.py / verifier.py / cli.py）
│       └── claim_evidence/      # Claim-to-Experiment 实证闭环核验模块（extractor.py / verifier.py / cli.py）
├── references/                  # 评分量表、四查校准指南、报告模板
├── docs/
│   ├── developer-guide.md       # 本文档：工程架构与指标规范手册
│   ├── logic-ast-design.md      # 模块化架构、logic_ast 微逻辑审计与全篇纵深核验设计文档
│   ├── benchmark-and-methodology.md  # Benchmark v4、交叉验证、v2.1 公式/预印本标定与 Pangram 横向评测报告
│   ├── benchmark_v4_public_manifest.csv  # 公开评测论文溯源清单
│   └── guide-and-faq.md         # CLI 进阶用法、OpenAlex Key 池配置、get-paper 联动与 FAQ
└── tests/                       # 纯标准库单元测试与仓库防呆套件：
    ├── test_ndld.py             # NDLD 特征、Bounded-LLR 抗孤立点、Writing Hygiene 回归
    ├── test_math_fingerprint.py # 7 项公式指纹（含 SIG_CHAIN_BLOAT）与 R1_2sig 双共振边界回归
    ├── test_scan_scoring.py     # 五维评分地板、双共振扣分、--no-cite 线性折算、Render 容错与合流附表
    ├── test_slop_probe.py       # 批量扫描容错（cross_compare 跳过坏文件）与解析错误分级（classify_level）回归
    ├── test_citation_audit.py   # 引用解析、附录截断、HAL、预印本自引画像、Key 轮询脱敏与状态机判定
    ├── test_logic_ast.py        # 模块底座、双栏/噪声切片、logic-ir-v0.2 校验、MinerU 插件与双栏保护回归
    ├── test_deep_modules.py     # 全篇排除式分节器、method_grounding v0.3（平庸命题包装）与 claim_evidence 回归
    └── test_repo_hygiene.py     # install.sh 全部子代理软链、全仓 MD 防断链/防锚点漂移、敏感路径脱敏与模块注册校验
```

> **拓展模块设计文档**：关于 `scripts/modules/` 插件契约及 `logic_ast` 两阶段微逻辑审计流水线，请参阅 [模块化架构与 logic_ast 设计文档](./logic-ast-design.md)。

### 6.2 `scripts/ndld_model_v06.json` 完整 Schema 参考

```jsonc
{
  "version": "ndld-v0.6",
  "config_name": "T2_M5_alpha048",
  "trained_on": {
    "benchmark": "CS Benchmark v4 (Pangram-Free independent train split)",
    "train_neg": 159,
    "train_pos": 191,
    "pos_groups": {
      "AI_Scientist_CS": 10,
      "AI_Slop_ICLR": 9,
      "ICLR2027_Explicit_AI_Train": 14,
      "SciSlopBench_A4S_CS_Train": 87,
      "SciSlopBench_FARS_Train": 71
    }
  },
  "feats": [
    "prose_colon_k",
    "jump",
    "rule_of_three_k",
    "body_part_tail_k",
    "body_neg_par_k",
    "claude_style_strict_k",
    "ta",
    "tech_aside_k",
    "sent_len_iqr",
    "first_person_k"
  ],
  "protective_feats": ["tech_aside_k", "sent_len_iqr", "first_person_k"],
  "thresholds": { "review": 0.2921, "high": 0.7 },
  "bayes": {
    "tau_pos": 1.4,
    "tau_neg": 1.4,
    "feature_bounds": { "<feat>": [lower_bound, upper_bound] },
    "alpha": 0.48,
    "bandwidths": { "<feat>": float },
    "neg_samples": { "<feat>": [float, ...] },                    // 159 个人类标量值（推理时均分权 1/159）
    "pos_samples": { "<feat>": [[float, float_weight], ...] }     // 191 对 [值, 组均衡权重 1/(5*n_g)]
  },
  "r3": {
    "feats": ["vague", "undef", "ta"],
    "stats": { "<feat>": { "q90": float, "scale": float } },
    "max_neg_z3": 1.683333,
    "c3": 3.183333,
    "floor": 0.141851,
    "slope": 1.2,
    "z_cap": 4.0
  },
  "human_ref": {
    "<16_features>": {
      "p50": float,
      "p90": float,
      "max": float,
      "sorted_vals": [float, ...]                                 // 用于实时计算任意样本值的人类百分位 P_xx
    }
  }
}
```

### 6.3 新增或调优特征的四步准入工作流与源码注册清单

不要因为几篇个案或单一商用检测器打分而直接修改代码中的硬阈值。建议严格遵循以下工程闭环：

1. **双前体检（格式漂移 + 年代漂移）**：  
   - **格式一致性检验**：在相同论文的 PDF 抽取文本 vs 纯文本/LaTeX 抽取文本上跑新特征，确保该特征不是在偷偷测量“PDF 换行断字”。
   - **年代漂移检验**：比较 Pre-2023 人类论文与现代顶会录用论文的中位数偏移。若特征在现代人类录用稿中已经普及化但对审稿人指控 AI 稿增益微弱，应淘汰或严格收紧词表。
2. **严格嵌套双层交叉验证（CV + LOSO）**：  
   - **5-Fold 分层 CV**：折内**仅**用当前折 80% 训练数据重算 KDE 样本、带宽、截断区间与人类 P97 阈值，验证同 FPR 下的净 Recall 提升。
   - **留一来源 LOSO CV**：将一整届会议或一整个独立 AI 生成框架留作未见测试集，校验跨会议/跨框架泛化力不坍塌。
3. **参数导出、`ndld.py` 注册检查与安全脱敏**：  
   - 更新 `ndld_model_v06.json`（或升级模型版本文件，同步放行 `.gitignore` 规则）时，只保存纯浮点数组与基线统计；**严禁向公共仓库提交论文原文、个人本机路径或 API Key**。
   - **源码注册检查清单（`scripts/ndld.py`）**：仅在 JSON `feats` 里加名字还不够，新增特征必须在代码侧同步完成对应登记（**人类保护特征与风险特征路径严格分离**）：
     1. **`FEATURE_META`（仅限风险特征）**：补充三元组 `(lbl_zh, desc_zh, True)`（供 `top_drivers` 读取；**无** `risk/protective` 方向字段）。**严禁将人类保护特征写入 `FEATURE_META`**——`ndld.py` 源码遍历 `FEATURE_META` 直接生成 `top_drivers`，**代码中从未读取 JSON `protective_feats` 来过滤 `top_drivers`**；
     2. **特征提取返回字典**：在 `_extract_features_and_evidence()` 写入 `feats`；
     3. **Regime 与保护分支登记**：若为风险特征，加入 `analyze_narrative_discourse()` 内的 `pos_c`（断层/模板组）或 `pos_f`（流畅润色组）分流列表；若为人类保护特征，则登记到模型 JSON `protective_feats` 并在 `analyze_narrative_discourse()` 返回字典的 `human_protective` 区块手工追加暴露（不得写入 `FEATURE_META` 或 `pos_c`/`pos_f`）；
     4. **可解释证据句映射（如需要）**：同步更新 `REGIME_EVIDENCE_ORDER`、`EVIDENCE_FEATURE_MAP`、`REGIME_CORE_EVIDENCE` 与 `_build_advice()`。
4. **单元测试与全量回归验证**：  
   在 `tests/test_ndld.py` 中同时为新特征补齐正向触发断言与“正常人类科研类似写法不误报”的反向断言，随后运行全套回归测试：
   ```bash
   python3 -m compileall -q scripts tests
   python3 -m unittest discover -s tests -v
   ```
