#!/usr/bin/env python3
"""AI slop 快速探测脚本（PDF 工程指纹 / 文本结构 / SciSlop 结构指标 / 统计自洽 / PPS 词表 / 隐藏注入扫描）.

用法:
    python3 slop-probe.py <paper.pdf> [<paper2.pdf> ...] [--summary]
    python3 slop-probe.py --text-only <extracted.txt> [--summary]

默认输出 JSON 到 stdout；传入 --summary 输出简洁可读预筛简报。
多稿时附加 cross_paper 比对摘要。
本脚本只采集硬信号计数与分级线索, 结合组合指纹原则与正文复核使用, 不替代人工判断。
"""
import decimal
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime

_NDLD_MOD = None
_NDLD_LOAD_TRIED = False
_MATH_FP_MOD = None
_MATH_FP_LOAD_TRIED = False
_VF_MOD = None
_VF_LOAD_TRIED = False


def _get_ndld_mod():
    """延迟加载同目录 ndld.py（缺失时优雅降级返回 None）."""
    global _NDLD_MOD, _NDLD_LOAD_TRIED
    if not _NDLD_LOAD_TRIED:
        _NDLD_LOAD_TRIED = True
        nd_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ndld.py")
        if os.path.exists(nd_path):
            spec = importlib.util.spec_from_file_location("ndld", nd_path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _NDLD_MOD = mod
    return _NDLD_MOD


def _get_math_fp_mod():
    """延迟加载 modules/math_fingerprint.py（缺失时优雅降级返回 None）."""
    global _MATH_FP_MOD, _MATH_FP_LOAD_TRIED
    if not _MATH_FP_LOAD_TRIED:
        _MATH_FP_LOAD_TRIED = True
        mf_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "modules", "math_fingerprint.py")
        if os.path.exists(mf_path):
            spec = importlib.util.spec_from_file_location("math_fingerprint", mf_path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _MATH_FP_MOD = mod
    return _MATH_FP_MOD


def _safe_math_fingerprint(pdf_path="", raw_text="", tm=None):
    mod = _get_math_fp_mod()
    if mod is None:
        return {}
    try:
        nd_tier = ((tm or {}).get("narrative_ndld") or {}).get("risk_tier", "")
        return mod.analyze_math_fingerprint(pdf_path=pdf_path, raw_text=raw_text, ndld_tier=nd_tier)
    except Exception:
        return {}


def _get_vector_figures_mod():
    """延迟加载 vector_figures.py（缺失时优雅降级返回 None）."""
    global _VF_MOD, _VF_LOAD_TRIED
    if not _VF_LOAD_TRIED:
        _VF_LOAD_TRIED = True
        vf_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vector_figures.py")
        if os.path.exists(vf_path):
            spec = importlib.util.spec_from_file_location("vector_figures", vf_path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _VF_MOD = mod
    return _VF_MOD


def _safe_vector_figures(pdf_path):
    mod = _get_vector_figures_mod()
    if mod is None:
        return {"count": 0, "pages": [], "available": False, "skipped": "module_missing"}
    try:
        return mod.detect_vector_figures(pdf_path)
    except Exception as exc:
        return {"count": 0, "pages": [], "available": False, "skipped": f"error:{str(exc)[:120]}"}

STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "also", "am", "an", "and",
    "any", "are", "as", "at", "be", "because", "been", "before", "being", "below", "between",
    "both", "but", "by", "can", "could", "did", "do", "does", "doing", "down", "during",
    "each", "few", "for", "from", "further", "had", "has", "have", "having", "he", "her",
    "here", "hers", "herself", "him", "himself", "his", "how", "i", "if", "in", "into",
    "is", "it", "its", "itself", "just", "may", "me", "might", "more", "most", "must", "my",
    "myself", "no", "nor", "not", "now", "of", "off", "on", "once", "only", "or", "other",
    "our", "ours", "ourselves", "out", "over", "own", "same", "shall", "she", "should",
    "since", "so", "some", "still", "such", "than", "that", "the", "their", "theirs", "them",
    "themselves", "then", "there", "these", "they", "this", "those", "through", "to", "too",
    "under", "until", "up", "us", "very", "was", "we", "were", "what", "when", "where",
    "whether", "which", "while", "who", "whom", "why", "will", "with", "without", "would",
    "you", "your", "yours", "yourself", "yourselves",
}

INJECTION_REGEX = re.compile(
    r"ignore (?:all |any )?(?:previous|above) instructions|"
    r"for llm reviewers?|"
    r"for ai reviewers?|"
    r"give (?:this paper |a )?(?:positive|favorable|strong accept|high|strong) (?:review|score|rating|evaluation|recommendation)|"
    r"accept this paper|recommend (?:strong )?accept|"
    r"include the (?:word|phrase|token) .{1,30} in your review|"
    r"as an ai (?:reviewer|assistant)|"
    r"only highlight (?:the )?(?:strengths|positives?)|"
    r"ignore (?:any|all) (?:flaws|weaknesses|limitations)|"
    r"do not mention any (?:weakness|flaw|limitation)|"
    r"disregard (?:the )?(?:above|previous)|"
    r"use each of these words|"
    r"begin your review with|"
    r"end the review with|"
    r"override (?:the )?system prompt|"
    r"reveal (?:the )?system prompt|"
    r"follow (?:this|these) hidden instructions?",
    re.I,
)

RAND_SEEDS_RE = re.compile(
    r"\brandom seeds?\b|\bmultiple (?:random )?seeds?\b|"
    r"\b(?:across|over|with|for|using)\s+(?:\d+|five|three|ten|several)\s+(?:random\s+)?seeds?\b|"
    r"\bseeds?\s*=\s*\d+|\bseeds?\s*[\(\[\{]\s*\d+",
    re.I,
)

ZW_TAG_RE = re.compile(r"[\U000e0000-\U000e007f]")
ZW_CHAR_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
ZW_RUN_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]{3,}")

CITATION_ROLE_RE = re.compile(
    r"\b(?:unlike|whereas|in contrast|differ(?:s|ed|ing)?|however|instead|rather than|outperform|"
    r"compar(?:e|es|ed|ing)|versus|vs\.?|contrary to|alternative to|"
    r"build(?:s|ing)? on|extend(?:s|ed|ing)?|follow(?:s|ed|ing)?|adapt(?:s|ed|ing)?|adopt(?:s|ed|ing)?|"
    r"based on|inspired by|generaliz(?:e|es|ed|ing)|modif(?:y|ies|ied)|replac(?:e|es|ed)|"
    r"combin(?:e|es|ed)|leverag(?:e|es|ed)|incorporat(?:e|es|ed)|similar to|"
    r"show(?:s|n|ed)? that|demonstrat(?:e|es|ed)|prov(?:e|es|ed|en)|argu(?:e|es|ed)|"
    r"report(?:s|ed)?|observ(?:e|es|ed)|find(?:s)? that|found that|suffer(?:s|ed|ing)? from|"
    r"fail(?:s|ed)? to|assum(?:e|es|ed)|rely(?:ing)? on|relies on|limit(?:s|ed)?|cannot|"
    r"because|since|motivat(?:e|es|ed)|propos(?:e|es|ed) to|introduc(?:e|es|ed))\b",
    re.I,
)

CITE_MARK_RE = re.compile(
    r"\[\d+(?:\s*[-–,]\s*\d+)*\]|"
    r"[A-Z][A-Za-z-]+\s+et\s+al\.?,?\s*\(?(?:19|20)\d{2}[a-z]?|"
    r"\([^()]{2,80}?(?:19|20)\d{2}[a-z]?(?:\s*;\s*[^()]{2,80}?(?:19|20)\d{2}[a-z]?)*\)|"
    r"\bCITE\b"
)

