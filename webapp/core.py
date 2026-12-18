"""scislop-scan Web UI / MCP 服务核心逻辑：本地扫描、OCR（Tesseract / 视觉模型）、LLM 深度审计.

供 Gradio 页面与 MCP 工具共用；不保存任何 API Key。上游引擎默认取本仓库 scripts/scan.py，
也可用环境变量 SCISLOP_DIR 指定（HF Space 打包布局为 <app>/scislop-scan/scripts/）。
"""
from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterator, Optional

import pymupdf as fitz
import requests

ROOT = Path(__file__).resolve().parent


def _resolve_engine_dir() -> Path:
    env = os.environ.get("SCISLOP_DIR", "").strip()
    if env:
        return Path(env)
    for cand in (ROOT.parent, ROOT / "scislop-scan"):
        if (cand / "scripts" / "scan.py").is_file():
            return cand
    return ROOT.parent


SCISLOP_DIR = _resolve_engine_dir()
SCAN_SCRIPT = SCISLOP_DIR / "scripts" / "scan.py"

MAX_PDF_BYTES = 40 * 1024 * 1024
SCAN_TIMEOUT_SEC = int(os.environ.get("SCISLOP_SCAN_TIMEOUT", "420"))
OCR_MAX_PAGES = int(os.environ.get("SCISLOP_OCR_MAX_PAGES", "30"))
LLM_MAX_CHARS = int(os.environ.get("SCISLOP_LLM_MAX_CHARS", "30000"))

DEFAULT_LLM = {
    "protocol": "openai",
    "base_url": os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1"),
    "api_key": os.environ.get("LLM_API_KEY", ""),
    "model": os.environ.get("LLM_MODEL", "gpt-4o-mini"),
}
DEFAULT_OCR = {
    "protocol": os.environ.get("OCR_PROTOCOL", "openai"),
    "base_url": os.environ.get("OCR_BASE_URL", "https://router.huggingface.co/v1"),
    "api_key": os.environ.get("OCR_API_KEY", os.environ.get("HF_TOKEN", "")),
    "model": os.environ.get("OCR_MODEL", "Qwen/Qwen3-VL-8B-Instruct"),
}


class ScanError(RuntimeError):
    """可展示给用户的错误."""


@contextlib.contextmanager
def _tempdir(prefix: str) -> Iterator[str]:
    """临时目录；清理失败不影响主流程（部分沙箱/杀软会锁定子进程产物）."""
    d = tempfile.mkdtemp(prefix=prefix)
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


# --------------------------------------------------------------------------- helpers
def _norm_cfg(cfg: Optional[dict], default: dict) -> dict:
    out = dict(default)
    if cfg:
        for k in ("protocol", "base_url", "api_key", "model"):
            v = cfg.get(k)
            if v is not None:
                out[k] = str(v).strip()
    if not out.get("base_url"):
        out["base_url"] = default["base_url"]
    return out


def mask_secret(text: str, secret: str = "") -> str:
    if secret:
        text = text.replace(secret, "***")
    return re.sub(r"(api_key=)[^&\s\"']+", r"\1***", text)


def _pdf_from_b64(pdf_base64: str) -> bytes:
    s = (pdf_base64 or "").strip()
    if s.startswith("data:") and "," in s:
        s = s.split(",", 1)[1]
    try:
        data = base64.b64decode(s, validate=False)
    except Exception as exc:  # noqa: BLE001
        raise ScanError(f"pdf_base64 不是合法的 base64: {exc}") from exc
    if not data.startswith(b"%PDF-"):
        raise ScanError("输入内容不是 PDF（缺少 %PDF- 头）")
    if len(data) > MAX_PDF_BYTES:
        raise ScanError(f"PDF 过大（{len(data) // 1024 // 1024} MB），上限 {MAX_PDF_BYTES // 1024 // 1024} MB")
    return data


def _check_pdf_file(path: str) -> None:
    if not os.path.isfile(path):
        raise ScanError("未收到 PDF 文件")
    if os.path.getsize(path) > MAX_PDF_BYTES:
        raise ScanError(f"PDF 过大（上限 {MAX_PDF_BYTES // 1024 // 1024} MB）")
    with open(path, "rb") as fh:
        if not fh.read(5).startswith(b"%PDF-"):
            raise ScanError("输入内容不是 PDF（缺少 %PDF- 头）")


