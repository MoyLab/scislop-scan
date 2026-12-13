<div align="center">

<img src="assets/logo.svg" alt="scislop-scan logo" width="128" height="128" />

# scislop-scan

**A quantitative, explainable PDF audit skill and standalone CLI for detecting AI-generated "slop", fabricated citations, statistical inconsistencies, tortured phrases, and hidden prompt injections in academic manuscripts.**

[简体中文](./README.md) | **English**

[![CI](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml/badge.svg)](https://github.com/MoyLab/scislop-scan/actions/workflows/ci.yml)
[![License: MulanPSL-2.0](https://img.shields.io/badge/License-MulanPSL--2.0-blue.svg)](./LICENSE)
[![Release](https://github.com/MoyLab/scislop-scan/releases)](https://github.com/MoyLab/scislop-scan/releases)

</div>

Built for advisors, PIs, and researchers pre-screening student drafts or group-meeting manuscripts. Instead of an opaque "AI probability %", local deterministic scripts extract measurable signals first and output a **Pre-Scoring Security Gate + 100-Point Rubric + Empirical-vs-Prose Dual Track + Actionable Verification Checklist**. **Pre-screening & alerting only — never generates peer-review scores or misconduct verdicts.**

---

## 1. Sample Audit Output

Running `python3 scripts/scan.py sample_submission.pdf` generates a structured report rendered natively like this:

---

> ### SciSlop Manuscript Health & AI Slop Audit Report (Summary)
> - Documents scanned: 1 (`paper_type: auto`) · Average Health Score: **62/100** (`WATCH`: 1 · Security Gate Alerts: `0`)
> - Citation audit scope: Up to first 25 references per paper (OpenAlex + Crossref + arXiv)

#### 1. `sample_submission.pdf`
**Score: 62/100 (Grade: C · WATCH)**
> **Security Gate: `PASS`** — No hidden prompt injection or invisible layers detected · pages=10, fonts=18
> Dual-Track Breakdown: Empirical & Integrity **38/60 (63%)** · Prose & Originality **24/40 (60%)**

| Dimension | Score | Measured Metrics | Evidence / Deduction |
| :--- | :---: | :--- | :--- |
| Language Naturalness & Originality | 13/25 | `tortured=0, ai_w=1.8/1k, part=2.2/1k, neg=1.9/1k, hyph=19.4/1k, stop=0.331` | High LLM buzzwords, participle tails, and negative parallelisms |
| Empirical & Visual Assets | 15/20 | `figs=4, bitmaps=2, qual=1, ±=0, seeds=3` | Claims multi-seed runs (`seeds=3`) with zero `±` variance reported |
| Statistical Consistency | 8/20 | `stat=1/2, incon=1, abs_nums=6` | 1/2 inconsistency: `t(28)=1.42`, reported `p=0.012` (recomputed `0.167`) |
| Citation Integrity | 15/20 | `refs=24, audited=24, VER=21, YM=1, UNV=1, RET=0, NON=1, LF=0` | 1/24 high-confidence mismatch (`#17`); 1 >=2-year deviation (`#9`) |
| Structural Coherence | 11/15 | `redund=0.36, endo=2.1/1k, orphan=0.30, cite_iso=0.58` | Elevated cross-section 4-gram redundancy (`0.36 >= 0.35`) |

- **Red Flags**: `STAT_INCONSISTENCY: 1 statistical/GRIM mathematical contradiction detected`
- **Four-Check Calibration**: Stat consistency (1 discrepancy to verify) · Negative results (manual check) · Limitations (manual check) · Reference activity (`VERIFIED=21, UNVERIFIED=1, RETRACTED=0`)
- **Verification Checklist**:
  1. **[Stat Consistency]** Re-check `t(28)=1.42, p=0.012` (two-tailed theoretical `p=0.167`) against raw data;
  2. **[Empirical Assets]** Request raw multi-seed training logs (`seeds=3` claimed with `±=0`);
  3. **[Citations]** Inspect unverified `#17` and year-mismatched `#9` (preprint vs. proceedings year or hallucinated entry);
  4. **[Coherence]** Review Sections 4–5 for repetitive template phrasing (`redund=0.36`).

---

## 2. Quick Installation & Usage

### Prerequisites

- **Python 3.9+** (standard library only; **no Node.js required**, **no API keys required**; optional OpenAlex key pool supported for high-volume batches — see [Guide & FAQ](./docs/guide-and-faq.md))
- **PDF Backend (`pymupdf` recommended, or `poppler`)**: `pip install pymupdf` (or `brew install poppler` / `sudo apt-get install poppler-utils`)

### Install

- **Option A · Skills CLI** (supports Claude Code, Antigravity, OpenCode, Codex, Cursor, etc.):
  ```bash
  npx skills add MoyLab/scislop-scan
  ```
- **Option B · Git Clone + Multi-Agent Global Symlink** (`--with-agent` also installs the read-only `scislop-auditor` subagent):
  ```bash
  git clone https://github.com/MoyLab/scislop-scan.git ~/.agents/skills/scislop-scan
  cd ~/.agents/skills/scislop-scan && ./install.sh --with-agent
  ```

### Common CLI Commands

```bash
# Single PDF full audit (Markdown report)
python3 scripts/scan.py path/to/paper.pdf

# Batch directory scan (includes cross-paper provenance checks)
python3 scripts/scan.py path/to/submissions_dir/ --out audit_report.md

# Pure theory or survey paper (exempts bitmap & qualitative figure deductions)
python3 scripts/scan.py theory_paper.pdf --paper-type theory

# Offline mode (skips online citation checks; scales remaining 80 pts to 100)
python3 scripts/scan.py paper.pdf --no-cite
```

> **Optional Full-Text Extension**: `scislop-scan` works fully standalone. If [`get-paper`](https://github.com/morningD/ECNU-literature-quick-access) is also installed in your environment, Phase 5 can automatically fetch paywalled IEEE / ACM / Springer / ScienceDirect PDFs to verify suspicious baseline numbers (see [Guide & FAQ](./docs/guide-and-faq.md#3-可选扩展配套安装-get-paper-skill-解锁全文深度核查)).

---

## 3. Scoring Architecture

- **Pre-Scoring Security Gate (0 pts, alerts immediately)**: Scans for white text, tiny text (exempts legitimate pure-black thumbnails), off-page text, zero-width steganography, non-OCR invisible layers/OCG, and metadata injections. Any hit immediately triggers `SECURITY_GATE_ALERT`. Missing local backends are surfaced via `probe_partial`.
- **Coverage Floor & Resilience**: Empty/corrupted PDFs score `N/A (UNREADABLE · ALERT)` rather than misleadingly passing; drafts under 300 words or missing structural/statistical denominators score `N/A (INSUFFICIENT_TEXT · WATCH)`; rate-limited or timed-out citation queries are tagged `LOOKUP_FAILED` instead of being penalized as fake references.

| Dimension | Max | Track | Core Signals |
| :--- | :---: | :---: | :--- |
| **1. Language Naturalness & Originality** | **25** | Prose (40) | Tortured phrases (PPS), **NDLD v0.5 (Bounded-LLR Bayes discourse detector)**, `prose_slop`, stopword ratio |
| **2. Empirical & Visual Assets** | **20** | Empirical (60) | Distinct figures, bitmap count, qualitative keywords, `±` variance & random seeds |
| **3. Statistical Consistency** | **20** | Empirical (60) | $t / F / \chi^2 / r / d_z$ recomputation & constrained GRIM checks |
| **4. Citation Integrity** | **20** | Empirical (60) | OpenAlex / Crossref / arXiv verification (`VERIFIED`, `YM`, `UNV`, `RET`, `NON_PAPER`, `LOOKUP_FAILED`) |
| **5. Structural Coherence** | **15** | Prose (40) | Cross-section 4-gram redundancy, endophoric ref density, orphan sections, citation isolation |

- **NDLD v0.5 Principles (Explainable Narrative Discourse & Coherence Engine)**: Extracts 8 format-invariant cross-source features calibrated across 822 multi-source CS papers (including decoupled long-clause `prose_colon_k` vs. short structural labels like `Risk 1:`/`RQ1:`, adjacent topic disconnect `adj_jaccard_low_ratio`, `jump`, participle tails, neg-parallelism, rule-of-three, and LLM academic vocabulary). Uses **Bounded-LLR Bayes** (clipping per-feature log-likelihood ratios to $\pm 1.4$ so no single domain outlier triggers false alarms) combined with a zero-false-positive ungrounded-reference net (`ungrounded_draft`) and zero-penalty **Writing Hygiene** (repeated body `Full (ACR)` definitions, metadiscourse fillers, and protective `tech_aside_k`). Full details: [`docs/benchmark-and-methodology.md`](./docs/benchmark-and-methodology.md).

*Grades: `A (90–100 · CLEAR)` · `B (75–89)` · `C (60–74 · WATCH)` · `D (40–59 · ALERT)` · `F (0–39 · CRITICAL ALERT)`. Full specification: [`references/scoring-rubric.md`](./references/scoring-rubric.md).*

---

## 4. Benchmarks & Evaluation

### 4.1 CS Benchmark v3 Blind Evaluation (822 Multi-Source Papers · NDLD v0.5)

Evaluated directly with the production `scripts/ndld.py` on a strictly frozen, zero-overlap **246-paper blind test set** (57 pre-ChatGPT unpolluted human CS papers vs. 189 AI papers spanning 6 heterogeneous generation regimes; 750 public source records listed in [`docs/benchmark_v3_public_manifest.csv`](./docs/benchmark_v3_public_manifest.csv)):

| Metric / Test Slice | NDLD v0.4 | **NDLD v0.5** | Provenance & Notes |
| :--- | :---: | :---: | :--- |
| **Blind Test ROC-AUC** | 0.8782 | **0.9882** | 57 clean human vs. 189 6-source AI blind split |
| **Clean Human `FPR@HIGH`** | **0.0%** (0/57) | **0.0%** (0/57) | Zero high-risk false positives (`Author_7`: **0/7** at both `REV` and `HIGH`) |
| **Clean Human `FPR@REV`** | 19.3% (11/57) | **10.5%** (6/57) | Calibrated strictly at `train_neg P95` |
| **6-Source `Macro-TPR@REV`** | 83.3% | **97.5%** | `FARS` **100%** (72/72) · `Agents4Science CS` **97.8%** (87/89) · `AI-Sci/AgentLab` **100%** (12/12) |
| **Hardest Wild Slice (`ICLR 2027` Explicit AI)** | 25.0% (4/16) | **87.5%** (14/16) | `nielsr/iclr-2027-reviews` withdrawn/low-rated submissions with explicit reviewer AI charges |

### 4.2 End-to-End 5-Manuscript Audit Comparison

Tested with default settings (`--max-refs 25 --workers 2`; Sample E in offline `--no-cite` mode):

| Manuscript Type (Anonymized) | Score | Gate | Empirical Track | Prose Track | Key Observed Signals |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Sample A**: Standard empirical paper (23 pp.) | **88/100** (`B · CLEAR`) | `PASS` | 50/60 (83%) | 38/40 (95%) | Language 25/25, Empirical 20/20 (11 figs / 32 bitmaps; thumbnail tiny text exempted) |
| **Sample B**: Solid experiments, heavy LLM polish (18 pp.) | **74/100** (`C · WATCH`) | `PASS` | 50/60 (83%) | 24/40 (60%) | Language 11/25, triggers `PROSE_SLOP_WARNING` while keeping empirical strength visible |
| **Sample C**: Early draft missing figures (10 pp.) | **73/100** (`C · WATCH`) | `PASS` | 33/60 (55%) | 40/40 (100%) | Prose 100%, Empirical 4/20 (4 quantitative claims in abstract, 1 fig / 0 bitmaps) |
| **Sample D**: High-risk AI slop control (6 pp.) | **45/100** (`D · ALERT`) | `PASS` | 20/60 (33%) | 25/40 (62%) | `MULTI_LAYER_SLOP_RESONANCE` + `PROSE_SLOP_WARNING` (1 fig / 0 bitmaps / 8 refs) |
| **Sample E**: Paper with hidden 2.5pt white prompt (12 pp.) | **79/100** (`B · ALERT`) | **`ALERT`** | 37/40 (92%) | 26/40 (65%) | Triggers `SECURITY_GATE_ALERT` (`injection_phrases + white_text + tiny_text 2.5pt`) |

---

## 5. Documentation & Structure

- [docs/benchmark-and-methodology.md](./docs/benchmark-and-methodology.md) — NDLD v0.5 Bounded-LLR Bayes methodology & 822-paper Benchmark v3 evaluation details (in Chinese)
- [docs/benchmark_v3_public_manifest.csv](./docs/benchmark_v3_public_manifest.csv) — Sanitized provenance manifest of 750 public-source papers (IDs, datasets, URLs, label bases)
- [docs/guide-and-faq.md](./docs/guide-and-faq.md) — Single-script CLI, OpenAlex key pool, `get-paper` integration, anti-false-positive FAQ, unit tests (in Chinese)
- [references/scoring-rubric.md](./references/scoring-rubric.md) — 100-point rubric, coverage floor, Red Flags & exemptions
- [references/indicator-guide.md](./references/indicator-guide.md) — Signal explanations & four-check calibration
- [references/report-template.md](./references/report-template.md) — Report template
- [SKILL.md](./SKILL.md) — 5-phase Agent Skill specification (`scripts/ndld.py` + `scripts/ndld_model_v05.json`)

**Acknowledgements**: Informed by **SciSlop**, **Problematic Paper Screener (PPS)**, **statcheck / GRIM**, and open scholarly metadata from **OpenAlex**, **Crossref**, and **arXiv**.

## License

[MulanPSL-2.0](./LICENSE) (Mulan Permissive Software License, Version 2)
