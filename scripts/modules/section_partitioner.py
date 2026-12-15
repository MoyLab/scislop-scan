#!/usr/bin/env python3
"""全篇科研论文章节切分器：稳定切分 abstract / introduction / related_work / method / experiments / conclusion."""

import pathlib
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

_MODULES_DIR = str(pathlib.Path(__file__).resolve().parent)
if _MODULES_DIR not in sys.path:
    sys.path.insert(0, _MODULES_DIR)

from base import clean_raw_text  # noqa: E402
from logic_ast.slicer import (  # noqa: E402
    _merge_split_numbered_headings,
    _normalize_heading_line,
    _strip_tail_sections,
)

_OPT_NUM_PREFIX = r"(?:(?:\d{1,2}|[IVX]{1,4})\.?\s+)?"

_ABSTRACT_RE = re.compile(
    r"(?i)^\s*(?:abstract|a\s*bstract)\s*(?:[:.\-\u2014\u2013]\s*(?P<rest>.*))?$"
)
_INTRO_RE = re.compile(rf"(?i)^\s*{_OPT_NUM_PREFIX}(?:introduction|1\s+introduction)\s*$")
_RW_RE = re.compile(
    rf"(?i)^\s*{_OPT_NUM_PREFIX}(?:related\s+works?|prior\s+works?|literature\s+review|"
    r"background\s+and\s+related\s+works?|related\s+work\s+and\s+background|"
    r"preliminaries\s+and\s+related\s+works?)\s*$"
)
_EXP_RE = re.compile(
    rf"(?i)^\s*{_OPT_NUM_PREFIX}(?:"
    r"experiments?|experimental\s+(?:setup|protocol|results?|evaluation|design|analysis)|"
    r"evaluation(?:\s+and\s+results?)?|empirical\s+(?:evaluation|results?|study|analysis)|"
    r"results?(?:\s+and\s+(?:discussion|analysis))?|"
    r"rq\s*1\b(?:\s*[:.\-]\s*.*)?|"
    r"case\s+stud(?:y|ies)(?:\s+and\s+.*)?)"
    r"\s*$"
)
_CONC_RE = re.compile(
    rf"(?i)^\s*{_OPT_NUM_PREFIX}(?:"
    r"conclusions?(?:\s+and\s+(?:future\s+work|limitations?|discussion))?|"
    r"discussion(?:\s+and\s+(?:conclusions?|limitations?))?|"
    r"limitations?(?:\s+and\s+future\s+work)?|"
    r"summary(?:\s+and\s+conclusions?)?|"
    r"future\s+work)"
    r"\s*$"
)

# 顶层任意自定义章节标题（如 `3. Flow Q-Learning` 或全大写 `REGIME BOUNDARY ALIGNMENT`）
_NUMBERED_HEAD_RE = re.compile(
    r"^\s*(?P<num>\d{1,2}|[IVX]{1,4})\.?\s+(?P<title>[A-Z][A-Za-z0-9\-\s,&/()]{2,65})\s*$"
)
_KNOWN_OTHER_BARE_RE = re.compile(
    r"(?i)^\s*(?:preliminaries|background|problem\s+(?:formulation|statement|setup|setting)|"
    r"methodology|methods?|approach|framework|overview|"
    r"proposed\s+(?:method|framework|approach|system)|"
    r"system\s+(?:design|overview|architecture|model)|"
    r"theoretical\s+analysis|theory|analysis)\s*$"
)
_TITLE_NOISE_RE = re.compile(
    r"(?i)\b(?:figure|fig\.|table|algorithm|iclr|icml|neurips|published|under\s+review|arxiv)\b"
)


def _classify_partition_heading(raw_line: str) -> Optional[Tuple[str, str, str]]:
    """识别大节标题，返回 (kind, heading_text, inline_rest) 或 None."""
    s = _normalize_heading_line(raw_line)
    if not s or len(s) > 100 or _TITLE_NOISE_RE.search(s):
        return None

    m_abs = _ABSTRACT_RE.match(s)
    if m_abs:
        return "abstract", "Abstract", (m_abs.group("rest") or "").strip()

    # 排除子节号（如 `2.1 Model`）与带句号的正常句
    if re.match(r"^\d{1,2}\.\d+", s):
        return None
    if s.endswith((".", "?", "!")) and not re.match(r"^(?:\d{1,2}|[IVX]{1,4})\.?\s+", s):
        return None

    if _INTRO_RE.match(s):
        return "introduction", s, ""
    if _RW_RE.match(s):
        return "related_work", s, ""
    if _EXP_RE.match(s):
        return "experiments", s, ""
    if _CONC_RE.match(s):
        return "conclusion", s, ""

    if _KNOWN_OTHER_BARE_RE.match(s):
        return "other", s, ""

    m_num = _NUMBERED_HEAD_RE.match(s)
    if m_num:
        title = m_num.group("title").strip()
        # 避免把 `1. unstack(A,D)` 或 `1. BLOCKSWORLD: is our...` 当成主节标题
        if ":" in title or title.endswith(".") or len(title.split()) > 8:
            return None
        if re.match(r"^\d{3,}", s):
            return None
        return "other", s, ""

    # 全大写多词自定义章节短标题（如 `EDIT SIGNATURES AND TASK UTILITY` / `REGIME BOUNDARY ALIGNMENT`，至少 2 个纯字母词以排除表格缩写）
    if (
        re.fullmatch(r"[A-Z][A-Z\s\-&/]{4,60}", s)
        and 2 <= len(s.split()) <= 7
        and all(len(w.strip("-&/")) >= 2 for w in s.split())
        and "CONTRIBUTIONS" not in s
        and not re.match(r"^(?:EXAMPLE\s+RUN|RQ\s*\d)", s)
    ):
        return "other", s, ""

    return None