# --------------------------------------------------------------------------- scan engine
def run_scan_file(pdf_path: str, paper_type: str = "auto", online: bool = True,
                  max_refs: int = 25, workers: int = 2) -> tuple[dict, str]:
    """调用上游 scan.py，返回 (json_bundle, markdown_report)."""
    if not SCAN_SCRIPT.is_file():
        raise ScanError(
            f"找不到 scislop-scan 引擎: {SCAN_SCRIPT}（设置 SCISLOP_DIR，或确认本仓库 scripts/ 存在）"
        )
    with _tempdir("scislop_") as td:
        md_path = os.path.join(td, "report.md")
        cmd = [sys.executable, str(SCAN_SCRIPT), pdf_path, "--json", "--out", md_path,
               "--paper-type", paper_type, "--max-refs", str(max(1, int(max_refs))),
               "--workers", str(max(1, int(workers)))]
        if not online:
            cmd.append("--no-cite")
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=SCAN_TIMEOUT_SEC, env=env)
        except subprocess.TimeoutExpired as exc:
            raise ScanError(f"扫描超时（>{SCAN_TIMEOUT_SEC}s）。可关闭“联网核验参考文献”后重试") from exc
        if proc.returncode != 0:
            raise ScanError("scan.py 失败: " + (proc.stderr or proc.stdout or "")[-1500:])
        try:
            bundle = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise ScanError("scan.py 未返回合法 JSON: " + proc.stdout[-800:]) from exc
        report_md = ""
        if os.path.isfile(md_path):
            report_md = Path(md_path).read_text(encoding="utf-8")
        return bundle, report_md


def compact_paper(p: dict) -> dict:
    """去掉 probe 大对象，保留报告要点."""
    keep = ("filename", "paper_title", "paper_type", "cite_audited", "score_status",
            "total_score", "grade", "risk_level", "security_gate", "dual_track",
            "red_flags", "four_checks", "action_items", "dimensions")
    out = {k: p.get(k) for k in keep}
    dims = []
    for d in p.get("dimensions") or []:
        dims.append({k: d.get(k) for k in ("key", "name", "score", "max_score", "status",
                                           "evidence", "metrics")})
    out["dimensions"] = dims
    nd = p.get("narrative_ndld")
    if isinstance(nd, dict):
        out["narrative_ndld"] = {k: nd.get(k) for k in ("regime", "label", "probability_high",
                                                       "posterior", "skipped") if k in nd}
    return out


# --------------------------------------------------------------------------- text / OCR
def pdf_text(pdf_path: str) -> str:
    doc = fitz.open(pdf_path)
    try:
        return "\n".join(page.get_text("text") or "" for page in doc)
    finally:
        doc.close()


def text_to_pdf(text: str, out_path: str) -> None:
    """把纯文本写成一页页可被 PDF 引擎解析的 PDF（用于 OCR 结果 / 纯文本输入）."""
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", text))
    fontname = "china-s" if has_cjk else "helv"
    doc = fitz.open()
    page = doc.new_page()
    y = 48.0
    width = 150 if has_cjk else 120

    def wrap(line: str) -> list[str]:
        out, cur, units = [], "", 0
        for ch in line:
            w = 2 if ord(ch) > 127 else 1
            if units + w > width:
                out.append(cur)
                cur, units = ch, w
            else:
                cur += ch
                units += w
        if cur:
            out.append(cur)
        return out or [""]

    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        for chunk in wrap(raw):
            if y > 800:
                page = doc.new_page()
                y = 48.0
            page.insert_text((40, y), chunk, fontsize=9, fontname=fontname)
            y += 12
        y += 4
    doc.save(out_path)
    doc.close()


def ocr_available() -> str:
    """返回可用的本地 OCR 后端名称，无则空字符串."""
    return "tesseract" if shutil.which("tesseract") else ""


def _page_images(pdf_path: str, max_pages: int, dpi: int = 130) -> list[bytes]:
    doc = fitz.open(pdf_path)
    out = []
    try:
        for idx in range(min(len(doc), max_pages)):
            pix = doc[idx].get_pixmap(dpi=dpi)
            out.append(pix.tobytes("jpg"))
    finally:
        doc.close()
    return out


