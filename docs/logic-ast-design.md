# `scislop-scan` 模块化架构与 `logic_ast` 语义微逻辑审计设计文档

> **版本基线**：`scislop-scan` `v2.1.2` · `scripts/modules/` 底座 `v0.1.0` · `logic_ast` 切片 `logic-slice-v0.1` / 逻辑 IR `logic-ir-v0.2` / 骨架 `logic-skeleton-v0.1` / Verifier `0.2.1` · `method_grounding` `method-slice-v0.3` / `0.3.0` · `claim_evidence` `claim-slice-v0.1` / `0.1.0` · `math_fingerprint` 7 信号双共振探针
> **适用对象**：希望理解模块划分原理、扩展新检测器或复盘跨章节深度语义审计演进路径的开发者与研究者。

---

## 1. 设计动机与职责边界

传统学术体检脚本与统计模型已经能够高效捕获两类显性问题：

- **硬伤核验**（[slop-probe.py](../scripts/slop-probe.py)、[citation-audit.py](../scripts/citation-audit.py)）：隐藏文本与提示词注入、图件缺失、GRIM/样本量统计矛盾、机械同义改写词（Tortured Phrases）、不存在或撤稿的参考文献；
- **表层文风统计**（[ndld.py](../scripts/ndld.py)，`NDLD v0.6`）：以毫秒级纯本地标准库统计，捕捉大语言模型过度润色留下的词法/句法体制特征（例如高密度逗号分词结果尾、散文冒号揭示、否定对偶模板与句子相邻跳跃）。

然而，实证审计中反复出现一类**单靠本地统计无法辨别、却最让人类导师与审稿人困扰的问题**：

1. **批判靶点悬空（伪转折）**：前文文献综述只介绍了方向 A/B/C，从未提及评价指标 X，下一句却突然写 `Yet / However` 批判前人“忽视指标 X”；
2. **暗中偷换对象（范围跳变）**：上一段还在讨论复杂多模态输入下的真实决策，下一句毫无过渡直接跳成“因此我们研究三个一维带符号标量分数”；
3. **语义空转与盲目排比**：表面词藻流畅、连接词齐全，剥离修饰后发现后句只是把前句换词重说一遍（信息增量为零），或单句强行并列多个前文从未铺垫的异构维度；
4. **自造概念黑箱**：反复堆砌新模块名词（如自造多层架构与组件缩写），通篇不解释其操作定义，或前后章节层数自相矛盾。

`logic_ast` 的定位不是替代 `NDLD v0.6` 去“测 AI 率”（面对句式工整的轻度润色稿不应误报），而是作为**可选的 Agent 增强诊断模块**，专门从**句子语义与论证逻辑链条**出发，对“逻辑推不出、读者读不懂”的部分给出精确到句号的诊断依据。两者互补分工如下：

| 防线层级 | 代表模块 | 运行模式 | 核心职责 |
|---|---|---|---|
| 第一道防线（默认全开） | `probe` / `ndld` / `citation` | 确定性 Python 脚本（零 LLM 成本） | 安全门禁、实验图件与统计自洽性、文献真伪、表层 AI 润色体制 |
| 第二道防线（按需深挖） | `logic_ast` | 两阶段只读 Agent + 确定性 Verifier | 句子级微逻辑跳步、批判靶点悬空、对象偷换、盲目排比与语义空转 |
| 第三道防线（校准兜底） | [scislop-auditor.md](../agents/scislop-auditor.md) | 独立只读子代理 | 矢量图渲染核实、官方防 AI 水印鉴别、四查正向反证补全 |

---

## 2. 模块化底座架构

为保证现有零依赖 CLI 的稳定性并降低后续扩展成本，`scripts/modules/` 建立起统一的插件化契约层，使确定性引擎与 Agent 语义模块共用同一套上下文与输出协议：

