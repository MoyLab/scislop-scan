#!/usr/bin/env python3
"""全量参考文献存在性、年份一致与撤稿状态核验脚本（纯 Python 公开源：Crossref / OpenAlex / arXiv，零外部依赖）.

用法:
    python3 citation-audit.py <paper.pdf> [--max-refs 20] [--all] [--workers 3] [--summary] [--json]
    python3 citation-audit.py --text-only <refs.txt> [--max-refs 20] [--all] [--workers 3] [--summary] [--json]
"""
import argparse
import concurrent.futures
import difflib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter

USER_AGENT = "SciSlopScan/1.0 (https://github.com/morningD/scislop-scan; mailto:scislop-scan@users.noreply.github.com)"

_OA_KEY_LOCK = threading.Lock()
_OA_KEY_CACHE_SIG = None
_OA_KEY_CACHE = []
_OA_KEY_IDX = 0
_DEFAULT_OA_KEY_PATHS = (
    "~/.config/scislop-scan/openalex_keys.txt",
    "~/.config/get-paper/openalex_keys.txt",
)

REF_HEADER_RE = re.compile(r"(?:^|\n|\x0c)\s*(?:\d{1,4}\s+)?(?:References|REFERENCES|R\s*EFERENCES)\s*\n")
REF_END_RE = re.compile(
    r"(?:^|\n|\x0c)\s*(?:\d{1,4}\s+)?(?:A\s*PPENDIX|Appendix|ETHICS STATEMENT|Ethics Statement|"
    r"REPRODUCIBILITY STATEMENT|Reproducibility Statement|CHECKLIST|Checklist|ACKNOWLEDGMENTS|Acknowledgements|"
    r"This appendix\b|"
    r"A(?:\.1)?(?:\s+|\s*\n\s*)[A-Z][A-Za-z0-9\s\-]{3,65}\s*\n)"
)

WATERMARK_LINE_RE = re.compile(
    r"Confidential review copy|under review at\s+|Do not share this PDF|"
    r"Not for distribution,\s*archiving|Prepared for double-blind review|"
    r"As you write,\s*use each of these words|Begin your review with|"
    r"End the review with|Summary:\s*we assess this submission",
    re.I,
)

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s,;)\]>]+)")
ARXIV_RE = re.compile(r"arXiv\s*(?:preprint\s*)?(?:arXiv)?[:\s]+(\d{4}\.\d{4,5}(?:v\d+)?)", re.I)
YEAR_RE = re.compile(r"\b(19[6-9]\d|20[0-2]\d)[a-z]?\b")


def clean_ref_lines(raw_text):
    lines = [ln.strip() for ln in raw_text.splitlines()]
    counts = Counter(s for s in lines if 4 <= len(s) <= 100 and not s.isdigit())
    headers = {s for s, c in counts.items() if c >= 3 and not re.match(r"^\[\d+\]", s)}
    cleaned = []
    for s in lines:
        if not s:
            cleaned.append("")
            continue
        if re.fullmatch(r"\d{1,4}", s) or re.fullmatch(r"Page\s+\d+\s+of\s+\d+", s, re.I):
            continue
        if s in headers or WATERMARK_LINE_RE.search(s):
            continue
        cleaned.append(s)
    return "\n".join(cleaned)


def extract_ref_block(text, is_text_only=False):
    if is_text_only:
        return clean_ref_lines(text)
    m = REF_HEADER_RE.search(text)
    if not m:
        return ""
    tail = text[m.end() :]
    end_m = REF_END_RE.search(tail)
    if end_m:
        tail = tail[: end_m.start()]
    return clean_ref_lines(tail)


