#!/usr/bin/env python3
"""logic_ast 确定性切片器：定位 Abstract / Introduction / Related Work 并切分标注 S1..Sn."""

import pathlib
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

_MODULES_DIR = str(pathlib.Path(__file__).resolve().parent.parent)
if _MODULES_DIR not in sys.path:
    sys.path.insert(0, _MODULES_DIR)

from base import clean_raw_text  # noqa: E402


SLICE_SCHEMA_VERSION = "logic-slice-v0.1"

# 常见会议页眉/审查水印/首页作者机构脚注噪声行（仅从切片文本中清洗，不参与计句）
_BOILERPLATE_LINE_RE = re.compile(
    r"(?i)^\s*(?:"
    r"(?:published|accepted|under\s+review|submitted)\s+as\s+a\s+conference\s+paper\b.*|"
    r"preprint\.?\s*(?:under\s+review\.?)?|"
    r"arxiv:\d{4}\.\d{4,5}(?:v\d+)?.*|"
    r"proceedings\s+of\s+the\s+.*|"
    r"\d{1,3}\s+under\s+review\s+.*|"
    r"(?:equal\s+contribution|corresponding\s+author|correspondence\s+to\s*:).*|"
    r"[0-9*†‡,\s'\"]*(?:institute|university|department|laboratory|college|school|center|centre|academy)\b[^.]{0,140}$|"
    r"[^.]{0,100}\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b[^.]{0,50}"
    r")$"
)

# 正文末尾截断标记（References / Appendix / 声明节，兼容 Markdown 标题前缀）
_TAIL_CUT_RE = re.compile(
    r"(?im)^\s*(?:#{1,6}\s+)?(?:\d{1,2}\.?\s+|[IVX]{1,4}\.?\s+)?"
    r"(?:references|bibliography|acknowledg(?:e)?ments?|broader\s+impacts?|"
    r"ethics\s+statement|reproducibility\s+statement|author\s+contributions?|"
    r"appendix|appendices|supplementary\s+material)\s*$"
)

# 全大写 Small Caps 标题中的单字母拆分修复（如 `I NTRODUCTION` -> `INTRODUCTION`、`A BSTRACT` -> `ABSTRACT`）
_SMALL_CAPS_A_RE = re.compile(
    r"\bA\s+(BSTRACT|PPENDIX|PPENDICES|CKNOWLEDG(?:E)?MENTS?|PPROACH|NALYSIS|LGORITHMS?|RCHITECTURE)\b"
)
_SMALL_CAPS_I_RE = re.compile(r"\bI\s+(NTRODUCTION|MPLEMENTATION|MPACT)\b")
_SMALL_CAPS_OTHER_RE = re.compile(r"\b([B-HJ-Z])\s+([A-Z]{2,})\b")


def _normalize_heading_line(line: str) -> str:
    """规范化 Markdown 标题标记与 PDF 提取时产生的小型大写（Small Caps）首字母空格行."""
    s = line.strip()
    if not s:
        return s
    s = re.sub(r"^#{1,6}\s+", "", s).strip()
    if len(s) > 4 and ((s.startswith("**") and s.endswith("**")) or (s.startswith("__") and s.endswith("__"))):
        s = s[2:-2].strip()
    if not s or len(s) > 85:
        return s
    # 仅在整行以大写字母为主（无常规连续小写词）时尝试拼接，防止误伤正常英文句子
    if re.search(r"[a-z]{2,}", s):
        return s
    s = _SMALL_CAPS_A_RE.sub(lambda m: "A" + m.group(1), s)
    s = _SMALL_CAPS_I_RE.sub(lambda m: "I" + m.group(1), s)
    s = _SMALL_CAPS_OTHER_RE.sub(r"\1\2", s)
    return s