def partition_paper_sections(raw_text: str) -> Dict[str, Any]:
    """将全篇论文切分为 abstract / introduction / related_work / method / experiments / conclusion."""
    cleaned = clean_raw_text(raw_text or "")
    prepared = _merge_split_numbered_headings(_strip_tail_sections(cleaned))
    lines = prepared.splitlines()

    segments: List[Dict[str, Any]] = []
    cur_kind = "frontmatter"
    cur_heading = ""
    cur_lines: List[str] = []
    headings_detected: List[Dict[str, str]] = []

    def _flush() -> None:
        txt = "\n".join(cur_lines).strip()
        if txt:
            segments.append({"kind": cur_kind, "heading": cur_heading, "text": txt})

    for ln in lines:
        hd = _classify_partition_heading(ln)
        if hd is not None:
            _flush()
            cur_kind, cur_heading, inline_rest = hd
            cur_lines = [inline_rest] if inline_rest else []
            headings_detected.append({"kind": cur_kind, "heading": cur_heading})
        else:
            cur_lines.append(ln)
    _flush()

    sections: Dict[str, str] = {
        "abstract": "",
        "introduction": "",
        "related_work": "",
        "method": "",
        "experiments": "",
        "conclusion": "",
    }
    bufs: Dict[str, List[str]] = {k: [] for k in sections}
    body_other_bufs: List[str] = []

    seen_intro = False
    seen_exp = False
    seen_conc = False

    for seg in segments:
        k = seg["kind"]
        t = seg["text"]
        if k == "frontmatter":
            continue
        if k == "abstract":
            bufs["abstract"].append(t)
        elif k == "introduction":
            seen_intro = True
            bufs["introduction"].append(t)
        elif k == "related_work":
            bufs["related_work"].append(t)
        elif k == "experiments":
            seen_exp = True
            bufs["experiments"].append(t)
        elif k == "conclusion":
            seen_conc = True
            bufs["conclusion"].append(t)
        elif k == "other":
            hdr = seg["heading"]
            block = f"[{hdr}]\n{t}" if hdr else t
            if not seen_intro:
                # 极少数标题在 intro 之前误触发，忽略或视为 frontmatter 之后等待 intro
                body_other_bufs.append(block)
            elif not seen_exp and not seen_conc:
                bufs["method"].append(block)
            elif seen_exp and not seen_conc:
                # 实验大节之后出现如 RQ2 / Ablation 等子章节标题时，归入 experiments
                bufs["experiments"].append(block)
            else:
                bufs["conclusion"].append(block)

    for k in sections:
        sections[k] = "\n\n".join(bufs[k]).strip()

    fallback_partition = False
    # 兜底：若缺乏显式 Experiments 或 Method 标题导致某区为空，从剩余非叙事/非结论正文切半分配
    if not sections["method"] or not sections["experiments"]:
        # 收集去掉 abstract/intro/related_work/conclusion 后的正文内容
        rem_parts = [
            seg["text"]
            for seg in segments
            if seg["kind"] not in ("frontmatter", "abstract", "introduction", "related_work", "conclusion")
        ]
        rem_text = "\n\n".join(rem_parts).strip()
        if not rem_text and prepared.strip():
            # 若连 intro 都没切出，直接按全篇中后段兜底
            full = prepared.strip()
            cut_start = max(len(sections["abstract"]) + len(sections["introduction"]), int(len(full) * 0.25))
            rem_text = full[cut_start:].strip()
        if rem_text:
            mid = len(rem_text) // 2
            split_idx = rem_text.find("\n\n", mid)
            if split_idx == -1:
                split_idx = rem_text.find("\n", mid)
            if split_idx == -1:
                split_idx = mid
            if not sections["method"]:
                sections["method"] = rem_text[:split_idx].strip()
                fallback_partition = True
            if not sections["experiments"]:
                sections["experiments"] = rem_text[split_idx:].strip()
                fallback_partition = True

    return {
        "sections": sections,
        "headings_detected": headings_detected,
        "fallback_partition": fallback_partition,
    }
