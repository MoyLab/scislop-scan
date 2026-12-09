# SciSlop Scan 进阶指南与常见问题（Guide & FAQ）

本文档承接 `scislop-scan` 的进阶命令行用法、OpenAlex API Key 池配置、`get-paper` 深度核查联动、防误杀 FAQ 与本地开发测试说明。

---

## 1. 底层单脚本独立用法

除了主入口 [`scripts/scan.py`](../scripts/scan.py) 之外，两个底层探针与核验脚本也可独立调用：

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

## 2. OpenAlex API Key 池与 Polite Pool 配置（可选）

`citation-audit.py` **默认无需任何 API Key** 即可匿名联网核验；但在批量核验几十篇论文时，匿名并发容易遇到 OpenAlex `429` 限流。配置 Key 后脚本会自动开启线程安全 Round-Robin 轮询加速（且任何报错均自动脱敏 `api_key=***`，不会泄漏到日志或报告）：

按优先级自动读取以下配置：
1. **环境变量 `OPENALEX_API_KEY`**：支持单个 Key，或逗号 / 空格分隔多个 Key；
2. **环境变量 `OPENALEX_KEYS_FILE`**：指向包含每行一个 Key 的文本文件；
3. **`~/.config/scislop-scan/openalex_keys.txt`**：本地 Key 池文件（支持 `#` 注释与空行）；
4. **`~/.config/get-paper/openalex_keys.txt`**：若已安装配套 `get-paper` skill，自动零配置复用其 Key 池。

另可按需设置 `OPENALEX_MAILTO` 与 `CROSSREF_MAILTO` 环境变量以进入 Crossref / OpenAlex Polite Pool：

```bash
export OPENALEX_API_KEY="your_key_1,your_key_2"
export CROSSREF_MAILTO="you@example.edu"
python3 scripts/scan.py submissions_dir/ --workers 3
```

---

## 3. 可选扩展：配套安装 `get-paper` skill 解锁全文深度核查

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

## 4. 防误杀原则与常见问题（FAQ）

1. **纯理论或纯数学论文被提示 `bitmaps=0` 怎么办？**
   请使用 `--paper-type theory`（或 `--paper-type survey`）。即使在 `auto` 模式下，如果 AI 助手发现论文属于纯理论证明或纯矢量图（TikZ / PGFPlots），也会按 [`references/indicator-guide.md`](../references/indicator-guide.md) 豁免对应扣分。
2. **为什么检测出 `white_text` / `tiny_text` 隐藏提示词，但论文看着很正常？**
   部分国际会议和评审平台（如部分 OpenReview / ACM track）会在盲审 PDF 分发页脚自动注入极小浅色防 AI 评审水印（canary 词）。`scislop-scan` 会如实截取命中片段提醒用户确认，遇到官方平台水印应予以豁免，不要误责作者或学生；另外，插图缩略排版内的正常纯黑极小字已内置豁免，不再误报。
3. **扫描版 PDF（OCR 生成）会被误报为隐藏不可见文字层吗？**
   不会。脚本已对整页覆盖式 OCR 文字层做了内置豁免（`invisible_render_or_ocg` 仅对局部可疑隐形渲染或隐藏 OCG 图层触发）。
4. **遇到网络限流（`429` / 超时）会被当成“虚构文献”扣分吗？**
   不会。核验失败的条目会被单列为 `LOOKUP_FAILED`，既不记为 `UNVERIFIED` 也不进分母扣分；当失败条目占半数以上时，该维度禁止标 `PASS` 并提示降低 `--workers`、配置 OpenAlex API Key 或暂切 `--no-cite` 离线模式。
5. **`citation-audit.py` 报告某条经典文献 `YEAR_MISMATCH` 是不是一定错了？**
   不一定。常见原因包括：作者引用了 arXiv 预印本年份（如 2018）而数据库登记了正式期刊刊出年份（如 2020），或反之；报告中会并列展示“原文年份”与“数据库匹配年份”供一眼分辨。
6. **0 字节文件、损坏 PDF 或极短骨架稿会拿到虚高基础分吗？**
   不会。`scan.py` 内置了覆盖率地板（`MIN_SCORABLE_WORDS = 300`）：
   - 无法解析 / 0 字节 PDF：Security Gate 置 `ALERT`、总分与五维记 **`N/A (UNREADABLE · ALERT)`** 并触发 `UNREADABLE_PDF` 红旗；
   - 过短文本或缺乏有效结构/统计信号：缺失维度记 `N/A`，全无有效信号时输出 **`N/A (INSUFFICIENT_TEXT · WATCH)`**，不会因“没有负面信号”给出高分。
7. **Security Gate 上出现“探测降级（未取到 fonts / bitmaps / text 信号）”是什么意思？**
   说明本机缺少部分 `poppler` 命令（如 `pdffonts` / `pdfimages`）且未命中 PyMuPDF 完整兜底，相关维度或跨稿字体子集同源比对可能失真；建议执行 `pip install pymupdf` 或安装 `poppler` 后重新扫描。
8. **能只靠 `stopword_ratio` 低或 `prose_slop` 偏高判断学术造假吗？**
   绝对不能。`PROSE_SLOP_WARNING` 仅代表正文带有 LLM 润色腔，与实证真实性严格双轨拆解；同时本工具坚持**前置门禁 + 五维组合指纹 + 四查正向反证**，任何单一语言特征不构成学术不端预警。

---

## 5. 本地开发与单元测试

项目内置纯标准库回归测试（无需联网与真实 PDF 样本）：

```bash
# 静态编译检查
python3 -m py_compile scripts/*.py

# 运行全量单元测试（覆盖批处理容错、LOOKUP_FAILED / API Key 池、覆盖率地板等）
python3 -m unittest discover -s tests -v
```

详细评分标准、报告模板与反误杀校准规范请参阅：
- [`references/scoring-rubric.md`](../references/scoring-rubric.md)
- [`references/indicator-guide.md`](../references/indicator-guide.md)
- [`references/report-template.md`](../references/report-template.md)