def parse_references(text, is_text_only=False):
    block = extract_ref_block(text, is_text_only=is_text_only)
    if not block.strip():
        return []

    lines = [ln.strip() for ln in block.splitlines()]
    numbered_hits = sum(1 for ln in lines if re.match(r"^\[\d{1,3}\]\s+\S", ln))
    entries = []

    if numbered_hits >= 3:
        cur_idx, cur_buf = None, []
        for ln in lines:
            if not ln:
                continue
            m = re.match(r"^\[(\d{1,3})\]\s+(.*)$", ln)
            if m:
                if cur_buf:
                    entries.append((cur_idx, " ".join(cur_buf)))
                cur_idx = m.group(1)
                cur_buf = [m.group(2)]
            elif cur_buf:
                cur_buf.append(ln)
        if cur_buf:
            entries.append((cur_idx, " ".join(cur_buf)))
    else:
        # 无编号 Author-Year / Author. Title. 格式（结合几何段落边界 + 未闭合条目保护）
        cur_buf = []
        seq = 1
        for i, ln in enumerate(lines):
            if not ln:
                if cur_buf:
                    joined = " ".join(cur_buf)
                    # 若当前缓冲只是“作者 + 年份.”（长度短且后无标题/会议），绝不在空行处劈断
                    just_author_year = bool(re.search(r"(?:19|20)\d{2}[a-z]?\.\s*$", joined)) and len(joined) < 110 and joined.count(". ") <= 2
                    has_closing = bool(
                        re.search(r"(?:\b\d+\s*[-–]\s*\d+|doi:\S+|10\.\d{4,9}/\S+|arXiv:\S+|\d+:\d+|pages\s+\d+|pp\.\s*\d+|Version\s+[\d.]+|Accessed:\s*\S+|Press|MIT|University|ACM|IEEE|PMLR)\.?$", joined, re.I)
                        or (len(joined) >= 65 and not just_author_year and joined.endswith("."))
                    )
                    if has_closing:
                        entries.append((str(seq), joined))
                        seq += 1
                        cur_buf = []
                continue
            if not cur_buf:
                cur_buf = [ln]
                continue
            prev_done = bool(re.search(r"(?:(?:19|20)\d{2}[a-z]?|doi\s*:\s*\S+|\d+)\.\s*$", cur_buf[-1], re.I))
            is_cont_kw = bool(re.match(r"^(?:In\s+|pp\.|pages|vol\.|volume|arXiv|doi|https?://|10\.\d{4,9}/|and\s+|Proceedings)", ln, re.I))
            looks_author_start = bool(re.match(r"^[A-Z][A-Za-z\u00C0-\u024F\-']+(?:,\s+[A-Z]\.|(?:\s+[A-Z]\.?)*\s+[A-Z][A-Za-z\u00C0-\u024F\-']+(?:,|\s+and\s+|\.))", ln))
            if prev_done and looks_author_start and not is_cont_kw:
                entries.append((str(seq), " ".join(cur_buf)))
                seq += 1
                cur_buf = [ln]
            else:
                cur_buf.append(ln)
        if cur_buf:
            entries.append((str(seq), " ".join(cur_buf)))

    non_paper_kw = re.compile(
        r"\b(?:GNU General Public License|Apache\s+[Ll]icense|Mozilla\s+[Pp]ublic\s+[Ll]icense|"
        r"Creative Commons|Attribution[-–\s]+NonCommercial|Open Database License|Community\s+.*License|"
        r"OpenRAIL|Open Source License|Terms of Use|Sustainable Use License|"
        r"W3C\s+(?:Member|Recommendation)|OASIS\s+.*Standard|Court of Appeals|First amended complaint|ECF No\.|"
        r"System Card|Accessed:\s*\d{4}|Post of\s+\d{1,2}\s+[A-Z]|Replication package|SPDX specification|CycloneDX)\b|"
        r"https?://|github\.com|huggingface\.co",
        re.I,
    )
    academic_venue_kw = re.compile(
        r"\b(?:Proceedings|Conference|Journal|Transactions|Workshop|Symposium|"
        r"NeurIPS|ICLR|ICML|CVPR|ACL|EMNLP|ICSE|FSE|ISSTA|WWW|SIGKDD|"
        r"IEEE|ACM|PMLR|Nature|Science|PeerJ|arXiv|pp\.|pages|"
        r"Semantic Web|Information Systems|Information and Software Technology|"
        r"Automated Software Engineering|Educational and Psychological Measurement|"
        r"Copyright Society|Concurrency and Computation|Software Law Review|"
        r"Machine Learning Research|Computer Vision)\b",
        re.I,
    )
    vol_page_re = re.compile(r"\b\d+\(\d+\):\d+|\b\d{2,4}:\d{3,6}\b|\b\d+:e\d+\b")

    parsed = []
    for idx, raw in entries:
        raw_clean = re.sub(r"[\u00ad\ufffd]", "-", raw)
        raw_clean = re.sub(r"-\s+", "-", re.sub(r"\s+", " ", raw_clean)).strip()
        if len(raw_clean) < 20:
            continue
        doi_m = DOI_RE.search(raw_clean)
        doi = doi_m.group(1).rstrip(".") if doi_m else ""
        arx_m = ARXIV_RE.search(raw_clean)
        arxiv_id = arx_m.group(1) if arx_m else ""

        pub_yr_m = re.search(r"(?:^|\.\s+|\(\s*)(19[6-9]\d|20[0-2]\d)[a-z]?(?:\s*\.|\s*\))", raw_clean)
        if pub_yr_m:
            year_claimed = int(pub_yr_m.group(1))
        else:
            yrs = YEAR_RE.findall(raw_clean)
            year_claimed = int(yrs[-1]) if yrs else None

        # 判断非学术论文条目（GitHub/官网/许可证文本/W3C-SPDX标准/法律判例/System Card 等，排除含卷期页码的期刊会议）
        has_non_paper_signal = bool(non_paper_kw.search(raw_clean))
        has_venue_or_id = bool(doi or arxiv_id or academic_venue_kw.search(raw_clean) or vol_page_re.search(raw_clean))
        is_non_paper = has_non_paper_signal and not has_venue_or_id and len(raw_clean) < 280

        title_guess = guess_title(raw_clean)
        parsed.append({
            "idx": idx,
            "raw": raw_clean[:320],
            "doi": doi,
            "arxiv_id": arxiv_id,
            "year_claimed": year_claimed,
            "is_non_paper": is_non_paper,
            "title_guess": title_guess,
        })
    return parsed


