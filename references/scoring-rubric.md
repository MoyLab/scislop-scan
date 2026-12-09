# SciSlop Scan 百分制评分准则（Scoring Rubric）

本量表用于将 `slop-probe.py` 与 `citation-audit.py` 采集的客观指标映射为 **0–100 分科研健康度评分（SciSlop Health Score）** 与 **A–F 风险等级**，帮助导师与作者一眼定位问题所在与扣分依据，而非提供黑盒 AI 概率。

> 重要原则：评分仅衡量“可观测的工程、结构、统计、措辞与文献合规线索”；**绝对不可将低分直接等同于学术不端**。纯理论文章、扫描版 PDF、会议防 AI 平台水印等情况均设有明确豁免与四查校准项。

---

## 一、总分与等级映射

| 等级（Grade） | 分数区间 | 默认风险档位 | 含义与建议动作 |
| :--- | :--- | :--- | :--- |
| **A** | **90 – 100** | `CLEAR` | 各项可观测指标健康，图件、统计与引文均无明显异常，正常放行。 |
| **B** | **75 – 89** | `CLEAR` / `MINOR NOTES` | 整体稳健，存在少量可解释的轻微波动（如个别引文年份偏差或部分章节互引偏稀），建议作者自检即可。 |
| **C** | **60 – 74** | `WATCH` | 存在多项结构或实证待核查疑点，建议按清单定向抽查原始数据、作图脚本与关键引文。 |
| **D** | **40 – 59** | `ALERT` | 多个独立维度共振异常，强烈建议导师约谈核对实验日志、代码仓库与逐条引用来源。 |
| **F** | **0 – 39** | `CRITICAL ALERT` | 出现严重硬红旗或全维缺失，强烈建议暂停投稿并逐项核验。 |

### 覆盖率地板与不可评分处理（防止空输入拿高分）

- **`UNREADABLE`（PDF 解析失败 / 0 字节 / 损坏文件）**：前置安全门禁置 `ALERT`，五大评分维度与总分统一记为 **`N/A`**（不参与任何“从满分往下扣”的虚假打分），并生成 `[文件解析]` 高危提醒。
- **`INSUFFICIENT_TEXT` / 单维 `N/A` 地板**：正常解析但提取字数低于 **300 词** 或关键分母全为空时（如纯图扫描件/封面页/缺失结构指标），缺失相应信号维度记为 **`N/A`**；若全部维度均无有效信号，总分记为 **`N/A (INSUFFICIENT_TEXT · WATCH)`**，绝不因“无负面信号”给出高分。

---

## 二、前置安全门禁（Security Gate）+ 五大评分维度（满分 100 分）

### 前置门禁：文档安全门禁（Security Gate · 不计入 100 分，发现即严重报警）

评估指标：`prompt_injection`（`has_alert`、`injection_phrases`、`white_text`、`tiny_text`、`offpage_text`、`zero_width_chars`、`invisible_render_or_ocg`、`metadata_injection`）

- **`PASS`**：未检出隐藏文字、微字号、零宽隐写、非 OCR 不可见渲染图层或 PDF 元数据注入指令。
- **`ALERT`（`SECURITY_GATE_ALERT`）**：只要 `prompt_injection.has_alert == true`（命中任一隐藏文本/提示词注入向量），**立即在总分前亮红灯并强制将整篇风险档位设为 `ALERT`**，不再给任何“安全基础分”（避免空壳/问题论文凭“无隐藏注入”白白多拿 10 分）。
  - **平台水印说明**：若排查确认为学术会议或审稿系统统一插入的防 AI 平台水印（例如带投稿系统声明与固定 Canary 词的官方提示），应标注“**系统平台水印（已豁免作者责任）**”，但安全门禁仍需如实提示发现位置供导师确认。

---

### 1. 语言自然度与原创措辞（25 分）

评估指标：`tortured_phrases`（`count`、`hits`）、`prose_slop`（LLM 润色热词、`participle_tail`、否定对偶 `neg_parallelism`、句中冒号/分号拼接、连字符堆叠）、`stopword_ratio`、`long_word_ratio`、`first_person_per_1k`