```text
scripts/
├── scan.py                      # 原有主编排入口（保持 100 分制兼容，支持 --logic-json/--method-json/--claim-json 合流渲染）
└── modules/
    ├── __init__.py              # 自动导出并注册全部 6 个内置模块
    ├── base.py                  # DocumentContext / Finding / ModuleResult / BaseModule / MODULE_REGISTRY
    ├── mineru_extractor.py      # 可选 MinerU (mdize) PDF 插件（SHA-256 缓存 / >20页正文自动裁剪 / 轻量免 token API / v4 / 本地回退）
    ├── legacy_adapters.py       # 确定性引擎薄适配器：NDLDModule / ProbeModule / CitationModule
    ├── section_partitioner.py   # 全篇排除式分节器（abstract/introduction/related_work/method/experiments/conclusion）
    ├── logic_ast/               # 可插拔句子级微逻辑审计模块
    │   ├── slicer.py            # 双栏感知抽取、分节切片 S1..Sn 与排版噪声标定
    │   ├── schema.py            # logic-ir-v0.2 校验、骨架导出 (skeleton) 与补丁合并
    │   ├── linter.py            # 确定性 6-Pass Verifier（噪声豁免、去重与密度评分）
    │   └── cli.py               # 独立 CLI：slice / skeleton / lint 子命令
    ├── method_grounding/        # 可插拔 Method 承诺-实现落地核验模块
    │   ├── extractor.py         # 抽取 Intro 承诺切片与 Method 段落/符号上下文
    │   ├── verifier.py          # 落地状态校验、COMMON_MATH_SYMBOLS 白名单过滤与加权评级
    │   └── cli.py               # 独立 CLI：extract / verify 子命令
    └── claim_evidence/          # 可插拔 Claim-to-Experiment 实证闭环核验模块
        ├── extractor.py         # 抽取 Abstract/Intro 断言切片与 Experiments 段落上下文
        ├── verifier.py          # 实证闭环校验、table_noisy_skip 豁免与加权评级
        └── cli.py               # 独立 CLI：extract / verify 子命令
agents/
├── scislop-auditor.md           # 视觉/水印/四查校准子代理
├── logic-parser.md              # logic_ast Frontend 子代理：将切片编译为纯命题逻辑块 (BasicBlock)
├── logic-verifier.md            # logic_ast Adversarial Verifier 子代理：仅审命题骨架并输出补丁
├── method-grounding-auditor.md  # method_grounding 核验子代理：对照 Intro 承诺与 Method 实现/符号定义
└── claim-evidence-auditor.md    # claim_evidence 核验子代理：对照主张与 Experiments 数据/消融支撑
```

### 统一数据契约（`scripts/modules/base.py`）

- **`DocumentContext`**：统一封装输入文件路径、匿名或自定义 `paper_id`、`raw_text` 与清洗后的 `cleaned_text`，避免多个模块重复解析与清洗 PDF。
- **`Finding`**：统一告警项结构（`rule_id`, `severity`, `section`, `sent_ids`, `message`, `evidence`, `suggestion`）。
- **`ModuleResult`**：统一模块返回契约（`module`, `version`, `status`, `summary`, `metrics`, `findings`, `meta`），状态枚举为 `OK | WARN | ALERT | SKIPPED`。
- **`BaseModule` 与 `@register_module`**：所有模块按 `"deterministic"` 或 `"agentic"` 声明类型，通过 `get_module(name)` 动态实例化；`legacy_adapters.py` 以薄封装方式将 `ndld`、`probe`、`citation` 接入 `MODULE_REGISTRY`，零代码复制。

---

## 3. 核心设计决策：为什么采用 LLVM 三步解耦流水线？

在迭代设计过程中，早期的“单阶段启发式 / 单次综合评估”方案在真实论文检验中暴露出两个决定性的工程教训，最终促使我们将架构演进为仿照 **LLVM（Frontend IR 编译 → 骨架精简 → 独立 Verifier Pass）** 的三步解耦流水线：

### 教训一：PDF 双栏拼串与 OCR 碎片会产生“伪逻辑跳跃”
多栏排版的学术 PDF（及部分预提取纯文本）在跨栏或跨越图注文本框时，会出现句中混入半截另一栏正文或括号未闭合的碎片（例如 `"...question category. how it changes..."`）。如果不加隔离直接交给语义推理模型，模型会如实把排版错序当成作者前后矛盾，导致对正常录用论文产生高危误报。

