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
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter

USER_AGENT = "SciSlopScan/1.0 (https://github.com/morningD/scislop-scan; mailto:scislop-scan@users.noreply.github.com)"

REF_HEADER_RE = re.compile(r"(?:^|\n|\x0c)\s*(?:References|REFERENCES|R\s*EFERENCES)\s*\n")
REF_END_RE = re.compile(
    r"(?:^|\n|\x0c)\s*(?:A\s*PPENDIX|Appendix|ETHICS STATEMENT|Ethics Statement|"
    r"REPRODUCIBILITY STATEMENT|Reproducibility Statement|CHECKLIST|Checklist|ACKNOWLEDGMENTS|Acknowledgements|"
    r"A(?:\.1)?(?:\s+|\s*\n\s*)(?:Limitations|Notation|Appendix|Proofs?|Additional|Supplementary|Implementation|Experimental|Ethics|Broader Impact))\b"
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
        # 无编号 Author-Year / Author. Title. 格式
        cur_buf = []
        seq = 1
        for ln in lines:
            if not ln:
                if cur_buf and re.search(r"(?:\d{4}|doi:|10\.\d{4,9}/\S+)\.?\s*$", cur_buf[-1], re.I):
                    entries.append((str(seq), " ".join(cur_buf)))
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

    parsed = []
    for idx, raw in entries:
        raw_clean = re.sub(r"-\s+", "-", re.sub(r"\s+", " ", raw)).strip()
        if len(raw_clean) < 20:
            continue
        doi_m = DOI_RE.search(raw_clean)
        doi = doi_m.group(1).rstrip(".") if doi_m else ""
        arx_m = ARXIV_RE.search(raw_clean)
        arxiv_id = arx_m.group(1) if arx_m else ""
        yrs = YEAR_RE.findall(raw_clean)
        year_claimed = int(yrs[-1]) if yrs else None

        # 判断非学术论文条目（纯 GitHub/官网链接等）
        has_url = bool(re.search(r"https?://|github\.com|huggingface\.co", raw_clean, re.I))
        has_venue_or_id = bool(doi or arxiv_id or re.search(r"\b(?:Proceedings|Conference|Journal|Transactions|Workshop|Symposium|NeurIPS|ICLR|ICML|CVPR|ACL|EMNLP|IEEE|ACM|AAAI|VLDB|arXiv|pp\.|pages)\b", raw_clean, re.I))
        is_non_paper = has_url and not has_venue_or_id and len(raw_clean) < 220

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
    # 1. 双引号标题
    qm = re.search(r"[\"\u201c]([^\"\u201d]{12,220})[\"\u201d]", raw)
    if qm:
        return qm.group(1).strip().rstrip(".,;")
    # 2. 保护人名缩写与文献缩写句点，防止把作者中间名 "C. " 或 "P. W. " 劈成两半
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


def _http_get_json(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "ignore")), "ok"
    except urllib.error.HTTPError as e:
        return None, f"http_{e.code}"
    except Exception as e:
        return None, f"err:{str(e)[:50]}"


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
    oa_url = "https://api.openalex.org/works/https://doi.org/" + urllib.parse.quote(doi, safe="/:") + "?select=title,doi,publication_year,is_retracted,open_access,primary_location,ids"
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
    cr_url = "https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="")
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
    return None, (oa_err if oa_err != "ok" else cr_err)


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
    last_err = "not_found"

    # 1. OpenAlex 标题检索
    oa_url = (
        "https://api.openalex.org/works?search="
        + urllib.parse.quote(title_guess[:180])
        + "&per-page=3&select=title,doi,publication_year,is_retracted,open_access,primary_location,ids"
    )
    oa_data, oa_err = _http_get_json(oa_url, timeout=10)
    last_err = oa_err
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
    cr_url = "https://api.crossref.org/works?query.bibliographic=" + urllib.parse.quote(title_guess[:180]) + "&rows=3"
    cr_data, cr_err = _http_get_json(cr_url, timeout=12)
    if cr_err != "ok" and last_err == "ok":
        last_err = cr_err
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
    return None, last_err


def check_openalex_retracted(doi):
    if not doi:
        return False
    url = "https://api.openalex.org/works/https://doi.org/" + urllib.parse.quote(_norm_doi(doi), safe="/:") + "?select=is_retracted"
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
    err = ""
    if entry["doi"]:
        meta, err = lookup_doi(entry["doi"])
        via = "doi"
    if not meta and entry["arxiv_id"]:
        meta, err = lookup_arxiv(entry["arxiv_id"])
        via = "arxiv"
    if not meta and entry["title_guess"]:
        meta, err = search_by_title(entry["title_guess"])
        via = "title"

    if not meta:
        return {
            **entry,
            "status": "UNVERIFIED",
            "via": via or "none",
            "note": err or "not_found",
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


def extract_pdf_text(pdf_path):
    try:
        proc = subprocess.run(["pdftotext", pdf_path, "-"], capture_output=True, text=True, errors="ignore")
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout
    except Exception:
        pass
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(pdf_path)
        text = "\x0c".join(page.get_text("text") for page in doc)
        doc.close()
        return text
    except Exception as e:
        print(f"PDF text extraction failed (install poppler or PyMuPDF): {e}", file=sys.stderr)
        sys.exit(1)


def print_summary(rep):
    c = rep["counts"]
    print(
        f"[CITATION AUDIT] {os.path.basename(rep['path'])} | parsed={rep['total_refs_parsed']} "
        f"audited={rep['audited_count']} time={rep['elapsed_sec']}s | "
        f"VERIFIED={c.get('VERIFIED',0)} LOW_CONF={c.get('LOW_CONFIDENCE',0)} "
        f"YEAR_MISMATCH={c.get('YEAR_MISMATCH',0)} UNVERIFIED={c.get('UNVERIFIED',0)} "
        f"RETRACTED={c.get('RETRACTED',0)} NON_PAPER={c.get('NON_PAPER_REF',0)}"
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