def _ocr_page_tesseract(img_bytes: bytes) -> str:
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
        f.write(img_bytes)
        img_path = f.name
    try:
        langs = "chi_sim+eng"
        try:
            proc = subprocess.run(["tesseract", img_path, "stdout", "-l", langs, "--psm", "3"],
                                  capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=180)
            if proc.returncode != 0 and "Failed loading language" in (proc.stderr or ""):
                proc = subprocess.run(["tesseract", img_path, "stdout", "-l", "eng", "--psm", "3"],
                                      capture_output=True, text=True, encoding="utf-8",
                                      errors="replace", timeout=180)
        except subprocess.TimeoutExpired as exc:
            raise ScanError("Tesseract OCR 单页超时") from exc
        if proc.returncode != 0:
            raise ScanError("Tesseract OCR 失败: " + (proc.stderr or "")[-400:])
        return proc.stdout or ""
    finally:
        try:
            os.unlink(img_path)
        except OSError:
            pass


OCR_PROMPT = (
    "Transcribe this PDF page image into clean Markdown. Preserve reading order, section headings, "
    "figure/table captions, and numbers exactly. Convert tables to Markdown tables and formulas to LaTeX. "
    "Do not summarize, do not add commentary. Output only the page content."
)


def ocr_pdf_to_text(pdf_path: str, ocr_cfg: Optional[dict] = None, max_pages: int = OCR_MAX_PAGES) -> tuple[str, str]:
    """OCR 整篇 PDF，返回 (text, engine_name). 优先使用配置了 API Key 的视觉模型，否则 Tesseract."""
    cfg = _norm_cfg(ocr_cfg, DEFAULT_OCR)
    images = _page_images(pdf_path, max_pages, dpi=120 if cfg.get("api_key") else 150)
    if cfg.get("api_key"):
        parts = []
        for i, img in enumerate(images, 1):
            try:
                txt = chat(cfg, [{"role": "user", "content": OCR_PROMPT}], images=[img])
            except Exception as exc:  # noqa: BLE001
                if ocr_available():
                    raise ScanError(f"视觉模型 OCR 第 {i} 页失败（{exc}），可清空 OCR API Key 改用 Tesseract")
                raise ScanError(f"视觉模型 OCR 第 {i} 页失败: {exc}") from exc
            parts.append(f"<!-- page {i} -->\n{txt.strip()}")
        return "\n\n".join(parts), f"vision:{cfg.get('model')}"
    if ocr_available():
        parts = [f"<!-- page {i} -->\n{_ocr_page_tesseract(img).strip()}" for i, img in enumerate(images, 1)]
        return "\n\n".join(parts), "tesseract"
    raise ScanError("需要 OCR 但未配置视觉模型 API Key，且服务器未安装 Tesseract")


# --------------------------------------------------------------------------- LLM protocols
def _join_url(base: str, suffix: str, endpoints: tuple[str, ...]) -> str:
    b = (base or "").rstrip("/")
    if b.endswith(endpoints):
        return b
    return b + "/" + suffix


def _post_json(url: str, headers: dict, body: dict, timeout: int = 240) -> dict:
    try:
        r = requests.post(url, headers=headers, json=body, timeout=timeout)
    except requests.RequestException as exc:
        raise ScanError(f"请求 LLM 接口失败: {exc}") from exc
    if r.status_code >= 400:
        raise ScanError(f"LLM 接口返回 HTTP {r.status_code}: {mask_secret(r.text[:600])}")
    try:
        return r.json()
    except ValueError as exc:
        raise ScanError("LLM 接口返回非 JSON: " + r.text[:300]) from exc