**解法**：
1. 在 `base.py` 中实现 `_extract_pdf_via_fitz_columns()`，利用 PyMuPDF 对双栏页面按横跨中线的全宽块纵向切分条带，条带内严格执行“左栏自上而下 → 右栏自上而下”重排，仅当 `fitz` 不可用或抽取为空时回退 `pdftotext`；同时支持 `--pdf-backend mineru|auto|local` 挂载可选 [`mineru_extractor.py`](../scripts/modules/mineru_extractor.py)（基于 SHA-256 缓存 + 免 token 轻量 API / v4 / 本地回退，还原 Markdown 章节与 HTML 实验表）；
2. 在 `slicer.py` 中通过 `_is_extraction_noisy()` 自动标定句中 `. [a-z]` 拼串、括号差值 `>= 2` 及 OCR 重复连字乱码（`extraction_noisy: true`），并兼容剥离 MinerU Markdown 标题/图片占位/HTML 表格标签，避免表格碎片污染句子切片；
3. 针对**无 MinerU 的预提取 `.txt` 混排防护**，`slicer.py` 新增 `_detect_column_interleave_risk()` 检测高占比噪句叠加断字连字符/粘连标题（`column_interleave_suspected`），并在 `linter.py` 中同时执行两项护栏：(a) 跨越 `extraction_noisy` 桥梁句的相邻跳跃告警自动豁免；(b) `column_interleave_suspected=true` 时，豁免涉及含噪逻辑块的块间 `logic_leap` / `scope_shift` 告警并附注切换提示。

### 教训二：把“梳理结构”与“逻辑挑错”混在同一次生成里，会触发 LLM 的“老好人效应”
当同一个子代理直接阅读英文原论文并同时完成“归纳逻辑块”与“标注逻辑缺陷”时，流畅自然的英文学术句式会显著诱导模型替作者**自行脑补缺失前提（Charity Filling）**：即便底层抽取到的 `BasicBlock` 已经清楚暴露了前句未提某指标、下句突兀跳跃，模型在一次生成内仍往往顺手把跳转标成 `smooth`。

**解法**：严格模仿编译器前后端解耦，将“剥离修辞”与“对抗挑错”拆成两个互不见面的只读子代理：

```mermaid
flowchart TD
    PDF["输入论文 (.pdf / .txt / .md)"] --> Slicer["1. slicer.py: 双栏物理排序切片 + 噪声标定 (S1..Sn)"]
    Slicer --> SliceJSON["logic-slice-v0.1 JSON"]
    SliceJSON --> Frontend["2. agents/logic-parser.md (只读 Frontend)"]
    Frontend --> BaseIR["logic-ir-v0.2: BasicBlock + 命题 (scope, claim, parallel_items)"]
    BaseIR --> SkelCLI["cli.py skeleton: 剥离华丽英文与修饰"]
    SkelCLI --> SkelJSON["logic-skeleton-v0.1 (纯命题骨架 + 噪声标记)"]
    SkelJSON --> Verifier["3. agents/logic-verifier.md (独立 Adversarial Verifier)"]
    Verifier --> PatchJSON["Verifier Patch JSON (仅断层跳转与语义缺陷补丁)"]
    BaseIR --> Linter["4. merge_verifier_patch + linter.py (确定性校验与去重计分)"]
    PatchJSON --> Linter
    SliceJSON --> Linter
    Linter --> Report["标准化 ModuleResult (OK / WARN / ALERT + 句号证据)"]
```

- **Frontend（`logic-parser.md`）** 只负责客观回答“这一块的目标是什么、每句话剥掉修辞后对象与断言是什么、有哪些并列项”；
- **骨架导出（`cli.py skeleton`）** 剥离原始英文修辞，只把干瘪的命题序列与 `adjacent_transitions` 交给下游；
- **Adversarial Verifier（`logic-verifier.md`）** 见不到作者流畅的行文包装，直接面对命题 `(scope, claim, depends_on)` 逐条核查因果是否闭合、靶点是否悬空、并列维度是否混杂。

---

## 4. 核心数据契约与防幻觉机制

### 四类流转文件规范

1. **`logic-slice-v0.1`（`slicer.py` 产出）**
   - 自动识别 `abstract`、`introduction` 及位于正文任意位置的 `related_work`（支持 ICLR 常见 Small Caps 首字母拆分标题修复如 `I NTRODUCTION` → `INTRODUCTION`，屏蔽图注题注与首页作者机构邮箱行）；
   - 按 `S1..Sn` 顺序编号（默认上限 `abstract=20`、`introduction=55`、`related_work=55`、总计 `120` 句），每句附带 `explicit_connective`、`has_bare_anaphora` 与 `extraction_noisy`。