# 顶层章节标题识别模式：覆盖有编号（1 / 1. / I.）与独立无编号行
_HEADING_PREFIX = r"(?:(?P<num>\d{1,2}|[IVX]{1,4})\.?\s+)?"
_ABSTRACT_HEAD_RE = re.compile(
    r"(?im)^\s*(?:abstract|a\s*bstract)\s*(?:[:.\-\u2014\u2013]\s*(?P<rest>.*))?$"
)
_INTRO_HEAD_RE = re.compile(
    rf"(?im)^\s*{_HEADING_PREFIX}(?:introduction|1\s+introduction)\s*$"
)
_RW_HEAD_RE = re.compile(
    rf"(?im)^\s*{_HEADING_PREFIX}(?:related\s+works?|prior\s+works?|literature\s+review|"
    r"background\s+and\s+related\s+works?|related\s+work\s+and\s+background|"
    r"preliminaries\s+and\s+related\s+works?)\s*$"
)

# 任何可能标志着进入下一主章节的标题（用于界定 Introduction / Related Work 结束边界）
_NUMBERED_TOP_HEAD_RE = re.compile(
    r"^\s*(?:(?P<num>\d{1,2}|[IVX]{1,4})\.?)\s+(?P<title>[A-Z][A-Za-z0-9\-\s,&:/()]{2,65})\s*$"
)
_BARE_SECTION_HEAD_RE = re.compile(
    r"(?i)^\s*(?:preliminaries|background|methodology|methods?|protocol\s+and\s+methods?|"
    r"proposed\s+(?:method|framework|approach|system)|the\s+[a-z0-9\-]+\s+method|"
    r"approach|framework|problem\s+(?:formulation|statement|setup|setting)|"
    r"system\s+(?:design|overview|architecture|model)|overview|"
    r"experimental\s+setup|experiments?|evaluation|results?|discussion|limitations?|conclusion(?:s)?|"
    r"conclusions?\s+and\s+future\s+work|summary)\s*$"
)

# 句首显式连接词分类映射（按长短语优先排序）
_CONNECTIVE_RULES: List[Tuple[re.Pattern, str]] = [
    (
        re.compile(
            r"^(On the other hand|In contrast|Even though|Although|Nevertheless|Nonetheless|"
            r"However|Conversely|Instead|Yet|While|Whereas|Despite|Though|Rather)\b",
            re.I,
        ),
        "contrast",
    ),
    (
        re.compile(
            r"^(As a result|To this end|To address|To overcome|To mitigate|To bridge|To solve|"
            r"Therefore|Consequently|Accordingly|Hence|Thus|Because|Since)\b",
            re.I,
        ),
        "cause",
    ),
    (
        re.compile(
            r"^(In addition|Furthermore|Moreover|Additionally|Similarly|Likewise|Besides|Also)\b",
            re.I,
        ),
        "addition",
    ),
    (
        re.compile(
            r"^(In particular|For example|For instance|In fact|Specifically|Notably|Importantly|Indeed)\b",
            re.I,
        ),
        "elaboration",
    ),
]

_BARE_ANAPHORA_HEAD_RE = re.compile(r"^(?:This|These|Those|Such|It|They)\b")


_ABBREV_SAFE_RE = re.compile(
    r"(?:\b(?:et\s+al|e\.g|i\.e|Fig|Figs|Eq|Eqs|Sec|Secs|Tab|Ref|Refs|Vol|No|vs|cf|Prof|Dr|[A-Z])\.|\d\.\d)"
)


def _is_extraction_noisy(sent_text: str) -> bool:
    """判定句子是否带有明显的双栏拼接错位、括号截断或 OCR 重复连字噪声."""
    if not sent_text:
        return False
    # 1. 剥离标准缩写和小数点后，句子中部仍出现 `. [a-z]{2,}`（常见于双栏或页眉穿插拼接）
    masked = _ABBREV_SAFE_RE.sub("<SAFE>", sent_text)
    if re.search(r"[.!?]\s+[a-z]{2,}\b", masked):
        return True
    # 2. 圆括号/方括号严重不配对（OCR 截断引用常见）
    if abs(sent_text.count("(") - sent_text.count(")")) >= 2:
        return True
    if abs(sent_text.count("[") - sent_text.count("]")) >= 2:
        return True
    # 3. 明显 OCR 重复连字或重复所有格碎片（如 `re- re-training`、`'s 's`）
    if re.search(r"\b([a-z]{2,6})-\s+\1-?|'s\s+'s", sent_text, re.I):
        return True
    return False


