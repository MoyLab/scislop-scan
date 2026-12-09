# SciSlop Scan 指标原理与防误杀参考手册

本手册用于解释 `scripts/slop-probe.py` 与 `scripts/citation-audit.py` 输出的各项量化指标，帮助导师、研究者和科研团队正确判读信号，避免误伤正常研究稿件。

---

## 一、核心判读原则：组合指纹 + 四查反误杀

**单一指标异常不等于 AI slop。** 规范写作、纯理论研究、特定排版习惯或第三方编译流程都会触发个别统计阈值。判断一篇稿件是否需要重点跟进核对，必须看**多层独立信号是否共振**，并执行以下“四查”正向反证：

1. **统计自洽性（优先查 `stat_consistency`）**：检验论文中报告的 $t$、$F$、$\chi^2$、$r$ 检验统计量与其附带的 $p$ 值、自由度，以及配对效应量 $d_z = t/\sqrt{n}$、受限小样本均值粒度（GRIM）是否数学一致。虚构结果极难同时让多套检验统计量、自由度和小数精确吻合；若 `checked > 0` 且 `inconsistent == 0`，是非常有力的真实研究正向反证。
2. **负面或非显著结果**：论文是否如实报告了未达到统计显著的设定、个别数据集落后于基线的结果或消融实验中无效模块？“全指标碾压且提升幅面精准落入固定舒适区”才是异常信号。
3. **诚实声明边界**：是否明确承认采集缺失、样本量偏小、方法适用限制或假设前设？
4. **引用与基准真实性**：核验参考文献是否可查、年份与期刊是否一致、有无撤稿论文，以及对比方法是否为该领域公认活跃基线。

---

## 二、预筛输出分级与主要旗标（`quick_flags`）

脚本综合工程、文本、图件、统计与引用信号给出三档提示：

- **`CLEAR`**：未触发硬告警或仅见常见孤立波动（如纯理论文章少图），通常无需进一步核查。
- **`WATCH`**：命中若干可疑特征（如缺少不确定度描述、引文量偏低或孤立结构指标偏高），建议定向翻看对应章节或找学生核对实验日志。
- **`ALERT`**：出现高置信异常或多项信号共振：
  - `hidden_text_or_prompt_injection`：命中隐藏文字、极小字号、页边外文字、零宽字符/Unicode Tag、隐藏 OCG 图层或 PDF 元数据元指令；
  - `tortured_phrases`：命中 paper-mill 常见机器同义词改写词库（75 条高置信词表，经跨领域人类论文验证零误报）；
  - `stat_inconsistency`：报告的检验统计量与 $p$ 值或效应量出现数学矛盾；
  - 多项实证缺失信号组合（例如实证研究声明但零位图 + 极少图表 + 零方差或极低引用量）。

---

## 三、七层检测维度说明与典型误报豁免

### 1. PDF 工程指纹（元数据与字体生态）

- 观察 `Producer`、`Creator`、`CreationDate` 与字体集标签（`font_count`）。
- **常见豁免**：当 `Producer` 为第三方期刊/投稿系统统一转档库（如 `PDFlib+PDI`、`IEEE PDF eXpress`）时，`CreationDate` 反映的是服务器重编时刻而非作者本地编译行为，此时不得据此判定同批多稿“编译时间不可能”。

### 2. 声明与行文模板指纹

- 重点关注固定结构化表头（例如反复千篇一律的“假设注册 -> 验证 -> 证伪”协议表）、高度雷同的复现声明/AI 使用声明模板。
- 注意“去 AI 味提示词”产物：很多 AI 辅助改写文本刻意删掉了长破折号（em-dash）与常见“Notably / delve”高频词，因此**仅看常见 AI 禁用词是不够的**。

### 3. 文本统计、现代 LLM 润色腔（`prose_slop`）与 SciSlop 结构指标（`scislop_struct`）

- `prose_slop`（针对参考文献之前的正文）：
  - `ai_buzzwords_per_1k`：现代 LLM 学术润色热词（如 *crucially / notably / ultimately / delve / underscore / pivotal / foster / leverage / nuanced / pervasive / indispensable* 等），`>= 1.0/1k` 且 `count >= 4` 触发提醒；
  - `participle_tail_per_1k`：句尾逗号分词结果状语（`, making / , yielding / , demonstrating / , indicating / , preventing...`），`>= 1.5/1k` 且 `count >= 6` 触发提醒；
  - `neg_parallelism_per_1k`：否定对偶句式（`not only...but / rather than / instead of / neither...nor`），`>= 1.5/1k` 且 `count >= 5` 触发提醒；
  - `mid_colon_per_1k` / `semicolon_per_1k` / `hyphen_compound_per_1k`：句中冒号解释体、分号拼接与连字符前置定语堆叠密度。
