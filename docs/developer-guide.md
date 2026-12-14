# SciSlop Scan 开发者指南与指标原理手册（Developer Guide）

欢迎参与改进 `scislop-scan`！这份文档面向希望**理解底层指标含义、复现评测基准或扩展新特征**的开发者与研究者，重点解答三个问题：

1. 工具的整体架构与设计边界是什么？
2. 报告里诸如 `body_part_tail_k`、`tech_aside_k`、`jump`、`prose_colon_k` 这些指标到底在测什么写作现象、为什么这样算、哪些情况容易误伤？
3. 概率引擎 `NDLD v0.6` 是如何工作的，怎样在不破坏跨会议泛化力的前提下迭代新特征？

---

## 1. 架构总览与设计哲学

很多 AI 检测器只输出一个黑盒的 `"AI 率 83%"`——既说不清哪几句话有问题，也分不清“实验扎实但找 GPT 润过语法”与“整篇实验与文献都是编造的”。`scislop-scan` 的出发点恰恰相反：**把黑盒拆成可定位、可核验的工程探针，并将实证真实性与行文自然度彻底解耦。**

```mermaid
flowchart LR
    PDF["学术论文 PDF"] --> Probe["scripts/slop-probe.py<br/>版面/字体/图像/统计/注入探测"]
    PDF --> Cite["scripts/citation-audit.py<br/>OpenAlex + Crossref + arXiv 核验"]
    Probe --> NDLD["scripts/ndld.py + ndld_model_v06.json<br/>NDLD v0.6 叙事逻辑与写作规范引擎"]
    Probe --> Scan["scripts/scan.py<br/>前置安全门禁 + 双轨 100 分制评分"]
    Cite --> Scan
    NDLD --> Scan
    Scan --> Report["Markdown 诊断报告 + 逐条核对清单"]
```

### 三条不可动摇的设计红线

1. **实证轨（60 分）与行文轨（40 分）严格分离**：哪怕论文拿了 20 分级的文风提醒（如大量 GPT 润色腔），只要实验图件完整、统计式数学自洽、参考文献真实可查，实证轨照样高分；报告只会提示“行文待精修”，绝不由此推导学术造假。
2. **安全门禁（Security Gate）不参与平均分**：隐藏白字、2pt 微字提示词、非 OCR 隐形图层一旦命中，立刻触发 `SECURITY_GATE_ALERT`，不给问题稿白拿基础安全分。
3. **不把闭源商业检测器当作 Ground Truth**：在迭代 `NDLD` 模型时，训练集仅采用“时间线/人工确认的 ChatGPT 之前纯人类论文”以及“已知端到端 AI 生成器或审稿人显式指控论文”，**严禁把黑盒商用检测器判低的现代论文直接喂进训练集**，避免模型退化成对第三方 API 的知识蒸馏。

---

## 2. NDLD v0.6 叙事与文风指标详解

**NDLD（Narrative Discourse & Logical-Chain Detector）** 运行在参考文献剥离后的主体正文与叙事区（`Abstract + Introduction + Related Work`）上。在经过 1,284 篇跨会议 CS 论文（Benchmark v4）的“年代漂移体检”后，NDLD v0.6 将全部语言特征划分为四组：**风险信号**、**人类保护反证**、**悬空指代安全网**、**零扣分写作规范自查**。

### 2.1 风险信号特征（进入 Bounded-LLR 主模型，共 7 维）

