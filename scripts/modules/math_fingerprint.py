#!/usr/bin/env python3
"""第一层零成本公式与符号指纹探针 (Math & Formal-Packaging Fingerprint).

提取 7 项公式与形式化结构信号；单独触发时仅作提示并建议联动 `method_grounding`，
当与 `NDLD >= REVIEW` 形成双共振（`>= 2` 项信号）时，在 `scan.py` 第 4 维联动扣分并触发 WATCH。
"""

from collections import Counter
import os
import re
from typing import Any, Dict, List, Optional, Tuple
import unicodedata

try:
    import fitz  # type: ignore
except Exception:  # pragma: no cover - PyMuPDF 缺失时优雅降级为纯文本特征
    fitz = None

REF_HEAD_RE = re.compile(r"^\s*References\s*$", re.I)
REF_SEARCH_RE = re.compile(r"(?:^|\n)\s*References\s*(?:\n|$)", re.I)
EXP_HEAD_RE = re.compile(
    r"(?:^|\n)\s*(?:\d+(?:\.\d+)?\s+)?(?:Experiments?|Empirical\s+(?:Evaluation|Study|Results?)|Numerical\s+(?:Experiments?|Results?|Examples?)|Toy\s+Experiment|Evaluation)\s*(?:\n|$)",
    re.I,
)
APP_HEAD_RE = re.compile(r"(?:^|\n)\s*(?:Appendix|A\s+[A-Z][a-z]+)", re.M)

GREEK_RE = re.compile(r"[α-ωΑ-Ω]")
GREEK_OR_SUB_RE = re.compile(
    r"(?:[α-ωΑ-Ω](?:_[a-zA-Z0-9]+|[0-9]+|′|')?|\b[A-Z]_[A-Za-z0-9]{1,4}\b|\b[a-z]_[A-Za-z0-9]{1,4}\b)"
)

DECL_CORE_RE = re.compile(
    r"(?:^|\n)\s*(Theorem|Lemma|Proposition|Corollary)\s+(\d+(?:\.\d+)?)\s*(?:\(([^)\n]{2,80})\))?\s*[.:]",
    re.M,
)
TITLE_BUZZ_RE = re.compile(
    r"\b(?:soundness|exact|optimal(?:ity)?|guarantee[sd]?|equivalence|collapse|unified|unifying|principled|certif(?:ied|icate)|auditable|consistency|provable|recovery|robustness|completeness|preservation|non-?promotion)\b",
    re.I,
)

STANDALONE_EQNO_RE = re.compile(r"^\s*\((\d{1,3})\)\s*$")
INLINE_EQNO_RE = re.compile(r"^(.{4,160}?)\((\d{1,3})\)\s*$")
NUM_EQ_LINE_RE = re.compile(r"(?:^|\n)(.{6,140}?\(\d{1,3}\))\s*$", re.M)
MATH_CHAR_RE = re.compile(r"(?:=|≤|≥|∈|→|⇒|∑|∏|∫|:=|≜|≈|∼|α|β|γ|θ|λ|μ|σ|ω|∇|‖)")
EXPLICIT_EQ_REF_RE = re.compile(r"\b(?:Eqs?\.?|Equations?)\s*\(?(\d{1,3})\)?", re.I)
WHERE_EXPLAIN_RE = re.compile(r"\b(?:where|here|let|denote[sd]?|with|such\s+that|for\s+any)\b", re.I)

CHAIN_REL_RE = re.compile(r"(?:=|≤|≥|≈|∼|⇒|≜|:=)")
CHAIN_TABLE_NUM_RE = re.compile(r"(?:±|\d+\.\d+\s+\d+\.\d+\s+\d+\.\d+|^\s*\d+\s*%\s*$)")
CHAIN_PROSE_CONN_RE = re.compile(
    r"\b(?:summarized|shown|reported|observed|find|found|obtain|table|figure|section|respectively|when|while|because|although|however|moreover)\b",
    re.I,
)