def chat(cfg: dict, messages: list[dict], images: Optional[list[bytes]] = None,
         timeout: int = 240) -> str:
    """最小 LLM 客户端，支持 openai(OpenAI 兼容) 与 anthropic 两种协议."""
    c = _norm_cfg(cfg, DEFAULT_LLM)
    protocol = (c.get("protocol") or "openai").lower()
    key = c.get("api_key") or ""
    if not key:
        raise ScanError("未配置 API Key，请到“设置”页填写")
    if not c.get("model"):
        raise ScanError("未配置模型名，请到“设置”页填写")

    msgs = [dict(m) for m in messages]
    if images:
        last = msgs[-1] if msgs else {"role": "user", "content": ""}
        text = last.get("content") if isinstance(last.get("content"), str) else ""
        if protocol == "anthropic":
            parts = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                  "data": base64.b64encode(img).decode()}} for img in images]
            parts.append({"type": "text", "text": text})
            last["content"] = parts
        else:
            parts = [{"type": "text", "text": text}]
            parts += [{"type": "image_url", "image_url": {
                "url": "data:image/jpeg;base64," + base64.b64encode(img).decode()}} for img in images]
            last["content"] = parts
        if not msgs:
            msgs = [last]
        else:
            msgs[-1] = last

    if protocol == "anthropic":
        url = _join_url(c["base_url"], "messages", ("/messages",))
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        system_parts = [m["content"] for m in msgs if m.get("role") == "system" and isinstance(m.get("content"), str)]
        body: dict[str, Any] = {
            "model": c["model"],
            "max_tokens": int(os.environ.get("LLM_MAX_TOKENS", "4096")),
            "messages": [m for m in msgs if m.get("role") != "system"],
        }
        if system_parts:
            body["system"] = "\n\n".join(system_parts)
        data = _post_json(url, headers, body, timeout)
        blocks = data.get("content") or []
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
        if not text.strip():
            raise ScanError("Anthropic 返回空内容: " + json.dumps(data)[:300])
        return text

    url = _join_url(c["base_url"], "chat/completions", ("/chat/completions",))
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body = {"model": c["model"], "messages": msgs, "stream": False}
    data = _post_json(url, headers, body, timeout)
    choices = data.get("choices") or []
    if not choices:
        raise ScanError("OpenAI 兼容接口返回无 choices: " + json.dumps(data)[:300])
    msg = choices[0].get("message") or {}
    content = msg.get("content")
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    if not content or not str(content).strip():
        raise ScanError("模型返回空内容")
    return str(content)


# --------------------------------------------------------------------------- deep audit
AUDIT_SYSTEM = (
    "你是一位严谨的学术论文审计助手。只依据用户提供的论文文本、图表截图和扫描器结果作判断；"
    "每条问题都要引用原文片段、章节或图表编号作为证据，无法确认时明确标注“待人工核实”，不得编造文献或数据。"
    "你的结论是辅助判断，不是学术不端定论。"
)

AUDIT_TASK = """请对下面这篇论文做深度语义审计，输出 Markdown 报告，包含以下小节：
1. **总体判断**（2-4 句）
2. **逻辑与结构问题**（逐条：位置/原文片段 → 问题 → 建议；没有就写未发现）
3. **方法承诺与实现一致性**（Introduction 承诺 vs Method 实际实现）
4. **主张与证据/表格/图件一致性**（结论是否有实验数据支撑，数值是否自洽）
5. **图表/公式检查**（若附有页面截图：检查图注、坐标轴、表格数值、图文矛盾；未提供截图则说明）
6. **修改清单**（按优先级排序的 checklist）

扫描器给出的客观信号（可能误报，仅作参考）：
{scan_summary}

论文文本（可能截断，共 {total_chars} 字符）：
```text
{text}
```
"""

AUDIT_VISION_NOTE = "\n已附带 {n} 张含图表的页面截图，请结合截图检查图表与正文的一致性。\n"


def _figure_pages(pdf_path: str, max_images: int = 4) -> list[int]:
    doc = fitz.open(pdf_path)
    try:
        pages = []
        for i, page in enumerate(doc):
            try:
                imgs = page.get_images(full=True)
            except Exception:  # noqa: BLE001
                imgs = []
            if imgs:
                pages.append(i)
        if not pages and len(doc) > 0:
            pages = [0]
        return pages[:max_images]
    finally:
        doc.close()


def deep_audit(pdf_path: str, llm_cfg: dict, scan_summary: Optional[dict] = None,
               vision: bool = False) -> str:
    text = pdf_text(pdf_path)
    total = len(text)
    text = text[:LLM_MAX_CHARS]
    if not text.strip():
        raise ScanError("PDF 提取不到文本，无法做 LLM 审计；请先启用 OCR")
    summary = json.dumps(scan_summary or {}, ensure_ascii=False)
    prompt = AUDIT_TASK.format(scan_summary=summary[:4000], total_chars=total, text=text)
    images: list[bytes] = []
    if vision:
        doc = fitz.open(pdf_path)
        try:
            for idx in _figure_pages(pdf_path):
                pix = doc[idx].get_pixmap(dpi=110)
                images.append(pix.tobytes("jpg"))
        finally:
            doc.close()
        prompt += AUDIT_VISION_NOTE.format(n=len(images))
    messages = [{"role": "system", "content": AUDIT_SYSTEM}, {"role": "user", "content": prompt}]
    return chat(llm_cfg, messages, images=images or None)


