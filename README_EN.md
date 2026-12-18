<div align="center">

<img src="assets/logo.svg" alt="scislop-scan logo" width="128" height="128" />

# scislop-scan

**An open-source, explainable, local-first PDF audit skill and standalone CLI for detecting AI-generated slop, fabricated citations, ungrounded methods, and hidden prompt injections in academic manuscripts.**

[简体中文](./README.md) | **English**

[![CI](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml/badge.svg)](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml)
[![License: MulanPSL-2.0](https://img.shields.io/badge/License-MulanPSL--2.0-blue.svg)](./LICENSE)
[![Release](https://img.shields.io/badge/Release-v2.1.0-blue.svg)](https://github.com/MoyLab/scislop-scan/releases)

[Highlights](#highlights--scope) · [Quick Start](#30-second-quick-start) · [Sample Output](#sample-audit-output) · [How It Works](#how-it-works) · [Benchmarks](#benchmarks--comparison) · [Docs](#documentation-by-role)

</div>

---

Black-box AI detectors returning only **"83% AI probability"** give **no actionable locations**, penalize disciplined technical enumerations, and force **unpublished drafts onto third-party cloud servers**. `scislop-scan` combines **fast local millisecond probes + a white-box Bayesian discourse model + optional deep cross-section semantic audits** into concrete, sentence- and reference-level revision checklists.

## Highlights & Scope

| Core Capability | How It Works (Without Black-Box Cloud Scores) |
| :--- | :--- |
| 🛡️ **Pre-Scoring Security Gate** | Detects white text, micro-prompts, zero-width steganography, invisible layers, and PDF metadata injections — with built-in exemptions for vector diagrams and scanned OCR layers |
| ⚖️ **Strict Dual-Track Scoring** | Decouples **Empirical Integrity (60 pts)** from **Linguistic Originality (40 pts)** so heavy LLM grammar polishing never masquerades as data fabrication |
| 🧠 **Discourse × Math Fingerprint** | **NDLD** (7 drift-resistant risk + 3 protective signals) paired with **Math Fingerprint** (7 structural signals incl. subscript bloat, orphan eqs & expanding chains); double resonance deducts 3–5 pts & flags deep audit |
| 🧩 **Deep Semantic Audits** | Decoupled read-only subagents run **`logic_ast`** (micro-logic leaps), **`method_grounding`** (method promises, assumption mismatches & trivial proposition packaging), and **`claim_evidence`** (claims vs. experimental/HTML tables) |
| 📄 **Dual PDF Backends & Guard** | Default offline PyMuPDF/pdftotext + **`.txt` column-interleave guard**; switch to **`--pdf-backend mineru`** (token-free lightweight API, auto-trims >20pp PDFs to References + SHA-256 disk cache) for dense formulas & tables |
| 🔢 **Stat Math & 4-Source Refs** | Recomputes $t / F / \chi^2 / r / d_z$ p-values and GRIM means; checks **OpenAlex + Crossref + arXiv + HAL** (never penalizing rate limits) plus ratio-gated **preprint self-citation cluster risk** |

| Built For | Explicitly Not For |
| :--- | :--- |
| ✅ Pre-submission self-audits, lab manuscript triage, and citation/stat sanity checks | ❌ **Generating peer-review scores, accept/reject decisions, or review text** |
| ✅ Pinpointing broken sentence logic, ungrounded methods, and claim-table conflicts | ❌ **Treating any single prose metric as proof of academic misconduct** |
| ✅ Offline-first local execution with zero mandatory uploads or detector fees | ❌ **Uploading unpublished manuscripts to closed commercial AI detectors** |

---

## 30-Second Quick Start

### Step 1: Prerequisites & Install

Requires **Python 3.11+** and `pip install pymupdf` (or `poppler`; zero Node.js, zero mandatory API keys):

```bash
# Option A · Skills CLI (Claude Code, Antigravity, OpenCode, Codex, Cursor, etc.)
npx skills add MoyLab/scislop-scan

# Option B · Git Clone + Global Symlinks (--with-agent installs isolated read-only subagents)
git clone https://github.com/MoyLab/scislop-scan.git ~/.agents/skills/scislop-scan
cd ~/.agents/skills/scislop-scan && ./install.sh --with-agent
```

### Step 2: Run via CLI or Natural Language

**Option 1 · Standalone CLI (Main Audit + v2 Deep Slicers)**

```bash
# 1. First line of defense: 100-point rubric audit
python3 scripts/scan.py path/to/paper.pdf
python3 scripts/scan.py path/to/dir/ --out audit_report.md
python3 scripts/scan.py theory.pdf --paper-type theory --no-cite

# 2. Second line of defense (v2 optional): deep semantic extractors & merged report
python3 scripts/modules/logic_ast/cli.py slice paper.pdf --out /tmp/sl.json
python3 scripts/modules/claim_evidence/cli.py extract paper.pdf \
  --pdf-backend mineru --out /tmp/ce.json
python3 scripts/scan.py paper.pdf --logic-json /tmp/la.json --claim-json /tmp/ce_res.json
```

**Option 2 · Conversational Prompt (as an Agent Skill)**

- *"Run `scislop-scan` on `draft.pdf` and check for hallucinated citations or LLM prose."*
- *"This intro reads smoothly yet feels disconnected — run a `logic_ast` audit."*
- *"Verify method grounding and experimental tables with `--pdf-backend mineru`."*

> **Optional Full-Text Extension**: When [`get-paper`](https://github.com/morningD/ECNU-literature-quick-access) is installed alongside `scislop-scan`, deep citation checks can fetch paywalled IEEE / ACM / Springer / ScienceDirect PDFs automatically (see [Guide & FAQ](./docs/guide-and-faq.md#3-可选扩展配套安装-get-paper-skill-解锁全文深度核查)).

---

## Sample Audit Output

**Read any report in 10 seconds**: Check the **Security Gate & Red Flags** first → inspect the **Empirical (60) vs. Prose (40)** split to distinguish weak experiments from prose polish → follow the numbered **Action Checklist**.

<details>
<summary>Click to expand a full sample report output (<code>sample_submission.pdf · 62/100 WATCH</code>)</summary>

> ### SciSlop Manuscript Health & AI Slop Audit Report (Summary)
> - Documents scanned: 1 (`paper_type: auto`) · Average Health Score: **62/100** (`Grade: C · WATCH` · Security Gate: `PASS`)
> - Dual-Track Split: Empirical Integrity **38/60 (63%)** · Linguistic Originality **24/40 (60%)**
>
> | Dimension | Score | Key Metrics | Rationale |
> | :--- | :---: | :--- | :--- |
> | Linguistic Originality | 13/25 | `tortured=0, ai_w=1.8/1k, ndld=HIGH(0.88)` | NDLD HIGH (fluent polish); elevated buzzwords & negative parallelisms |
> | Empirical Completeness | 15/20 | `figs=4, bitmaps=2, ±=0, seeds=3` | Claims `seeds=3` with zero `±` variance reported |
> | Statistical Consistency | 8/20 | `stat=1/2, incon=1` | Mismatch: `t(28)=1.42`, reported `p=0.012` (recomputed `0.167`) |
> | Citation Integrity | 15/20 | `refs=24, VER=21, YM=1, UNV=1, RET=0` | `#17` unverified; `#9` year offset `>=2` |
> | Structural Coherence | 11/15 | `redund=0.36, orphan=0.30` | High cross-section 4-gram repetition (`0.36>=0.35`) |
>
> - **Action Checklist**: Verify `t(28)=1.42` raw p-value · request multi-seed logs · check `#17` & `#9` · trim repetitive text in Sec. 4–5

</details>

---

## How It Works

```mermaid
flowchart LR
    PDF["Input Manuscript (.pdf / .txt / .md)"] --> L1
    PDF --> L2

    subgraph L1["Line 1 · Fast Local Offline Screening + 100-Point Rubric (Always On)"]
        direction LR
        P1["slop-probe.py<br/>Gate · Stats · Figures · Math Fingerprint"] --> ND["ndld.py (White-Box NDLD)<br/>7 Risk + 3 Protective · Double Resonance"]
        P1 --> SC["scan.py<br/>Dual-Track 100 pts & Four-Checks"]
        ND --> SC
        CA["citation-audit.py<br/>OpenAlex + Crossref + arXiv + HAL<br/>& Preprint Self-Cite Risk"] --> SC
    end

    subgraph L2["Line 2 · Optional Deep Semantic Audits (scripts/modules/)"]
        direction LR
        EXT["base.py<br/>local PyMuPDF / optional mineru_extractor"] --> SP["section_partitioner<br/>Full Partition + .txt Interleave Guard"]
        SP --> LA["logic_ast<br/>LLVM Two-Stage Logic Audit"]
        SP --> MG["method_grounding<br/>Method Grounding & Trivial Props"]
        SP --> CE["claim_evidence<br/>Claims vs. Exp & HTML Tables"]
    end

    L1 --> RPT["Audit Report + Sentence/Section/Table Action Checklist"]
    L2 --> RPT
```

| Dimension | Max | Track | Core Quantitative Signals |
| :--- | :---: | :---: | :--- |
| **1. Linguistic Originality** | **25** | Prose (40) | PPS tortured phrases, white-box **NDLD** discourse engine, LLM polish markers & stopword ratio |
| **2. Empirical Completeness** | **20** | Empirical (60) | Independent figures, bitmaps, `±` variance & multi-seed signals (exempted for theory/surveys) |
| **3. Statistical Consistency** | **20** | Empirical (60) | Recomputation of $t / F / \chi^2 / r / d_z$ test p-values & GRIM mean-decimal granularity checks |
| **4. Citation Integrity** | **20** | Empirical (60) | 4-source check (incl. HAL) for existence, year drift, retractions & preprint self-cite clusters (skips repos/rate limits) |
| **5. Structural Coherence** | **15** | Prose (40) | Cross-section 4-gram redundancy, figure/table cross-refs, orphan/isolated cites & `NDLD × Math` double resonance (-3/-5 pts) |

> **Anti-False-Positive Design**: The white-box discourse engine (NDLD) pairs **7 drift-resistant risk features** with **3 human scholarly protective signals** inside an **asymmetric truncated-LLR Bayesian** model, preventing single domain outliers from hijacking the verdict. Full math lives in [`docs/developer-guide.md`](./docs/developer-guide.md).

---

## Benchmarks & Comparison

### 1. Multi-Venue Benchmark (1,284 Papers) vs. Commercial Reference

Evaluated across **ICLR (2020–2027), NeurIPS, CoRL, ICML, COLM, EMNLP, TMLR** strictly **without training on commercial detector labels** (1,212 public provenance records in [`benchmark_v4_public_manifest.csv`](./docs/benchmark_v4_public_manifest.csv); full ablations in [`docs/benchmark-and-methodology.md`](./docs/benchmark-and-methodology.md)):

| Evaluation Slice / Comparison | **scislop-scan (Offline)** | Pangram *(Ref)* | Key Takeaway |
| :--- | :---: | :---: | :--- |
| **5-Fold Cross-Validation** (`ROC-AUC`, `n=672`) | **0.9913** | **1.0000** | Offline stdlib scoring near commercial SOTA |
| **Blind Holdout Separation** (132 human vs. 211 problematic) | **0.9893** *(Strict)* | **1.0000** | Zero uploads, zero API fees, milliseconds |
| **Clean Human High-Risk False-Positive Rate** | **0.0%** (0/132) | **0.0%** (0/132) | Zero high-risk false positives; review-tier FP is **`6.1%`** |
| **Modern Accepted Papers Review-Flag Rate** (150) | **25.3%** | **1.3%** *(>=0.30)* | Controls false alarms on modern venues |
| **Writing-Collapse Rejections vs. Modern Accepted** (`AUC`) | **0.5904** | **0.7965** | Clear separation on peer-reviewed collapse drafts |

### 2. v2 Deep Semantic Audit Gains (vs. v1)

| Evaluation Set & Task | v1 (Offline Screening / Default Parser) | **v2 (+ Deep Semantic Modules / Optional MinerU)** | Substantive Gain |
| :--- | :--- | :--- | :--- |
| **12-Paper Blind Holdout** (6 Collapse Rejections vs. 6 Modern Accepted) | `v1` flagged 3 modern accepted controls (`50.0%` FPR) | `logic_ast` + `.txt` interleave guard cleared 6/6 accepted controls (**`0.0%` FPR · `100%` precision**); cascade caught claim contradictions on a low-score miss | Eliminates modern-venue false alarms while localizing exact broken sentences |
| **4-Paper Two-Column PDF A/B** | Default parser heading fallback caused `2/2` false alarms on classic two-column papers; `v1` rated an AI slop draft `78/100 (Grade B, 0 flags)` | `--pdf-backend mineru` **eliminated two-column false alarms (`2/2 -> 0/2`)**, restored up to `123` LaTeX formulas & `55` HTML table rows, and exposed missing subsections, dangling symbols & baseline contradictions on the Grade-B miss | Pierces fluent-yet-hollow drafts missed by surface heuristics |
| **232-Paper Math × Preprint Calibration** *(v2.1)* | Surface prose metrics missed formula-stuffed drafts; raw self-cite counts flagged high-ref human surveys | `Math Fingerprint × NDLD` resonance + `SIG_CHAIN_BLOAT` raised 5-Fold AUC to **`0.8801`** & `Slop WATCH+` to **`73.4%`**; ratio-gated preprint check scored **`0/130` (`0.0%`) FP** on human/hard-neg controls | Catches trivial proposition packaging & heavy preprint self-citation with zero extra human false positives |

<details>
<summary>Click to expand end-to-end 5-manuscript sample audit table (Empirical vs. Prose vs. Gate)</summary>

| Manuscript Type (Anonymized) | Score | Gate | Empirical Track | Prose Track | Key Observed Findings |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Sample A**: Standard empirical paper (23 pp.) | **88/100** (Clear) | Pass | 50/60 (83%) | 38/40 (95%) | Full prose score, 20/20 empirical (11 figs / 32 bitmaps; diagram labels exempted) |
| **Sample B**: Solid experiments, heavy LLM polish (18 pp.) | **74/100** (Watch) | Pass | 50/60 (83%) | 24/40 (60%) | Language 11/25; flags heavy LLM polish while preserving high empirical track score |
| **Sample C**: Early draft missing figures (10 pp.) | **73/100** (Watch) | Pass | 33/60 (55%) | 40/40 (100%) | Prose 100%, Empirical 4/20 (4 claims in abstract vs. 1 fig / 0 bitmaps) |
| **Sample D**: High-risk AI slop control (6 pp.) | **45/100** (Alert) | Pass | 20/60 (33%) | 25/40 (62%) | Multi-layer anomalies across prose, missing figures, and sparse refs (8 refs) |
| **Sample E**: Paper with hidden 2.5pt white prompt (12 pp.) | **79/100** (Alert) | **Alert** | 37/40 (92%) | 26/40 (65%) | Triggers Security Gate alert (hidden prompt phrase + 2.5pt white text) |

</details>

---

## Documentation by Role

- **👤 Everyday Users (Advisors, Students, Researchers)**: [Guide & FAQ](./docs/guide-and-faq.md) (in Chinese) · [100-Point Scoring Rubric](./references/scoring-rubric.md) · [Indicator Guide](./references/indicator-guide.md)
- **🔬 Methodology & Benchmarks**: [Offline Benchmark & Pangram Comparison](./docs/benchmark-and-methodology.md) (in Chinese) · [Public Provenance CSV (1,212 records)](./docs/benchmark_v4_public_manifest.csv)
- **🛠️ Developers & Researchers**: [Developer Reference Manual](./docs/developer-guide.md) (in Chinese) · [Modular Architecture & Deep Audit Design](./docs/logic-ast-design.md) (in Chinese)

<details>
<summary>Click to expand repository structure & acknowledgements</summary>

```text
scislop-scan/
├── SKILL.md                             # 5-phase Agent Skill specification & v2 deep module workflow
├── agents/                              # Read-only auditor, logic_ast, method_grounding & claim_evidence specs
├── scripts/
│   ├── scan.py                          # Main entrypoint: probes + citations + scoring + report
│   ├── slop-probe.py                    # Physical PDF, Security Gate, PPS, SciSlop & stat probes
│   ├── ndld.py / ndld_model_v06.json    # Offline truncated-Bayes discourse engine & frozen KDE params
│   ├── citation-audit.py                # OpenAlex / Crossref / arXiv / HAL verification & preprint self-cite risk
│   ├── tortured_phrases.json            # Curated PPS tortured-phrases dictionary
│   └── modules/                         # Pluggable module layer, math_fingerprint, partitioner, 3 deep modules & MinerU plugin
├── references/                          # Rubric, report template & indicator guide
├── docs/                                # Developer reference, deep semantic design doc, benchmarks & FAQ
├── assets/logo.svg                      # Swiss Ink Logo
├── tests/                               # Standard-library regression & repo-hygiene test suite (verified by CI)
├── install.sh                           # Global symlink installer
└── LICENSE                              # MulanPSL-2.0
```

**Acknowledgements**: Informed by **SciSlop**, **Problematic Paper Screener (PPS)**, **statcheck / GRIM**, open scholarly metadata (**OpenAlex**, **Crossref**, **arXiv**, **HAL**), and optional **MinerU** document parsing.

</details>

## Contributing & License

Issues and Pull Requests are welcome! Before adding features, review [Section 6.3 of the Developer Reference](./docs/developer-guide.md#63-新增或调优特征的四步准入工作流与源码注册清单) and verify all unit tests pass via `python3 -m unittest discover -s tests -v`. Licensed under [MulanPSL-2.0](./LICENSE).