def _strip_toc_and_refs(raw_text: str) -> str:
    if not raw_text:
        return ""
    lines = [ln for ln in raw_text.splitlines() if "....." not in ln and ". . . ." not in ln]
    txt = "\n".join(lines)
    m_ref = REF_SEARCH_RE.search(txt)
    return txt[: m_ref.start()] if m_ref else txt


def _extract_pdf_physical_subscripts(pdf_path: str, max_pages: int = 35) -> Dict[str, Any]:
    """使用 PyMuPDF 真实字号与基线偏移提取物理下标特征（跳过页眉页脚、目录与 References 之后）."""
    if fitz is None or not pdf_path or not os.path.isfile(pdf_path):
        return {"available": False}

    try:
        doc = fitz.open(pdf_path)
    except Exception:
        return {"available": False}

    page_dicts = []
    size_hist: Counter = Counter()
    body_pages_text: List[str] = []
    try:
        n_scan = min(len(doc), max_pages)
        for i in range(n_scan):
            page = doc[i]
            h = page.rect.height
            raw_txt = page.get_text("text")
            lines_txt = [ln for ln in raw_txt.splitlines() if "....." not in ln and ". . . ." not in ln]
            stop_here = False
            for ln in lines_txt:
                if i >= 4 and REF_HEAD_RE.match(ln):
                    stop_here = True
                    break

            d = page.get_text("dict")
            page_dicts.append((page.rect.width, h, d))
            for blk in d.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for line in blk.get("lines", []):
                    y0, y1 = line["bbox"][1], line["bbox"][3]
                    if y0 < 45 or y1 > h - 45:
                        continue
                    for sp in line.get("spans", []):
                        t = sp.get("text", "").strip()
                        if len(t) >= 2:
                            size_hist[round(sp.get("size", 10.0), 1)] += len(t)

            if stop_here:
                kept = []
                for ln in lines_txt:
                    if REF_HEAD_RE.match(ln):
                        break
                    kept.append(ln)
                body_pages_text.append("\n".join(kept))
                break
            body_pages_text.append("\n".join(lines_txt))
    finally:
        doc.close()

    body_size = size_hist.most_common(1)[0][0] if size_hist else 10.0
    sub_texts: List[str] = []
    sub_sym_pairs: List[str] = []
    complex_samples: List[str] = []
    reconstructed_lines: List[str] = []

    for pw, h, d in page_dicts:
        page_row_items: List[Tuple[float, float, float, str]] = []
        for blk in d.get("blocks", []):
            if blk.get("type") != 0:
                continue
            for line in blk.get("lines", []):
                y0, y1 = line["bbox"][1], line["bbox"][3]
                if y0 < 45 or y1 > h - 45:
                    continue
                spans = [sp for sp in line.get("spans", []) if sp.get("text", "").strip()]
                if not spans:
                    continue
                line_plain = "".join(sp.get("text", "") for sp in spans)
                if "....." in line_plain or REF_HEAD_RE.match(line_plain):
                    continue

                ln_nfkc = " ".join(unicodedata.normalize("NFKC", line_plain).split())
                if ln_nfkc:
                    lx0, _, lx1, _ = line["bbox"]
                    page_row_items.append((lx0, lx1, 0.5 * (y0 + y1), ln_nfkc))

                idx = 0
                while idx < len(spans):
                    base = spans[idx]
                    b_sz = base.get("size", body_size)
                    b_txt = base.get("text", "").strip()
                    b_mid = 0.5 * (base["bbox"][1] + base["bbox"][3])
                    b_orig_y = base.get("origin", (0, base["bbox"][3]))[1]

                    if b_sz >= 0.72 * body_size and b_txt and re.search(r"[A-Za-zα-ωΑ-Ω\)\]]$", b_txt):
                        j = idx + 1
                        sub_parts: List[str] = []
                        while j < len(spans):
                            cand = spans[j]
                            c_sz = cand.get("size", body_size)
                            c_txt = cand.get("text", "").strip()
                            c_mid = 0.5 * (cand["bbox"][1] + cand["bbox"][3])
                            c_orig_y = cand.get("origin", (0, cand["bbox"][3]))[1]
                            is_smaller = 0.38 * body_size <= c_sz <= 0.84 * b_sz
                            is_lower = (c_orig_y > b_orig_y + 0.08 * b_sz) or (c_mid > b_mid + 0.14 * b_sz)
                            if is_smaller and is_lower and c_txt and len(c_txt) <= 24:
                                sub_parts.append(c_txt)
                                j += 1
                            else:
                                break
                        if sub_parts:
                            joined_sub = "".join(sub_parts).strip(" ,.;")
                            if joined_sub and re.search(r"[A-Za-z0-9α-ωΑ-Ω]", joined_sub) and len(joined_sub) <= 20:
                                sub_texts.append(joined_sub)
                                base_tok_m = re.search(r"([A-Za-zα-ωΑ-Ω])$", b_txt)
                                base_ch = base_tok_m.group(1) if base_tok_m else b_txt[-1]
                                sym_pair = f"{base_ch}_{joined_sub}"
                                sub_sym_pairs.append(sym_pair)
                                if (len(joined_sub) >= 3 or re.search(r"[,:;+\-]", joined_sub)) and len(complex_samples) < 6:
                                    if sym_pair not in complex_samples:
                                        complex_samples.append(sym_pair)
                            idx = j
                            continue
                    idx += 1

        page_row_items.sort(key=lambda item: (round(item[2] / 3.0), item[0]))
        ri = 0
        while ri < len(page_row_items):
            cx0, cx1, cym, ctxt = page_row_items[ri]
            rj = ri + 1
            while rj < len(page_row_items):
                nx0, nx1, nym, ntxt = page_row_items[rj]
                if abs(nym - cym) > 5.0:
                    break
                is_eqno = bool(STANDALONE_EQNO_RE.match(ntxt))
                gap = nx0 - cx1
                two_col_prose = (cx1 < pw * 0.50 and nx0 > pw * 0.48 and gap > pw * 0.04 and not is_eqno)
                if two_col_prose:
                    break
                if is_eqno or gap < 35:
                    ctxt = ctxt + " " + ntxt
                    cx1 = max(cx1, nx1)
                    rj += 1
                else:
                    break
            reconstructed_lines.append(ctxt)
            ri = rj

    body_txt = "\n".join(body_pages_text)
    words = len(re.findall(r"[A-Za-z0-9']+", body_txt))
    wk = max(1.0, words / 1000.0)
    complex_cnt = sum(1 for s in sub_texts if len(s) >= 3 or re.search(r"[,:;+\-]", s))
    return {
        "available": True,
        "pages_scanned": len(body_pages_text),
        "body_words_pdf": words,
        "n_subs": len(sub_texts),
        "unique_sub_sym_per_1k": round(len(set(sub_sym_pairs)) / wk, 3),
        "complex_sub_per_1k": round(complex_cnt / wk, 3),
        "complex_sub_samples": complex_samples,
        "body_text_pdf": body_txt,
        "reconstructed_lines": reconstructed_lines,
    }