2. **`logic-ir-v0.2`（`logic-parser.md` 产出）**
   - `blocks[]`：逻辑块集合，每块包含 `block_id`、`section`、`goal`、`sent_ids[]` 与 `propositions[]`；
   - 每条 `proposition` 包含 `prop_id`、`sent_id`、`role`（`fact | def | problem | gap | assumption | deduce | method | example | prior | claim`）、`scope`、`claim`、`depends_on[]`、`info_gain`（`new_mechanism | new_evidence | new_scope | restate | slogan_only`）、`parallel_items[]`、`parallel_grounded`；
   - `transitions[]`：块间跳转，状态为 `smooth | logic_leap | scope_shift`；
   - `semantic_defects[]`：句内或块内纯语义缺陷列表。
3. **`logic-skeleton-v0.1`（`export_ir_skeleton` 产出）**
   - 仅保留各 `BasicBlock` 下的纯命题骨架与 `adjacent_transitions`（含 `from_scope -> to_scope` 及 `involves_noisy` 提示），彻底隔离英文原文修辞干扰。
4. **Verifier Patch（`logic-verifier.md` 产出，`merge_verifier_patch` 合并）**
   - 包含可选 `proposition_updates[]`、异常 `transitions[]` 与 `semantic_defects[]`，合并后再次经过 `validate_logic_ir()` 统一清洗。

### 确定性防幻觉规则（`schema.py` & `linter.py`）

- **零幻觉句号 / 块号校对**：比对传入的 `slice_packet`，任何不存在于输入切片中的 `sent_id`、`prop_id` 或 `block_id` 会被立即剔除并记录至 `validation_warnings`。
- **空桥梁强制降级**：任何标为 `logic_leap` 或 `scope_shift` 的块间跳转，若无法写出具体的 `missing_bridge`（到底缺少哪一步前提或建模过渡），`validate_logic_ir()` 自动将其降级为 `smooth`。
- **跨节重开豁免**：从 `abstract` 结束跳转到 `introduction` 开头属于章节结构重开，不作为块间逻辑跳步处罚。
- **同源去重**：所有缺陷统一按 `(rule_id, tuple(sorted(sent_ids)))` 去重，避免同一问题在 `transitions`、`propositions` 和 `semantic_defects` 中被重复计分。

---

## 5. 纯语义缺陷类型与评分规范

与 `NDLD v0.6` 基于词法分布计算概率不同，`logic_ast` 聚焦于 **6 类核心语义微逻辑病灶 + 2 类 `LOW` 权重低级写作防线**（`v2.1.1` 新增，30 篇全 PDF 分层盲测中 15 篇人类含 `HardNeg` 保持 `0.0%` 误报，在 `AI_Scientist` / `AgentLab` 模板生成论文上联合检出 **`5/6 (83.3%)`**）：

| 缺陷类型 (`rule_id`) | 严重度 (权重) | 触发条件与语义核查焦点 | 常见豁免边界 |
|---|---:|---|---|
| `NON_SEQUITUR` | `HIGH` (3 分) | 批判靶点悬空（前文未提 X 却突然 `Yet` 批驳 X），或前置 `depends_on` 语义上推不出结论 | 涉及 `extraction_noisy` 句自动豁免 |
| `SCOPE_SHIFT` | `HIGH` (3 分) | 相邻块或句间无桥梁切换讨论对象/抽象层级，或使用指代不明的裸复数代词切换未出场实体 | `abstract -> introduction` 章节重开或噪音句豁免 |
| `UNINTRODUCED_CONCEPT` | `HIGH` (3 分) | 自造核心机制、协议或组件名词未经操作定义直接用于核心论证或前后自相矛盾 | 领域公知术语（如 `Transformer`、`SGD`）与摘要预告后在正文定义情形豁免 |
| `TAUTOLOGY` | `MEDIUM` (2 分) | 剥离修辞后后句仅是对前文已陈述命题的同义复述（含 `info_gain == "restate"`），零信息增量 | `abstract` 高度概括章节豁免 |
| `BOGUS_PARALLELISM` | `MEDIUM` (2 分) | 句内并列 `>=3` 项时硬塞前文无铺垫、维度错乱的凑数项（含 `parallel_grounded == false`），或连篇异构文献无对比平铺罗列 | 正常同质实验基线或数据集举例放行 |
| `UNEXPLAINED_ASSERTION` | `MEDIUM` (2 分) | 在需要机制阐述的节点以纯口号式抽象短断语替代论证（含 `info_gain == "slogan_only"`） | `abstract` 高度概括章节豁免 |
| `SYNONYM_CYCLING` | `LOW` (1 分) | 相邻/邻近句反复轮换 `>= 3` 个不同泛化名词（`framework / paradigm / architecture / pipeline / mechanism / system / approach` 等）指代同一个本文方法致指代模糊 | 区分层级子组件、区分他人与本文工作、或正常领域术语并用豁免 |
| `FRAGMENTED_HEADER` | `LOW` (1 分) | 存在 `>= 2` 处小节标题紧跟的首句仅空洞复述标题或抛出零信息常识重要性格言 | 第 2 句立刻切入数据集/定义/公式/参数，或全篇仅偶发 1 次豁免 |