def guess_title(raw):
    # 1. Author. YYYY. Title. 格式（ACL / ACM Author-Year 常见体例）
    ay_m = re.search(r"\.\s*(?:19[6-9]\d|20[0-2]\d)[a-z]?\.\s+(.+)$", raw)
    if ay_m:
        rest = ay_m.group(1).strip()
        # 切分到 In Proceedings / ArXiv / Journal / 卷期号之前
        end_m = re.search(
            r"(?<=[.!?\"'\u2019\u201d])\s+(?=(?:In\s+(?:Proceedings|Advances|The\s+|Computer\s+|Findings|Companion)|"
            r"Proceedings\s+of|Journal\s+of|Transactions\s+on|ACM\s+Transactions|IEEE\s+|"
            r"ArXiv\s+preprint|arXiv\s+preprint|Preprint,|Nature\s+|PeerJ\s+|Semantic\s+Web|"
            r"Information\s+(?:and|Systems)|Software\s+and|Automated\s+|Contemporary\s+|Concurrency\s+|"
            r"W3C\s+|OASIS\s+|Version\s+\d))",
            rest,
        )
        cand = rest[: end_m.start()].strip() if end_m else rest.split(". ")[0].strip()
        if 10 <= len(cand) <= 220:
            return cand.rstrip(".,;")
    # 2. 双引号标题
    qm = re.search(r"[\"\u201c]([^\"\u201d]{12,220})[\"\u201d]", raw)
    if qm:
        return qm.group(1).strip().rstrip(".,;")
    # 3. 保护人名缩写与文献缩写句点，防止把作者中间名 "C. " 或 "P. W. " 劈成两半
    protected = raw
    for _ in range(2):
        protected = re.sub(r"\b([A-Z])\.\s+", r"\1__DOT__ ", protected)
    protected = re.sub(r"\b(et al|pp|vol|no|ed|eds|proc|conf)\.\s+", r"\1__DOT__ ", protected, flags=re.I)
    parts = [p.replace("__DOT__", ".").strip() for p in re.split(r"\.\s+(?=[A-Za-z0-9])", protected) if len(p.strip()) >= 8]
    if len(parts) >= 2:
        for cand in parts[1:]:
            if re.match(r"^(?:In\s+|Proceedings|arXiv|IEEE|ACM|pp\.|pages|doi|http|\d{4}|volume\b)", cand, re.I):
                continue
            c = re.sub(r"^(?:\(\d{4}[a-z]?\)\s*\.?\s*)", "", cand).strip()
            c = re.split(r"\s+(?:In\s+[A-Z]|In\s+Proceedings|arXiv\s+preprint|IEEE\s+Transactions|Journal\s+of|Proceedings\s+of)\b", c)[0].strip()
            if c.count(",") >= 3 and " and " in c and len(c) < 120:
                continue
            if 12 <= len(c) <= 220:
                return c.rstrip(".,;")
    c = parts[0] if parts else raw[:140]
    return c.rstrip(".,;")[:200]


def _sanitize_err(msg):
    """屏蔽错误串中可能出现的 API Key，防止写入日志或报告."""
    return re.sub(r"(api_key=)[^&\s\"']+", r"\1***", str(msg or ""))


def _reset_openalex_key_cache():
    global _OA_KEY_CACHE_SIG, _OA_KEY_CACHE, _OA_KEY_IDX
    with _OA_KEY_LOCK:
        _OA_KEY_CACHE_SIG = None
        _OA_KEY_CACHE = []
        _OA_KEY_IDX = 0