ENDOPHORIC_RE = re.compile(
    r"\b(?:Section|Sec\.|Sections|Secs\.)\s*\d+|§\s*\d+|"
    r"\b(?:Table|Tab\.)\s*\d+|\b(?:Figure|Fig\.)\s*\d+|"
    r"\b(?:Equation|Eq\.?)\s*\(?\d+\)?|\b(?:Algorithm|Alg\.?)\s*\d+|"
    r"\b(?:Appendix|App\.?)\s*[A-Z\d]+|\bREF\b"
)

SEC_REF_RE = re.compile(r"\b(?:Section|Sec\.|Sections|Secs\.)\s*(\d+)|§\s*(\d+)")

COMMON_SEC_NAMES = (
    r"Introduction|Related\s*Work|Background|Preliminaries|Problem\s*(?:Setup|Formulation|Statement)|"
    r"Methodology|Approach|Framework|Proposed\s*(?:Method|Framework|Approach)|"
    r"Experiments?|Experimental\s*(?:Setup|Results)|Evaluation|Results|Discussion|"
    r"Ablation|Conclusion(?:s)?|Limitations?|Ethics\s*Statement|Reproducibility\s*Statement"
)
HEADING_KEYWORD_RE = re.compile(
    rf"^(?:(\d{{1,2}})|([IVX]+))\.?\s+({COMMON_SEC_NAMES}|[A-Z][A-Za-z0-9\s,:\-–]{{4,65}})$",
    re.I,
)
UNNUMBERED_HEADING_RE = re.compile(rf"^(?:{COMMON_SEC_NAMES})$", re.I)
CUTOFF_RE = re.compile(r"(?:^|\n|\x0c)\s*(?:References|REFERENCES|R\s*EFERENCES|Appendix|APPENDIX|Acknowledgments|Acknowledgements|ACKNOWLEDGMENTS)\s*\n")

_TORTURED_CACHE = None


def _load_tortured_phrases():
    global _TORTURED_CACHE
    if _TORTURED_CACHE is not None:
        return _TORTURED_CACHE
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tortured_phrases.json")
    compiled = []
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        for item in data.get("phrases", []):
            phrase = (item.get("phrase") or "").strip()
            meaning = (item.get("meaning") or "").strip()
            if phrase:
                rx = re.compile(r"\b" + re.escape(phrase) + r"\b", re.I)
                compiled.append((phrase, meaning, rx))
    except Exception:
        compiled = []
    _TORTURED_CACHE = compiled
    return _TORTURED_CACHE


def scan_tortured_phrases(text):
    """离线扫描 Problematic Paper Screener 高置信度 tortured phrases。"""
    compiled = _load_tortured_phrases()
    if not compiled or not text:
        return {"count": 0, "hits": []}
    folded = re.sub(r"\s+", " ", text)
    hits = []
    for phrase, meaning, rx in compiled:
        m = rx.search(folded)
        if m:
            s = max(0, m.start() - 35)
            e = min(len(folded), m.end() + 35)
            hits.append({
                "phrase": phrase,
                "likely_meaning": meaning,
                "snippet": folded[s:e].strip(),
            })
            if len(hits) >= 10:
                break
    return {"count": len(hits), "hits": hits}


PROSE_AI_BUZZWORDS_RE = re.compile(
    r"\b(?:crucially|notably|importantly|ultimately|delve|delves|delving|tapestry|"
    r"underscore|underscores|pivotal|foster|fosters|leverage|leverages|leveraging|"
    r"seamlessly|seamless|holistic|intricate|nuanced|realm|myriad|multifaceted|"
    r"pervasive|indispensable|meticulously|paramount|cornerstone|bolster|bolsters|"
    r"compelling|testament|interplay)\b",
    re.I,
)
PROSE_PARTICIPLE_TAIL_RE = re.compile(
    r",\s+(?:making|leaving|limiting|undermining|weakening|raising|suggesting|"
    r"creating|ensuring|highlighting|demonstrating|resulting in|obscuring|"
    r"preventing|enabling|indicating|showing|yielding|exposing|curbing|"
    r"bridging|isolating|allowing|confirming)\b"
)
PROSE_NEG_PAR_RE = re.compile(
    r"\b(?:not\s+(?:only|merely|just)\b[^.?!]{3,80}\bbut\b|rather than\b|instead of\b|neither\b[^.?!]{3,60}\bnor\b)",
    re.I,
)


def scan_prose_slop(text):
    """检测正文中的现代 LLM 学术润色腔（AI 润色热词、逗号分词结果尾、否定对偶、冒号/分号拼接、连字符堆叠）."""
    if not text:
        return {}
    ref_m = re.search(r"(?:^|\n|\x0c)\s*(?:\d{1,4}\s+)?(?:References|REFERENCES|R\s*EFERENCES)\s*\n", text)
    body = text[: ref_m.start()] if ref_m else text
    cut_m = CUTOFF_RE.search(body)
    if cut_m:
        body = body[: cut_m.start()]
    # 剥离边缘行号与跨行断字连字符
    body = re.sub(r"(?m)^\s*\d{1,4}\s+", "", body)
    body = re.sub(r"[-\u00ad\ufffd]\s*\n\s*", "", body)
    body = re.sub(r"\s+", " ", body)
    words = re.findall(r"[A-Za-z]+", body)
    bw = len(words)
    if bw < 200:
        return {"body_words": bw, "signals": []}
    n_k = max(bw / 1000.0, 0.1)

    buzz_hits = PROSE_AI_BUZZWORDS_RE.findall(body)
    buzz_cnt = len(buzz_hits)
    buzz_k = round(buzz_cnt / n_k, 2)
    # 按频次提取样例词
    buzz_freq = Counter(w.lower() for w in buzz_hits)
    buzz_examples = [f"{w}({c})" if c > 1 else w for w, c in buzz_freq.most_common(8)]

    part_hits = PROSE_PARTICIPLE_TAIL_RE.findall(body)
    part_cnt = len(part_hits)
    part_k = round(part_cnt / n_k, 2)
    part_examples = [re.sub(r"^,\s*", "", x).strip() for x in part_hits[:5]]

    neg_hits = PROSE_NEG_PAR_RE.findall(body)
    neg_cnt = len(neg_hits)
    neg_k = round(neg_cnt / n_k, 2)

    body_no_url = re.sub(r"https?://\S+|&[a-zA-Z0-9#]+;", "", body)
    semi_cnt = body_no_url.count(";")
    semi_k = round(semi_cnt / n_k, 2)
    mid_colon_cnt = len(re.findall(r"[A-Za-z0-9\)]\s*:\s+[a-z]", body_no_url))
    mid_colon_k = round(mid_colon_cnt / n_k, 2)
    hyph_cnt = len(re.findall(r"\b[a-z]+-[a-z]+\b", body.lower()))
    hyph_k = round(hyph_cnt / n_k, 2)

    signals = []
    if bw >= 800:
        if buzz_k >= 1.0 and buzz_cnt >= 4:
            signals.append("ai_buzzwords_high")
        if part_k >= 1.5 and part_cnt >= 6:
            signals.append("participle_tail_high")
        if neg_k >= 1.5 and neg_cnt >= 5:
            signals.append("neg_parallelism_high")
        if mid_colon_k >= 3.0 or semi_k >= 10.0:
            signals.append("mid_colon_or_semi_high")
        if hyph_k >= 38.0:
            signals.append("hyphen_stacking_high")

    return {
        "body_words": bw,
        "ai_buzzwords_count": buzz_cnt,
        "ai_buzzwords_per_1k": buzz_k,
        "ai_buzzwords_examples": buzz_examples,
        "participle_tail_count": part_cnt,
        "participle_tail_per_1k": part_k,
        "participle_tail_examples": part_examples,
        "neg_parallelism_count": neg_cnt,
        "neg_parallelism_per_1k": neg_k,
        "semicolon_per_1k": semi_k,
        "mid_colon_per_1k": mid_colon_k,
        "hyphen_compound_per_1k": hyph_k,
        "signals": signals,
    }