# --------------------------------------------------------------------------- one-call orchestration
def analyze_pdf_file(pdf_path: str, filename: str = "paper.pdf", paper_type: str = "auto",
                     online: bool = True, max_refs: int = 25, use_ocr: bool = False,
                     auto_ocr: bool = True, ocr_cfg: Optional[dict] = None,
                     llm_cfg: Optional[dict] = None, deep: bool = False, vision: bool = False,
                     include_report: bool = True) -> dict:
    _check_pdf_file(pdf_path)
    if paper_type not in ("auto", "empirical", "theory", "survey"):
        paper_type = "auto"
    warnings: list[str] = []
    ocr_used = None
    scan_path = pdf_path

    with _tempdir("scislop_work_") as td:
        def _ocr_and_scan(src: str):
            nonlocal scan_path, ocr_used
            txt, engine = ocr_pdf_to_text(src, ocr_cfg)
            if len(txt.strip()) < 50:
                raise ScanError("OCR 未提取到有效文字")
            out_pdf = os.path.join(td, "ocr_text.pdf")
            text_to_pdf(txt, out_pdf)
            scan_path = out_pdf
            ocr_used = engine
            return out_pdf

        if use_ocr:
            _ocr_and_scan(pdf_path)
            bundle, md = run_scan_file(scan_path, paper_type, online, max_refs)
        else:
            try:
                bundle, md = run_scan_file(pdf_path, paper_type, online, max_refs)
            except ScanError as exc:
                if online:
                    warnings.append(f"联网核验失败/超时，已回退离线模式: {str(exc)[:200]}")
                    bundle, md = run_scan_file(pdf_path, paper_type, False, max_refs)
                else:
                    raise
            p0 = (bundle.get("papers") or [{}])[0]
            if auto_ocr and p0.get("score_status") == "INSUFFICIENT_TEXT" and p0.get("total_score") is None:
                try:
                    _ocr_and_scan(pdf_path)
                    bundle, md = run_scan_file(scan_path, paper_type, online, max_refs)
                    warnings.append(f"正文过少，已自动 OCR（{ocr_used}）后重扫")
                except ScanError as exc:
                    warnings.append(f"自动 OCR 未执行: {str(exc)[:300]}")

        paper = compact_paper((bundle.get("papers") or [{}])[0])
        paper["ocr_engine"] = ocr_used
        result: dict[str, Any] = {
            "ok": True,
            "filename": filename,
            "engine": "MoyLab/scislop-scan",
            "generated_at": bundle.get("generated_at"),
            "paper": paper,
            "warnings": warnings,
            "ocr_used": ocr_used,
        }
        if include_report:
            result["report_md"] = md
        if deep:
            if not llm_cfg or not (llm_cfg.get("api_key") if isinstance(llm_cfg, dict) else False):
                raise ScanError("启用了 LLM 深度审计但未配置 API Key，请到“设置”页填写")
            result["deep_audit_md"] = deep_audit(scan_path, llm_cfg, paper, vision=vision)
        return result


def analyze_pdf_bytes(pdf_bytes: bytes, **kwargs) -> dict:
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise ScanError(f"PDF 过大（上限 {MAX_PDF_BYTES // 1024 // 1024} MB）")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise ScanError("输入内容不是 PDF（缺少 %PDF- 头）")
    with _tempdir("scislop_in_") as td:
        safe = re.sub(r"[^\w.\-\u4e00-\u9fff]", "_", os.path.basename(kwargs.get("filename") or "paper.pdf"))[:120]
        if not safe.lower().endswith(".pdf"):
            safe += ".pdf"
        p = os.path.join(td, safe)
        with open(p, "wb") as fh:
            fh.write(pdf_bytes)
        kwargs["filename"] = safe
        return analyze_pdf_file(p, **kwargs)


def capabilities() -> dict:
    return {
        "name": "scislop-scan-webapp",
        "engine": "MoyLab/scislop-scan",
        "engine_dir": str(SCISLOP_DIR),
        "engine_present": SCAN_SCRIPT.is_file(),
        "max_pdf_mb": MAX_PDF_BYTES // 1024 // 1024,
        "ocr_local": ocr_available(),
        "ocr_default_model": DEFAULT_OCR["model"],
        "defaults": {
            "llm_protocol": DEFAULT_LLM["protocol"], "llm_base_url": DEFAULT_LLM["base_url"],
            "llm_model": DEFAULT_LLM["model"], "ocr_protocol": DEFAULT_OCR["protocol"],
            "ocr_base_url": DEFAULT_OCR["base_url"], "ocr_model": DEFAULT_OCR["model"],
        },
        "tools": ["scan_pdf", "deep_audit_pdf", "scislop_capabilities"],
    }