| 特征标识 | 人类 P50 / P90 | 它在测什么写作问题？（为什么 AI 容易触发？） | 计算口径与防误杀细节 |
| :--- | :---: | :--- | :--- |
| **`prose_colon_k`**<br>散文句中冒号揭示 | `1.103 / 2.218`<br>*(/1k 词)* | **典型 AI “总—分”长句腔**。大模型极喜欢先写半句抽象铺垫，再用冒号甩出一串概括（例如 *“This architecture addresses three fundamental limitations: scalability, latency, and …”*）。 | 先按纯正文匹配句中冒号（前 `≥4` 词且后 `≥3` 词），**显式剔除了软件工程/安全论文高频的 `Risk 1:`、`RQ1:`、`Step 2:`、`Fig. 1:`、`https:` 等编号短标题**，避免工程论文躺枪。 |
| **`jump`**<br>叙事语义断层率 | `0.450 / 0.571`<br>*(比例)* | **段落“句句在说理、其实上下不接”的断层感**。AI 扩写或拼接段落时，相邻两句往往切换实体且不用显式逻辑连接词（如 *however / therefore*）或回指词（如 *this / these*）。 | 在叙事区逐对计算相邻句的去停用词实词 Jaccard 相似度；若 Jaccard `< 0.06` 且后句句首既无连接词也无回指词，计为一次语义断层（占总句对比例）。在野生 ICLR 退稿 AI 上极具判别力。 |
| **`rule_of_three_k`**<br>三连并列修辞密度 | `0.230 / 1.042`<br>*(/1k 词)* | **高频对称“三元组”排比癖**。LLM 追求工整节奏时喜欢反复堆叠 `A, B, and C`（如 *“efficiency, scalability, and robustness”*），跨审稿人与自动化生成框架都非常突出。 | 匹配连续三个短名词/形容词短语以 `, ... , and ...` 组成的对称三元结构并按正文千词归一化；通过 Bayes 单维截断防止综述/合规枚举类文章误报。 |
| **`body_part_tail_k`**<br>逗号分词结果尾 | `0.325 / 1.125`<br>*(/1k 词)* | **典型英文“翻译/润色腔”尾缀**。LLM 非常偏爱在主句末尾加逗号并用现在分词总结意义（如 *“, highlighting the importance of …” / “, ensuring seamless integration …” / “, paving the way for …”*）。 | 统计正文中 `, making / , ensuring / , highlighting / , demonstrating / , limiting / , undermining / , yielding ...` 等结果状语出现频次（/1k 词）。因现代规范论文也有上升趋势，v0.6 将其正向证据上限从 `1.40` 收敛至 `1.05`。 |
| **`body_neg_par_k`**<br>否定对偶模板 | `0.423 / 1.154`<br>*(/1k 词)* | **“不是 A 而是 B / 不仅 A 而且 B”的机械对偶修辞**。AI 写动机与贡献对比时常成堆使用 *not only … but …*、*rather than …*、*instead of …* 来拉长句式张力。 | 统计正文 `not only...but / not merely...but / rather than / instead of / neither...nor` 的千词频次。在跨年代人类论文中几乎零漂移（中位数稳定在 `0.41–0.43`）。 |
| **`claude_style_strict_k`**<br>去噪高特异 LLM 润色词 | `0.000 / 0.235`<br>*(/1k 词)* | **v0.6 重点改进**：旧版词表混入了 `comprehensive / systematically / paradigm / notably / leverage` 等现代人类作者也常用的学术词汇，导致现代顶会录用论文误报偏高。去噪后仅保留现代人类极少用、而 LLM 极高频的词。 | 匹配正文 `operationalize / upshot / bridge the gap / interplay / nuanced / multifaceted / holistic / foster / underscore / bolster / seamless / intricate / pivotal / compelling / realm / myriad / elucidate / delineate / substantiate / delve / tapestry / cornerstone / indispensable / meticulously / paramount`（/1k 词）。 |
| **`ta`**<br>模板开篇占比 | `0.037 / 0.087`<br>*(比例)* | **Related Work“报菜名式”流水账开篇**。AI 写综述经常连续七八句都是 *“In 2022, Smith et al. proposed … / SystemX introduces …”*，缺乏技术演进对比与动机归类。 | 将叙事区每句话的句首分类为 8 种语法槽位，计算 `TIME_AUTHOR_WORK` 与 `SYSTEM_VERB` 两种机械开篇所占比例。 |

> **向后兼容保留特征（不直接入 v0.6 主模型，仍随 JSON 返回供分析与兼容旧测试）**：
> - `adj_jaccard_low_ratio`：相邻句实词 Jaccard `< 0.08` 比例。v0.6 实验发现它与 `jump` 高度共线且在现代论文上存在显著年代漂移，因此主模型保留更纯净的 `jump` 替代之。
> - `claude_style_k` / `body_buzz_k` / `empty_promo_k` / `inv_ent` / `sent_len_uniformity`：继续提取并供报告辅助展示。

---

### 2.2 人类保护反证特征（v0.6 核心抗误杀机制，共 3 维）

