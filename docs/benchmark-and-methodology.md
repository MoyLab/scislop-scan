# NDLD v0.5 检测原理与 CS Benchmark v3 评测报告

> 本页说明 `scislop-scan` 中 **NDLD v0.5（Narrative Discourse & Logical-Chain Detector）** 的核心算法原理、**CS Benchmark v3（822 篇 CS 论文，涵盖 6 类不同来源 AI 样本与 4 类零污染人类对照）** 的数据构成规范，以及完整的冻结盲测得分。
>
> - **公开论文溯源清单**：[benchmark_v3_public_manifest.csv](./benchmark_v3_public_manifest.csv)（包含全部 750 条公开来源记录的 ID / 来源数据集 / 原文链接 / 标签依据；不含原始 PDF 文件及本地未公开评审归档）

---

## 1. NDLD v0.5 核心检测原理

传统的词表/连字符规则容易误杀正常润色或受制于单一 AI workflow 的模板癖好；而普通线性分类器（如不截断的 Logistic Regression）在遇到某个领域正常的极端高维特征时（例如软件工程/开源合规论文大量使用三元组枚举），容易被单一维度 Outlier 绑架造成高误报。

**NDLD v0.5** 采用 **8 维格式无偏特征 + Bounded-LLR Bayes（单特征证据封顶的联合贝叶斯后验）+ 无监督悬空指代安全网**：

### 1.1 八维跨源无偏核心特征

通过训练集内部 `PDF` vs 纯文本 `body_txt` 的格式一致性审计（`FormatAUC < 0.78`）及 5 个异构 AI 来源的交叉验证，筛选出 8 维具备跨框架泛化能力且不受双栏/纯文本排版干扰的核心特征：

| 特征键 | 中文含义 | 提取口径与区分依据 |
| :--- | :--- | :--- |
| `prose_colon_k` | 散文句中冒号揭示 | 长从句（≥4 词）后接冒号展开阐释（≥3 词）的密度（/1k 词）；**已与 `Risk 1:`/`RQ1:` 等短编号结构标题解耦**，消除工程类论文排版偏置（`FormatAUC=0.449`，5 源 `Macro-AUC=0.861`） |
| `adj_jaccard_low_ratio` | 相邻句话题断层率 | 叙事段相邻两句实词 Jaccard 重叠 `< 0.08` 的比例（5 源 `Macro-AUC=0.849`） |
| `jump` | 叙事语义断层率 | 相邻句既无实词重叠（`< 0.06`）又无显式连接词/回指词的比例（在 ICLR 2027 野生 AI 上单特征 `AUC=0.932`） |
| `rule_of_three_k` | 三连并列修辞密度 | `A, B, and C` 对称三元组短语密度（/1k 词，5 源 `Macro-AUC=0.838`） |
| `body_part_tail_k` | 逗号分词结果尾 | 正文 `, making / , ensuring / , highlighting ...` 句尾分词结构密度（/1k 词，跨自动化科研框架最稳特征之一） |
| `body_neg_par_k` | 否定对偶模板 | 正文 `not only...but / rather than / instead of` 密度（/1k 词） |
| `claude_style_k` | LLM 学术高频词密度 | 正文 `operationalize / principled / nuanced / interplay / leverage...` 等高频学术词密度（/1k 词） |
| `ta` | 模板开篇占比 | `Time / Author / System-Verb` 机械句首开篇占比 |

> **零扣分辅助自查与人类正向反证**：
> - `Writing Hygiene`（不扣分）：纯正文（严格剥离 References / 图表注 / Abstract 后）同一缩写 `Full Name (ACR)` 反复定义 ≥3 次（轻提示）或 ≥4 次（强提示，人类仅 1.3%、自动化科研框架可达 18.2%）；以及冗余导读元话语口水句密度（`meta_filler/1k`，人类 `P90=0.272`）。
> - `human_protective.tech_aside_k`：句中括号技术限定/举例密度（`(e.g., ...)`, `(i.e., ...)`, `(see Sec./Fig.)`），在人类论文中显著高于 AI（反向 `Macro-AUC=0.753`），报告中提供用于防误杀校准参考。

### 1.2 Bounded-LLR Bayes 联合概率与防过拟合机制