def _extract_chain_bloat_metrics(lines: List[str]) -> Tuple[int, Optional[float], List[str]]:
    """提取逐步展开公式链块数与‘越展越膨胀’比例（排除普通散文数值行与表格行）."""
    clean_lines = [unicodedata.normalize("NFKC", ln).strip() for ln in lines]

    def _is_deriv_line(ln: str) -> bool:
        if not ln or len(ln) > 140:
            return False
        if CHAIN_TABLE_NUM_RE.search(ln) or CHAIN_PROSE_CONN_RE.search(ln):
            return False
        rels = CHAIN_REL_RE.findall(ln)
        if not rels:
            return False
        words_alpha = re.findall(r"\b[a-z]{3,}\b", ln)
        if len(words_alpha) > 6:
            return False
        starts_rel = bool(re.match(r"^(?:=|≤|≥|≈|∼|⇒|≜|:=)", ln))
        ends_eqno = bool(INLINE_EQNO_RE.match(ln))
        return starts_rel or ends_eqno or len(rels) >= 2

    chains: List[Tuple[bool, str]] = []
    i = 0
    n = len(clean_lines)
    while i < n:
        ln = clean_lines[i]
        if _is_deriv_line(ln):
            block = [ln]
            j = i + 1
            gap_words = 0
            while j < n and gap_words <= 18:
                nxt = clean_lines[j]
                if not nxt:
                    j += 1
                    continue
                if _is_deriv_line(nxt):
                    block.append(nxt)
                    gap_words = 0
                    j += 1
                else:
                    w_cnt = len(nxt.split())
                    if gap_words + w_cnt <= 18 and not re.match(r"^(?:Proof|Theorem|Lemma|Proposition|Figure|Table|\d+\.)", nxt):
                        gap_words += w_cnt
                        j += 1
                    else:
                        break
            rel_cnt = sum(len(CHAIN_REL_RE.findall(b)) for b in block)
            if len(block) >= 2 or rel_cnt >= 2:
                joined_block = " | ".join(block)
                segs = [s.strip() for s in re.split(r"(?:=|≤|≥|≈|∼|⇒|≜|:=)", " ".join(block)) if s.strip()]
                grows = len(segs) >= 2 and len(segs[-1]) > len(segs[0]) * 1.15
                chains.append((grows, joined_block[:130]))
                i = j
                continue
        i += 1

    nc = len(chains)
    if nc < 2:
        return nc, None, []
    growth_ratio = round(sum(1 for g, _ in chains if g) / nc, 3)
    samples = [snip for g, snip in chains if g][:3]
    return nc, growth_ratio, samples