def _detect_explicit_connective(sent_text: str) -> Optional[Dict[str, str]]:
    s = sent_text.strip()
    for rx, rel in _CONNECTIVE_RULES:
        m = rx.match(s)
        if m:
            return {"word": m.group(1), "expected_rel": rel}
    return None


def _detect_column_interleave_risk(
    sentences: List[Dict[str, Any]],
    raw_text: str,
) -> Tuple[bool, List[str]]:
    """检测纯 .txt 等预提取文本是否存在双栏交错混排风险."""
    total = len(sentences)
    if total == 0:
        return False, []
    noisy_cnt = sum(1 for s in sentences if s.get("extraction_noisy"))
    noisy_ratio = noisy_cnt / max(1, total)
    hyphen_space_cnt = len(re.findall(r"\b[a-z]{2,}-\s+[a-z]{2,}\b", raw_text or ""))
    glued_heading_cnt = sum(
        1 for s in sentences if re.search(r"--\s*\d+\s+[A-Z][a-z]+", s.get("text", ""))
    )

    suspected = (noisy_cnt >= 4 and noisy_ratio >= 0.08) and (
        hyphen_space_cnt >= 4 or glued_heading_cnt >= 1
    )
    signals: List[str] = []
    if noisy_cnt:
        signals.append(f"noisy={noisy_cnt}/{total} ({noisy_ratio:.1%})")
    if hyphen_space_cnt:
        signals.append(f"hyphen_breaks={hyphen_space_cnt}")
    if glued_heading_cnt:
        signals.append(f"glued_headings={glued_heading_cnt}")
    return suspected, signals


def _strip_tail_sections(cleaned: str) -> str:
    """在文末参考文献/致谢/附录处安全截断，避免误入非正文部分."""
    lines = cleaned.splitlines()
    kept = []
    total_lines = len(lines)
    for idx, ln in enumerate(lines):
        norm_ln = _normalize_heading_line(ln)
        # References / Appendix 只在全文 35% 之后生效，防止误伤首页脚注或目录
        if idx >= total_lines * 0.35 and _TAIL_CUT_RE.match(norm_ln):
            break
        if _BOILERPLATE_LINE_RE.match(ln):
            continue
        kept.append(ln)
    return "\n".join(kept)


def _merge_split_numbered_headings(text: str) -> str:
    """将 `1.\nIntroduction` 或 `1.1\n\nC ONTRIBUTIONS` 这类跨行章节编号与标题行合并."""
    return re.sub(
        r"(?m)^(\s*(?:\d{1,2}(?:\.\d{1,2})?|[IVX]{1,4})\.?)\s*\n+\s*([A-Z][A-Za-z\-\s&]{2,50}\s*)$",
        r"\1 \2",
        text,
    )