1. **分组均衡加权 KDE**：训练集中 5 个不同 AI 来源按组均等赋权（防止样本数较多的单一代写框架淹没多样化的野生投稿），分别用 Gaussian KDE 估计人类分布 $p(x_j \mid H)$ 与 AI 分布 $p(x_j \mid A)$。
2. **单特征证据封顶（Bounded Log-Likelihood Ratio）**：对每维特征的对数似然比做对称截断：
   $$\tilde{\ell}_j(x_j) = \operatorname{clip}\!\left(\log\frac{p(x_j \mid A)}{p(x_j \mid H)},\; -\tau,\; +\tau\right), \quad \tau = 1.4$$
   任意单个特征即使出现极端 Outlier，最多也只能贡献 $+1.4$ 的对数似然比；只有当多个独立维度形成交叉印证时，联合后验概率 $p_{\text{bayes}} = \sigma\!\left(\alpha \sum_{j=1}^{8} \tilde{\ell}_j(x_j)\right)$（$\alpha = 0.35$）才会跨过预警阈值。
3. **P3 无监督悬空指代安全网**：针对尚无大模型润色词、但存在严重悬空裸指代（`This shows / these issues`）与未定义定冠词概念（`the proposed ...`）的初稿，保留基于训练集 `P90` 单侧尾部超额的零底噪通道 $p_3$（所有人类训练样本 $p_3 = 0$），与主后验做 Noisy-OR 融合：
   $$P_{\text{NDLD}} = 1 - (1 - p_{\text{bayes}})(1 - p_3)$$
4. **严格分位数阈值校准**：仅在零污染人类训练集上校准阈值：`REVIEW = P95 (0.3382)`、`HIGH = 0.7200`（实测零污染人类盲测 `HIGH` 误报率 `0.0%`）。

---

## 2. CS Benchmark v3（822 篇）数据来源与划分

为解决单一 AI workflow 样式趋同导致的过拟合问题，Benchmark v3 严格区分 **2023 年前零污染纯人类文献** 与 **6 种异构 AI 生成体制**，且训练集（279 篇）与冻结盲测集（246 篇）保持标题与 ID 零重叠：

| Split | 分组名称 | 篇数 | 数据来源 | 标签依据与说明 |
| :--- | :--- | ---: | :--- | :--- |
| **`train`** (279) | `Gold_HighCite_CS` / `Gold_Extra_Train` | 22 | `arXiv` 经典高引 CS 论文 | Pre-ChatGPT 经典基线（`label=0`） |
| | `SciSlopBench_Human_Pre2023_Train` | 39 | `yerim0210/Scientific_Slop` (`human_v1_year <= 2022`) | ChatGPT 前同行评议录用论文（`label=0`） |
| | `Human_Pre2024_Train` | 23 | 本地匿名化 Pre-2024 评审归档（未公开原稿） | ChatGPT 前人工撰写投稿（`label=0`） |
| | `AI_Scientist_CS` / `AI_Slop_ICLR` | 19 | SakanaAI `AI-Scientist` + 公开 ICLR Slop | 端到端 AI 生成 / 公开撤稿（`label=1`） |
| | `ICLR2027_Explicit_AI_Train` | 16 | `nielsr/iclr-2027-reviews` + OpenAlex/arXiv PDF | 审稿人明确指控 AI 撰写或虚构引用之低分/撤稿（已逐篇人工核验片段，剔除研究 AI 检测主题误匹配，`label=1`） |
| | `SciSlopBench_FARS_Train` / `A4S_CS_Train` | 160 | `yerim0210/Scientific_Slop` (`FARS` 71 + `Agents4Science` CS 89) | FARS 端到端生成 & Agents4Science 2025 CS 投稿（`label=1`） |
| **`test`** (246) | `Gold_Extra_Test` | 14 | `arXiv` 经典高引 CS 论文（2017–2022） | 盲测零污染人类基线（`label=0`） |
| 严格盲测 | `SciSlopBench_Human_Pre2023_Test` | 26 | `yerim0210/Scientific_Slop` (`human_v1_year <= 2022`) | 盲测零污染人类对照（`label=0`） |
| | `Author_FirstAuthor_Human` | 7 | 作者亲笔一作已发表人类 CS 论文（本地归档） | 含安全/软件工程/联邦学习（`label=0`） |
| | `Human_Pre2024_Test` | 10 | 本地匿名化 Pre-2024 评审归档（未公开原稿） | 盲测人类投稿（`label=0`） |
| | `AI_Scientist_shi3z` / `v2_ICLR25` / `AgentLab` | 12 | `shi3z` / SakanaAI v2 / `AgentLaboratory` | 多架构端到端 AI 科研框架 OOD（`label=1`） |
| | `ICLR2027_Explicit_AI_Test` | 16 | `nielsr/iclr-2027-reviews` + OpenAlex/arXiv PDF | 盲测野生 ICLR 2027 AI/Slop 退稿（`label=1`） |
| | `SciSlopBench_FARS_Test` / `A4S_CS_Test` | 161 | `yerim0210/Scientific_Slop` (`FARS` 72 + `Agents4Science` CS 89) | 盲测多源 AI 论文（`label=1`） |
| **`aux`** (297) | `SciSlopBench_Modern_Anchor_2023plus` | 250 | `yerim0210/Scientific_Slop` (`year >= 2023` 或无年份) | 现代录用论文观察集（可能含 LLM 润色，不充当零污染基线） |
| 辅助观察 | `ICLR2027_LowScore_WritingCollapse` | 15 | `nielsr/iclr-2027-reviews` (≥3 审稿人吐槽读不懂/术语未解释 + ≥2 个 `rating<=2`) | 高危写作崩溃观察池（未明说 AI，独立观测触发率） |
| | `Modern_CS_2024_2027` / `AI_Assisted_Annotated` / `SkCC` | 32 | 本地现代 CS 归档与导师标注学生初稿（未公开） | 教学与边界案例回归验证 |