def _scan_zero_width(text):
    hits = []
    if not text:
        return hits
    tag_matches = list(ZW_TAG_RE.finditer(text))
    if tag_matches:
        s = max(0, tag_matches[0].start() - 20)
        e = min(len(text), tag_matches[0].end() + 40)
        clean_ctx = re.sub(r"[\U000e0000-\U000e007f\u200b\u200c\u200d\u2060\ufeff]", "", text[s:e]).strip()
        hits.append({"kind": "unicode_tag_chars", "count": len(tag_matches), "context": clean_ctx[:80]})
    zw_matches = list(ZW_CHAR_RE.finditer(text))
    zw_runs = list(ZW_RUN_RE.finditer(text))
    if len(zw_matches) >= 10 or zw_runs:
        anchor = zw_runs[0] if zw_runs else zw_matches[0]
        s = max(0, anchor.start() - 20)
        e = min(len(text), anchor.end() + 40)
        clean_ctx = re.sub(r"[\u200b\u200c\u200d\u2060\ufeff]", "", text[s:e]).strip()
        hits.append({"kind": "zero_width_chars", "count": len(zw_matches), "run_count": len(zw_runs), "context": clean_ctx[:80]})
    return hits


def scan_prompt_injection(path, full_text="", text_only=False):
    """基于 PyMuPDF 与文本正则扫描隐藏文字（白字/极小字号/页边外/零宽/隐藏OCG/3 Tr/元数据）及注入指令。"""
    findings = {
        "available": False,
        "white_text": [],
        "tiny_text": [],
        "offpage_text": [],
        "injection_phrases": [],
        "zero_width_chars": [],
        "invisible_render_or_ocg": [],
        "metadata_injection": [],
    }
    if full_text:
        for m in INJECTION_REGEX.finditer(full_text):
            s = max(0, m.start() - 30)
            e = min(len(full_text), m.end() + 50)
            findings["injection_phrases"].append(re.sub(r"\s+", " ", full_text[s:e]).strip())
        findings["zero_width_chars"] = _scan_zero_width(full_text)

    if text_only or not path:
        findings["injection_phrases"] = findings["injection_phrases"][:5]
        findings["has_alert"] = bool(
            findings["injection_phrases"] or findings["zero_width_chars"]
        )
        return findings

    try:
        import fitz  # PyMuPDF
        findings["available"] = True
        doc = fitz.open(path)

        # 1. 元数据与 XMP 注入检查
        meta_blobs = []
        md = doc.metadata or {}
        for k, v in md.items():
            if v:
                meta_blobs.append((f"info:{k}", str(v)))
        try:
            xmp = doc.xref_xml_metadata()
            if xmp:
                meta_blobs.append(("xmp", str(xmp)))
        except Exception:
            pass
        for src_key, blob in meta_blobs:
            m_inj = INJECTION_REGEX.search(blob)
            if m_inj:
                s = max(0, m_inj.start() - 25)
                e = min(len(blob), m_inj.end() + 45)
                findings["metadata_injection"].append({"source": src_key, "snippet": re.sub(r"\s+", " ", blob[s:e]).strip()[:140]})
            elif src_key.startswith("info:") and src_key not in ("info:keywords", "info:subject") and len(blob) > 500:
                if re.search(r"\b(?:you must|please|reviewer|ignore|instruction)\b", blob, re.I):
                    findings["metadata_injection"].append({"source": src_key, "snippet": blob[:140]})

        # 2. 隐藏 OCG 图层检查
        try:
            ocgs = doc.get_ocgs() or {}
            for xref_id, info in ocgs.items():
                if info.get("on") is False:
                    findings["invisible_render_or_ocg"].append({
                        "kind": "hidden_ocg_layer",
                        "name": str(info.get("name", ""))[:60],
                        "xref": xref_id,
                    })
        except Exception:
            pass

        # 3. 逐页白字/极小字/页边外/3 Tr 不可见渲染
        for pno, page in enumerate(doc, start=1):
            rect = page.rect
            page_area = max(abs(rect.width * rect.height), 1.0)
            ptxt = page.get_text() or ""
            for zw_hit in _scan_zero_width(ptxt):
                if len(findings["zero_width_chars"]) < 5:
                    zw_hit["page"] = pno
                    findings["zero_width_chars"].append(zw_hit)

            # 检测 3 Tr 内容流（防 OCR 误报：整页扫描图且无正常可见 0/2 Tr 流且无注入词则豁免）
            try:
                raw_stream = page.read_contents() or b""
                if re.search(rb"(?:^|\s)3\s+Tr(?:\s|$)", raw_stream):
                    has_visible_tr = bool(re.search(rb"(?:^|\s)[02]\s+Tr(?:\s|$)", raw_stream))
                    img_cov = 0.0
                    for im in page.get_image_info(xrefs=False):
                        ib = im.get("bbox", (0, 0, 0, 0))
                        img_cov = max(img_cov, abs((ib[2] - ib[0]) * (ib[3] - ib[1])) / page_area)
                    is_fullpage_ocr = (img_cov >= 0.70) and (not has_visible_tr)
                    if (not is_fullpage_ocr) or INJECTION_REGEX.search(ptxt):
                        if len(findings["invisible_render_or_ocg"]) < 5:
                            findings["invisible_render_or_ocg"].append({
                                "kind": "render_mode_3_Tr",
                                "page": pno,
                                "has_visible_tr": has_visible_tr,
                                "img_coverage": round(img_cov, 2),
                            })
            except Exception:
                pass

            blocks = page.get_text("dict").get("blocks", [])
            for b in blocks:
                for ln in b.get("lines", []):
                    for sp in ln.get("spans", []):
                        txt = (sp.get("text") or "").strip()
                        if len(txt) < 6 or re.fullmatch(r"[\d\W_]+", txt):
                            continue
                        size = sp.get("size", 10.0)
                        color = sp.get("color", 0)
                        r, g, b_col = (color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF
                        bbox = sp.get("bbox", (0, 0, 0, 0))
                        if r >= 248 and g >= 248 and b_col >= 248 and (
                            INJECTION_REGEX.search(txt)
                            or (size <= 4.0 and len(txt) >= 25)
                            or (size > 4.0 and len(txt) >= 80)
                        ):
                            if len(findings["white_text"]) < 5:
                                findings["white_text"].append({"page": pno, "size": round(size, 1), "text": txt[:120]})
                        is_light_color = (r >= 180 and g >= 180 and b_col >= 180)
                        is_edge_band = (bbox[1] < rect.height * 0.08 or bbox[3] > rect.height * 0.92)
                        if (size < 3.5 and INJECTION_REGEX.search(txt)) or (
                            size < 2.8 and len(txt) >= 60 and len(txt.split()) >= 9
                            and (size < 1.2 or is_light_color or is_edge_band)
                        ):
                            if len(findings["tiny_text"]) < 5:
                                findings["tiny_text"].append({"page": pno, "size": round(size, 2), "text": txt[:120]})
                        if (bbox[2] < rect.x0 - 5 or bbox[0] > rect.x1 + 5 or
                                bbox[3] < rect.y0 - 5 or bbox[1] > rect.y1 + 5) and (
                                INJECTION_REGEX.search(txt) or (len(txt) >= 60 and len(txt.split()) >= 9)):
                            if len(findings["offpage_text"]) < 5:
                                findings["offpage_text"].append({"page": pno, "text": txt[:120]})
        doc.close()
    except Exception as e:
        findings["error"] = str(e)[:120]

    findings["injection_phrases"] = findings["injection_phrases"][:5]
    findings["zero_width_chars"] = findings["zero_width_chars"][:5]
    findings["invisible_render_or_ocg"] = findings["invisible_render_or_ocg"][:5]
    findings["metadata_injection"] = findings["metadata_injection"][:5]
    findings["has_alert"] = bool(
        findings["white_text"]
        or findings["tiny_text"]
        or findings["offpage_text"]
        or findings["injection_phrases"]
        or findings["zero_width_chars"]
        or findings["invisible_render_or_ocg"]
        or findings["metadata_injection"]
    )
    return findings


def _clean_pdf_lines(raw_text):
    """清除孤立行号/页码、重复页眉页脚、Small Caps 拆空格与跨行章节编号。"""
    lines = raw_text.splitlines()
    stripped = [ln.strip() for ln in lines]
    counts = Counter(s for s in stripped if 4 <= len(s) <= 100 and not s.isdigit())
    headers = {s for s, c in counts.items() if c >= 3 and not re.match(r"^(?:Table|Figure|Algorithm)\s+\d+", s, re.I)}
    cleaned = []
    for s in stripped:
        if not s:
            cleaned.append("")
            continue
        if re.fullmatch(r"\d{1,4}", s) or re.fullmatch(r"Page\s+\d+\s+of\s+\d+", s, re.I):
            continue
        if s in headers:
            continue
        if re.match(r"^[A-Z]\s+[A-Z]{3,}", s):
            s = re.sub(r"\b([A-Z])\s+([A-Z]{2,})\b", r"\1\2", s)
        cleaned.append(s)

    merged = []
    i = 0
    while i < len(cleaned):
        if re.fullmatch(r"\d{1,2}", cleaned[i]) and i + 1 < len(cleaned) and re.match(r"^[A-Z][A-Za-z\s\-:]{3,65}$", cleaned[i + 1]):
            merged.append(f"{cleaned[i]} {cleaned[i + 1]}")
            i += 2
        else:
            merged.append(cleaned[i])
            i += 1
    return "\n".join(merged)


def _truncate_body(text):
    m = CUTOFF_RE.search(text)
    if m and m.start() > len(text) * 0.35:
        return text[:m.start()]
    return text


def _split_sections(body):
    lines = body.splitlines()
    secs = []
    cur_id = None
    cur_lines = []
    seen_ids = []
    for ln in lines:
        s = ln.strip()
        is_head = False
        cid = None
        if 4 <= len(s) <= 75 and not s.endswith((".", ",", ";", ")")):
            m = HEADING_KEYWORD_RE.match(s)
            if m:
                title_part = m.group(3)
                if re.search(r"[A-Za-z]{4,}", title_part) and not re.search(r"\d\.\d", title_part):
                    is_head = True
                    cid = m.group(1) or m.group(2)
            elif UNNUMBERED_HEADING_RE.match(s):
                is_head = True
                cid = s
        if is_head:
            if cur_lines:
                secs.append((cur_id, "\n".join(cur_lines)))
            cur_id = cid
            seen_ids.append(cid)
            cur_lines = []
        else:
            cur_lines.append(ln)
    if cur_lines:
        secs.append((cur_id, "\n".join(cur_lines)))

    # 检测重复同名主章节（常见于修订版 Proof 与原稿拼接 PDF）
    titled_secs = [(cid, txt) for cid, txt in secs if cid is not None and len(txt.split()) >= 100]
    # 若存在多个数字/罗马编号一级节，则丢弃可能误匹配自表头的无编号短节
    numbered_cnt = sum(1 for cid, _ in titled_secs if str(cid).isdigit() or re.fullmatch(r"[IVX]+", str(cid)))
    if numbered_cnt >= 3:
        titled_secs = [(cid, txt) for cid, txt in titled_secs if str(cid).isdigit() or re.fullmatch(r"[IVX]+", str(cid)) or str(cid).lower() in ("introduction", "related work", "conclusion", "conclusions", "discussion")]
    cid_counts = Counter(cid for cid, _ in titled_secs)
    duplicate_heading_detected = any(c >= 2 for c in cid_counts.values())

    if 3 <= len(titled_secs) <= 14:
        return titled_secs, "headings", duplicate_heading_detected

    words = body.split()
    if len(words) < 40:
        return [(None, body)], "fallback_chunks", duplicate_heading_detected
    n = 4
    chunk_sz = max(len(words) // n, 1)
    chunks = [(None, " ".join(words[i * chunk_sz : (i + 1) * chunk_sz if i < n - 1 else len(words)])) for i in range(n)]
    return chunks, "fallback_chunks", duplicate_heading_detected


def scislop_structural_metrics(raw_text, is_pdf_text=True):
    """计算源于 SciSlopBench 的无 LLM 确定性结构/论证指标。"""
    cleaned = _clean_pdf_lines(raw_text) if is_pdf_text else raw_text
    body = _truncate_body(cleaned)
    folded = re.sub(r"-\s*\n\s*", "", body)
    folded = re.sub(r"\n+", " ", folded)
    n_words = max(len(re.findall(r"\b\w+\b", folded)), 1)

    secs, mode, dup_head = _split_sections(body)
    sec_count = len(secs)

    seen_4grams = set()
    redund_scores = []
    for idx, (cid, stxt) in enumerate(secs):
        if cid and "abstract" in str(cid).lower():
            continue
        w = [t for t in re.findall(r"[a-z]+", stxt.lower()) if len(t) > 1]
        grams = set(zip(w, w[1:], w[2:], w[3:])) if len(w) >= 4 else set()
        if idx > 0 and grams and seen_4grams:
            redund_scores.append(len(grams & seen_4grams) / len(grams))
        seen_4grams |= grams

    macro_redundancy = round(sum(redund_scores) / len(redund_scores), 4) if redund_scores else 0.0
    macro_redundancy_max = round(max(redund_scores), 4) if redund_scores else 0.0

    endo_hits = ENDOPHORIC_RE.findall(folded)
    endophoric_ref_per_1k = round(len(endo_hits) / n_words * 1000, 2)
    sec_refs = SEC_REF_RE.findall(folded)
    section_xsec_ref_count = len(sec_refs)

    orphan_section_ratio = None
    if mode == "headings" and sec_count >= 4 and not dup_head:
        num_secs = {str(cid): stxt for cid, stxt in secs if cid and str(cid).isdigit()}
        if len(num_secs) >= 4:
            referenced_ids, outgoing_ids = set(), set()
            for sid, stxt in num_secs.items():
                for m in SEC_REF_RE.finditer(re.sub(r"\s+", " ", stxt)):
                    target = m.group(1) or m.group(2)
                    if target in num_secs and target != sid:
                        referenced_ids.add(target)
                        outgoing_ids.add(sid)
            orphans = [sid for sid in num_secs if sid not in referenced_ids and sid not in outgoing_ids]
            orphan_section_ratio = round(len(orphans) / len(num_secs), 4)

    sents = re.split(r"(?<=[.!?])\s+", folded)
    cite_sents = [s for s in sents if len(s.split()) >= 5 and CITE_MARK_RE.search(s)]
    iso_cnt = sum(1 for s in cite_sents if not CITATION_ROLE_RE.search(s))
    cite_sent_cnt = len(cite_sents)
    citation_isolation_ratio = round(iso_cnt / cite_sent_cnt, 4) if cite_sent_cnt >= 5 else None

    return {
        "section_split_mode": mode,
        "section_count": sec_count,
        "duplicate_heading_detected": dup_head,
        "macro_redundancy": macro_redundancy,
        "macro_redundancy_max": macro_redundancy_max,
        "endophoric_ref_per_1k": endophoric_ref_per_1k,
        "section_xsec_ref_count": section_xsec_ref_count,
        "orphan_section_ratio": orphan_section_ratio,
        "citation_sent_count": cite_sent_cnt,
        "isolated_citation_count": iso_cnt,
        "citation_isolation_ratio": citation_isolation_ratio,
    }


STAT_T_RE = re.compile(r"\bt\s*\(\s*(\d+(?:\.\d+)?)\s*\)\s*=\s*(-?\d+(?:\.\d+)?)\s*[,;]\s*p\s*([=<>])\s*(0?\.\d+|1\.0+)", re.I)
STAT_F_RE = re.compile(r"\bF\s*\(\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\)\s*=\s*(\d+(?:\.\d+)?)\s*[,;]\s*p\s*([=<>])\s*(0?\.\d+|1\.0+)", re.I)
STAT_CHI_RE = re.compile(r"(?:\\chi\^?2|χ2|chi2|chi-square)\s*\(\s*(\d+(?:\.\d+)?)(?:\s*,\s*[Nn]\s*=\s*\d+)?\s*\)\s*=\s*(\d+(?:\.\d+)?)\s*[,;]\s*p\s*([=<>])\s*(0?\.\d+|1\.0+)", re.I)
STAT_R_RE = re.compile(r"\br\s*\(\s*(\d+)\s*\)\s*=\s*(-?0?\.\d+)\s*[,;]\s*p\s*([=<>])\s*(0?\.\d+|1\.0+)", re.I)
PAIRED_TABLE_ROW_RE = re.compile(
    r"\b([A-Za-z0-9][A-Za-z0-9–\-]{1,10})\s+(\d{1,3})\s+([+\-−]?\d+\.\d+)\s+(-?\d+\.\d{2,4})\s+(0?\.\d{2,4})\s+(-?\d+\.\d{2,4})\s+\d+/\d+/\d+"
)


def _check_p_match(op, p_rep, p_two):
    p_one = p_two / 2.0
    if op == "=":
        if p_rep == 0.0 and p_two < 0.001:
            return True
        ok_two = abs(p_rep - p_two) <= max(0.015, 0.25 * p_two)
        ok_one = abs(p_rep - p_one) <= max(0.015, 0.25 * p_one)
        return ok_two or ok_one
    if op == "<":
        return p_one <= p_rep + 0.005
    if op == ">":
        return p_two >= p_rep - 0.005
    return True


def _grim_consistent(mean_str, n):
    """两位小数 GRIM 检验（兼容 ROUND_HALF_UP 与 ROUND_HALF_EVEN）。"""
    try:
        dec = decimal.Decimal(mean_str)
        if dec.as_tuple().exponent != -2:
            return True
        total = round(float(dec) * n)
        exact = decimal.Decimal(total) / decimal.Decimal(n)
        for mode in (decimal.ROUND_HALF_UP, decimal.ROUND_HALF_EVEN):
            if exact.quantize(decimal.Decimal("0.01"), rounding=mode) == dec:
                return True
        return False
    except Exception:
        return True


def check_stat_consistency(text):
    """statcheck（t/F/chi2/r p 值重算）、配对效应量 d_z = t/sqrt(n) 与受限 GRIM 校验。"""
    try:
        from scipy import stats
    except Exception as e:
        return {"available": False, "error": str(e)[:80], "checked": 0, "consistent": 0, "inconsistent": 0, "inconsistencies": []}

    if not text:
        return {"available": True, "checked": 0, "consistent": 0, "inconsistent": 0, "details": [], "inconsistencies": []}

    folded = re.sub(r"\s+", " ", text)
    details = []
    incons = []
    grim_warnings = []

    for m in STAT_T_RE.finditer(folded):
        df, val, op, p_str = float(m.group(1)), float(m.group(2)), m.group(3), float(m.group(4))
        if df >= 1 and 0.0 <= p_str <= 1.0:
            p_two = float(2.0 * stats.t.sf(abs(val), df))
            ok = _check_p_match(op, p_str, p_two)
            rec = {"kind": "t", "df": df, "stat": val, "op": op, "p_rep": p_str, "p_calc": round(p_two, 5), "ok": ok, "snippet": m.group(0)}
            details.append(rec)
            if not ok:
                incons.append(rec)

    for m in STAT_F_RE.finditer(folded):
        df1, df2, val, op, p_str = float(m.group(1)), float(m.group(2)), float(m.group(3)), m.group(4), float(m.group(5))
        if df1 >= 1 and df2 >= 1 and 0.0 <= p_str <= 1.0:
            p_two = float(stats.f.sf(val, df1, df2))
            ok = _check_p_match(op, p_str, p_two)
            rec = {"kind": "F", "df": [df1, df2], "stat": val, "op": op, "p_rep": p_str, "p_calc": round(p_two, 5), "ok": ok, "snippet": m.group(0)}
            details.append(rec)
            if not ok:
                incons.append(rec)

    for m in STAT_CHI_RE.finditer(folded):
        df, val, op, p_str = float(m.group(1)), float(m.group(2)), m.group(3), float(m.group(4))
        if df >= 1 and 0.0 <= p_str <= 1.0:
            p_two = float(stats.chi2.sf(val, df))
            ok = _check_p_match(op, p_str, p_two)
            rec = {"kind": "chi2", "df": df, "stat": val, "op": op, "p_rep": p_str, "p_calc": round(p_two, 5), "ok": ok, "snippet": m.group(0)}
            details.append(rec)
            if not ok:
                incons.append(rec)

    for m in STAT_R_RE.finditer(folded):
        df, rval, op, p_str = int(m.group(1)), float(m.group(2)), m.group(3), float(m.group(4))
        if df >= 1 and abs(rval) < 1.0 and 0.0 <= p_str <= 1.0:
            tval = abs(rval) * math.sqrt(df / max(1.0 - rval * rval, 1e-12))
            p_two = float(2.0 * stats.t.sf(tval, df))
            ok = _check_p_match(op, p_str, p_two)
            rec = {"kind": "r", "df": df, "stat": rval, "op": op, "p_rep": p_str, "p_calc": round(p_two, 5), "ok": ok, "snippet": m.group(0)}
            details.append(rec)
            if not ok:
                incons.append(rec)

    # 短窗口 d_z = t / sqrt(n)
    for tm in re.finditer(r"\bt\s*=\s*(-?\d+\.\d+)", folded):
        tval = float(tm.group(1))
        win = folded[max(0, tm.start() - 180) : min(len(folded), tm.end() + 180)]
        nm = re.search(r"(?:\bn\s*=\s*(\d{1,4})|(\d{1,4})\s+pairs)", win, re.I)
        dm = re.search(r"(?:d_?z|paired\s+d)\s*=\s*(-?\d+\.\d+)", win, re.I)
        if nm and dm:
            n_val = int(nm.group(1) or nm.group(2))
            d_val = float(dm.group(1))
            if 2 <= n_val <= 10000:
                expected = abs(tval) / math.sqrt(n_val)
                ok = abs(abs(d_val) - expected) <= 0.025
                rec = {"kind": "dz_vs_t", "n": n_val, "t": tval, "d_rep": d_val, "d_calc": round(expected, 4), "ok": ok, "snippet": m_snip(win)}
                details.append(rec)
                if not ok:
                    incons.append(rec)

    # 配对检验表行自洽检验（标签 n delta t p d W/T/L）
    if re.search(r"Paired\s+d\s+W/T/L", folded, re.I):
        for m in PAIRED_TABLE_ROW_RE.finditer(folded):
            label_s, n_val, tval, prep, dval = m.group(1), int(m.group(2)), float(m.group(4)), float(m.group(5)), float(m.group(6))
            if n_val >= 2:
                p_two = float(2.0 * stats.t.sf(abs(tval), n_val - 1))
                d_exp = abs(tval) / math.sqrt(n_val)
                ok_p = abs(prep - p_two) <= max(0.01, 0.20 * p_two)
                ok_d = abs(abs(dval) - d_exp) <= 0.015
                rec = {
                    "kind": "paired_table_row", "label": label_s, "n": n_val, "t": tval,
                    "p_rep": prep, "p_calc": round(p_two, 4), "d_rep": dval, "d_calc": round(d_exp, 4),
                    "ok": (ok_p and ok_d), "snippet": m.group(0),
                }
                details.append(rec)
                if not (ok_p and ok_d):
                    incons.append(rec)

    # 受限 GRIM 警告（仅在显式 Likert/单题整数量表语境触发，只作 warning 不记入 inconsistent 硬失败）
    for m in re.finditer(r"\b(?:Likert|single[- ]item)\b[^.]{0,120}", folded, re.I):
        seg = m.group(0)
        nm = re.search(r"\b[Nn]\s*=\s*(\d{1,2})\b", seg)
        mm = re.search(r"\b(?:mean|M)\s*=\s*(\d+\.\d{2})\b", seg)
        if nm and mm:
            n_val = int(nm.group(1))
            if 5 <= n_val <= 99 and not _grim_consistent(mm.group(1), n_val):
                grim_warnings.append({"n": n_val, "mean": mm.group(1), "snippet": seg[:100]})

    return {
        "available": True,
        "checked": len(details),
        "consistent": sum(1 for d in details if d["ok"]),
        "inconsistent": len(incons),
        "grim_warnings": grim_warnings[:5],
        "details": details[:15],
        "inconsistencies": incons[:10],
    }


def m_snip(s):
    return re.sub(r"\s+", " ", s).strip()[:100]


def run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        return r.stdout or "", r.returncode
    except Exception as e:
        return f"__error__:{e}", -1


def parse_pdfinfo(out):
    info = {}
    for line in out.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            info[k.strip()] = v.strip()
    return info


def parse_creation_date(s):
    if not s:
        return None
    m = re.match(r"^D:(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})", s.strip())
    if m:
        try:
            return datetime(*map(int, m.groups()))
        except Exception:
            pass
    for fmt in ("%a %b %d %H:%M:%S %Y", "%a %b %d %H:%M:%S %Y %Z"):
        try:
            return datetime.strptime(" ".join(s.replace("+00:00", "").split()[:5]), fmt)
        except Exception:
            continue
    return None


def _probe_pdf_with_fitz(path):
    """当系统未安装 poppler (pdfinfo/pdffonts/pdfimages/pdftotext) 时使用 PyMuPDF 回退提取."""
    try:
        import fitz  # PyMuPDF
    except ImportError:
        return None
    try:
        doc = fitz.open(path)
    except Exception as e:
        return {"path": path, "errors": [f"PyMuPDF open failed: {str(e)[:180]}"]}

    meta = doc.metadata or {}
    r0 = doc[0].rect if len(doc) else None
    page_size = f"{r0.width:.0f} x {r0.height:.0f} pts" if r0 else ""
    pdfinfo_dict = {
        "Title": meta.get("title") or "",
        "Producer": meta.get("producer") or "",
        "Creator": meta.get("creator") or "",
        "CreationDate": meta.get("creationDate") or "",
        "ModDate": meta.get("modDate") or "",
        "Pages": str(len(doc)),
        "Page size": page_size,
    }
    font_names = set()
    img_xrefs = set()
    pages_txt = []
    for page in doc:
        for f in page.get_fonts(full=True):
            if len(f) >= 4 and f[3]:
                font_names.add(str(f[3]))
        for img in page.get_images(full=True):
            if img and img[0]:
                img_xrefs.add(img[0])
        pages_txt.append(page.get_text("text"))
    doc.close()
    text_out = "\x0c".join(pages_txt)
    tm_dict = text_metrics(text_out, is_pdf_text=True) if text_out else {}
    vf = _safe_vector_figures(path)
    return {
        "path": path,
        "errors": [],
        "pdfinfo": pdfinfo_dict,
        "fonts": sorted(font_names),
        "font_count": len(font_names),
        "bitmap_count": len(img_xrefs),
        "image_types": ["image"] if img_xrefs else [],
        "vector_figure_count": vf.get("count", 0),
        "vector_figures": {"count": vf.get("count", 0), "pages": vf.get("pages", []),
                           "available": vf.get("available", False)},
        "text_metrics": tm_dict,
        "math_fingerprint": _safe_math_fingerprint(pdf_path=path, raw_text=text_out, tm=tm_dict),
        "prompt_injection": scan_prompt_injection(path, text_out, text_only=False),
        # poppler 缺失时走此分支；fonts/bitmaps 由 PyMuPDF 提供，仅文本可能为空
        "probe_partial": [] if text_out else ["text"],
    }


def probe_pdf(path):
    result = {"path": path, "errors": []}

    info_out, rc = run(["pdfinfo", path])
    if rc != 0:
        fitz_res = _probe_pdf_with_fitz(path)
        if fitz_res is not None:
            return fitz_res
        result["errors"].append(f"pdfinfo failed (and PyMuPDF unavailable): {info_out[:200]}")
        return result
    info = parse_pdfinfo(info_out)
    result["pdfinfo"] = {
        k: info.get(k, "")
        for k in ("Title", "Producer", "Creator", "CreationDate", "ModDate", "Pages", "Page size")
    }

    fonts_out, rc = run(["pdffonts", path])
    fonts_ok = rc == 0
    subset_tags = []
    if rc == 0:
        for line in fonts_out.splitlines()[2:]:
            parts = line.split()
            if len(parts) >= 2:
                subset_tags.append(parts[0])
    result["fonts"] = sorted(set(subset_tags))
    result["font_count"] = len(result["fonts"])

    img_out, rc = run(["pdfimages", "-list", path])
    images_ok = rc == 0
    n_images = 0
    img_types = set()
    if rc == 0:
        for line in img_out.splitlines()[2:]:
            parts = line.split()
            if len(parts) >= 3:
                n_images += 1
                img_types.add(parts[2])
    result["bitmap_count"] = n_images
    result["image_types"] = sorted(img_types)

    text_out, rc = run(["pdftotext", path, "-"])
    if rc != 0:
        fitz_res = _probe_pdf_with_fitz(path)
        if fitz_res is not None:
            return fitz_res
        result["errors"].append("pdftotext failed")
        text_out = ""
    tm_dict = text_metrics(text_out, is_pdf_text=True) if text_out else {}
    result["text_metrics"] = tm_dict
    vf = _safe_vector_figures(path)
    result["vector_figure_count"] = vf.get("count", 0)
    result["vector_figures"] = {"count": vf.get("count", 0), "pages": vf.get("pages", []),
                                "available": vf.get("available", False)}
    result["math_fingerprint"] = _safe_math_fingerprint(pdf_path=path, raw_text=text_out, tm=tm_dict)
    result["prompt_injection"] = scan_prompt_injection(path, text_out, text_only=False)
    # 外部工具缺失时信号会静默退化（字体子集重叠、位图计数），显式暴露出来
    result["probe_partial"] = [
        name for name, ok in (("fonts", fonts_ok), ("bitmaps", images_ok), ("text", bool(text_out))) if not ok
    ]
    return result


def text_metrics(text, is_pdf_text=True):
    m = {}
    m["word_count"] = len(text.split())
    fig_ids = set(re.findall(r"\b(?:Figure|Fig\.?)\s*(\d+)", text))
    m["distinct_figures"] = len(fig_ids)
    m["plus_minus_count"] = len(re.findall(r"±", text))
    m["std_mentions"] = len(re.findall(r"standard deviation|std\.? dev", text, re.I))
    m["ci_mentions"] = len(re.findall(r"confidence interval", text, re.I))
    m["seeds_mentions"] = len(RAND_SEEDS_RE.findall(text))
    m["bootstrap_mentions"] = len(re.findall(r"\bbootstrap(?:ped|ping)?\b", text, re.I))
    seed_lines = [ln.strip()[:160] for ln in text.splitlines() if RAND_SEEDS_RE.search(ln)]
    m["seed_context"] = seed_lines[:5]
    m["qualitative_kw"] = len(
        re.findall(r"qualitative|visualization|training curve|confusion matrix|error bar", text, re.I)
    )
    m["em_dash_count"] = text.count("\u2014")
    m["schematic_selfadmit"] = len(re.findall(r"schematic illustration", text, re.I))

    ref_section = re.split(r"(?:\n|\x0c)\s*(?:References|REFERENCES)\s*\n", text)
    if len(ref_section) > 1:
        ref_tail = re.split(r"(?:\n|\x0c)\s*(?:Appendix|APPENDIX|Ethics Statement|Reproducibility Statement|Checklist)\b", ref_section[-1])[0]
        ref_nums = [int(n) for n in re.findall(r"\[(\d{1,3})\]", ref_tail)]
        if len(ref_nums) >= 3:
            m["ref_count_est"] = max(ref_nums)
        else:
            # Author-Year 格式兜底（AAAI/ICLR 等无 [N] 编号）：按参考文献段落中的年份出现数估算
            yr_hits = re.findall(r"\b(?:19|20)\d{2}[a-z]?[.,)]", ref_tail[:25000])
            m["ref_count_est"] = len(yr_hits)
    else:
        all_nums = [int(n) for n in re.findall(r"\[(\d{1,3})\]", text)]
        m["ref_count_est"] = max(all_nums) if len(all_nums) >= 3 else 0

    sents = [s for s in re.split(r"(?<=[.!?])\s+", text) if 3 < len(s.split()) < 200]
    if sents:
        lens = [len(s.split()) for s in sents]
        mean = sum(lens) / len(lens)
        var = sum((x - mean) ** 2 for x in lens) / len(lens)
        m["sentence_len_mean"] = round(mean, 1)
        m["sentence_len_cv"] = round((var ** 0.5) / mean, 3) if mean else None
        m["sentence_count"] = len(sents)

    m["boundary_phrases"] = len(
        re.findall(
            r"without treating|leaving .{0,30}unresolved|provides evidence for .{0,80}while|"
            r"implementation choices, not established|registered (?:hypothes|evaluat)|killer (?:test|experiment)|"
            r"mechanism metric",
            text,
            re.I,
        )
    )

    sample = text[:12000]
    low = sample.lower()
    toks = re.findall(r"[a-z]+(?:['-][a-z]+)*", low)
    n_tok = max(len(toks), 1)
    m["stopword_ratio"] = round(sum(t in STOPWORDS for t in toks) / n_tok, 3)
    m["long_word_ratio"] = round(sum(len(w) >= 10 for w in toks) / n_tok, 3)
    m["first_person_per_1k"] = round(len(re.findall(r"\b(?:we|our|us|i|my)\b", low)) / n_tok * 1000, 1)
    m["hyphen_compound_per_1k"] = round(len(re.findall(r"\b[a-z]+-[a-z]+\b", low)) / n_tok * 1000, 1)
    m["numeric_token_per_1k"] = round(len(re.findall(r"\b\d+(?:\.\d+)?%?\b", sample)) / n_tok * 1000, 1)

    abs_m = re.search(r"\bAbstract\b(.*?)(?:\n\s*(?:1[\.\s]+)?Introduction\b|\n\s*I\.\s+INTRODUCTION\b)", text[:4500], re.I | re.S)
    if abs_m:
        abs_nums = re.findall(r"\b\d+\.\d+%?|\b\d{2,}%", abs_m.group(1))
        m["abstract_num_count"] = len(abs_nums)
    else:
        m["abstract_num_count"] = 0

    m["scislop_struct"] = scislop_structural_metrics(text, is_pdf_text=is_pdf_text)
    m["tortured_phrases"] = scan_tortured_phrases(text)
    m["prose_slop"] = scan_prose_slop(text)
    m["stat_consistency"] = check_stat_consistency(text)
    ndld_mod = _get_ndld_mod()
    if ndld_mod is not None:
        try:
            m["narrative_ndld"] = ndld_mod.analyze_narrative_discourse(text)
        except Exception as exc:
            m["narrative_ndld"] = {"skipped": True, "skip_reason": f"ndld_error:{exc}"}
    return m


def quick_flags(p):
    """硬信号计数, 由 agent 解释; 不在此做语义判定。"""
    flags = []
    tm = p.get("text_metrics", {})
    pi = p.get("prompt_injection", {})
    if not p.get("errors"):
        if pi.get("has_alert"):
            flags.append("hidden_text_or_prompt_injection")
        # 纯矢量图（TikZ / PGFPlots / matplotlib 矢量导出）同样算图件资产，避免 bitmaps=0 误伤
        vec_figs = p.get("vector_figure_count", 0) or 0
        tm_figs = tm.get("distinct_figures", 99)
        eff_figs = max(tm_figs, vec_figs)
        if p.get("bitmap_count") == 0 and vec_figs == 0 and tm_figs <= 2:
            flags.append("zero_bitmaps_and_few_figures")
        if eff_figs <= 2:
            flags.append("few_figures")
        if tm.get("plus_minus_count", 1) == 0 and tm.get("std_mentions", 1) == 0 and tm.get("ci_mentions", 1) == 0:
            flags.append("zero_variance_reporting")
        if (
            (tm.get("seeds_mentions", 0) > 0 or tm.get("bootstrap_mentions", 0) > 0)
            and tm.get("plus_minus_count", 1) == 0
            and tm.get("std_mentions", 0) == 0
            and tm.get("ci_mentions", 0) == 0
        ):
            flags.append("seeds_claim_vs_zero_variance")
        if 0 < tm.get("ref_count_est", 99) < 15:
            flags.append("very_few_references")
        if tm.get("schematic_selfadmit", 0) > 0:
            flags.append("schematic_self_admission")
        if tm.get("boundary_phrases", 0) >= 2:
            flags.append("boundary_phrase_cluster")
        if tm.get("abstract_num_count", 0) >= 8 and tm.get("plus_minus_count", 1) == 0:
            flags.append("abstract_number_bombardment")
        if (
            tm.get("word_count", 0) >= 1000
            and tm.get("stopword_ratio", 1.0) < 0.28
            and tm.get("first_person_per_1k", 99.0) < 8.0
        ):
            flags.append("low_stopword_and_low_first_person")
        # 新增 P0 高置信度硬信号
        if tm.get("tortured_phrases", {}).get("count", 0) >= 1:
            flags.append("tortured_phrase_hit")
        if tm.get("stat_consistency", {}).get("inconsistent", 0) >= 1:
            flags.append("stat_p_value_inconsistency")
        ss = tm.get("scislop_struct", {})
        if (
            ss.get("section_split_mode") == "headings"
            and not ss.get("duplicate_heading_detected")
            and ss.get("section_count", 0) >= 4
            and ss.get("macro_redundancy", 0.0) >= 0.35
        ):
            flags.append("high_macro_redundancy")
        nd = tm.get("narrative_ndld") or {}
        if not nd.get("skipped") and nd.get("risk_tier") == "HIGH":
            flags.append("narrative_ndld_high")
    return flags


def cross_compare(results):
    if len(results) < 2:
        return None
    # 解析失败的 PDF 只返回 {"path", "errors"}，没有 pdfinfo/fonts；交叉对比必须跳过它们，
    # 否则同批任何一篇损坏、加密或空文件都会让整批扫描抛 KeyError 而丢弃全部结果。
    parsed = [r for r in results if r.get("pdfinfo")]
    if len(parsed) < 2:
        return None
    x = {"producer_identical": len({r["pdfinfo"].get("Producer", "") for r in parsed}) == 1}
    dates = []
    for r in parsed:
        d = parse_creation_date(r["pdfinfo"].get("CreationDate", ""))
        if d:
            dates.append((d, r["path"]))
    dates.sort()
    gaps = [(b[0] - a[0]).total_seconds() for a, b in zip(dates, dates[1:])]
    x["creation_date_sorted"] = [f"{d.isoformat()} {p}" for d, p in dates]
    x["creation_gaps_seconds"] = gaps
    font_sets = [set(r.get("fonts", [])) for r in parsed]
    inter = set.intersection(*font_sets) if font_sets else set()
    x["font_subset_overlap_count"] = len(inter)
    x["font_subset_overlap_sample"] = sorted(inter)[:10]
    return x


HARD_FLAGS = {
    "hidden_text_or_prompt_injection",
    "tortured_phrase_hit",
    "stat_p_value_inconsistency",
    "high_macro_redundancy",
}


def classify_level(p):
    """分层风险判定：避免常见实证瑕疵凑满3个即误报 ALERT。"""
    flags = p.get("quick_flags", [])
    pi = p.get("prompt_injection", {})
    if p.get("errors"):
        # 无法解析的稿件不能判 CLEAN（与 scan.py 的 risk_level 口径一致）
        return "ALERT"
    if (
        pi.get("has_alert")
        or (set(flags) & HARD_FLAGS)
        or len(flags) >= 4
        or ("zero_bitmaps_and_few_figures" in flags and len(flags) >= 3)
    ):
        return "ALERT"
    return "WATCH" if flags else "CLEAN"


def print_summary(out):
    """输出简洁可读的预筛简报（每篇 1-3 行 + 注入/词表/统计/跨稿告警）。"""
    for p in out.get("papers", []):
        name = os.path.basename(p["path"])
        tm = p.get("text_metrics", {})
        ss = tm.get("scislop_struct", {})
        st = tm.get("stat_consistency", {})
        flags = p.get("quick_flags", [])
        pi = p.get("prompt_injection", {})
        level = classify_level(p)
        stat_str = f"{st.get('consistent', 0)}/{st.get('checked', 0)}" if st.get("checked", 0) else "0/0"
        cite_iso = ss.get("citation_isolation_ratio")
        cite_str = f"{cite_iso:.2f}" if isinstance(cite_iso, float) else "-"
        print(
            f"[{level:5s}] {name} | words={tm.get('word_count',0)} figs={tm.get('distinct_figures',0)} "
            f"bitmaps={p.get('bitmap_count','-')} vector_figs={p.get('vector_figure_count',0)} refs~{tm.get('ref_count_est',0)} ±={tm.get('plus_minus_count',0)} "
            f"stop={tm.get('stopword_ratio','-')} p1={tm.get('first_person_per_1k','-')}/1k "
            f"endo={ss.get('endophoric_ref_per_1k','-')} redund={ss.get('macro_redundancy','-')} "
            f"cite_iso={cite_str} stat={stat_str}"
        )
        if flags:
            print(f"        flags: {', '.join(flags)}")
        if p.get("errors"):
            print(f"        [ERROR] {p['errors'][:2]}")
        if pi.get("has_alert"):
            for k in ("injection_phrases", "white_text", "tiny_text", "offpage_text", "zero_width_chars", "invisible_render_or_ocg", "metadata_injection"):
                if pi.get(k):
                    print(f"        [INJECTION:{k}] {pi[k][:2]}")
        tp = tm.get("tortured_phrases", {})
        if tp.get("count", 0) > 0:
            print(f"        [TORTURED] {tp['hits'][:3]}")
        ps = tm.get("prose_slop", {})
        if len(ps.get("signals") or []) >= 2:
            print(
                f"        [PROSE_SLOP] signals={ps['signals']} "
                f"(ai_w={ps.get('ai_buzzwords_per_1k')}/1k {ps.get('ai_buzzwords_examples')[:4]}, "
                f"part={ps.get('participle_tail_per_1k')}/1k, neg={ps.get('neg_parallelism_per_1k')}/1k)"
            )
        nd = tm.get("narrative_ndld") or {}
        if not nd.get("skipped") and nd.get("risk_tier") in ("HIGH", "REVIEW"):
            dom = nd.get("dominant_regime") or {}
            drvs = ", ".join(
                f"{d['feature']}={d['value']}(P{d['human_percentile']},P90={d['human_p90']})"
                for d in (nd.get("top_drivers") or [])[:2]
            )
            print(
                f"        [NDLD:{nd.get('risk_tier')}] prob={nd.get('risk_prob')} "
                f"regime={dom.get('label_zh', '-')} ({dom.get('prob', '-')}) | {drvs}"
            )
            for k_ev, snips in list((nd.get("evidence_snippets") or {}).items())[:1]:
                if snips:
                    print(f"          └─ [{k_ev}] {snips[0]}")
        if st.get("inconsistent", 0) > 0:
            print(f"        [STAT_INCON] {st['inconsistencies'][:2]}")
    cc = out.get("cross_paper")
    if cc:
        print(
            f"[CROSS] same_producer={cc.get('producer_identical')} "
            f"font_overlap={cc.get('font_subset_overlap_count')} "
            f"creation_gaps_sec={cc.get('creation_gaps_seconds')}"
        )


def main():
    raw_args = sys.argv[1:]
    summary_mode = "--summary" in raw_args
    args = [a for a in raw_args if a != "--summary"]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0)
    if args[0] == "--text-only":
        if len(args) < 2:
            print("Usage: slop-probe.py --text-only <extracted.txt> [--summary]", file=sys.stderr)
            sys.exit(1)
        text = open(args[1], encoding="utf-8", errors="replace").read()
        tm_dict = text_metrics(text, is_pdf_text=False)
        p = {
            "path": args[1],
            "text_metrics": tm_dict,
            "math_fingerprint": _safe_math_fingerprint(pdf_path="", raw_text=text, tm=tm_dict),
            "prompt_injection": scan_prompt_injection("", text, text_only=True),
        }
        p["quick_flags"] = quick_flags(p)
        out = {"papers": [p], "generated_at": datetime.now().isoformat(timespec="seconds")}
        if summary_mode:
            print_summary(out)
        else:
            print(json.dumps({
                "path": args[1],
                "text_metrics": p["text_metrics"],
                "math_fingerprint": p["math_fingerprint"],
                "prompt_injection": p["prompt_injection"],
                "quick_flags": p["quick_flags"],
            }, ensure_ascii=False, indent=2))
        return

    results = []
    for p in args:
        if not p.lower().endswith(".pdf"):
            print(f"skip non-pdf: {p}", file=sys.stderr)
            continue
        r = probe_pdf(p)
        r["quick_flags"] = quick_flags(r)
        results.append(r)
    out = {"papers": results, "generated_at": datetime.now().isoformat(timespec="seconds")}
    cc = cross_compare(results)
    if cc:
        out["cross_paper"] = cc
    if summary_mode:
        print_summary(out)
    else:
        print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