def _classify_heading(line: str) -> Optional[Tuple[str, str]]:
    """判断单行是否为大节标题，返回 (kind, inline_rest)。

    kind 取值: "abstract" | "introduction" | "related_work" | "other"
    """
    s = _normalize_heading_line(line)
    if not s or len(s) > 120:
        return None

    m_abs = _ABSTRACT_HEAD_RE.match(s)
    if m_abs:
        return "abstract", (m_abs.group("rest") or "").strip()

    # 若出现明显句末标点且不带章节编号，通常是正文句子而非标题
    if s.endswith((".", "?", "!")) and not re.match(r"^(?:\d{1,2}|[IVX]{1,4})\.?\s+", s):
        return None

    if _INTRO_HEAD_RE.match(s):
        return "introduction", ""

    if _RW_HEAD_RE.match(s):
        return "related_work", ""

    # 排除子章节编号（如 `1.1 Motivation`、`2.3 Notation`），避免提前打断大节
    if re.match(r"^\d{1,2}\.\d+", s):
        return None

    m_num = _NUMBERED_TOP_HEAD_RE.match(s)
    if m_num:
        title = m_num.group("title").strip()
        if not title.endswith(".") and len(title.split()) <= 8:
            # 确认不是类似 "100 samples were tested" 的正文句
            if re.match(r"^\d{3,}", s):
                return None
            return "other", ""

    if _BARE_SECTION_HEAD_RE.match(s):
        return "other", ""

    # 识别 ICLR Small Caps 格式化的全大写非编号独立节标题（如 `OUR APPROACH` / `PROBLEM FORMULATION`）
    if (
        re.fullmatch(r"[A-Z][A-Z0-9\s\-&:/]{3,55}", s)
        and len(s.split()) <= 6
        and s != _normalize_heading_line(line)
        and "CONTRIBUTIONS" not in s
    ):
        # 仅当原始行含 Small Caps 空格且不像子标题 `CONTRIBUTIONS` 时，判作新顶层节以安全结束前一节
        if re.search(r"\b(?:METHOD|APPROACH|FRAMEWORK|EXPERIMENT|SETUP|EVALUATION|MODEL|RESULT|DISCUSSION|CONCLUSION|PRELIMINAR|THEORY|DESIGN|OVERVIEW|ARCHITECTURE)\b", s):
            return "other", ""

    return None


def _extract_section_texts(cleaned: str) -> Tuple[Dict[str, str], bool]:
    """扫描清洗后的全文，提取 abstract / introduction / related_work 原文块."""
    prepared = _merge_split_numbered_headings(_strip_tail_sections(cleaned))
    lines = prepared.splitlines()

    buckets: Dict[str, List[str]] = {
        "abstract": [],
        "introduction": [],
        "related_work": [],
    }
    current: Optional[str] = None
    seen_sections: List[str] = []

    for ln in lines:
        hd = _classify_heading(ln)
        if hd is not None:
            kind, inline_rest = hd
            if kind in buckets:
                current = kind
                if kind not in seen_sections:
                    seen_sections.append(kind)
                if inline_rest:
                    buckets[kind].append(inline_rest)
            else:
                current = None
            continue

        if current is not None:
            buckets[current].append(ln)

    result = {k: "\n".join(v).strip() for k, v in buckets.items() if "\n".join(v).strip()}
    fallback_used = False

    # 兜底：若极少数文本缺乏标准大节标题，取正文靠前部分作为 introduction 以保证可审计
    if not result:
        body = prepared.strip()
        if body:
            result["introduction"] = body[:12000]
            fallback_used = True

    return result, fallback_used


def _has_bare_anaphora(sent_text: str) -> bool:
    return bool(_BARE_ANAPHORA_HEAD_RE.match(sent_text.strip()))


_MD_IMAGE_LINE_RE = re.compile(r"^!\[[^\]]*\]\([^)]*\)\s*$")
_HTML_TABLE_BLOCK_RE = re.compile(r"(?is)<table\b.*?</table>")
_HTML_TABLE_TAG_RE = re.compile(r"(?i)</?(?:table|tbody|thead|tfoot|tr|td|th)\b[^>]*>")


