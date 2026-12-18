# SciSlop Scan 进阶指南与常见问题（Guide & FAQ）

本文档承接 `scislop-scan` 的进阶命令行用法、OpenAlex API Key 池配置、`get-paper` 深度核查联动、防误杀常见问题与本地开发测试说明。若想了解更深一层的算法公式与开发细节，请参阅 [工程架构与指标规范手册](./developer-guide.md) 或 [指标原理解读](../references/indicator-guide.md)。

---

## 1. 底层单脚本独立用法

除了统一主入口 [`scripts/scan.py`](../scripts/scan.py) 之外，两个底层探针与文献核验脚本也可按需单独运行：

```bash
# 仅跑本地工程/结构/统计/隐藏注入探测（毫秒级，不联网）
python3 scripts/slop-probe.py paper1.pdf paper2.pdf --summary

# 支持直接扫描已提取出的纯文本文件
python3 scripts/slop-probe.py --text-only extracted.txt --summary

# 仅跑参考文献公开数据库核验（OpenAlex + Crossref + arXiv + HAL）与预印本自引分析
python3 scripts/citation-audit.py paper.pdf --all --summary

# 支持纯文本参考文献列表核验
python3 scripts/citation-audit.py --text-only refs.txt --all --summary
```

### 1.2 深度语义审计模块与可选 MinerU 后端

除了第一道防线之外，`scripts/modules/` 提供三大独立深度审计模块 CLI（均支持 `--pdf-backend {local,auto,mineru}` 与 `--mineru-cache-dir`）：

```bash
# 1. 句子级微逻辑切片与校验（Abstract / Intro / Related Work）
python3 scripts/modules/logic_ast/cli.py slice paper.pdf --out /tmp/slice.json
# 2. Method 承诺落地与符号定义切片（对公式密集 PDF 可切换 mineru 后端）
python3 scripts/modules/method_grounding/cli.py extract paper.pdf --pdf-backend mineru --mineru-cache-dir /tmp/mcache --out /tmp/method_slice.json
# 3. 主张-实验表格一致性切片（保留 MinerU HTML <table> 结构，或本地启用 table_noisy_skip 防护）
python3 scripts/modules/claim_evidence/cli.py extract paper.pdf --pdf-backend mineru --mineru-cache-dir /tmp/mcache --out /tmp/claim_slice.json
# 4. 将深度审计 JSON 一键合流写入统一 Markdown 体检报告（不影响原有 100 分制）
python3 scripts/scan.py paper.pdf --logic-json /tmp/logic_res.json --method-json /tmp/method_res.json --claim-json /tmp/claim_res.json --out report.md
```

> - **MinerU 后端分级策略**：默认 `--pdf-backend local` 纯离线运行（并内置 `.txt` 预提取双栏混排风险保护 `column_interleave_suspected`）；显式开启 `mineru` 或 `auto` 时，对 `<=10MB` 且 `<=20 页` 的 PDF 默认走免 Token 轻量接口并按原文件 SHA-256 落盘缓存；**超过 20 页的附附录长文在未配置 Token 时会自动利用本地 PyMuPDF 识别 `References` 页并裁剪正文子 PDF 提交轻量接口**（如需完整附录全文，可配置 `MINERU_API_TOKEN` 走 v4 接口或使用本地 `mineru-kit`）。详细两阶段流水线参阅 [模块化与逻辑审计设计文档](./logic-ast-design.md)。

---

## 2. OpenAlex API Key 池与 Polite Pool 配置（可选）

`citation-audit.py` **默认无需任何 API Key** 即可匿名联网核验；但在一次性批量扫描几十篇论文时，匿名并发容易遇到 OpenAlex `429` 限流。配置 Key 后，脚本会自动开启线程安全的多 Key 轮换机制来分摊请求并发（且任何报错都会自动屏蔽 `api_key=***`，不会泄漏到日志或报告）：

按优先级自动读取以下配置：
1. **环境变量 `OPENALEX_API_KEY`**：支持单个 Key，或逗号 / 空格分隔多个 Key；
2. **环境变量 `OPENALEX_KEYS_FILE`**：指向包含每行一个 Key 的文本文件；
3. **`~/.config/scislop-scan/openalex_keys.txt`**：本地 Key 池文件（支持 `#` 注释与空行）；
4. **`~/.config/get-paper/openalex_keys.txt`**：若已安装配套 `get-paper` skill，自动零配置复用其 Key 池。