- **25 分**：零命中 PPS 机器改写词库且未触发任何现代 LLM 润色腔超标信号，功能词与长词分布正常（`stopword_ratio >= 0.27`）。
- **19–22 分（`PASS`）**：零 PPS 机器改写词，仅触发 1 项轻微风格/压缩提示（如单一 `stopword < 0.27` 扣 3 分，或单一润色腔信号）。
- **10–18 分（`WATCH`）**：未涉及实验造假，但触发 `>= 3` 项现代 LLM 润色腔超标信号（触发 `PROSE_SLOP_WARNING`，各项累计最高扣 15 分：热词 -5、逗号分词结果尾 -4、否定对偶 -3、冒号/分号拼接 -2、连字符定语堆叠 -4），或停用词与第一人称严重过低（-6 分），提示正文经明显 AI 润色/改写，建议逐句去 AI 味精修。
- **5–10 分（`ALERT`）**：命中 `1–2` 条高置信 PPS 机器改写短语（例如把 *random forest* 改写为 *arbitrary timberland*，扣 15 分），强烈提示使用了同义词洗稿工具。
- **0–3 分（`ALERT`）**：命中 `>= 3` 条 PPS 机器改写短语（扣 22 分）或多项严重润色腔叠加。

> **双轨拆解说明**：为避免将“**研究扎实但正文 AI 润色腔重**”与“**实验造假/空壳水文**”混为一谈，报告同步列出**实证与真实性轨（实验 20 + 统计 20 + 文献 20 = 60 分，离线 40 分）**与**行文与原创轨（语言 25 + 结构 15 = 40 分）**双轨健康度百分比。

### 2. 实验与图件完备度（20 分）

评估指标：`distinct_figures`、`bitmap_count`、`qualitative_mentions`、`plus_minus_count`、`seeds_mentions`、`errors`

- **实证论文（`empirical` / `auto`）**：
  - **20 分**：`distinct_figures >= 3`、`bitmap_count >= 1`，且若声称多随机种子/方差实验则包含相应误差条/方差报告（`±` > 0 或显式报告偏差）。
  - **14–16 分**：图件齐全但缺少部分实验误差/多次运行方差（声称 seeds 却零 `±`），或图件较少（1–2 张图）且缺乏定性可视化关键词。
  - **6–10 分**：有实证实验声称却零位图（`bitmap_count == 0`），或同时命中多项图件与方差缺失（例如无 `±` 且 `figures <= 2`）。
  - **0–4 分**：实证论文既无位图又极少图表（`figures <= 1`）且声称多轮随机实验却全篇零方差。
- **理论 / 综述论文（`theory` / `survey`）豁免**：
  - 理论或综述论文不强制要求实验位图与定性可视化；若文档提取完整且无工程损坏，默认计 **18–20 分**（免除 `empirical_no_bitmaps` 与 `low_figures` 扣分）。

### 3. 统计与数值自洽性（20 分）

评估指标：`stat_consistency`（`checked`、`consistent`、`inconsistent`、`inconsistencies`）、`plus_minus_count`、`abstract_num_count`

- **20 分**：存在标准检验统计量报告且全部复算自洽（`checked >= 1` 且 `inconsistent == 0`）——构成真实研究强正向反证；或无需统计检验的方法论文数值格式无明显异常（无矛盾）。
- **16–18 分**：全文未提取到 `t/F/chi2/r` 等标准参数检验表达式（`checked == 0`，如大量机器学习精度表仅报均值±标准差），属正常覆盖盲区，轻微扣分以提示“未经历统计检验自洽校验”；若摘要数字密集且正文缺乏不确定度记 14 分；若正文声称多次随机种子运行却全篇零 `±` 方差，再扣 6 分（记 11 分）。
- **6–10 分**：命中 1 处统计量与 $p$ 值/效应量或 GRIM 粒度矛盾（`inconsistent == 1`），需回原文核实是否为截断舍入或双向检验差异。
- **0–4 分**：命中 `>= 2` 处数学统计矛盾（`inconsistent >= 2`）。