def _split_clean_sentences(block_text: str) -> List[str]:
    """按段落规范断句，并过滤过短、图片占位、HTML表格及孤立图注标签堆."""
    if not block_text:
        return []

    block_text = _HTML_TABLE_BLOCK_RE.sub("\n\n", block_text)

    abbrev_map = [
        (r"\b(et\s+al)\.", r"\1<DOT>"),
        (r"\b(e\.g)\.", r"\1<DOT>"),
        (r"\b(i\.e)\.", r"\1<DOT>"),
        (r"\b(Fig|Figs|Eq|Eqs|Sec|Secs|Tab|Ref|Refs|Vol|No|vs|cf|Prof|Dr)\.", r"\1<DOT>"),
        (r"\b([A-Z])\.", r"\1<DOT>"),
        (r"(\d)\.(\d)", r"\1<DOT>\2"),
    ]

    out: List[str] = []
    # 按空行分段断句，避免流程图短标签块拼接成正常句子
    paragraphs = re.split(r"\n\s*\n+", block_text)
    for para in paragraphs:
        norm = re.sub(r"\s+", " ", para).strip()
        if not norm:
            continue
        if _MD_IMAGE_LINE_RE.match(norm):
            continue
        if _HTML_TABLE_TAG_RE.search(norm):
            norm = _HTML_TABLE_TAG_RE.sub(" ", norm)
            norm = re.sub(r"\s+", " ", norm).strip()
            if not norm:
                continue
        # 若段落整体像 `Figure 1:` / `Table 2:` 题注，跳过以免干扰正文逻辑链分析
        if re.match(r"^(?:Figure|Fig\.|Table|Algorithm)\s+\d+\s*[:.]", norm):
            continue

        protected = norm
        for pat, rep in abbrev_map:
            protected = re.sub(pat, rep, protected)

        raw_sents = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])", protected)
        for raw_s in raw_sents:
            s = raw_s.replace("<DOT>", ".").strip()
            if not s:
                continue
            words = re.findall(r"[A-Za-z]+", s)
            if len(words) < 5:
                continue
            non_ws = len(re.sub(r"\s+", "", s))
            alpha_chars = sum(len(w) for w in words)
            if non_ws > 0 and (alpha_chars / non_ws) < 0.45 and len(words) < 12:
                continue
            out.append(s)
    return out


def slice_paper_for_logic(
    raw_text: str,
    paper_id: str = "",
    max_abs: int = 20,
    max_intro: int = 55,
    max_rw: int = 55,
    max_total: int = 120,
) -> Dict[str, Any]:
    """将论文抽取并切片为 `logic-slice-v0.1` 结构，附带 S1..Sn 句号与句首连接词/回指标记."""
    cleaned = clean_raw_text(raw_text or "")
    sec_texts, fallback_used = _extract_section_texts(cleaned)

    limits = {
        "abstract": max_abs,
        "introduction": max_intro,
        "related_work": max_rw,
    }
    ordered_sections = ("abstract", "introduction", "related_work")

    sentences: List[Dict[str, Any]] = []
    sections_found: List[str] = []
    section_counts: Dict[str, int] = {"abstract": 0, "introduction": 0, "related_work": 0}
    noisy_sentence_count = 0
    truncated = False
    idx = 0

    for sec in ordered_sections:
        txt = sec_texts.get(sec, "")
        if not txt:
            continue
        sec_sents = _split_clean_sentences(txt)
        if not sec_sents:
            continue
        sections_found.append(sec)

        sec_cap = limits[sec]
        if len(sec_sents) > sec_cap:
            sec_sents = sec_sents[:sec_cap]
            truncated = True

        for s in sec_sents:
            if len(sentences) >= max_total:
                truncated = True
                break
            idx += 1
            sid = f"S{idx}"
            noisy = _is_extraction_noisy(s)
            if noisy:
                noisy_sentence_count += 1
            sentences.append(
                {
                    "id": sid,
                    "section": sec,
                    "text": s,
                    "explicit_connective": _detect_explicit_connective(s),
                    "has_bare_anaphora": _has_bare_anaphora(s),
                    "extraction_noisy": noisy,
                }
            )
            section_counts[sec] += 1

        if len(sentences) >= max_total:
            break

    interleave_suspected, interleave_signals = _detect_column_interleave_risk(sentences, raw_text or "")

    return {
        "schema_version": SLICE_SCHEMA_VERSION,
        "paper_id": paper_id,
        "sections_found": sections_found,
        "section_counts": section_counts,
        "total_sentences": len(sentences),
        "noisy_sentence_count": noisy_sentence_count,
        "column_interleave_suspected": interleave_suspected,
        "interleave_signals": interleave_signals,
        "truncated": truncated,
        "fallback_slicing": fallback_used,
        "sentences": sentences,
    }