def _load_openalex_keys(force_reload=False):
    """按优先级加载可选 OpenAlex API Key 池（无配置时返回空列表走匿名请求）."""
    global _OA_KEY_CACHE_SIG, _OA_KEY_CACHE, _OA_KEY_IDX
    env_key = os.environ.get("OPENALEX_API_KEY", "").strip()
    env_file = os.environ.get("OPENALEX_KEYS_FILE", "").strip()
    sig = (env_key, env_file)
    with _OA_KEY_LOCK:
        if not force_reload and _OA_KEY_CACHE_SIG == sig:
            return list(_OA_KEY_CACHE)
        keys = []
        seen = set()

        def _add(k):
            k = (k or "").strip()
            if k and k not in seen:
                seen.add(k)
                keys.append(k)

        if env_key:
            for item in re.split(r"[\s,]+", env_key):
                _add(item)

        paths = []
        if env_file:
            paths.append(env_file)
        paths.extend(_DEFAULT_OA_KEY_PATHS)
        for p in paths:
            fp = os.path.expanduser(p)
            if not os.path.isfile(fp):
                continue
            try:
                with open(fp, encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        line = line.split("#", 1)[0].strip()
                        _add(line)
            except OSError:
                continue

        _OA_KEY_CACHE_SIG = sig
        _OA_KEY_CACHE = keys
        _OA_KEY_IDX = 0
        return list(keys)


def _next_openalex_key():
    global _OA_KEY_IDX
    keys = _load_openalex_keys()
    if not keys:
        return ""
    with _OA_KEY_LOCK:
        # 使用最新缓存列表（长度可能刚更新）
        pool = _OA_KEY_CACHE or keys
        key = pool[_OA_KEY_IDX % len(pool)]
        _OA_KEY_IDX = (_OA_KEY_IDX + 1) % len(pool)
        return key


def _with_openalex_params(url):
    key = _next_openalex_key()
    sep = "&" if "?" in url else "?"
    if key and "api_key=" not in url:
        url = f"{url}{sep}api_key={urllib.parse.quote(key, safe='')}"
        sep = "&"
    mailto = (os.environ.get("OPENALEX_MAILTO") or os.environ.get("CROSSREF_MAILTO") or "").strip()
    if mailto and "mailto=" not in url:
        url = f"{url}{sep}mailto={urllib.parse.quote(mailto, safe='@._+-')}"
    return url


def _with_crossref_mailto(url):
    mailto = (os.environ.get("CROSSREF_MAILTO") or "").strip()
    if mailto and "mailto=" not in url:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}mailto={urllib.parse.quote(mailto, safe='@._+-')}"
    return url


def _http_get_json(url, timeout=10):
    for attempt in range(2):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", "ignore")), "ok"
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt == 0:
                time.sleep(0.9)
                continue
            return None, f"http_{e.code}"
        except Exception as e:
            if attempt == 0:
                time.sleep(0.6)
                continue
            return None, f"err:{_sanitize_err(e)[:50]}"
    return None, "err:retry_exhausted"


TRANSIENT_LOOKUP_HTTP = {403, 408, 429}


def _is_transient_lookup_error(err):
    """区分「这次没查成」和「确实查无此文」。

    http_404 / http_410 / not_found / arxiv_not_found 说明公开库里没有这篇文献；
    其余传输层错误（429、5xx、超时、JSON/XML 解析失败、arXiv 返回 Error）只说明
    核验没完成，不该按 UNVERIFIED 记。
    """
    if not err:
        return False
    if err.startswith("err:") or err.startswith("arxiv_err:") or err == "arxiv_empty":
        return True
    m = re.fullmatch(r"http_(\d{3})", err)
    if m:
        code = int(m.group(1))
        return code in TRANSIENT_LOOKUP_HTTP or code >= 500
    return False


def _pick_lookup_error(*errs):
    """多源均未命中时，优先保留瞬态传输错误（避免 404 掩盖 429/5xx）."""
    non_empty = [e for e in errs if e and e != "ok"]
    for e in non_empty:
        if _is_transient_lookup_error(e):
            return e
    return non_empty[0] if non_empty else "not_found"


def _norm_title(t):
    t = re.sub(r"[^a-z0-9\s]", " ", (t or "").lower())
    return re.sub(r"\s+", " ", t).strip()


def title_similarity(a, b):
    na, nb = _norm_title(a), _norm_title(b)
    if not na or not nb:
        return 0.0
    seq = difflib.SequenceMatcher(None, na, nb).ratio()
    ta, tb = set(na.split()), set(nb.split())
    if not ta or not tb:
        return seq
    inter = len(ta & tb)
    f1 = 2 * inter / (len(ta) + len(tb))
    return round(max(seq, f1), 4)


def _extract_crossref_year(msg):
    for key in ("published-print", "published-online", "issued", "created"):
        dp = (msg.get(key) or {}).get("date-parts") or []
        if dp and isinstance(dp[0], list) and dp[0]:
            try:
                return int(dp[0][0])
            except Exception:
                pass
    return None


def _norm_doi(doi):
    if not doi:
        return ""
    return re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi.strip(), flags=re.I)


