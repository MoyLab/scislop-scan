#!/usr/bin/env python3
"""method_grounding 切片器：抽取 Abstract+Intro 承诺、Method 正文、定理前提块、核心公式链与实验设置片段."""

import pathlib
import re
import sys
from typing import Any, Dict, List

_MODULES_DIR = str(pathlib.Path(__file__).resolve().parent.parent)
if _MODULES_DIR not in sys.path:
    sys.path.insert(0, _MODULES_DIR)

from section_partitioner import partition_paper_sections  # noqa: E402

METHOD_SLICE_VERSION = "method-slice-v0.3"

_THEOREM_BLOCK_RE = re.compile(
    r"(?:^|\n)\s*((?:Theorem|Proposition|Lemma|Corollary|Definition|Assumption)\s+\d+(?:\.\d+)?(?:\s*\([^)\n]{2,80}\))?\s*[.:].+?)(?=\n\s*(?:Proof|Theorem|Proposition|Lemma|Corollary|Definition|Assumption|\d+(?:\.\d+)?\s+[A-Z]|Figure|Table|Remark|Algorithm|References)|\Z)",
    re.S,
)
_CHAIN_REL_RE = re.compile(r"(?:=|≤|≥|≈|∼|⇒|≜|:=)")
_MATH_SYM_RE = re.compile(r"[α-ωΑ-Ω=≤≥≠≈∼∈∉⊆⊂∪∩∀∃⇒⇔↦→←∑∏∫∂∇‖⊥△≜:=±×·]")


def _extract_formula_chains(method_text: str, raw_text: str = "", limit: int = 5) -> List[str]:
    """从 Method 正文抽取包含多步展开链或核心公式的高信息密度窗口（带前后上下文）."""
    src = method_text or raw_text or ""
    lines = [ln.strip() for ln in src.splitlines() if ln.strip() and "....." not in ln and ". . . ." not in ln]
    scored = []
    idx = 0
    while idx < len(lines):
        ln = lines[idx]
        rels = len(_CHAIN_REL_RE.findall(ln))
        syms = len(_MATH_SYM_RE.findall(ln))
        has_eqno = bool(re.search(r"\(\d{1,3}\)\s*$", ln))
        if rels >= 1 and (syms >= 3 or has_eqno or rels >= 2) and len(ln) <= 160:
            w_start = max(0, idx - 2)
            w_end = min(len(lines), idx + 5)
            k = idx + 1
            while k < len(lines) and k < idx + 6:
                if len(_CHAIN_REL_RE.findall(lines[k])) >= 1 and len(lines[k]) <= 160:
                    w_end = min(len(lines), k + 3)
                    k += 1
                else:
                    break
            win_lines = lines[w_start:w_end]
            math_score = sum(len(_CHAIN_REL_RE.findall(x)) * 2 + len(_MATH_SYM_RE.findall(x)) for x in win_lines)
            scored.append((math_score, w_start, w_end, "\n".join(win_lines)))
            idx = w_end
            continue
        idx += 1

    scored.sort(key=lambda x: x[0], reverse=True)
    chosen = []
    for sc, ws, we, txt in scored:
        if any(not (we <= cws or ws >= cwe) for _, cws, cwe, _ in chosen):
            continue
        chosen.append((sc, ws, we, txt))
        if len(chosen) >= limit:
            break
    chosen.sort(key=lambda x: x[1])
    return [txt[:650] for _, _, _, txt in chosen]


def _extract_theorem_blocks(raw_text: str, limit: int = 10) -> List[str]:
    lines = [ln for ln in (raw_text or "").splitlines() if "....." not in ln and ". . . ." not in ln]
    clean = "\n".join(lines)
    blocks: List[str] = []
    seen = set()
    for m in _THEOREM_BLOCK_RE.finditer(clean):
        blk = " ".join(m.group(1).split())
        if len(blk) < 35 or len(blk) > 1000:
            continue
        head = blk[:40]
        if head in seen:
            continue
        seen.add(head)
        blocks.append(blk[:850])
        if len(blocks) >= limit:
            break
    return blocks


def extract_method_slice(
    raw_text: str,
    paper_id: str = "",
    max_promise_chars: int = 12000,
    max_method_chars: int = 22000,
    max_exp_chars: int = 6000,
) -> Dict[str, Any]:
    """切分论文并打包供方法落地核查的 `method-slice-v0.2` 结构."""
    part = partition_paper_sections(raw_text or "")
    secs = part["sections"]

    promise_parts = []
    if secs.get("abstract"):
        promise_parts.append("[ABSTRACT]\n" + secs["abstract"])
    if secs.get("introduction"):
        promise_parts.append("[INTRODUCTION]\n" + secs["introduction"])
    promises_full = "\n\n".join(promise_parts).strip()

    method_full = (secs.get("method") or "").strip()
    exp_full = (secs.get("experiments") or "").strip()

    promises_truncated = len(promises_full) > max_promise_chars
    method_truncated = len(method_full) > max_method_chars
    exp_truncated = len(exp_full) > max_exp_chars

    promises_text = promises_full[:max_promise_chars].rstrip() if promises_truncated else promises_full
    method_text = method_full[:max_method_chars].rstrip() if method_truncated else method_full
    experiments_setup_text = exp_full[:max_exp_chars].rstrip() if exp_truncated else exp_full

    theorem_blocks = _extract_theorem_blocks(raw_text or "", limit=10)
    formula_chains = _extract_formula_chains(method_full, raw_text=raw_text or "", limit=5)

    return {
        "schema_version": METHOD_SLICE_VERSION,
        "paper_id": paper_id,
        "promises_text": promises_text,
        "method_text": method_text,
        "theorem_blocks": theorem_blocks,
        "formula_chains": formula_chains,
        "experiments_setup_text": experiments_setup_text,
        "promises_chars": len(promises_text),
        "method_chars": len(method_text),
        "experiments_chars": len(experiments_setup_text),
        "theorem_count": len(theorem_blocks),
        "formula_chain_count": len(formula_chains),
        "promises_truncated": promises_truncated,
        "method_truncated": method_truncated,
        "experiments_truncated": exp_truncated,
        "fallback_partition": bool(part.get("fallback_partition")),
    }