为什么要引入“反向保护指标”？我们在 150 篇现代顶会（ICML / ICLR / COLM / EMNLP / TMLR）录用论文与人工退稿样本上做体检时发现：仅靠惩罚风险词表，容易把文风偏规范的现代人类作者误拉进预警区；而真正的人类一线研究者往往自然带有以下三种**零时代漂移、但在 AI 论文（尤其是审稿人实锤指控稿）中大幅坍缩**的习惯：

| 特征标识 | 人类 P50 / P90 | 写作学直觉（为什么能区分人类与 AI？） | 在模型中的保护作用 |
| :--- | :---: | :--- | :--- |
| **`tech_aside_k`**<br>技术括号旁注密度 | `0.754 / 2.632`<br>*(/1k 词)* | 人类学者写实验或公式推导时，习惯随时在括号里补注精确锚点或边界条件，例如 `(e.g., ...)`, `(i.e., ...)`, `(cf. ...)`, `(see Sec. 3 / Fig. 2)`, `(where x > 0)`, `(denoted by ...)`。**AI 生成草稿极少主动插入跨节细节旁注**（审计中在显式 AI 组中位数直接跌到 `0.000`）。 | 采用非对称 LLR 截断 `[-1.5, +0.5]`：当论文技术旁注充足时提供强负向（安全侧）证据，大幅抵消偶然偏高的修辞分；且**不会混入异常驱动列表 `top_drivers`**。 |
| **`sent_len_iqr`**<br>叙事区句长四分位距 | `15.0 / 20.0`<br>*(词)* | 人类叙事经常在精炼短断言与包含多个定语从句的长机制解释之间大幅切换，句长四分位距（$Q_{75} - Q_{25}$）较宽；AI 生成文本则倾向维持中等匀速句长。 | 非对称截断 `[-1.2, +0.6]`：句长长短错落变化丰富的手稿获得负向保护分。 |
| **`first_person_k`**<br>研究主体第一人称密度 | `17.857 / 26.089`<br>*(/1k 词)* | 真实研究作者通常持续用 `we / our / ours` 承担实验设计与取舍责任（例如 *“we ablate… / our allocator avoids…”*）；而审稿人实锤的 AI 论文常大量使用无人称被动铺陈（中位数仅 `4.85/1k`）。 | 非对称截断 `[-1.5, +0.5]`：主体责任感强的真实第一人称行文压低误报风险。 |

---

### 2.3 Regime 3 无监督悬空指代安全网（`ungrounded_draft`）

部分早期学生初稿或“去热词”提示词生成的草稿几乎不触发高频润色词，但存在严重的可读性硬伤——**指代悬空与概念未经定义直接当已知物使用**。NDLD 专门为此保留了一道基于人类 `train_neg` `P90` 的零底噪单侧通道 $p_3$：

- **`vague`（悬空裸指代与空壳名词，人类 `P90 = 2.29/1k`）**：捕获句首毫无修饰的裸指代动词句（`This shows… / These demonstrate…`）以及抽象空壳指代名词（`these challenges / such issues / relevant actions / these elements`）。
- **`undef`（未定义定冠词概念，人类 `P90 = 0.60/1k`）**：在摘要与引言前半段扫描首次出现的 `the proposed / complete / existing / underlying / resulting + 名词短语`，向前回溯两句检查该核心名词词根是否已介绍；未介绍即记为一次未接地引用。
- 只有当 `vague`、`undef`、`ta` 联合超标并越过训练集全量人类最大值（$Z_{3,\max}^{\text{neg}} = 1.6833$）时，$p_3$ 才从 `0.0` 平滑抬起，保证对严谨人类稿件零干扰。

---

### 2.4 写作规范自查（Writing Hygiene · 严格零扣分）

- **`acronym_hygiene.redefined_in_body`**：在严格剥离 References、Abstract、表头与框图文字后，使用 Schwartz-Hearst 算法反向对齐正文中的 `Full Name (ACR)` 定义。同一缩略词在纯正文反复出现 `Full Name (ACR)` **≥ 3 次**触发轻提示，**≥ 4 次**标为强提示（疑似不同章节独立拼装或由大模型逐段生成，未做全局缩写统一）。
- **`metadiscourse_fillers`**：统计诸如 `The rest of the paper is organized as follows / Section 3.1 answers the first question / We refer to this parser as` 等冗余导读口水句密度（`/1k` 词）。

---

## 3. 其余四大评估维度指标速查

下面速览除 NDLD 之外、共同组成 `scan.py` 五维 100 分制与前置安全门禁的底层探针指标：