def lookup_doi(doi):
    doi = _norm_doi(doi)
    # 1. OpenAlex (同时返回撤稿状态、OA 链接与标准标题)
    oa_url = _with_openalex_params(
        "https://api.openalex.org/works/https://doi.org/" + urllib.parse.quote(doi, safe="/:") + "?select=title,doi,publication_year,is_retracted,open_access,primary_location,ids"
    )
    oa_data, oa_err = _http_get_json(oa_url, timeout=9)
    if oa_data and oa_data.get("title"):
        loc = oa_data.get("primary_location") or {}
        src = (loc.get("source") or {}).get("display_name") or ""
        arx_id = ""
        ids = oa_data.get("ids") or {}
        for link in (loc.get("pdf_url") or "", oa_data.get("open_access", {}).get("oa_url") or "", str(ids)):
            m = re.search(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", str(link), re.I)
            if m:
                arx_id = m.group(1)
                break
        return {
            "title": oa_data.get("title", ""),
            "doi": _norm_doi(oa_data.get("doi") or doi),
            "arxiv": arx_id,
            "venue": src,
            "year": oa_data.get("publication_year"),
            "oaPdf": loc.get("pdf_url") or (oa_data.get("open_access") or {}).get("oa_url") or "",
            "is_retracted": bool(oa_data.get("is_retracted", False)),
            "sim": 1.0,
            "confidence": "high",
            "source": "openalex",
        }, "ok"

    # 2. Crossref 回退
    cr_url = _with_crossref_mailto("https://api.crossref.org/works/" + urllib.parse.quote(doi, safe=""))
    cr_data, cr_err = _http_get_json(cr_url, timeout=10)
    msg = (cr_data or {}).get("message") if isinstance(cr_data, dict) else None
    if msg:
        titles = msg.get("title") or [""]
        venues = msg.get("container-title") or [""]
        return {
            "title": titles[0] if titles else "",
            "doi": _norm_doi(msg.get("DOI") or doi),
            "arxiv": "",
            "venue": venues[0] if venues else "",
            "year": _extract_crossref_year(msg),
            "oaPdf": "",
            "is_retracted": False,
            "sim": 1.0,
            "confidence": "high",
            "source": "crossref",
        }, "ok"
    return None, _pick_lookup_error(oa_err, cr_err)


def lookup_arxiv(arxiv_id):
    clean_id = re.sub(r"v\d+$", "", arxiv_id.strip())
    url = "https://export.arxiv.org/api/query?id_list=" + urllib.parse.quote(clean_id)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
        ns = {"a": "http://www.w3.org/2005/Atom"}
        entry = root.find("a:entry", ns)
        if entry is None:
            return None, "arxiv_not_found"
        t_el = entry.find("a:title", ns)
        pub_el = entry.find("a:published", ns)
        title = re.sub(r"\s+", " ", (t_el.text or "")).strip() if t_el is not None else ""
        if not title or "Error" in title and len(title) < 20:
            return None, "arxiv_empty"
        yr = None
        if pub_el is not None and pub_el.text:
            ym = re.match(r"(\d{4})", pub_el.text.strip())
            if ym:
                yr = int(ym.group(1))
        return {
            "title": title,
            "doi": f"10.48550/arXiv.{clean_id}",
            "arxiv": clean_id,
            "venue": "arXiv",
            "year": yr,
            "oaPdf": f"https://arxiv.org/pdf/{clean_id}",
            "is_retracted": False,
            "sim": 1.0,
            "confidence": "high",
            "source": "arxiv",
        }, "ok"
    except Exception as e:
        return None, f"arxiv_err:{str(e)[:50]}"


def search_by_title(title_guess):
    best = None
    best_sim = 0.0

    # 1. OpenAlex 标题检索
    oa_url = _with_openalex_params(
        "https://api.openalex.org/works?search="
        + urllib.parse.quote(title_guess[:180])
        + "&per-page=3&select=title,doi,publication_year,is_retracted,open_access,primary_location,ids"
    )
    oa_data, oa_err = _http_get_json(oa_url, timeout=10)
    for w in (oa_data or {}).get("results") or []:
        wt = w.get("title") or ""
        sim = title_similarity(title_guess, wt)
        if sim > best_sim:
            best_sim = sim
            loc = w.get("primary_location") or {}
            src = (loc.get("source") or {}).get("display_name") or ""
            arx_id = ""
            for link in (loc.get("pdf_url") or "", (w.get("open_access") or {}).get("oa_url") or "", str(w.get("ids") or "")):
                m = re.search(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", str(link), re.I)
                if m:
                    arx_id = m.group(1)
                    break
            best = {
                "title": wt,
                "doi": _norm_doi(w.get("doi") or ""),
                "arxiv": arx_id,
                "venue": src,
                "year": w.get("publication_year"),
                "oaPdf": loc.get("pdf_url") or (w.get("open_access") or {}).get("oa_url") or "",
                "is_retracted": bool(w.get("is_retracted", False)),
                "sim": sim,
                "confidence": "high" if sim >= 0.85 else ("medium" if sim >= 0.65 else "low"),
                "source": "openalex",
            }
    if best and best_sim >= 0.85:
        return best, "ok"

    # 2. Crossref 标题检索补充（覆盖 OpenAlex 未收录或近刊论文）
    cr_url = _with_crossref_mailto(
        "https://api.crossref.org/works?query.bibliographic=" + urllib.parse.quote(title_guess[:180]) + "&rows=3"
    )
    cr_data, cr_err = _http_get_json(cr_url, timeout=12)
    items = ((cr_data or {}).get("message") or {}).get("items") or []
    for it in items:
        wt = (it.get("title") or [""])[0]
        sim = title_similarity(title_guess, wt)
        if sim > best_sim:
            best_sim = sim
            venues = it.get("container-title") or [""]
            best = {
                "title": wt,
                "doi": _norm_doi(it.get("DOI") or ""),
                "arxiv": "",
                "venue": venues[0] if venues else "",
                "year": _extract_crossref_year(it),
                "oaPdf": "",
                "is_retracted": False,
                "sim": sim,
                "confidence": "high" if sim >= 0.85 else ("medium" if sim >= 0.65 else "low"),
                "source": "crossref",
            }
    if best:
        # Crossref 命中但未检查撤稿时，若存在 DOI 则补查一次 OpenAlex 撤稿标志
        if best.get("doi") and best.get("source") == "crossref" and best_sim >= 0.65:
            best["is_retracted"] = check_openalex_retracted(best["doi"])
        return best, "ok"
    return None, _pick_lookup_error(oa_err, cr_err)


def check_openalex_retracted(doi):
    if not doi:
        return False
    url = _with_openalex_params(
        "https://api.openalex.org/works/https://doi.org/" + urllib.parse.quote(_norm_doi(doi), safe="/:") + "?select=is_retracted"
    )
    data, _ = _http_get_json(url, timeout=6)
    return bool((data or {}).get("is_retracted", False))


def build_fetch_hint(meta):
    if not meta:
        return ""
    arx = meta.get("arxiv") or ""
    oa = meta.get("oaPdf") or ""
    doi = meta.get("doi") or ""
    if arx:
        return f"arXiv PDF: https://arxiv.org/pdf/{arx}"
    if oa:
        return f"OA PDF: {oa}"
    if doi:
        return f"DOI: https://doi.org/{doi}"
    return ""


def verify_one(entry):
    if entry["is_non_paper"]:
        return {**entry, "status": "NON_PAPER_REF", "matched": None, "fetch_hint": ""}

    meta = None
    via = ""
    errs = []
    if entry["doi"]:
        meta, err = lookup_doi(entry["doi"])
        via = "doi"
        errs.append(err)
    if not meta and entry["arxiv_id"]:
        meta, err = lookup_arxiv(entry["arxiv_id"])
        via = "arxiv"
        errs.append(err)
    if not meta and entry["title_guess"]:
        meta, err = search_by_title(entry["title_guess"])
        via = "title"
        errs.append(err)

    if not meta:
        transient = any(_is_transient_lookup_error(e) for e in errs)
        return {
            **entry,
            "status": "LOOKUP_FAILED" if transient else "UNVERIFIED",
            "via": via or "none",
            "note": "; ".join(dict.fromkeys(e for e in errs if e)) or "not_found",
            "matched": None,
            "fetch_hint": "",
        }

    retracted = bool(meta.get("is_retracted", False))
    sim = meta.get("sim")
    if sim is None and via in ("doi", "arxiv"):
        sim = 1.0
    conf = meta.get("confidence", "")
    yr_found = meta.get("year")
    yr_claimed = entry["year_claimed"]

    if retracted:
        status = "RETRACTED"
    elif via in ("doi", "arxiv") or conf == "high" or (isinstance(sim, (int, float)) and sim >= 0.85):
        if yr_claimed and yr_found and abs(int(yr_claimed) - int(yr_found)) >= 2:
            status = "YEAR_MISMATCH"
        else:
            status = "VERIFIED"
    elif isinstance(sim, (int, float)) and sim >= 0.65:
        status = "LOW_CONFIDENCE"
    else:
        status = "UNVERIFIED"

    return {
        **entry,
        "status": status,
        "via": via,
        "is_retracted": retracted,
        "matched": {
            "title": meta.get("title", ""),
            "doi": meta.get("doi", ""),
            "arxiv": meta.get("arxiv", ""),
            "venue": meta.get("venue", ""),
            "year": yr_found,
            "oaPdf": meta.get("oaPdf", ""),
            "sim": sim,
            "confidence": conf,
            "source": meta.get("source", ""),
        },
        "fetch_hint": build_fetch_hint(meta),
    }


def audit_text(raw_text, path, max_refs=20, audit_all=False, workers=3, is_text_only=False):
    t0 = time.time()
    parsed = parse_references(raw_text, is_text_only=is_text_only)
    target = parsed if audit_all else parsed[:max_refs]
    results = []
    if target:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            results = list(ex.map(verify_one, target))

    counts = Counter(r["status"] for r in results)
    return {
        "path": path,
        "total_refs_parsed": len(parsed),
        "audited_count": len(results),
        "elapsed_sec": round(time.time() - t0, 2),
        "counts": dict(counts),
        "results": results,
    }


HYPHEN_KEEP_PREFIXES = {
    "non", "multi", "cross", "pre", "post", "sub", "self", "co", "re", "anti",
    "fine", "end", "real", "open", "long", "high", "low", "well", "two", "three",
    "zero", "one", "semi", "inter", "over", "under", "auto", "meta", "micro",
    "macro", "hyper", "super", "ultra", "large", "small", "short", "full", "half",
    "mid", "top", "all", "class", "task", "thin", "edge", "cloud", "model", "data",
    "code", "rule", "term", "free", "case", "time", "type", "cost", "step", "line",
    "font", "text", "page", "user", "word", "head", "tail", "single", "double",
    "dual", "base", "core", "hard", "soft", "fast", "deep", "wide", "rich", "raw",
    "new", "old", "llm", "ai", "ml", "dl", "os", "ui", "vlm", "context", "action",
    "license", "release", "reuse", "clause", "agent", "source", "target", "impact",
    "graph", "layout", "render", "client", "server", "device", "scarce", "worst",
    "retrieval", "few", "pair", "token", "document", "dependency",
}


def _extract_clean_lines(page):
    """从 page.get_text('dict') 提取行，剥离 ICLR/ACL/NeurIPS 左右边缘行号与页边纯数字."""
    w = page.rect.width
    lines_out = []
    for b in page.get_text("dict").get("blocks", []):
        if b.get("type", 0) != 0:
            continue
        for ln in b.get("lines", []):
            kept_spans = []
            for sp in ln.get("spans", []):
                raw_t = sp.get("text") or ""
                st = raw_t.strip()
                if not st:
                    continue
                sb = sp.get("bbox", (0, 0, 0, 0))
                in_margin = sb[2] < w * 0.16 or sb[0] > w * 0.84
                if in_margin and re.fullmatch(r"\d{1,4}", st):
                    continue
                kept_spans.append((sb, raw_t))
            if not kept_spans:
                continue
            # 按 span x0 拼接本行文本（间隔小时紧拼，间隔正常补空格）
            kept_spans.sort(key=lambda item: item[0][0])
            parts = [kept_spans[0][1]]
            for idx in range(1, len(kept_spans)):
                prev_b = kept_spans[idx - 1][0]
                cur_b = kept_spans[idx][0]
                gap = cur_b[0] - prev_b[2]
                if gap > 1.2 and not parts[-1].endswith(" ") and not kept_spans[idx][1].startswith(" "):
                    parts.append(" ")
                parts.append(kept_spans[idx][1])
            text = re.sub(r"\s+", " ", "".join(parts)).strip()
            if not text:
                continue
            x0 = min(item[0][0] for item in kept_spans)
            y0 = min(item[0][1] for item in kept_spans)
            x1 = max(item[0][2] for item in kept_spans)
            y1 = max(item[0][3] for item in kept_spans)
            lines_out.append((x0, y0, x1, y1, text))
    return lines_out


def _join_column_lines(col_lines):
    """合并同一栏内相邻行：根据垂直行距与悬挂缩进恢复仅在真实段落边界插空行."""
    if not col_lines:
        return []
    paras = []
    cur = col_lines[0][4]
    prev_x0, prev_y0, prev_x1, prev_y1 = col_lines[0][:4]
    for x0, y0, x1, y1, txt in col_lines[1:]:
        prev_h = max(prev_y1 - prev_y0, 6.0)
        cur_h = max(y1 - y0, 6.0)
        dy = y0 - prev_y1
        hanging_reset = (prev_x0 - x0) >= 6.0 and not re.match(r"^(?:and|or|in|of|the|on|for|with|to|pp\.|pages)\b", txt, re.I)
        sec_boundary = bool(
            re.fullmatch(r"(?:\d{1,4}\s+)?(?:References|REFERENCES|R\s*EFERENCES|Appendix|APPENDIX)", txt.strip())
            or re.fullmatch(r"(?:\d{1,4}\s+)?(?:References|REFERENCES|R\s*EFERENCES|Appendix|APPENDIX)", cur.strip())
            or re.match(r"^(?:A(?:\.1)?\s+[A-Z]|This appendix\b)", txt.strip())
        )
        is_para_break = sec_boundary or (dy > max(prev_h, cur_h) * 0.45) or hanging_reset
        if is_para_break:
            paras.append(cur)
            cur = txt
        else:
            # 跨行断词连字符处理
            cur_clean = cur.rstrip()
            if (cur_clean.endswith("-") or cur_clean.endswith("\u00ad") or cur_clean.endswith("\ufffd")) and re.match(r"^[a-z]", txt):
                stem_m = re.search(r"([A-Za-z]+)[-–\u00ad\ufffd]$", cur_clean)
                prefix = stem_m.group(1).lower() if stem_m else ""
                if prefix in HYPHEN_KEEP_PREFIXES:
                    cur = cur_clean[:-1] + "-" + txt
                else:
                    cur = cur_clean[:-1] + txt
            else:
                cur = cur + " " + txt
        prev_x0, prev_y0, prev_x1, prev_y1 = x0, y0, x1, y1
    paras.append(cur)
    return paras


def _order_two_column_lines(lines_in, page_width):
    """按通栏分段 -> 左栏(y0) -> 右栏(y0) 排好整页并按几何段落合并."""
    if not lines_in:
        return ""
    mid_x = page_width * 0.5
    wide_idx = {
        i for i, l in enumerate(lines_in)
        if (l[2] - l[0]) > page_width * 0.56 and l[0] < mid_x - 20 and l[2] > mid_x + 20
    }
    narrow = [l for i, l in enumerate(lines_in) if i not in wide_idx]
    has_two_col = (
        any(l[2] <= mid_x + 25 for l in narrow)
        and any(l[0] >= mid_x - 25 for l in narrow)
        and len(narrow) >= 6
    )
    if not has_two_col:
        ordered = sorted(lines_in, key=lambda l: (round(l[1], 1), round(l[0], 1)))
        return "\n\n".join(_join_column_lines(ordered))

    wide_lines = sorted((lines_in[i] for i in wide_idx), key=lambda l: l[1])
    out_chunks = []
    prev_y = -1e9
    for wl in wide_lines:
        band = [l for l in narrow if prev_y <= l[1] < wl[1]]
        left = sorted((l for l in band if (l[0] + l[2]) * 0.5 <= mid_x), key=lambda l: l[1])
        right = sorted((l for l in band if (l[0] + l[2]) * 0.5 > mid_x), key=lambda l: l[1])
        out_chunks.extend(_join_column_lines(left))
        out_chunks.extend(_join_column_lines(right))
        out_chunks.append(wl[4])
        prev_y = wl[3] - 2
    tail = [l for l in narrow if l[1] >= prev_y]
    left = sorted((l for l in tail if (l[0] + l[2]) * 0.5 <= mid_x), key=lambda l: l[1])
    right = sorted((l for l in tail if (l[0] + l[2]) * 0.5 > mid_x), key=lambda l: l[1])
    out_chunks.extend(_join_column_lines(left))
    out_chunks.extend(_join_column_lines(right))
    return "\n\n".join(out_chunks)


def extract_pdf_text(pdf_path):
    """优先使用 PyMuPDF 行级几何去边行号 + 双栏段落重排提取文本；失败再回退 pdftotext."""
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(pdf_path)
        pages = []
        for page in doc:
            lines_clean = _extract_clean_lines(page)
            pages.append(_order_two_column_lines(lines_clean, page.rect.width))
        doc.close()
        joined = "\x0c".join(pages)
        if joined.strip():
            return joined
    except Exception:
        pass
    try:
        proc = subprocess.run(["pdftotext", pdf_path, "-"], capture_output=True, text=True, errors="ignore")
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout
    except Exception as e:
        print(f"PDF text extraction failed (install PyMuPDF or poppler): {e}", file=sys.stderr)
        sys.exit(1)
    print("PDF text extraction produced empty text", file=sys.stderr)
    sys.exit(1)


def print_summary(rep):
    c = rep["counts"]
    print(
        f"[CITATION AUDIT] {os.path.basename(rep['path'])} | parsed={rep['total_refs_parsed']} "
        f"audited={rep['audited_count']} time={rep['elapsed_sec']}s | "
        f"VERIFIED={c.get('VERIFIED',0)} LOW_CONF={c.get('LOW_CONFIDENCE',0)} "
        f"YEAR_MISMATCH={c.get('YEAR_MISMATCH',0)} UNVERIFIED={c.get('UNVERIFIED',0)} "
        f"RETRACTED={c.get('RETRACTED',0)} NON_PAPER={c.get('NON_PAPER_REF',0)} "
        f"LOOKUP_FAILED={c.get('LOOKUP_FAILED',0)}"
    )
    for r in rep["results"]:
        st = r["status"]
        if st != "VERIFIED":
            m = r.get("matched") or {}
            print(
                f"  [{st:14s}] #{r['idx']} | guess='{r['title_guess'][:65]}' "
                f"(claimed={r['year_claimed']}) -> found='{str(m.get('title',''))[:55]}' (yr={m.get('year')}, sim={m.get('sim')})"
            )
    hints = [r for r in rep["results"] if r.get("fetch_hint")]
    if hints:
        print(f"  [可访问/待核验条目链接示例 ({len(hints)}/{rep['audited_count']})]")
        for r in hints[:5]:
            print(f"    #{r['idx']}: {r['fetch_hint']}")


def main():
    ap = argparse.ArgumentParser(description="Full-bibliography verification via public Crossref / OpenAlex / arXiv APIs")
    ap.add_argument("target", help="PDF path or text file (with --text-only)")
    ap.add_argument("--text-only", action="store_true")
    ap.add_argument("--max-refs", type=int, default=20)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.text_only:
        text = open(args.target, encoding="utf-8", errors="replace").read()
    else:
        text = extract_pdf_text(args.target)

    rep = audit_text(text, args.target, max_refs=args.max_refs, audit_all=args.all, workers=args.workers, is_text_only=args.text_only)
    if args.summary and not args.json:
        print_summary(rep)
    else:
        print(json.dumps(rep, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
