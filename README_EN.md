<div align="center">

<img src="assets/logo.svg" alt="scislop-scan logo" width="128" height="128" />

# scislop-scan

**An open-source, explainable, local-first PDF audit skill and standalone CLI for detecting AI-generated slop, fabricated citations, statistical inconsistencies, and hidden prompt injections in academic manuscripts.**

[简体中文](./README.md) | **English**

[![CI](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml/badge.svg)](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml)
[![License: MulanPSL-2.0](https://img.shields.io/badge/License-MulanPSL--2.0-blue.svg)](./LICENSE)
[![Release](https://github.com/MoyLab/scislop-scan/releases)](https://github.com/MoyLab/scislop-scan/releases)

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

- 🛡️ **Pre-Scoring Security Gate (Independent of Total Score)**: Detects hidden white text, tiny prompts, off-page coordinates, zero-width steganography, non-OCR invisible layers, and PDF metadata injections. Any hit immediately triggers `SECURITY_GATE_ALERT`, with built-in exemptions for pure-black vector diagram labels and full-page scanned OCR layers.
- ⚖️ **Strict Dual-Track Decoupling (Empirical 60 / Prose 40)**: A draft with solid experiments and heavy LLM grammar polishing keeps its empirical score high and receives a targeted `PROSE_SLOP_WARNING` for style cleanup—never conflating prose polishing with data fabrication.
- 🧠 **Explainable Offline Discourse Engine (`NDLD v0.6`)**: Goes beyond buzzword counting with **7 drift-resistant narrative/rhetorical features** + **3 human scholarly protective signals** (`tech_aside_k`, `sent_len_iqr`, `first_person_k`) fused via asymmetric Bounded-LLR Bayes, backed by a zero-floor `ungrounded_draft` safety net and zero-penalty **Writing Hygiene** (repeated in-body acronym definitions & metadiscourse filler checks).
- 🔢 **Statistical Recomputation & 3-Source Citation Verification**: Recomputes $t / F / \chi^2 / r / d_z$ test p-values and constrained GRIM granularity checks; verifies references concurrently via **OpenAlex + Crossref + arXiv** cascade, categorizing rate limits/timeouts as `LOOKUP_FAILED` rather than false accusations.
- 🔒 **Zero-Dependency Standard Library Core · CLI + Agent Skill**: Runs with Python 3.9+ stdlib alone; works either as a batch CLI tool or as a conversational **Agent Skill** inside AI coding/research assistants.
- 📋 **Four-Check Positive Calibration**: Balances automated flags with statistical consistency, negative/null results, honest limitations, and baseline activity checks to curb false alarms.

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

> **Optional Full-Text Extension**: `scislop-scan` works standalone out of the box. If [`get-paper`](https://github.com/morningD/ECNU-literature-quick-access) is also installed, Phase 5 can automatically fetch paywalled IEEE / ACM / Springer / ScienceDirect PDFs to verify suspicious baseline numbers (see [Guide & FAQ](./docs/guide-and-faq.md#3-可选扩展配套安装-get-paper-skill-解锁全文深度核查)).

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

1. **Check `Security Gate` & `Red Flags` first**: Hidden prompt injections or hard flags (`STAT_INCONSISTENCY`, `RETRACTED_CITATION`, `TORTURED_PHRASES`) deserve immediate inspection;
2. **Compare the two tracks**: High Empirical (`.../60`) paired with lower Prose (`.../40`) indicates credible work that simply needs human de-slopping rather than data doubt;
3. **Follow the Verification Checklist**: Jump directly to `#17`, the mismatched p-value, or redundant section instead of manually auditing from page 1.

---

## How It Works

```mermaid
flowchart LR
    PDF["Academic PDF"] --> Probe["scripts/slop-probe.py<br/>Layout · Security Gate · Stats/GRIM · PPS · Structure"]
    PDF --> Cite["scripts/citation-audit.py<br/>OpenAlex + Crossref + arXiv Cascade"]
    Probe --> NDLD["scripts/ndld.py (NDLD v0.6)<br/>Narrative Slicing + Bounded-LLR + Writing Hygiene"]
    Probe --> Scan["scripts/scan.py<br/>Coverage Floor + Security Gate + Dual-Track 100-pt Rubric"]
    Cite --> Scan
    NDLD --> Scan
    Scan --> Out["Markdown Audit Report & JSON"]
```

| Dimension | Max | Track | Core Signals |
| :--- | :---: | :---: | :--- |
| **1. Language Naturalness & Originality** | **25** | Prose (40) | Tortured phrases (PPS), **NDLD v0.6 discourse engine**, `prose_slop`, stopword ratio (`max(NDLD, prose_slop)` capped at 15 pts) |
| **2. Empirical & Visual Assets** | **20** | Empirical (60) | Distinct figures, bitmap count, `±` variance & random seeds (`--paper-type theory/survey` exempt) |
| **3. Statistical Consistency** | **20** | Empirical (60) | $t / F / \chi^2 / r / d_z$ p-value recomputation & constrained GRIM granularity checks |
| **4. Citation Integrity** | **20** | Empirical (60) | 3-source status machine (`VERIFIED`, `YEAR_MISMATCH`, `UNVERIFIED`, `RETRACTED`, `NON_PAPER_REF`, `LOOKUP_FAILED`) |
| **5. Structural Coherence** | **15** | Prose (40) | Cross-section 4-gram redundancy, endophoric ref density, two-way orphan sections, isolated citations |

- **How `NDLD v0.6` Prevents Modern Accepted-Paper False Positives**:  
  Older lexical lists penalized words like `comprehensive`, `systematically`, `paradigm`, and `leverage` that human scholars also use heavily after 2023—pushing `v0.5` review-tier false alarms on modern top-venue accepted papers to `50.7%`. `NDLD v0.6` retains **7 drift-resistant risk features** paired with **3 human scholarly protective signals** (`tech_aside_k` inline technical asides, `sent_len_iqr` sentence-length variation, and `first_person_k` `we/our/ours` agency) inside an **asymmetric Bounded-LLR Bayes** engine ($\alpha = 0.48$). Bounding prevents any single domain outlier (such as compliance enumerations) from triggering a `HIGH` alert while cutting modern accepted-paper false positives in half. Full math and a worked example live in [`docs/developer-guide.md`](./docs/developer-guide.md).

*Grades: `A (90–100 · CLEAR)` · `B (75–89)` · `C (60–74 · WATCH)` · `D (40–59 · ALERT)` · `F (0–39 · CRITICAL ALERT)`; `<300` words or unreadable files return `N/A`.*

---

## Benchmarks & Comparison

### 1. CS Benchmark v4 (1,284 Multi-Venue Papers) Cross-Validation & Commercial Reference

Evaluated across **ICLR (2020–2027), NeurIPS, CoRL, ICML, COLM, EMNLP, TMLR**, and multiple end-to-end AI paper generators — strictly **without using commercial detector outputs as training ground truth** (1,212 public provenance records in [`docs/benchmark_v4_public_manifest.csv`](./docs/benchmark_v4_public_manifest.csv)):

| Evaluation Slice / Comparison | NDLD v0.5 | **NDLD v0.6** | Pangram v4.1 *(Commercial Ref)* | Provenance & Notes |
| :--- | :---: | :---: | :---: | :--- |
| **5-Fold Independent CV `ROC-AUC`** (`n=672`) | 0.9889 | **0.9913** | **1.0000** *(fixed-model eval)* | Pangram-free human (`<=2022`) vs. known AI / reviewer-charged AI (`NDLD TPR@FPR<=5% = 96.6%`, `Pangram TPR@>=0.30 = 99.2%`) |
| **Benchmark v4 Blind `ROC-AUC`** (`132/211`) | 0.9802 | **0.9867** *(Full)*<br>**0.9893** *(Indep)* | **1.0000** | Pure local stdlib offline inference in milliseconds at zero cost |
| **Clean Human `FPR@HIGH`** | **0.0%** | **0.0%** (0/132) | **0.0%** (0/132) | Zero high-risk false positives; `NDLD FPR@REV = 6.1%` (down from `11.4%` in v0.5) |
| **Modern Top-Venue Accept (150) `FPR@REV`** | **50.7%** | **25.3%** | **1.3%** *(>=0.30)* | **Cuts NDLD false alarms in half** (`EMNLP23: 16.7%`, `ICML25: 23.3%`, `TMLR: 20.0%`); Pangram flags `16.7%` (25/150) at `>=0.05` (light polishing) |
| **Reviewer T2 Writing Collapse vs. Modern Accept** | 0.4964 | **0.5904** | **0.7965** | Re-aligns scoring with real ICLR peer-reviewer collapse feedback (`T2, n=170`) |

> **How do `scislop-scan` and commercial neural detectors complement each other?**
> - For `5-Fold`, the fixed-weight commercial API is evaluated directly across the exact same 672 samples (`1.0000±0.0000` across the 5 folds) without retraining; on `Modern Accept (150)`, Pangram hits `2/150 (1.3%)` at `>=0.30` and `25/150 (16.7%)` at `>=0.05`, reflecting light LLM copy-editing in real recent publications.
> - Commercial neural APIs excel at fine-grained token classification but remain cloud-bound, paid black boxes. `scislop-scan` provides **zero-upload, zero-cost, 1-second white-box triage** while covering **Security Gate, statistical verification, 3-source citation audits, and sentence-level writing diagnostics** that pure text detectors leave untouched. See [`docs/benchmark-and-methodology.md`](./docs/benchmark-and-methodology.md).

### 2. End-to-End 5-Manuscript Audit Comparison

Tested with default settings (`--max-refs 25 --workers 2`; Sample E in offline `--no-cite` mode):

| Manuscript Type (Anonymized) | Score | Gate | Empirical Track | Prose Track | Key Observed Signals |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Sample A**: Standard empirical paper (23 pp.) | **88/100** (`B · CLEAR`) | `PASS` | 50/60 (83%) | 38/40 (95%) | Language 25/25, Empirical 20/20 (11 figs / 32 bitmaps; thumbnail tiny text exempted) |
| **Sample B**: Solid experiments, heavy LLM polish (18 pp.) | **74/100** (`C · WATCH`) | `PASS` | 50/60 (83%) | 24/40 (60%) | Language 11/25, triggers `PROSE_SLOP_WARNING` while keeping empirical strength visible |
| **Sample C**: Early draft missing figures (10 pp.) | **73/100** (`C · WATCH`) | `PASS` | 33/60 (55%) | 40/40 (100%) | Prose 100%, Empirical 4/20 (4 quantitative claims in abstract, 1 fig / 0 bitmaps) |
| **Sample D**: High-risk AI slop control (6 pp.) | **45/100** (`D · ALERT`) | `PASS` | 20/60 (33%) | 25/40 (62%) | `MULTI_LAYER_SLOP_RESONANCE` + `PROSE_SLOP_WARNING` (1 fig / 0 bitmaps / 8 refs) |
| **Sample E**: Paper with hidden 2.5pt white prompt (12 pp.) | **79/100** (`B · ALERT`) | **`ALERT`** | 37/40 (92%) | 26/40 (65%) | Triggers `SECURITY_GATE_ALERT` (`injection_phrases + white_text + tiny_text 2.5pt`) |

---

## Documentation by Role

- **👤 Everyday Users (Advisors, Students, Researchers)**:
  - [Guide & FAQ](./docs/guide-and-faq.md) — Single-script CLI, OpenAlex API key pool, `get-paper` integration, anti-false-positive FAQ (in Chinese)
  - [Scoring Rubric](./references/scoring-rubric.md) — 100-point rubric, coverage floor, Red Flags & theory/survey exemptions
  - [Indicator Guide](./references/indicator-guide.md) — Signal explanations & four-check calibration
- **🔬 Methodology & Benchmark Reproducibility**:
  - [Benchmark & Methodology](./docs/benchmark-and-methodology.md) — NDLD v0.6 ablations, 1,284-paper CS Benchmark v4 CV & Pangram v4.1 comparison (in Chinese)
  - [Public Provenance Manifest](./docs/benchmark_v4_public_manifest.csv) — 1,212 public-source records (split, dataset, URLs, label basis)
- **🛠️ Developers & Model Contributors**:
  - [Developer Reference Manual](./docs/developer-guide.md) — Public module contracts, 4-stream text slicing, 10+3+2 feature spec cards, Bounded-LLR math, reproducible worked example & extension checklist (in Chinese)

<details>
<summary>Click to expand repository structure & acknowledgements</summary>

```text
scislop-scan/
├── SKILL.md                             # 5-phase Agent Skill specification
├── agents/scislop-auditor.md            # Isolated read-only deep-audit subagent
├── scripts/
│   ├── scan.py                          # Main entrypoint: probes + citations + scoring + report
│   ├── slop-probe.py                    # Physical PDF, Security Gate, PPS, SciSlop & stat probes
│   ├── ndld.py                          # NDLD v0.6 Bounded-LLR Bayes engine & Writing Hygiene
│   ├── ndld_model_v06.json              # Frozen KDE parameters trained on CS Benchmark v4
│   ├── citation-audit.py                # OpenAlex / Crossref / arXiv verification engine
│   └── tortured_phrases.json            # Curated PPS tortured-phrases dictionary
├── references/                          # Rubric, report template & indicator guide
├── docs/
│   ├── developer-guide.md               # Engineering architecture & metric reference
│   ├── benchmark-and-methodology.md     # Benchmark v4, dual CV & Pangram comparison
│   ├── benchmark_v4_public_manifest.csv # 1,212 public provenance records
│   └── guide-and-faq.md                 # CLI guide, key pool & FAQ
├── assets/logo.svg                      # Swiss Ink Logo
├── tests/                               # Standard-library unit test suite (29 tests)
├── install.sh                           # Global symlink installer
├── README.md / README_EN.md
└── LICENSE                              # MulanPSL-2.0
```

**Acknowledgements**: Informed by **SciSlop**, **Problematic Paper Screener (PPS)**, **statcheck / GRIM**, and open scholarly metadata from **OpenAlex**, **Crossref**, and **arXiv**.

</details>

## Contributing & License

Issues (false-positive reports, new venue edge cases) and Pull Requests are welcome! Before adding new features to `NDLD`, please review [Section 6.3 of the Developer Reference](./docs/developer-guide.md#63-新增或调优特征的四步准入工作流与源码注册清单) (format/temporal drift checks + nested CV + full unit test run via `python3 -m unittest discover -s tests -v`).

Licensed under [MulanPSL-2.0](./LICENSE) (Mulan Permissive Software License, Version 2).