| 所属板块 | 核心指标键 | 含义与判定边界 |
| :--- | :--- | :--- |
| **Security Gate**<br>前置安全门禁 (0 分，不计权重) | `white_text`, `tiny_text`, `offpage_text`, `zero_width_chars`, `invisible_render_or_ocg`, `metadata_injection`, `injection_phrases` | 扫描 PDF 隐藏文字、极小浅色字（已豁免纯黑缩略图微字）、页边外坐标、零宽隐写字符、局部隐形渲染（已豁免整页扫描 OCR 层）及 PDF Info/XMP 指令注入；触发即置 `SECURITY_GATE_ALERT`。 |
| **语言与自然度 (25 分)** | `tortured_phrases` (`tortured`)<br>`prose_slop` (`ai_w`, `part`, `neg`, `hyph`)<br>`stopword_ratio` (`stop`) | 75 条 PPS 机器同义词改写词库（出现即高危提醒）；连字符前置定语堆叠与虚词占比（常规人类 `0.32–0.44`，过度压缩常 `< 0.28`）；NDLD 扣分与 `prose_slop` 取最大而非盲目叠加，且总语言 slop 扣分封顶 15 分。 |
| **实验与图件 (20 分)** | `distinct_figures` (`figs`), `bitmap_count` (`bitmaps`), `qualitative_mentions` (`qual`), `plus_minus_count` (`±`), `seeds_mentions` (`seeds`) | 检查是否缺乏实验图表支撑，以及“口头声称多种子/消融实验却全文零 `±` 方差”。纯理论与综述（`--paper-type theory/survey`）自动豁免 `bitmaps=0` 与 `qual=0`。 |
| **统计与数值自洽 (20 分)** | `stat_consistency` (`stat`, `incon`), `abstract_num_count` (`abs_nums`) | 自动抓取并重算论文中的 $t$、$F$、$\chi^2$、$r$、$d_z$ 检验式及受限整数样本 GRIM 均值，发现数学矛盾即触发红旗。 |
| **文献真实性 (20 分)** | `VERIFIED`, `YEAR_MISMATCH` (`YM`), `UNVERIFIED` (`UNV`), `RETRACTED` (`RET`), `NON_PAPER_REF` (`NON`), `LOOKUP_FAILED` (`LF`) | 并发查 OpenAlex / Crossref / arXiv；GitHub 仓库/开源许可证/标准文档等自动归入 `NON_PAPER_REF` 不扣分；接口限流归入 `LOOKUP_FAILED` 不按假引用扣分。 |
| **结构连贯性 (15 分)** | `macro_redundancy` (`redund`), `endophoric_ref_per_1k` (`endo`), `orphan_section_ratio` (`orphan`), `citation_isolation_ratio` (`cite_iso`) | 跨大节 4-gram 复读率（`>= 0.35` 告警）、内指互引（`Section/Figure/Table`）密度、未被引用的孤岛章节比、句尾孤立堆砌引用占比。 |

---

## 4. Bounded-LLR Bayes 概率引擎是怎么算分的？

如果你打算自己扩展特征，建议先理解 `scripts/ndld.py` 里几十行核心概率融合代码背后的三个工程巧思：

1. **分组均衡加权 KDE（防单一来源垄断）**：
   不同 AI 科研框架与野生投稿人数差距很大（例如 `FARS`/`A4S` 样本远多于 `AI-Scientist` 和 `ICLR 2027 Explicit AI`）。训练时我们对每个正样本来源组均等赋权，保证小众但更接近真实投稿风格的来源拥有同等话语权，再用 Gaussian KDE 分别估计人类分布 $p(x_j \mid H)$ 与 AI 分布 $p(x_j \mid A)$。
2. **非对称 Bounded-LLR（防 Outlier 绑架 + 防年代漂移）**：
   直接相加未截断的对数似然比 $\log\frac{p(x_j \mid A)}{p(x_j \mid H)}$ 是导致误报的罪魁祸首——只要某个专业领域在某个维度自然偏高，一维就能把整篇论文直接炸上 0.99。NDLD v0.6 对每个特征强制设截断区间 $[\tau_j^-, \tau_j^+]$：
   - **风险特征**限制正向过冲（如 `body_part_tail_k` 上界 `+1.05`，`prose_colon_k` 上界 `+1.15`）；
   - **保护特征**（`tech_aside_k`、`sent_len_iqr`、`first_person_k`）允许强负向抵消（下界 `-1.5` 或 `-1.2`），但严格限制反向推高风险（上界仅 `+0.5` 或 `+0.6`）。