### 量化指标与状态判定

- **加权缺陷总分**：$\text{weighted\_defect\_score} = 3 \times N_{\text{HIGH}} + 2 \times N_{\text{MEDIUM}} + 1 \times N_{\text{LOW}}$
- **每百句加权缺陷密度**：$\text{defect\_density\_per\_100\_sents} = \frac{\text{weighted\_defect\_score}}{\max(1, N_{\text{sents}})} \times 100$
- **模块状态分级**：
  - `ALERT`：$N_{\text{HIGH}} \ge 3$ 或 $\text{defect\_density\_per\_100\_sents} \ge 20.0$
  - `WARN`：$N_{\text{HIGH}} \ge 1$ 或 $\text{defect\_density\_per\_100\_sents} \ge 8.0$
  - `OK`：其余情形（正常逻辑严密论文通常为 `0.0`）

> **评分独立性原则**：目前 `logic_ast` 输出独立的诊断板块与句号证据清单，**不修改** `scripts/scan.py` 原有经全量基准校准的 100 分制评分公式。

---

## 6. 独立 CLI 端到端用法

```bash
# Step 1: 确定性双栏切片与排版噪声标定
python3 scripts/modules/logic_ast/cli.py slice paper.pdf \
  --out /tmp/slice.json --paper-id P01

# Step 2: 由只读子代理依据 agents/logic-parser.md 将 /tmp/slice.json 编译为 /tmp/ir.json

# Step 3: 剥离修辞导出纯命题骨架
python3 scripts/modules/logic_ast/cli.py skeleton /tmp/ir.json \
  --slice /tmp/slice.json --out /tmp/skel.json

# Step 4: 由独立对抗子代理依据 agents/logic-verifier.md 审查 /tmp/skel.json 输出 /tmp/patch.json

# Step 5: 合并补丁并运行确定性 Linter 输出可读报告
python3 scripts/modules/logic_ast/cli.py lint /tmp/ir.json \
  --slice /tmp/slice.json --patch /tmp/patch.json --md
```

---

## 7. 全篇纵深扩展：`Method` 落地与 `Claim-Evidence` 实证核验

`logic_ast` 聚焦 `Abstract / Introduction / Related Work` 的句子级论证链，但实证排查表明，部分 AI 拼接稿件会在引言层维持流畅闭环，却把空洞承诺或实证脱节藏在正文中后段。为此，模块化底座进一步接入共享全篇分节器 `section_partitioner.py` 与两个独立纵深核验模块，连同既有的 `ndld`、`probe`、`citation`、`logic_ast`，在 `MODULE_REGISTRY` 中共注册 6 个内置模块。

### 7.1 排除式全篇分节器（`section_partitioner.py`）

`partition_paper_sections()` 复用 `logic_ast/slicer.py` 的双栏抽取、水印剥离与参考文献截断逻辑，按“关键词匹配 + 排除式边界”将全文划分为 6 个规范槽位：`abstract`、`introduction`、`related_work`、`method`、`experiments`、`conclusion`，并在返回结构中记录 `headings_detected` 与 `fallback_partition` 标记，供下游跨节核验模块统一消费。

### 7.2 Method 承诺落地、公式前提与命题包装核查（`method_grounding`）

