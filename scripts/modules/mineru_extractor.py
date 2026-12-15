#!/usr/bin/env python3
"""可选 MinerU (mdize) PDF 提取插件（仅使用 Python 标准库）."""

import hashlib
import http.client
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import time
from typing import Optional, Tuple
import urllib.error
import urllib.parse
import urllib.request
import zipfile


_AGENT_CREATE_URL = "https://mineru.net/api/v1/agent/parse/file"
_AGENT_POLL_URL = "https://mineru.net/api/v1/agent/parse/{task_id}"
_V4_BATCH_URL = "https://mineru.net/api/v4/file-urls/batch"
_V4_BATCH_RESULT_URL = "https://mineru.net/api/v4/extract-results/batch/{batch_id}"

_AGENT_MAX_BYTES = 10 * 1024 * 1024
_AGENT_MAX_PAGES = 20
_LIMIT_CODES = {-30001, -30003, "-30001", "-30003"}


class MinerULimitError(RuntimeError):
    """MinerU 轻量接口大小或页数超限异常."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _count_pdf_pages_fast(pdf_path: str) -> Optional[int]:
    try:
        import fitz  # type: ignore

        doc = fitz.open(pdf_path)
        cnt = len(doc)
        doc.close()
        return cnt
    except Exception:
        return None


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: Optional[dict] = None,
    headers: Optional[dict] = None,
    timeout: int = 60,
) -> dict:
    req_headers = dict(headers or {})
    data: Optional[bytes] = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def _http_put_binary(upload_url: str, data: bytes, timeout: int = 120) -> None:
    # Pre-signed OSS URL forbids Content-Type unless explicitly signed; urllib auto-adds
    # application/x-www-form-urlencoded when data is set, so use http.client directly.
    parsed = urllib.parse.urlsplit(upload_url)
    host = parsed.hostname or ""
    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    cls = http.client.HTTPConnection if parsed.scheme == "http" else http.client.HTTPSConnection
    conn = cls(host, port=parsed.port, timeout=timeout)
    try:
        conn.request("PUT", path, body=data, headers={"Content-Length": str(len(data))})
        resp = conn.getresponse()
        body = resp.read()
        if resp.status >= 400:
            raise RuntimeError(f"MinerU PUT upload failed: HTTP {resp.status} {body[:200]!r}")
    finally:
        conn.close()


def _http_download_bytes(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _extract_via_agent_lightweight(
    file_name: str,
    pdf_bytes: bytes,
    *,
    language: str = "en",
    timeout: int = 300,
    poll_interval: int = 3,
) -> str:
    res = _http_json(
        _AGENT_CREATE_URL,
        method="POST",
        payload={"file_name": file_name, "language": language},
        timeout=60,
    )
    code = res.get("code")
    if code in _LIMIT_CODES:
        raise MinerULimitError(res.get("msg") or f"MinerU lightweight limit exceeded: {code}")
    data = res.get("data") or {}
    task_id = data.get("task_id")
    file_url = data.get("file_url")
    if not task_id or not file_url:
        raise RuntimeError(f"MinerU agent create failed: {res}")

    _http_put_binary(file_url, pdf_bytes, timeout=max(60, min(timeout, 180)))

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        poll_res = _http_json(_AGENT_POLL_URL.format(task_id=task_id), method="GET", timeout=60)
        p_code = poll_res.get("code")
        if p_code in _LIMIT_CODES:
            raise MinerULimitError(poll_res.get("msg") or f"MinerU lightweight limit exceeded: {p_code}")
        p_data = poll_res.get("data") or {}
        state = p_data.get("state")
        if state == "done":
            md_url = p_data.get("markdown_url")
            if not md_url:
                raise RuntimeError(f"MinerU task {task_id} done without markdown_url")
            md_bytes = _http_download_bytes(md_url, timeout=120)
            text = md_bytes.decode("utf-8", errors="replace")
            if not text.strip():
                raise RuntimeError(f"MinerU returned empty markdown for task {task_id}")
            return text
        if state == "failed":
            err_msg = p_data.get("err_msg") or "unknown error"
            if any(str(c) in str(err_msg) for c in _LIMIT_CODES):
                raise MinerULimitError(err_msg)
            raise RuntimeError(f"MinerU agent parse failed: {err_msg}")
        time.sleep(poll_interval)

    raise TimeoutError(f"MinerU agent poll timed out after {timeout}s (task_id={task_id})")


def _extract_via_v4_api(
    file_name: str,
    pdf_bytes: bytes,
    token: str,
    *,
    language: str = "en",
    timeout: int = 360,
    poll_interval: int = 5,
) -> str:
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    res = _http_json(
        _V4_BATCH_URL,
        method="POST",
        payload={
            "files": [{"name": file_name}],
            "model_version": "vlm",
            "language": language,
        },
        headers=headers,
        timeout=60,
    )
    if res.get("code") not in (0, None) and not (res.get("data") or {}).get("batch_id"):
        raise RuntimeError(f"MinerU v4 batch create failed (code={res.get('code')}): {res.get('msg')}")
    data = res.get("data") or {}
    batch_id = data.get("batch_id")
    file_urls = data.get("file_urls") or []
    if not batch_id or not file_urls:
        raise RuntimeError(f"MinerU v4 missing batch_id/file_urls: {res}")

    _http_put_binary(file_urls[0], pdf_bytes, timeout=max(60, min(timeout, 180)))

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        poll_res = _http_json(
            _V4_BATCH_RESULT_URL.format(batch_id=batch_id),
            method="GET",
            headers={"Authorization": f"Bearer {token}"},
            timeout=60,
        )
        items = (poll_res.get("data") or {}).get("extract_result") or []
        if items:
            item = items[0]
            state = item.get("state")
            if state == "done":
                zip_url = item.get("full_zip_url")
                if not zip_url:
                    raise RuntimeError(f"MinerU v4 batch {batch_id} done without full_zip_url")
                zip_bytes = _http_download_bytes(zip_url, timeout=180)
                with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
                    md_names = [n for n in zf.namelist() if n.lower().endswith(".md")]
                    if not md_names:
                        raise RuntimeError("MinerU v4 result zip contains no .md file")
                    # Prefer full.md if present
                    preferred = sorted(md_names, key=lambda n: (0 if n.endswith("full.md") else 1, len(n)))
                    text = zf.read(preferred[0]).decode("utf-8", errors="replace")
                    if not text.strip():
                        raise RuntimeError("MinerU v4 returned empty markdown")
                    return text
            if state == "failed":
                raise RuntimeError(f"MinerU v4 parse failed: {item.get('err_msg', 'unknown')}")
        time.sleep(poll_interval)

    raise TimeoutError(f"MinerU v4 poll timed out after {timeout}s (batch_id={batch_id})")


def _find_local_mineru_bin() -> Optional[str]:
    env_bin = os.environ.get("MINERU_LOCAL_BIN", "").strip()
    if env_bin and pathlib.Path(env_bin).is_file():
        return env_bin
    for cmd in ("mineru", "mineru-kit", "magic-pdf"):
        exe = shutil.which(cmd)
        if exe:
            return exe
    return None


def _extract_via_local_cli(pdf_path: str, timeout: int = 360) -> str:
    exe = _find_local_mineru_bin()
    if not exe:
        raise RuntimeError("Local MinerU binary not found (set MINERU_LOCAL_BIN or install mineru/mineru-kit)")
    with tempfile.TemporaryDirectory(prefix="scislop_mineru_") as tmp_dir:
        proc = subprocess.run(
            [exe, "-p", pdf_path, "-o", tmp_dir],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Local MinerU failed (rc={proc.returncode}): {proc.stderr[:300]}")
        md_files = sorted(pathlib.Path(tmp_dir).rglob("*.md"), key=lambda p: p.stat().st_size, reverse=True)
        if not md_files:
            raise RuntimeError("Local MinerU finished without producing any .md output")
        text = md_files[0].read_text(encoding="utf-8", errors="replace")
        if not text.strip():
            raise RuntimeError("Local MinerU produced empty markdown")
        return text


_REF_PAGE_LINE_RE = re.compile(
    r"(?im)^\s*(?:\d{1,2}\.?\s+|[IVX]{1,4}\.?\s+)?(?:references|bibliography)\s*$"
)


def _trim_pdf_to_main_body_bytes(
    pdf_path: str, max_pages: int = _AGENT_MAX_PAGES
) -> Optional[Tuple[bytes, int, int]]:
    """对超过轻量限制的长 PDF，按 References 标题页截断裁剪正文页并返回 (bytes, total_pages, kept_pages)."""
    try:
        import fitz  # type: ignore
    except ImportError:
        return None
    try:
        doc = fitz.open(pdf_path)
    except Exception:
        return None
    try:
        total_pages = len(doc)
        if total_pages <= 0:
            return None
        end_idx = min(total_pages, max_pages) - 1
        start_scan = 3 if total_pages > 4 else 1
        for idx in range(start_scan, min(total_pages, max_pages)):
            txt = doc[idx].get_text("text") or ""
            if _REF_PAGE_LINE_RE.search(txt):
                end_idx = idx
                break
        sub = fitz.open()
        try:
            sub.insert_pdf(doc, from_page=0, to_page=end_idx)
            trimmed = sub.tobytes(garbage=3, deflate=True)
        finally:
            sub.close()
        return trimmed, total_pages, end_idx + 1
    except Exception:
        return None
    finally:
        doc.close()


def extract_pdf_via_mineru(
    pdf_path: str,
    *,
    mode: str = "auto",
    cache_dir: Optional[str] = None,
    timeout: int = 300,
    poll_interval: int = 3,
    language: str = "en",
) -> str:
    """使用 MinerU (Agent Lightweight / v4 API / Local CLI) 提取 PDF 为 Markdown，支持 SHA-256 缓存."""
    p = pathlib.Path(pdf_path)
    if not p.is_file():
        raise FileNotFoundError(f"输入 PDF 不存在: {pdf_path}")

    pdf_bytes = p.read_bytes()
    digest = _sha256_bytes(pdf_bytes)

    eff_cache = cache_dir if cache_dir is not None else os.environ.get("SCISLOP_MINERU_CACHE_DIR", "").strip()
    cache_path: Optional[pathlib.Path] = None
    if eff_cache:
        cdir = pathlib.Path(eff_cache)
        cdir.mkdir(parents=True, exist_ok=True)
        cache_path = cdir / f"{digest}.md"
        if cache_path.is_file():
            cached = cache_path.read_text(encoding="utf-8", errors="replace")
            if cached.strip():
                return cached

    token = os.environ.get("MINERU_API_TOKEN", "").strip()
    page_count = _count_pdf_pages_fast(str(p))
    over_light_limit = len(pdf_bytes) > _AGENT_MAX_BYTES or (page_count is not None and page_count > _AGENT_MAX_PAGES)

    text: Optional[str] = None
    last_err: Optional[Exception] = None

    if mode == "local":
        text = _extract_via_local_cli(str(p), timeout=timeout)
    elif mode == "v4":
        if not token:
            raise RuntimeError("MinerU v4 mode requires MINERU_API_TOKEN environment variable")
        text = _extract_via_v4_api(
            p.name, pdf_bytes, token, language=language, timeout=timeout, poll_interval=max(3, poll_interval)
        )
    elif mode in ("auto", "agent"):
        upload_bytes = pdf_bytes
        can_try_light = not over_light_limit
        if over_light_limit and (mode == "agent" or not token):
            trimmed = _trim_pdf_to_main_body_bytes(str(p), max_pages=_AGENT_MAX_PAGES)
            if trimmed is not None and len(trimmed[0]) <= _AGENT_MAX_BYTES:
                upload_bytes = trimmed[0]
                can_try_light = True
        if can_try_light or mode == "agent":
            try:
                text = _extract_via_agent_lightweight(
                    p.name, upload_bytes, language=language, timeout=timeout, poll_interval=poll_interval
                )
            except (MinerULimitError, urllib.error.URLError, RuntimeError, TimeoutError) as exc:
                last_err = exc
                if mode == "agent":
                    raise
        if text is None and mode == "auto" and token:
            try:
                text = _extract_via_v4_api(
                    p.name, pdf_bytes, token, language=language, timeout=timeout, poll_interval=max(3, poll_interval)
                )
            except (urllib.error.URLError, RuntimeError, TimeoutError) as exc:
                last_err = exc
        if text is None and mode == "auto" and _find_local_mineru_bin():
            text = _extract_via_local_cli(str(p), timeout=timeout)
        if text is None:
            if last_err is not None:
                raise last_err
            raise RuntimeError(
                "PDF exceeds MinerU lightweight limits (>10MB or >20pp) and neither MINERU_API_TOKEN nor local mineru is available"
            )
    else:
        raise ValueError(f"Unsupported MinerU mode: {mode}")

    if cache_path is not None and text.strip():
        cache_path.write_text(text, encoding="utf-8")
    return text