3. **双向斜率拉伸（$\alpha = 0.48$）与分位数校准**：
   计算主后验 $p_{\text{bayes}} = \sigma\!\left(\alpha \sum_{j=1}^{10} \tilde{\ell}_j(x_j)\right)$ 后，通过适度拉高 $\alpha = 0.48$，让 $z < 0$ 的人类论文概率向 `0.1–0.2` 下沉、让多维共振的 $z > 0$ 问题稿向 `0.7+` 拉升；最后通过 $P_{\text{NDLD}} = 1 - (1 - p_{\text{bayes}})(1 - p_3)$ 融合安全网，并仅依据训练集人类负样本分位数锁定 `REVIEW (P97 = 0.2921)` 与 `HIGH (0.7000)` 门槛。

---

## 5. 二次开发与持续迭代指南

### 5.1 仓库核心代码地图

```text
scislop-scan/
├── scripts/
│   ├── scan.py                  # 主入口：调度 probe + cite + 评分 + 跨稿对比 + Markdown/JSON 渲染
│   ├── slop-probe.py            # PDF 版面/字体/图像/统计/SciSlop/安全门禁抽取器（调用 ndld.py）
│   ├── ndld.py                  # NDLD v0.6 特征提取、Bounded-LLR 推理、Writing Hygiene
│   ├── ndld_model_v06.json      # 固化的训练参数（带宽、KDE 样本点、feature_bounds、阈值、human_ref）
│   ├── citation-audit.py        # 参考文献 OpenAlex / Crossref / arXiv 核验器
│   └── tortured_phrases.json    # PPS 机器改写短语库
├── references/                  # 评分量表、防误杀准则、报告模板
├── docs/
│   ├── developer-guide.md       # 本文档：架构与全部指标原理说明
│   ├── benchmark-and-methodology.md  # Benchmark v4、交叉验证与 Pangram 横向评测
│   ├── benchmark_v4_public_manifest.csv  # 1,212 篇公开评测论文溯源清单
│   └── guide-and-faq.md         # CLI 进阶配置、Key 池、get-paper 联动与 FAQ
└── tests/                       # 29 项纯标准库回归单元测试
```

### 5.2 如何正确地新增或修改一个写作特征？

如果你想为 `NDLD` 贡献一个新的可解释特征，强烈建议遵循以下四步工作流，避免陷入“在旧数据集刷高分、放到现代论文上误报爆炸”的陷阱：

1. **先过两道单特征体检**：
   - **格式一致性检验**：对比同一批论文的 PDF 抽取文本 vs 纯文本（Markdown/txt），确认新特征不是在测排版换行差异。
   - **年代漂移体检**：对比 `Pre-2023 Human` 与近年顶会录用论文（`Modern Accept`）的中位数偏移；如果新特征在现代人类录用论文上漂移剧烈，但在审稿人显式指控论文中却没有正向增益，果断剔除或收紧正则词表。
2. **用双层交叉验证检验泛化性**：
   - **5-Fold 分层 CV**：折内严格仅用当前折 80% 训练集重新估计 KDE、带宽和阈值，验证对同 FPR 上限下召回率的净增益；
   - **留一来源 LOSO CV**：把整整一个从未见过的会议（如 CoRL、NeurIPS）或一整个未见过的 AI 生成框架（如 AI-Scientist）留作测试集，检验跨会议外推是否依然稳健。
3. **更新参数并导出脱敏模型**：
   - 重新生成 `scripts/ndld_model_v06.json`（或升级版本号），确保只保留数值数组与人类基准分位数，**切勿将论文原文、本地路径或 API Key 写入仓库**；
   - 若新增模型 JSON 文件名有变更，记得同步放行 `.gitignore` 中的对应规则。
4. **补充单元测试并运行全量回归**：
   ```bash
   python3 -m py_compile scripts/*.py
   python3 -m unittest discover -s tests -v
   ```
   每个新特征或新正则在 `tests/test_ndld.py` 中都应至少有一组正向触发断言与一组“正常人类类似写法不误报”的反向断言。
