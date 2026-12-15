<div align="center">

<img src="assets/logo.svg" alt="scislop-scan logo" width="128" height="128" />

# scislop-scan

**An open-source, explainable, local-first PDF audit skill and standalone CLI for detecting AI-generated slop, fabricated citations, statistical inconsistencies, and hidden prompt injections in academic manuscripts.**

[简体中文](./README.md) | **English**

[![CI](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml/badge.svg)](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml)
[![License: MulanPSL-2.0](https://img.shields.io/badge/License-MulanPSL--2.0-blue.svg)](./LICENSE)
[![Release](https://img.shields.io/badge/Release-v2.0.0-blue.svg)](https://github.com/MoyLab/scislop-scan/releases)

[Highlights](#highlights--scope) · [Quick Start](#30-second-quick-start) · [Sample Output](#sample-audit-output) · [How It Works](#how-it-works) · [Benchmarks](#benchmarks--comparison) · [Docs](#documentation-by-role)

</div>

---

## Why `scislop-scan`?

When advising graduate students, pre-screening group-meeting drafts, or running a pre-submission check, a black-box detector returning only **"83% AI probability"** rarely helps:

1. **No actionable localization**: It cannot tell you whether the problem is disconnected abstract logic, missing empirical baselines, or harmless grammar polishing;
2. **Brittle false positives**: Legal/compliance three-item lists or software-engineering subheadings like `RQ1:` easily trigger naive lexical detectors;
3. **Cloud privacy & recurring cost**: Unpublished manuscripts must be uploaded to third-party commercial servers.

`scislop-scan` pairs **deterministic engineering probes + a transparent white-box Bayesian discourse model + live scholarly metadata checks**. Prose analysis and physical PDF inspection run **100% locally in milliseconds (zero uploads, zero API keys required)**, delivering exact sentences, reference indices, and math verification logs ready for revision.

---

## Highlights & Scope

- 🛡️ **Pre-Scoring Security Gate (Independent of Total Score)**: Detects hidden white text, tiny prompts, off-page coordinates, zero-width steganography, non-OCR invisible layers, and PDF metadata injections. Any hit immediately triggers a high-risk security alert, with built-in exemptions for pure-black vector diagram labels and full-page scanned OCR layers.
- ⚖️ **Strict Dual-Track Decoupling (Empirical 60 / Prose 40)**: A draft with solid experiments and heavy LLM grammar polishing keeps its empirical score high and receives a targeted style-revision notice—never conflating prose polishing with data fabrication.
- 🧠 **Explainable Offline Narrative Discourse Engine (NDLD)**: Goes beyond buzzword counting with **7 drift-resistant narrative/rhetorical signals** paired with **3 human scholarly protective signals** (inline technical asides, sentence-length variation, and first-person agency) inside a truncated Bayesian scoring model, backed by a dangling-reference safety net (e.g., bare `"This shows..."`) and zero-penalty writing-hygiene checks (repeated in-body acronym definitions & filler phrasing).
- 🧩 **Optional Deep Logic & Empirical Audit Modules (Skill / CLI)**: Beyond fast local statistics, decoupled read-only subagent pipelines audit the full argument chain—stripping prose polish into proposition blocks to catch sentence-level logical leaps, ungrounded critique targets, subtle scope shifts, tautological restatements, and ungrounded parallel lists, while cross-checking whether promised method components and symbols are actually grounded and whether abstract/intro claims align with experimental and ablation results. Supports an optional `--pdf-backend mineru` extractor (token-free lightweight API + SHA-256 disk cache) for dense formulas/tables alongside built-in `.txt` column-interleave and symbol whitelist safeguards.
- 🔢 **Statistical Recomputation & 3-Source Citation Verification**: Recomputes $t / F / \chi^2 / r / d_z$ test p-values and checks mean-decimal granularity (GRIM); verifies references concurrently via an **OpenAlex + Crossref + arXiv** cascade, isolating rate limits or timeouts as pending rather than penalizing them as fake references.
- 🔒 **Zero-Dependency Standard Library Core · CLI + Agent Skill**: Runs with Python 3.9+ stdlib alone; works either as a batch CLI tool or as a conversational **Agent Skill** inside AI coding/research assistants.
- 📋 **Four-Point Anti-False-Positive Checks**: Balances automated flags with statistical consistency, negative/null results, honest limitations, and reference activity checks to curb false alarms.

| Built For | Explicitly Not For |
| :--- | :--- |
| ✅ Pre-submission self-audits, lab manuscript triage, and citation/stat sanity checks | ❌ **Generating peer-review scores, accept/reject decisions, or review text** |
| ✅ Pinpointing LLM artifacts (narrative jumps, dangling `this`, repeated `Full (ACR)`) | ❌ **Treating any single prose metric as proof of academic misconduct** |
| ✅ Producing sentence- and reference-level revision checklists for authors | ❌ **Uploading unpublished drafts to closed-source third-party detectors** |

---

## 30-Second Quick Start

### Step 1: Prerequisites

- **Python 3.9+** (standard library only; **no Node.js**, **no API keys required**; optional OpenAlex key pool supported for large batches — see [Guide & FAQ](./docs/guide-and-faq.md#2-openalex-api-key-池与-polite-pool-配置可选))
- **PDF Backend (`pymupdf` recommended, or `poppler`)**:
  ```bash
  pip install pymupdf          # Cross-platform zero-hassle setup
  # Or macOS: brew install poppler / Ubuntu: sudo apt-get install poppler-utils
  ```

### Step 2: Install

- **Option A · Skills CLI (recommended for Claude Code, Antigravity, OpenCode, Codex, Cursor, etc.)**:
  ```bash
  npx skills add MoyLab/scislop-scan
  ```
- **Option B · Git Clone + Global Symlinks (`--with-agent` also installs the isolated read-only auditor subagent)**:
  ```bash
  git clone https://github.com/MoyLab/scislop-scan.git ~/.agents/skills/scislop-scan
  cd ~/.agents/skills/scislop-scan && ./install.sh --with-agent
  ```

### Step 3: Run via CLI or Natural Language

<table>
<tr>
<th>Option 1: Standalone CLI (ideal for batch & CI)</th>
<th>Option 2: Conversational Prompt (as an Agent Skill)</th>
</tr>
<tr>
<td>

```bash
# Full audit on a single manuscript (Markdown report)
python3 scripts/scan.py path/to/paper.pdf

# Batch directory audit + cross-paper provenance check
python3 scripts/scan.py path/to/submissions_dir/ --out audit_report.md

# Pure theory or survey paper (exempts bitmap & qualitative rules)
python3 scripts/scan.py theory_paper.pdf --paper-type theory

# Offline mode (skips citation APIs; scales remaining 80 pts to 100)
python3 scripts/scan.py paper.pdf --no-cite
```

</td>
<td>

Once installed, pass a PDF path to your assistant in plain language:

- *"Run `scislop-scan` on `draft.pdf` and check for hallucinated references or LLM prose patterns."*
- *"Batch scan everything in `submissions/` and summarize concrete fixes for the authors."*
- *"Audit `proof.pdf` using `--paper-type theory`."*

</td>
</tr>
</table>

> **Optional Full-Text Extension**: `scislop-scan` works standalone out of the box. If [`get-paper`](https://github.com/morningD/ECNU-literature-quick-access) is also installed, the deep verification workflow can automatically fetch paywalled IEEE / ACM / Springer / ScienceDirect PDFs to verify suspicious baseline numbers (see [Guide & FAQ](./docs/guide-and-faq.md#3-可选扩展配套安装-get-paper-skill-解锁全文深度核查)).

---

## Sample Audit Output

Running `python3 scripts/scan.py sample_submission.pdf` produces a structured report rendered like this:

> ### SciSlop Manuscript Health & AI Slop Audit Report (Summary)
> - Documents scanned: 1 (`paper_type: auto`) · Average Health Score: **62/100** (`WATCH`: 1 · Security Gate Alerts: `0`)
> - Citation audit scope: Up to first 25 references per paper (OpenAlex + Crossref + arXiv)
>
> #### 1. `sample_submission.pdf`
> **Score: 62/100 (Grade: C · WATCH)**
> > **Security Gate: `PASS`** — No hidden prompt injection or invisible layers detected · pages=10, fonts=18
> > Dual-Track Breakdown: Empirical & Integrity **38/60 (63%)** · Prose & Originality **24/40 (60%)**
>
> | Dimension | Score | Measured Metrics | Evidence / Deduction |
> | :--- | :---: | :--- | :--- |
> | Language Naturalness & Originality | 13/25 | `tortured=0, ai_w=1.8/1k, part=2.2/1k, neg=1.9/1k, hyph=19.4/1k, stop=0.331, ndld=HIGH(0.88)` | NDLD HIGH (`p=0.88`, fluent polish); elevated LLM buzzwords, participle tails & negative parallelisms |
> | Empirical & Visual Assets | 15/20 | `figs=4, bitmaps=2, qual=1, ±=0, seeds=3` | Claims multi-seed runs (`seeds=3`) with zero `±` variance reported |
> | Statistical Consistency | 8/20 | `stat=1/2, incon=1, abs_nums=6` | 1/2 inconsistency: `t(28)=1.42`, reported `p=0.012` (recomputed `0.167`) |
> | Citation Integrity | 15/20 | `refs=24, audited=24, VER=21, YM=1, UNV=1, RET=0, NON=1, LF=0` | 1/24 high-confidence mismatch (`#17`); 1 `>=2`-year deviation (`#9`) |
> | Structural Coherence | 11/15 | `redund=0.36, endo=2.1/1k, orphan=0.30, cite_iso=0.58` | Elevated cross-section 4-gram redundancy (`0.36 >= 0.35`) |
>
> - **Red Flags**: `STAT_INCONSISTENCY: 1 statistical/GRIM mathematical contradiction detected`
> - **Four-Check Calibration**: Stat consistency (1 discrepancy to verify) · Negative results (manual check) · Limitations (manual check) · Reference activity (`VERIFIED=21, UNVERIFIED=1, RETRACTED=0`)
> - **Verification Checklist**:
>   1. **[Stat Consistency]** Re-check `t(28)=1.42, p=0.012` (two-tailed theoretical `p=0.167`) against raw data;
>   2. **[Empirical Assets]** Request raw multi-seed training logs (`seeds=3` claimed with `±=0`);
>   3. **[Citations]** Inspect unverified `#17` and year-mismatched `#9` (preprint vs. proceedings year or hallucinated entry);
>   4. **[Coherence]** Review Sections 4–5 for repetitive template phrasing (`redund=0.36`).

### Reading a Report in 10 Seconds

1. **Check the Security Gate & Red Flags first**: Hidden prompt injections, statistical contradictions, retracted references, or tortured phrases deserve immediate verification;
2. **Compare the two tracks**: High Empirical (`.../60`) paired with lower Prose (`.../40`) indicates credible research that simply needs human de-slopping rather than data doubt;
3. **Follow the Verification Checklist**: Jump directly to `#17`, the mismatched p-value, or the redundant section instead of manually auditing from page 1.

---

## How It Works

```mermaid
flowchart LR
    PDF["Academic PDF"] --> Probe["scripts/slop-probe.py<br/>Layout · Security Gate · Stats/GRIM · Phrase Bank · Structure"]
    PDF --> Cite["scripts/citation-audit.py<br/>OpenAlex + Crossref + arXiv Cascade"]
    Probe --> NDLD["scripts/ndld.py<br/>Narrative Slicing + Truncated Bayes + Writing Checks"]
    Probe --> Scan["scripts/scan.py<br/>Min-Word Floor + Security Gate + Dual-Track 100-pt Rubric"]
    Cite --> Scan
    NDLD --> Scan
    Scan --> Out["Markdown Audit Report & JSON"]
```

| Dimension | Max | Track | Core Signals |
| :--- | :---: | :---: | :--- |
| **1. Language Naturalness & Originality** | **25** | Prose (40) | Machine-paraphrased phrases (e.g., *counterfeit consciousness* for *artificial intelligence*, curated from PPS), **NDLD narrative engine**, common LLM polish tropes & stopword ratio (non-stacking cap of 15 pts) |
| **2. Empirical & Visual Assets** | **20** | Empirical (60) | Distinct figures, bitmap count, `±` variance & random seeds (`--paper-type theory/survey` exempt) |
| **3. Statistical Consistency** | **20** | Empirical (60) | $t / F / \chi^2 / r / d_z$ p-value recomputation & constrained mean-decimal granularity checks (GRIM) |
| **4. Citation Integrity** | **20** | Empirical (60) | 3-source metadata check for existence, publication-year drift, and retractions (auto-skips repos/licenses; never penalizes network rate limits) |
| **5. Structural Coherence** | **15** | Prose (40) | Cross-section 4-gram redundancy, figure/table cross-reference density, two-way orphan sections, isolated citations |

- **How Does the White-Box Discourse Engine Avoid Flagging Modern Accepted Papers?**  
  Older lexical lists penalized words like `comprehensive`, `systematically`, `paradigm`, and `leverage` that human scholars also use heavily after 2023—pushing review-tier false alarms on modern top-venue accepted papers to `50.7%`. The current `NDLD v0.6` engine retains **7 drift-resistant risk features** paired with **3 human scholarly protective signals** (inline technical asides, sentence-length variation, and first-person agency) inside an **asymmetric truncated-LLR Bayesian** model. Bounding prevents any single domain outlier (such as compliance three-item enumerations) from triggering a high-risk alert while cutting modern accepted-paper false positives in half. Full math and a reproducible worked example live in [`docs/developer-guide.md`](./docs/developer-guide.md).

*Min-word floor & grade mapping: `A (90–100 · Clear)` · `B (75–89 · Clear)` · `C (60–74 · Watch)` · `D (40–59 · Alert)` · `F (0–39 · Critical Alert)`; drafts under 300 words or unreadable PDFs return `N/A` instead of receiving inflated base scores.*

---

## Benchmarks & Comparison

### 1. Multi-Venue CS Paper Benchmark (1,284 Papers) & Commercial Detector Reference

Evaluated across **ICLR (2020–2027), NeurIPS, CoRL, ICML, COLM, EMNLP, TMLR**, and multiple end-to-end AI paper generators — strictly **without using commercial detector outputs as training ground truth** (1,212 public provenance records in [`docs/benchmark_v4_public_manifest.csv`](./docs/benchmark_v4_public_manifest.csv)):

| Evaluation Slice / Comparison | Prior (v0.5) | **Current (v0.6)** | Pangram v4.1 *(Commercial Ref)* | Provenance & Notes |
| :--- | :---: | :---: | :---: | :--- |
| **5-Fold Cross-Validation** (`ROC-AUC`, `n=672`) | 0.9889 | **0.9913** | **1.0000** *(fixed-model eval)* | Pre-2023 human vs. known AI / reviewer-charged AI (`96.6%` recall at `<=5%` FPR; Pangram `99.2%` at `>=0.30`) |
| **Blind Holdout Separation** (132 human vs. 211 AI/problematic) | 0.9802 | **0.9867** *(Full)*<br>**0.9893** *(Strict Ground-Truth)* | **1.0000** | Pure local stdlib offline inference in milliseconds at zero cost |
| **Clean Human High-Risk False-Positive Rate** | **0.0%** | **0.0%** (0/132) | **0.0%** (0/132) | Zero high-risk false positives; review-tier false positives dropped from `11.4%` to **`6.1%`** |
| **Modern Accepted Papers Review-Flag Rate** (150) | **50.7%** | **25.3%** | **1.3%** *(>=0.30)* | **Cuts false alarms in half** (`EMNLP23: 16.7%`, `ICML25: 23.3%`, `TMLR: 20.0%`); Pangram flags `16.7%` (25/150) at `>=0.05` (light polishing) |
| **Writing-Collapse Rejections vs. Modern Accepted Papers** (`AUC`) | 0.4964 | **0.5904** | **0.7965** | Low-score rejections flagged by peer reviewers for severe clarity/logic breakdown (`n=170`) vs. modern accepted papers (`n=150`) |

> **How do `scislop-scan` and commercial neural detectors complement each other?**
> - For `5-Fold`, the fixed-weight commercial API is evaluated directly across the exact same 672 samples (`1.0000±0.0000` across the 5 folds) without retraining; on `Modern Accepted Papers (150)`, Pangram hits `2/150 (1.3%)` at `>=0.30` and `25/150 (16.7%)` at `>=0.05`, reflecting real-world light LLM copy-editing in recent accepted manuscripts.
> - Commercial neural APIs excel at fine-grained token classification but remain cloud-bound, paid black boxes. `scislop-scan` provides **zero-upload, zero-cost, 1-second white-box triage** while covering **hidden prompt gates, statistical verification, 3-source citation audits, and sentence-level writing diagnostics** that pure text detectors leave untouched. See [`docs/benchmark-and-methodology.md`](./docs/benchmark-and-methodology.md).

### 2. End-to-End 5-Manuscript Audit Comparison

Tested with default settings (up to 25 citations checked per manuscript; Sample E in offline `--no-cite` mode):

| Manuscript Type (Anonymized) | Score | Gate | Empirical Track | Prose Track | Key Observed Findings |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Sample A**: Standard empirical paper (23 pp.) | **88/100** (Clear) | Pass | 50/60 (83%) | 38/40 (95%) | Full prose score, 20/20 empirical (11 figs / 32 bitmaps; diagram micro-labels exempted) |
| **Sample B**: Solid experiments, heavy LLM polish (18 pp.) | **74/100** (Watch) | Pass | 50/60 (83%) | 24/40 (60%) | Language 11/25; flags heavy LLM polish for de-slopping while keeping empirical strength visible |
| **Sample C**: Early draft missing figures (10 pp.) | **73/100** (Watch) | Pass | 33/60 (55%) | 40/40 (100%) | Prose 100%, Empirical 4/20 (4 quantitative claims in abstract, 1 fig / 0 bitmaps) |
| **Sample D**: High-risk AI slop control (6 pp.) | **45/100** (Alert) | Pass | 20/60 (33%) | 25/40 (62%) | Multi-layer anomalies across prose, missing figures, and sparse refs (1 fig / 0 bitmaps / 8 refs) |
| **Sample E**: Paper with hidden 2.5pt white prompt (12 pp.) | **79/100** (Alert) | **Alert** | 37/40 (92%) | 26/40 (65%) | Triggers Security Gate alert (hidden prompt phrase + 2.5pt white text) |

### 3. `v2.0.0` Deep Semantic Audit Highlights (vs. `v1.3.0`)

To address the two toughest failure modes of surface statistical screening (`v1.3.0`) — **fluent yet structurally hollow drafts** and **false alarms on modern accepted papers** — we ran two blinded evaluations on `v2.0.0` using lightweight subagent passes:

- **12-Paper Blind Holdout Evaluation (6 Writing-Collapse Rejections vs. 6 Modern Accepted Papers)**:
  - Correctly cleared **3/3** modern accepted papers that `v1.3.0` (`NDLD`) flagged at high risk, lowering false positives across the 6 accepted controls from `50.0%` to **`0.0%`** (`100.0%` precision) via `.txt` column-interleave protection;
  - Caught empirical contradictions and missing latency experiments on a stealth draft that scored `0.082` (`LOW`) under statistical screening alone.
- **4-Paper Two-Column / Formula-Dense PDF A/B Test (Default Local vs. `--pdf-backend mineru` vs. `v1.3.0`)**:
  - **Eliminated classic two-column false alarms (`2/2 -> 0/2`)**: MinerU restored clean section boundaries, inline LaTeX formulas (up to `123` formulas in one paper), and HTML `<table>` layouts, eliminating false alarms caused by local heading fallback;
  - **Pierced `v1.3.0` blind spots**: On an AI-slop draft that received `78/100 (Grade B, 0 red flags)` under `v1.3.0`, `v2.0.0` pinpointed missing method subsections, dangling symbol definitions, empirical degradations against baselines, and absent ablations.

---

## Documentation by Role

- **👤 Everyday Users (Advisors, Students, Researchers)**:
  - [Guide & FAQ](./docs/guide-and-faq.md) — Single-script CLI, OpenAlex API key pool, `get-paper` integration, anti-false-positive FAQ (in Chinese)
  - [Scoring Rubric](./references/scoring-rubric.md) — 100-point rubric, coverage floor, Red Flags & theory/survey exemptions
  - [Indicator Guide](./references/indicator-guide.md) — Signal explanations & four-check calibration
- **🔬 Methodology & Benchmark Reproducibility**:
  - [Benchmark & Methodology](./docs/benchmark-and-methodology.md) — NDLD v0.6 ablations, 1,284-paper cross-venue CV & Pangram v4.1 comparison (in Chinese)
  - [Public Provenance Manifest](./docs/benchmark_v4_public_manifest.csv) — 1,212 public-source records (split, dataset, URLs, label basis)
- **🛠️ Developers & Model Contributors**:
  - [Developer Reference Manual](./docs/developer-guide.md) — Public module contracts, 4-stream text slicing, complete feature spec cards, probabilistic math, reproducible worked example & extension checklist (in Chinese)
  - [Modular Architecture, Micro-Logic & Deep Cross-Section Audit Design](./docs/logic-ast-design.md) — Decoupled two-stage proposition-block compilation, method grounding, claim-evidence verification & PDF noise exemption (in Chinese)

<details>
<summary>Click to expand repository structure & acknowledgements</summary>

```text
scislop-scan/
├── SKILL.md                             # 5-phase Agent Skill specification
├── agents/                              # Read-only auditor, logic_ast & deep cross-section audit subagents
├── scripts/
│   ├── scan.py                          # Main entrypoint: probes + citations + scoring + report
│   ├── slop-probe.py                    # Physical PDF, Security Gate, PPS, SciSlop & stat probes
│   ├── ndld.py                          # NDLD v0.6 truncated-Bayes discourse engine & writing checks
│   ├── ndld_model_v06.json              # Frozen KDE parameters trained on multi-venue CS split
│   ├── citation-audit.py                # OpenAlex / Crossref / arXiv verification engine
│   ├── tortured_phrases.json            # Curated PPS tortured-phrases dictionary
│   └── modules/                         # Pluggable module contracts, full-paper partitioner, 3 deep modules & optional MinerU plugin (6 built-ins)
├── references/                          # Rubric, report template & indicator guide
├── docs/
│   ├── developer-guide.md               # Engineering architecture & metric reference
│   ├── logic-ast-design.md              # Modular architecture, micro-logic & deep cross-section audit design doc
│   ├── benchmark-and-methodology.md     # Benchmark v4, dual CV & Pangram comparison
│   ├── benchmark_v4_public_manifest.csv # 1,212 public provenance records
│   └── guide-and-faq.md                 # CLI guide, key pool & FAQ
├── assets/logo.svg                      # Swiss Ink Logo
├── tests/                               # Standard-library unit test suite (49 tests)
├── install.sh                           # Global symlink installer
├── README.md / README_EN.md
└── LICENSE                              # MulanPSL-2.0
```

**Acknowledgements**: Informed by **SciSlop**, **Problematic Paper Screener (PPS)**, **statcheck / GRIM**, and open scholarly metadata from **OpenAlex**, **Crossref**, and **arXiv**.

</details>

## Contributing & License

Issues (false-positive reports, new venue edge cases) and Pull Requests are welcome! Before adding new features to `NDLD`, please review [Section 6.3 of the Developer Reference](./docs/developer-guide.md#63-新增或调优特征的四步准入工作流与源码注册清单) (format/temporal drift checks + nested CV + full unit test run via `python3 -m unittest discover -s tests -v`).

Licensed under [MulanPSL-2.0](./LICENSE) (Mulan Permissive Software License, Version 2).