### 4. 文献真实性与规范性（20 分）

评估指标：`citation-audit.py` 输出（`VERIFIED`、`YEAR_MISMATCH`、`LOW_CONFIDENCE`、`UNVERIFIED`、`RETRACTED`）、`ref_count_est`

- **20 分**：总引用量充足（非短文 `>= 20`），核验抽样无撤稿、无未证实或年份错配条目（或 `UNVERIFIED == 0` 且 `RETRACTED == 0`）。
- **15–18 分**：存在个别（1–2 条）年份偏差（`YEAR_MISMATCH`，常见于 arXiv 与正式刊出年混用）或 `LOW_CONFIDENCE`，或总体引用偏少（`15–19` 条）。
- **8–14 分**：存在 1–2 条真实学术文献 `UNVERIFIED`，或常规篇幅下参考文献总量极低（`< 12` 条扣 8 分，`12–14` 条扣 5 分）。
- **0–6 分**：命中任意已撤稿文献（`RETRACTED >= 1`），或大量未证实引用（`UNVERIFIED >= 3` 且占有效学术文献比高）。
- **离线跳过模式（`--no-cite`）**：本维标记为 **`N/A`**，由其余 4 维（满分 80 分）线性折算为 100 分（报告必须明示“不含联网文献核验”）。

### 5. 结构连贯与非冗余性（15 分）

评估指标：`scislop_struct`（`macro_redundancy`、`endophoric_ref_per_1k`、`orphan_section_ratio`、`citation_isolation_ratio`）

- **15 分**：跨节 4-gram 复读率低（`macro_redundancy < 0.28`）、内指互引充分（`endophoric_ref_per_1k >= 1.5`）、无大面积孤岛章节（`orphan_section_ratio <= 0.50`）且孤立引文比例正常（`citation_isolation_ratio <= 0.70`）。
- **10–13 分**：存在 1 项轻微结构特征（如 `macro_redundancy` 处于 `0.28–0.34`、`endophoric_ref_per_1k < 1.5` 或轻微块状引用堆砌 `> 0.70`）。
- **4–9 分**：出现明显跨节空转复读（`macro_redundancy >= 0.35`）或多项结构孤立信号并发。
- **0–3 分**：严重结构空转（`macro_redundancy >= 0.45`）且伴随高度无锚定章节与引文堆砌。

---

## 三、Red Flags 硬熔断规则

无论总分处于哪个区间，只要触发以下任一硬红旗，报告顶部**必须高亮展示 `Red Flags`**，且自动将风险档位至少提升至 `WATCH`（安全门禁命中、多条或严重项直接 `ALERT`）：

1. **`SECURITY_GATE_ALERT`**：文档内检测到未确认豁免的隐藏注入指令、白字/微字、隐形文字、零宽字符隐写或元数据元指令（前置安全门禁直接触发，不参与得分加权）；
2. **`TORTURED_PHRASES`**：命中 paper-mill 高置信机器同义词改写短语（`>= 1` 条）；
3. **`STAT_INCONSISTENCY`**：报告的 $t/F/\chi^2/r/d_z$ 检验或 GRIM 均值粒度数学自相矛盾；
4. **`RETRACTED_CITATION`**：参考文献列表中包含 OpenAlex 标记已被撤稿（`is_retracted=true`）的论文；
5. **`MISSING_EMPIRICAL_ASSETS`**：声明为实证方法研究却同时出现“零位图 + 极少图表 + 声明 seeds 却零方差”；
6. **`MULTI_LAYER_SLOP_RESONANCE`**：同时命中 4 项及以上非注入类底层 slop 旗标（例如图件缺失 + 多种子零方差矛盾 + 低引用或极端停用词压缩共振）；
7. **软提醒 `PROSE_SLOP_WARNING`（不升级造假级 `ALERT`）**：`prose_slop` 命中 `>= 3` 项现代 LLM 润色腔信号时将风险档位设为 `WATCH`，提醒用户进行行文去 AI 味精修。