- `stopword_ratio`：英文功能词（虚词）占比。常规人类学术写作多在 `0.32–0.44`；过度浓缩生成的机器文本常低于 `0.28`。
- `first_person_per_1k`：第一人称（`I/we/our`）密度。
- `macro_redundancy`：基于跨一级大节的 4-gram 重复度衡量正文是否反复“换壳复读”同一结论（`>= 0.35` 为结构空转警告；注意如果 PDF 尾部合并了大段重复附录或重述定理，应回到正文章节核实）。
- `endophoric_ref_per_1k`：每千词内指互引密度（如 `Section N` / `Table N` / `Figure N` / `Eq. N`）。过低（`< 1.5/1k`）常对应图表、公式与论证脱节。
- `orphan_section_ratio`：整份稿件中完全没有被前后文互引提到的编号小节比例。
- `citation_isolation_ratio`：孤立引用（如独立成句却未说明机制贡献、或连续多篇堆砌在句尾 `[1-8]` 而不展开区别）占总引用的比例。

### 4. 图件与可视化检查

- `distinct_figures`、`bitmap_count`、`qualitative_mentions`：
  - 实证论文如果既没有位图也没有真实消融曲线/定性样例图，是重点复核线索；
  - **重要豁免**：
    1. **纯理论、数学推导、立场（Position）或政策分析文章**天然无需实验图与位图；
    2. **部分用 PGFPlots / TikZ 纯矢量绘制曲线的真实实验论文**，`bitmap_count` 也可能为 0，必须通过 `pdftoppm` 渲染 PDF 页面目视确认图内是否含有真实坐标轴与实验数据曲线。

### 5. 实验数值与统计自洽检查（`stat_consistency`）

- `plus_minus_count` 与 `seeds_mentions`：正文声称进行了多随机种子（`seeds` / `bootstrap`）重复实验，但全文表格零 `±` 或标准差，属于重点核查线索（排查是否未跑完多轮实验）。
- `stat_consistency`：自动解析标准写法如 `t(24) = 2.45, p = .022`、`F(2, 45) = ...`、`chi2`、`r`、`d_z` 及小样本整数比例均值（GRIM），复算是否存在数学矛盾。若出现 `inconsistent`，务必核实原文是否是四舍五入、多尾检验差异还是直接编造。

### 6. 参考文献核验（`citation-audit.py`）

- 纯 Python 调用 OpenAlex、Crossref 与 arXiv 公开接口逐条验证文献存在性、年份一致与撤稿状态（`is_retracted`）。
- 常见状态解读：
  - `VERIFIED`：标题相似度高且年份吻合；
  - `YEAR_MISMATCH`：年份差距 >= 2 年（常见于把 arXiv 预印本年份与正式刊出年份混用，或记错年份）；
  - `UNVERIFIED`：三大公开库未高置信匹配（需人工核实是否为刚刊出会议论文、教材/技术报告、非英文文献或拼写错误，还是大模型编造的“幽灵引用”）；
  - `RETRACTED`：OpenAlex 标记该 DOI 已被撤稿，需立刻提醒作者/学生核查替换；
  - `NON_PAPER_REF`：GitHub 代码库、开源许可证（Apache/GPL/OpenRAIL 等）、技术标准（W3C/SPDX/CycloneDX）、法院判例或模型 System Card 等非学术文献条目，不纳入假引用扣分。

### 7. 隐藏提示词与蜜罐扫描（`prompt_injection`）

- 同时检测：白字/浅灰隐身文字（`white_text`）、极小字号浅色或边缘区域文字（`tiny_text`，已豁免论文缩放对比图中的正常黑色表格微字）、页边裁剪区外文字（`offpage_text`）、零宽字符/Unicode Tag 隐写（`zero_width_chars`）、PDF 不可见渲染（`3 Tr`，已自动豁免扫描版 OCR 底层文字）与隐藏 OCG 图层（`invisible_render_or_ocg`），以及 PDF Info/XMP 元数据注入（`metadata_injection`）。
- **重要提醒**：部分学术会议/评审平台会在分发的盲审 PDF 页脚自动添加统一浅色文字提示（防 AI 评审蜜罐水印）。检测到 `has_alert` 时应先查看打印片段判断是平台水印还是文档内部夹带，不要直接把平台水印误归咎于学生或论文作者。

---

## 四、同课题组多稿并发比对（Batch Mode）

如果同时检查同一批次提交的多份报告或论文（传入多个 PDF 参数：`slop-probe.py a.pdf b.pdf c.pdf --summary`），脚本会附加 `cross_paper` 摘要：

- `producer_identical`：是否共用完全一致的 PDF 生成器配置；
- `font_subset_overlap_count`：自定义子集字体前缀重合数（来自完全同一编译模板或环境常出现高度重合）；
- `creation_gaps_seconds`：多篇论文编译时间戳间隔（秒）。若多篇毫无关联的作业在短于正常排版编译时间内连续产出，值得核实过程记录。