> 完整 750 篇公开来源清单（`split / label / group / source_dataset / origin_id / title / venue / year / source_url / label_basis`）见 [benchmark_v3_public_manifest.csv](./benchmark_v3_public_manifest.csv)。出于版权与盲审保密要求，仓库不分发原始 PDF 正文文件，也不包含任何本地评审归档、学生未公开初稿或个人目录路径。

---

## 3. 盲测评测得分对比（NDLD v0.4 vs NDLD v0.5）

在完全冻结的 **246 篇盲测集（`57` 零污染人类 vs `189` 六源 AI）** 上直接运行生产代码 `scripts/ndld.py`：

### 3.1 总体指标跃升

| 模型版本 | `Test ROC-AUC` | `TPR@REVIEW` | `TPR@HIGH` | `Macro-TPR@REV` | **`Worst-Group TPR`** | 人类 `FPR@REV` | **人类 `FPR@HIGH`** | 一作 7 篇误报 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| NDLD v0.4 | 0.8782 | 82.0% | 27.5% | 83.3% | 25.0% | 19.3% (11/57) | **0.0%** (0/57) | `1/7 REV · 0/7 HIGH` |
| **NDLD v0.5** | **0.9882** | **97.9%** | **62.4%** | **97.5%** | **87.5%** | **10.5%** (6/57) | **0.0%** (0/57) | **`0/7 REV · 0/7 HIGH`** |

### 3.2 分来源盲测明细（NDLD v0.5 实测）

| 盲测分组 | 篇数 | 中位概率 `med_p` | `REVIEW+` 命中率 | `HIGH` 命中率 |
| :--- | ---: | :---: | :---: | :---: |
| **AI 正样本：`AI_Scientist_shi3z`** | 8 | 0.582 | **100.0%** (8/8) | 25.0% |
| **AI 正样本：`AI_Scientist_v2_ICLR25`** | 3 | 0.770 | **100.0%** (3/3) | 66.7% |
| **AI 正样本：`AgentLab_Paper`** | 1 | 0.524 | **100.0%** (1/1) | — |
| **AI 正样本：`SciSlopBench_FARS_Test`** | 72 | 0.807 | **100.0%** (72/72) | 63.9% |
| **AI 正样本：`SciSlopBench_A4S_CS_Test`** | 89 | 0.801 | **97.8%** (87/89) | 71.9% |
| **AI 正样本：`ICLR2027_Explicit_AI_Test`** | 16 | 0.629 | **87.5%** (14/16) | 25.0% |
| **零污染人类：`Author_FirstAuthor_Human`** | 7 | 0.208 | **0.0%** (0/7 误报) | **0.0%** (0/7) |
| **零污染人类：`Human_Pre2024_Test`** | 10 | 0.142 | **0.0%** (0/10 误报) | **0.0%** (0/10) |
| **零污染人类：`Gold_Extra_Test`** | 14 | 0.222 | **7.1%** (1/14 误报) | **0.0%** (0/14) |
| **零污染人类：`SciSlopBench_Human_Pre2023_Test`** | 26 | 0.260 | 19.2% (5/26 误报) | **0.0%** (0/26) |
| **辅助观察：`ICLR2027_LowScore_WritingCollapse`** | 15 | 0.613 | **80.0%** (12/15 预警) | 13.3% |
| **辅助观察：`AI_Assisted_Annotated`**（学生标注初稿） | 4 | 0.741 | **100.0%** (4/4 预警) | 75.0% |

> **说明**：NDLD 检测输出仅用于维度 1（语言自然度与原创措辞）及可读性/指代自查，**与实验完备度、统计自洽性和文献真实性严格分离**；实证扎实的论文即便触发高概率语言预警，系统也会明确提示“仅行文待去 AI 味 / 补逻辑衔接”，不会混淆为学术不端认定。