另可按需设置 `OPENALEX_MAILTO` 与 `CROSSREF_MAILTO` 环境变量以加入 Crossref / OpenAlex 官方礼貌池（Polite Pool，可获更高并发配额）：

```bash
export OPENALEX_API_KEY="your_key_1,your_key_2"
export CROSSREF_MAILTO="you@example.edu"
python3 scripts/scan.py submissions_dir/ --workers 3
```

---

## 3. 可选扩展：配套安装 `get-paper` skill 解锁全文深度核查

- **默认独立可用**：`scislop-scan` 在无任何外部插件的情况下即可完成全部五维定量扫描，并输出可核查的 DOI 与公开元数据链接。
- **装上 `get-paper` 后解锁的进阶能力**：当环境中同时安装了 [`get-paper` skill](https://github.com/morningD/ECNU-literature-quick-access) 时，`scislop-scan` 会在深度核查可疑引文时（工作流第 5 阶段）自动探测并协同调用，解锁以下能力：
  1. **自动拉取付费数据库参考文献原文**：遇到仅靠摘要/元数据无法定夺的疑点引文时，按 DOI / 标题直接下载 IEEE Xplore、ACM DL、Springer、ScienceDirect 等付费库 PDF 全文核对；
  2. **核查“引用全真但数值/主张失实”**：自动下载关键对比基线（baseline）原文对照实验表格与数据集设置，快速识别“引用文献真实存在，但把对方在其他数据集上的指标挪用过来”的问题；
  3. **公开渠道优先 + 校园代理无缝衔接**：先走 arXiv / ACL Anthology / AAAI / 开源仓库开放获取直下，遇付费墙自动通过校园 WebVPN 代理拉取并校验 PDF 完整性（原生支持华东师大 ECNU，并附带其他高校适配说明）。

### 安装配套 `get-paper` skill

```bash
git clone https://github.com/morningD/ECNU-literature-quick-access.git
cd ECNU-literature-quick-access
bash get-paper/setup.sh
```

> Windows 用户可运行 `powershell -ExecutionPolicy Bypass -File get-paper\setup.ps1`。完整配置说明与支持数据库列表见 👉 [morningD/ECNU-literature-quick-access](https://github.com/morningD/ECNU-literature-quick-access)。

---

## 4. 防误杀原则与常见问题（FAQ）

1. **纯理论或纯数学论文被提示“没有实验位图（`bitmaps=0`）”怎么办？**
   探针已通过 `vector_figure_count`（PyMuPDF drawings 聚类 + 题注关联）自动识别 TikZ / PGFPlots / matplotlib 纯矢量图并计入图件资产；若 `vector_figures.available=false`（无 PyMuPDF）或仍被提示，请加 `--paper-type theory`（或 `--paper-type survey`）。即使在默认 `auto` 模式下，如果 AI 助手确认论文属于纯理论证明或纯矢量绘图，也会按 [指标原理解读](../references/indicator-guide.md) 豁免对应扣分。
2. **为什么检测出白字或微字隐藏提示词，但论文肉眼看着很正常？**
   部分国际会议和评审平台（如部分 OpenReview / ACM track）会在盲审 PDF 页脚自动嵌入极小浅色的“防 AI 审稿蜜罐提示词”（用于诱捕违规使用大模型代写的审稿人）。`scislop-scan` 会如实截取命中片段提醒人工确认：确认属于会议官方水印时请予以豁免，不要误责作者或学生；另外，插图缩略排版内的正常纯黑小字已内置豁免，不会误报。
3. **扫描版 PDF（经 OCR 文字识别）会被误报成“隐藏不可见文字层”吗？**
   不会。工具已对整页覆盖式 OCR 文字层做了内置豁免（仅对局部可疑隐形渲染或手动隐藏的 PDF 图层 [`OCG`：可选内容图层] 触发预警，详见 [指标原理 · 隐藏提示词扫描](../references/indicator-guide.md#7-隐藏提示词与蜜罐扫描prompt_injection)）。
4. **遇到网络限流（`429` / 超时）会被当成“虚构文献”扣分吗？**
   不会。网络原因未能核验成功的条目会被单列为 `LOOKUP_FAILED`（待核验），既不记为假引用也不进扣分分母；当失败条目占半数以上时，报告会禁用 `PASS` 状态并提醒降低并发 `--workers`、配置 OpenAlex API Key 或暂切 `--no-cite` 离线模式。
5. **工具提示某条经典文献年份偏差（`YEAR_MISMATCH`），是不是一定写错了？**
   不一定。常见情况是：作者引用了 arXiv 预印本年份（如 2018），而数据库登记了正式期刊刊出年份（如 2020），或两者相反；报告会并列展示“原文声称年份”与“数据库匹配年份”供一眼分辨。
6. **0 字节空文件、损坏 PDF 或极短骨架草稿会拿到虚高基础分吗？**
   不会。评分引擎内置了**最低字数门槛与不可评分容错**（正文字数需至少 `300` 词，详见 [评分量表](../references/scoring-rubric.md)）：
   - 无法解析 / 0 字节 PDF：安全门禁置为高危，总分与五维统一记 **`N/A`**（无法评估）并触发文件解析红旗；
   - 过短文本或缺乏有效结构/统计信号：缺失维度记 `N/A`，全无有效信号时总分也记为 **`N/A`**，绝不会因为“没挑出毛病”就给出高分。
7. **安全门禁上出现“探测降级（未取到字体 / 位图 / 文本信号）”是什么意思？**
   说明本机缺少部分 `poppler` 命令行工具（如 `pdffonts` / `pdfimages`）且未能触发 `pymupdf` 兜底，导致部分结构检查或跨稿字体同源比对无法执行；建议执行 `pip install pymupdf` 或安装 `poppler` 后重新扫描。
8. **能只靠“虚词占比低”或“出现 LLM 润色词”就断定学术造假吗？**
   绝对不能。`PROSE_SLOP_WARNING`（行文润色腔提醒）仅说明正文可能经过大模型润色或偏模板化，与“实证真实性（60 分）”严格分离；工具坚持**“多层独立信号组合 + 四项防误杀正向核查（统计自洽、负面结果、局限声明、基准活性）”**，任何单一语言指标都不构成学术不端依据，详情参阅 [指标原理解读](../references/indicator-guide.md#一核心判读原则组合指纹--四项防误杀核查)。
9. **高密度数学/理论人类论文会因为符号或公式多而被 `Math Fingerprint` 误扣分吗？**
   不会。7 项公式指纹均设有**双共振硬锁（`R1_2sig`）**：单独命中公式信号（甚至出现 `HIGH_HINT`）但 `NDLD == LOW` 时，**0 扣分、不升档**，仅提示特征供参考；唯有同时命中叙事异常（`NDLD >= REVIEW`）且公式信号 `>= 2` 项时才在结构维扣 3–5 分并触发 `method_grounding v0.3` 深度核查。
10. **大型综述或工程论文引用了几篇团队前期的 arXiv 工作，会误触“预印本自引”扣分吗？**
    不会。经 232 篇全量校准后，自引预印本规则同时要求**绝对数量与占比双门槛**（自引 $\ge 3$ 篇且占全篇学术文献 $\ge 12\%$，或 $\ge 2$ 篇且 $\ge 15\%$），并过滤学术关键词误认人名；`RAG`、`T5`、`ViT`、`CLIP`、`InstructGPT` 等大论文因团队前期工作占比低于 10%，在 130 篇人类与硬负例对照上实现 **0% 误报**。

---

## 5. 本地开发与单元测试

项目内置纯 Python 标准库回归测试（无需联网，也不依赖真实论文 PDF）：

```bash
# 静态语法编译检查（覆盖 scripts 与 tests 全部目录）
python3 -m compileall -q scripts tests

# 运行全量单元测试（覆盖批处理容错、NDLD、v2 深度模块、MinerU 自动裁剪及仓库防呆自检）
python3 -m unittest discover -s tests -v
```

深入开发、评分量表与报告模板请参阅：
- [工程架构与指标规范手册（Developer Reference）](./developer-guide.md)
- [百分制评分准则](../references/scoring-rubric.md)
- [指标原理解读与防误杀指南](../references/indicator-guide.md)
- [标准报告输出模板](../references/report-template.md)