def evaluate_math_signals(metrics: Dict[str, Any], ndld_tier: str = "") -> Dict[str, Any]:
    """根据已提取的指标与可选 NDLD 档位，计算 7 项公式信号共振与推荐动作."""
    signals: List[str] = []

    uniq_sub = metrics.get("unique_sub_sym_per_1k")
    uniq_greek = metrics.get("unique_greek_per_10p")
    complex_sub = metrics.get("complex_sub_per_1k")
    n_eq = int(metrics.get("n_eq_detected") or 0)
    eq_orphan = metrics.get("eq_orphan_strict_ratio")
    core_decl = int(metrics.get("core_decl_count") or 0)
    named_ratio = metrics.get("named_thm_ratio")
    buzz_ratio = metrics.get("thm_title_buzz_ratio")
    where_ratio = metrics.get("eq_where_grounded_ratio")
    exp_ret = metrics.get("math_symbol_exp_retention")
    chain_cnt = int(metrics.get("eq_chain_block_cnt") or 0)
    chain_growth = metrics.get("chain_step_growth_ratio")

    if uniq_sub is not None and uniq_greek is not None and uniq_sub >= 5.0 and uniq_greek >= 3.5:
        signals.append("SIG_SYMBOL_BLOAT")
    if complex_sub is not None and complex_sub >= 8.0:
        signals.append("SIG_COMPLEX_SUB")
    if n_eq >= 4 and eq_orphan is not None and eq_orphan >= 0.65:
        signals.append("SIG_ORPHAN_EQS")
    if core_decl >= 2 and named_ratio is not None and named_ratio >= 0.60 and buzz_ratio is not None and buzz_ratio > 0.0:
        signals.append("SIG_BUZZ_THEOREMS")
    if n_eq >= 4 and where_ratio is not None and where_ratio >= 0.50:
        signals.append("SIG_TEXTBOOK_WHERE")
    if core_decl >= 3 and exp_ret is not None and exp_ret <= 0.10:
        signals.append("SIG_EXP_SYMBOL_DROP")
    if chain_cnt >= 3 and chain_growth is not None and chain_growth >= 0.65:
        signals.append("SIG_CHAIN_BLOAT")

    hit_count = len(signals)
    nd = (ndld_tier or "").upper()
    if hit_count >= 3:
        risk_tier = "HIGH_HINT"
    elif hit_count == 2:
        risk_tier = "WATCH"
    else:
        risk_tier = "CLEAR"

    double_resonance = risk_tier in ("WATCH", "HIGH_HINT") and nd in ("REVIEW", "HIGH")

    out = dict(metrics)
    out["signals"] = signals
    out["signal_count"] = hit_count
    out["risk_tier"] = risk_tier
    out["double_resonance"] = double_resonance
    out["recommend_method_grounding"] = risk_tier in ("WATCH", "HIGH_HINT")
    return out