* **数据契约**：切片基线 **`method-slice-v0.3`**、校验引擎 **`0.3.0`**（向下兼容 `v0.1/v0.2`），由 `extractor.py` 配对抽出 `Introduction` 核心承诺、`Method` 正文、定理/假设陈述块（`theorem_blocks`）、核心公式/多步展开链窗口（`formula_chains`）及实验设置片段（`experiments_setup_text`），交由只读子代理 [`agents/method-grounding-auditor.md`](../agents/method-grounding-auditor.md) 执行四维核查。
* **四态判定与白名单护栏**：组件落地支持 `grounded` / `handwaved` / `missing` / `contradicted`；内置 `COMMON_MATH_SYMBOLS` 常见数理符号白名单，避免把常规变量误报为未定义符号；严格区分常规理论光滑假设与关键实体缺失。
* **Finding 类型与加权评级**：`verifier.py` 产出 **`PROMISE_MISSING`**（HIGH, 3）、**`PROMISE_CONTRADICTED`**（HIGH, 3）、**`PROMISE_HANDWAVED`**（MEDIUM, 2）、**`UNDEFINED_METHOD_SYMBOL`**（MEDIUM, 2）、**`UNANCHORED_THEOREM_JARGON`**（MEDIUM, 2）、**`ASSUMPTION_EXP_MISMATCH`**（MEDIUM/HIGH, 2/3）及 **`TRIVIAL_PROPOSITION_PACKAGING`**（4 类：`legitimacy_tautology` / `degenerate_special_case` / `circular_identity` / `textbook_restatement`；**单条仅记 `MEDIUM` 防误杀人类工程论文，≥2 条升格 `HIGH`**）。当 `high_count >= 2` 或 `weighted_defect_score >= 8` 时判为 `ALERT`；当 `high_count >= 1` 或 `weighted_defect_score >= 3` 时判为 `WARN`；否则判为 `OK`。
* **独立 CLI**：

```bash
python3 scripts/modules/method_grounding/cli.py extract <pdf> --out /tmp/method_slice.json
python3 scripts/modules/method_grounding/cli.py verify /tmp/method_audit.json --slice /tmp/method_slice.json --md
```

### 7.3 主张-实验实证闭环核验（`claim_evidence`）

* **数据契约**：切片基线 `claim-slice-v0.1`、校验引擎 `0.1.0`，由 `extractor.py` 抽出 `Abstract / Introduction` 的可证伪断言（性能提升、消融收益、复杂度宣称等）并与 `Experiments` 章节段落配对，交由只读子代理 [`agents/claim-evidence-auditor.md`](../agents/claim-evidence-auditor.md) 逐条核对实验支撑。
* **五态判定与表格噪声豁免**：支持 `supported`（有明确实验结果支撑）、`overclaimed`（结论超出实验范围或夸大提升幅度）、`unsupported`（正文中找不到对应实验或消融）、`contradicted`（声明与实验表/数值明显矛盾）与 `table_noisy_skip`（PDF 双栏抽取导致表格文本碎裂无法对齐时显式跳过，防止伪阳性误报）。
* **Finding 类型与加权评级**：`verifier.py` 产出 3 类发现：`CLAIM_CONTRADICTED`（HIGH, 权重 3）、`CLAIM_OVERCLAIMED`（MEDIUM, 权重 2）、`CLAIM_UNSUPPORTED`（MEDIUM, 权重 2）。当 `high_count >= 1` 或 `weighted_defect_score >= 6` 时判为 `ALERT`；当 `weighted_defect_score >= 2` 时判为 `WARN`；否则判为 `OK`。
* **独立 CLI**：

```bash
python3 scripts/modules/claim_evidence/cli.py extract <pdf> --out /tmp/claim_slice.json
python3 scripts/modules/claim_evidence/cli.py verify /tmp/claim_audit.json --slice /tmp/claim_slice.json --md
```

## 8. 已知能力边界与后续演进方向

1. **表格版面解析边界**：`logic_ast`、`method_grounding` 与 `claim_evidence` 已覆盖从引言微逻辑、方法实现到实验实证的主体链条，默认 `local` 后端以零外网依赖优先运行并由 `table_noisy_skip` 与 `.txt` 双栏穿插保护兜底防误杀；当面对多栏嵌套复杂实验表或公式密集 PDF 时，可在提取子命令追加 `--pdf-backend mineru`（或 `auto`，未配 Token 遇到 >20 页附附录长文时会自动裁剪至 `References` 页后走轻量接口），并可通过 `scan.py --logic-json/--method-json/--claim-json` 一键合流进主报告；极端关键表格仍建议配合主报告视觉核验或 `STAT_INCONSISTENCY` 共同复核。
2. **伪装型 AI 稿件的协同识别**：部分高级大模型端到端生成的论文在表面论证与结构组织上具备较高完备度，三类结构性深度模块可能均判定 `OK`，此时仍由 `NDLD v0.6` 与参考文献核验模块负责识别其行文套路或引用真伪。
3. **平滑扩展能力**：依托 `BaseModule` 与 `MODULE_REGISTRY` 的注册机制，后续仍可复用 `DocumentContext` 与 `ModuleResult` 接入图表图文一致等专精诊断模块，而无需改动现有核心模块与主评分基准。