def analyze_math_fingerprint(
    pdf_path: str = "",
    raw_text: str = "",
    ndld_tier: str = "",
) -> Dict[str, Any]:
    """提取 7 项公式与符号指纹指标，结合 `ndld_tier` 返回共振档位与双共振联动标记."""
    phys = _extract_pdf_physical_subscripts(pdf_path) if pdf_path else {"available": False}
    text_clean = _strip_toc_and_refs(raw_text) if raw_text else (phys.get("body_text_pdf") or "")
    if not text_clean and phys.get("body_text_pdf"):
        text_clean = phys["body_text_pdf"]

    words = len(re.findall(r"[A-Za-z0-9']+", text_clean))
    wk = max(1.0, words / 1000.0)
    pages_est = phys.get("pages_scanned") if phys.get("available") else max(1, round(words / 450))
    p10 = max(0.5, float(pages_est) / 10.0)

    unique_greek_per_10p = round(len(set(GREEK_RE.findall(text_clean))) / p10, 3)

    # 定理括号标题与宏大保证词
    decls = list(DECL_CORE_RE.finditer(text_clean))
    core_decl_count = len(decls)
    named_titles = [m.group(3).strip() for m in decls if m.group(3)]
    named_thm_ratio = round(len(named_titles) / core_decl_count, 3) if core_decl_count > 0 else None
    buzz_samples: List[str] = []
    if named_titles:
        buzz_cnt = 0
        for m in decls:
            t_sub = (m.group(3) or "").strip()
            if t_sub and TITLE_BUZZ_RE.search(t_sub):
                buzz_cnt += 1
                if len(buzz_samples) < 4:
                    buzz_samples.append(f"{m.group(1)} {m.group(2)} ({t_sub})")
        thm_title_buzz_ratio = round(buzz_cnt / len(named_titles), 3)
    else:
        thm_title_buzz_ratio = 0.0 if core_decl_count > 0 else None

    # 严格编号公式 & 零引用孤立公式率
    raw_lines = text_clean.splitlines()
    eq_locs: Dict[int, int] = {}
    for idx, ln in enumerate(raw_lines):
        s = ln.strip()
        m_st = STANDALONE_EQNO_RE.match(s)
        if m_st:
            num = int(m_st.group(1))
            if 1 <= num <= 120:
                ctx = "\n".join(raw_lines[max(0, idx - 3) : min(len(raw_lines), idx + 3)])
                if MATH_CHAR_RE.search(ctx) and num not in eq_locs:
                    eq_locs[num] = idx
            continue
        m_in = INLINE_EQNO_RE.match(s)
        if m_in:
            body_part, num_s = m_in.group(1), m_in.group(2)
            num = int(num_s)
            if 1 <= num <= 120 and MATH_CHAR_RE.search(body_part) and not body_part.strip().endswith("."):
                if num not in eq_locs:
                    eq_locs[num] = idx

    eq_nums = sorted(eq_locs.keys())
    orphan_eq_samples: List[str] = []
    if len(eq_nums) >= 4:
        explicit_refs = {int(m.group(1)) for m in EXPLICIT_EQ_REF_RE.finditer(text_clean)}
        orphan_cnt = 0
        for num in eq_nums:
            decl_idx = eq_locs[num]
            found = num in explicit_refs
            if not found:
                p_re = re.compile(rf"(?<![0-9.])\({num}\)(?![0-9])")
                for j, oln in enumerate(raw_lines):
                    if abs(j - decl_idx) <= 1 or oln.strip().startswith(f"({num})"):
                        continue
                    if p_re.search(oln):
                        found = True
                        break
            if not found:
                orphan_cnt += 1
                if len(orphan_eq_samples) < 4:
                    prev_ln = raw_lines[max(0, decl_idx - 1)].strip()[:50]
                    orphan_eq_samples.append(f"({num}) [{prev_ln}]")
        eq_orphan_strict_ratio: Optional[float] = round(orphan_cnt / len(eq_nums), 3)
    else:
        eq_orphan_strict_ratio = None

    # 公式后紧跟 where/let/denote 教材腔比例
    eq_line_matches = list(NUM_EQ_LINE_RE.finditer(text_clean))
    if len(eq_line_matches) >= 3:
        grounded = 0
        for m in eq_line_matches:
            after = text_clean[m.end() : m.end() + 260]
            if WHERE_EXPLAIN_RE.search(after):
                grounded += 1
        eq_where_grounded_ratio: Optional[float] = round(grounded / len(eq_line_matches), 3)
    else:
        eq_where_grounded_ratio = None

    # 理论高频符号在实验章节留存率
    m_exp = EXP_HEAD_RE.search(text_clean)
    math_symbol_exp_retention: Optional[float] = None
    if m_exp:
        pre_exp = text_clean[: m_exp.start()]
        post_exp = text_clean[m_exp.start() :]
        m_app = APP_HEAD_RE.search(post_exp)
        exp_txt = post_exp[: m_app.start()] if m_app else post_exp
        if len(exp_txt) > 300:
            pre_counts: Dict[str, int] = {}
            for m in GREEK_OR_SUB_RE.finditer(pre_exp):
                sym = m.group(0)
                pre_counts[sym] = pre_counts.get(sym, 0) + 1
            top_syms = [s for s, c in sorted(pre_counts.items(), key=lambda x: x[1], reverse=True) if c >= 3][:15]
            if len(top_syms) >= 3:
                kept = sum(1 for s in top_syms if s in exp_txt)
                math_symbol_exp_retention = round(kept / len(top_syms), 3)

    chain_lines = phys.get("reconstructed_lines") if phys.get("available") else raw_lines
    eq_chain_block_cnt, chain_step_growth_ratio, bloat_chain_samples = _extract_chain_bloat_metrics(chain_lines)

    metrics: Dict[str, Any] = {
        "physical_subscripts_available": bool(phys.get("available")),
        "unique_sub_sym_per_1k": phys.get("unique_sub_sym_per_1k") if phys.get("available") else None,
        "complex_sub_per_1k": phys.get("complex_sub_per_1k") if phys.get("available") else None,
        "unique_greek_per_10p": unique_greek_per_10p,
        "n_eq_detected": len(eq_nums),
        "eq_orphan_strict_ratio": eq_orphan_strict_ratio,
        "core_decl_count": core_decl_count,
        "named_thm_ratio": named_thm_ratio,
        "thm_title_buzz_ratio": thm_title_buzz_ratio,
        "eq_where_grounded_ratio": eq_where_grounded_ratio,
        "math_symbol_exp_retention": math_symbol_exp_retention,
        "eq_chain_block_cnt": eq_chain_block_cnt,
        "chain_step_growth_ratio": chain_step_growth_ratio,
        "samples": {
            "complex_subs": phys.get("complex_sub_samples") or [],
            "orphan_eqs": orphan_eq_samples,
            "buzz_theorems": buzz_samples,
            "bloat_chains": bloat_chain_samples,
        },
    }
    return evaluate_math_signals(metrics, ndld_tier=ndld_tier)
