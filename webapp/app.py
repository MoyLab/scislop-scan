"""scislop-scan Web UI + MCP 服务（Gradio SDK，纯 CPU 计算）.

入口：
  /                         Gradio 页面（快速检测 / 设置 LLM·OCR 协议）
  /gradio_api/mcp/          MCP（streamable HTTP，Gradio 内置 MCP Server）
  /gradio_api/call/scan_pdf JSON API（gradio_client 协议）

可选部署到 Hugging Face ZeroGPU Space：ZeroGPU 要求至少一个绑定到事件处理器的
@spaces.GPU 函数，这里只挂一个隐藏 no-op 按钮；真实扫描/OCR/审计全部在 CPU 上完成。
本地未安装 spaces 包时直接跳过装饰。
"""
from __future__ import annotations

import html
import io
import json
import os
import tempfile
from pathlib import Path

try:
    import spaces  # type: ignore
except ImportError:  # 本地/常规环境
    spaces = None
import gradio as gr

import core

REPORT_DIR = Path(tempfile.gettempdir()) / "scislop_reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

RISK_COLOR = {"CLEAR": "#0a7d55", "WATCH": "#b7791f", "ALERT": "#c53030"}

CSS = """
.ss-wrap{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:8px}
.ss-card{flex:1 1 150px;min-width:140px;border:1px solid var(--border-color-primary,#e5e7eb);border-radius:10px;padding:10px 14px;background:var(--background-fill-secondary,#fafafa)}
.ss-card .k{font-size:12px;opacity:.7}
.ss-card .v{font-size:22px;font-weight:700;margin-top:2px}
.ss-card .s{font-size:12px;opacity:.75;margin-top:2px}
.ss-bar{height:6px;border-radius:3px;background:#e5e7eb;overflow:hidden;margin-top:4px}
.ss-bar>i{display:block;height:100%;background:#2563eb}
.ss-dim{display:grid;grid-template-columns:minmax(140px,1.2fr) 64px 2fr;gap:10px;align-items:center;padding:4px 0;font-size:13px}
.ss-list{margin:6px 0 0 18px;padding:0;font-size:13px}
.ss-note{font-size:12px;opacity:.75}
"""


def _esc(x) -> str:
    return html.escape("" if x is None else str(x))


# --------------------------------------------------------------------------- ZeroGPU keepalive no-op
def _gpu_noop() -> str:
    """No-op handler registered for ZeroGPU Spaces; never allocates memory."""
    return "ok"


_gpu_handler = spaces.GPU(duration=1)(_gpu_noop) if spaces is not None else _gpu_noop


# --------------------------------------------------------------------------- shared helpers
def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _cfg_or_none(protocol: str, base_url: str, api_key: str, model: str):
    d = {"protocol": protocol, "base_url": base_url, "api_key": api_key, "model": model}
    d = {k: v.strip() for k, v in d.items() if isinstance(v, str) and v.strip()}
    return d or None


def _merge_input(state: dict, section: str, protocol: str, base_url: str, api_key: str, model: str) -> dict:
    cfg = dict((state or default_state())[section])
    if protocol:
        cfg["protocol"] = protocol
    if base_url and base_url.strip():
        cfg["base_url"] = base_url.strip()
    if api_key and api_key.strip():
        cfg["api_key"] = api_key.strip()
    if model and model.strip():
        cfg["model"] = model.strip()
    return cfg


def default_state() -> dict:
    return {"llm": dict(core.DEFAULT_LLM), "ocr": dict(core.DEFAULT_OCR)}


def summary_html(result: dict) -> str:
    p = result.get("paper") or {}
    score = p.get("total_score")
    grade = p.get("grade") or "N/A"
    risk = p.get("risk_level") or "-"
    dt = p.get("dual_track") or {}
    sg = p.get("security_gate") or {}
    gate = sg.get("status", "-")
    cards = [
        ("综合评分", "N/A" if score is None else f"{score}/100",
         f"{p.get('score_status') or ''} · Grade {grade}"),
        ("风险档位", risk, p.get("paper_type") or ""),
        ("安全门禁", gate, f"pages={sg.get('pages', '-')} · fonts={sg.get('fonts', '-')}"),
        ("实证与真实性", f"{dt.get('empirical_score', 0)}/{dt.get('empirical_max', 0)}",
         f"{dt.get('empirical_pct') if dt.get('empirical_pct') is not None else 'N/A'}%"),
        ("行文与原创度", f"{dt.get('prose_score', 0)}/{dt.get('prose_max', 0)}",
         f"{dt.get('prose_pct') if dt.get('prose_pct') is not None else 'N/A'}%"),
    ]
    cards_html = "".join(
        f'<div class="ss-card"><div class="k">{_esc(k)}</div><div class="v">{_esc(v)}</div>'
        f'<div class="s">{_esc(s)}</div></div>' for k, v, s in cards
    )
    rows = []
    for d in p.get("dimensions") or []:
        sc, mx = d.get("score"), d.get("max_score") or 0
        pct = round(100 * sc / mx) if sc is not None and mx else 0
        shown = "N/A" if sc is None else f"{sc}/{mx}"
        rows.append(
            f'<div class="ss-dim"><div title="{_esc(d.get("evidence"))}">{_esc(d.get("name"))}</div>'
            f'<div style="text-align:right">{_esc(shown)}</div>'
            f'<div class="ss-bar"><i style="width:{pct}%"></i></div></div>'
        )
    meta = f"文件：{_esc(result.get('filename'))}"
    if p.get("paper_title"):
        meta += f" · 标题：{_esc(p.get('paper_title'))}"
    if result.get("ocr_used"):
        meta += f" · OCR：{_esc(result.get('ocr_used'))}"
    parts = [
        f'<style>{CSS}</style>',
        f'<div class="ss-note" style="margin-bottom:6px">{meta}</div>',
        f'<div class="ss-wrap">{cards_html}</div>',
        '<div class="ss-dim" style="font-weight:600"><div>评估维度</div><div style="text-align:right">得分</div><div></div></div>',
        "".join(rows),
    ]
    if gate == "ALERT":
        parts.append(
            f'<p style="color:{RISK_COLOR["ALERT"]};font-size:13px"><b>安全门禁告警：</b>'
            f'{_esc(", ".join(sg.get("vectors") or []))} — {_esc(sg.get("evidence") or "")}</p>'
        )
    flags = p.get("red_flags") or []
    if flags:
        parts.append('<div style="font-size:13px;font-weight:600;margin-top:8px">红旗项</div><ul class="ss-list">'
                     + "".join(f"<li>{_esc(f)}</li>" for f in flags) + "</ul>")
    actions = p.get("action_items") or []
    if actions:
        parts.append('<div style="font-size:13px;font-weight:600;margin-top:8px">优先核对清单</div><ul class="ss-list">'
                     + "".join(f"<li>{_esc(a)}</li>" for a in actions[:12]) + "</ul>")
    warns = result.get("warnings") or []
    if warns:
        parts.append('<p class="ss-note" style="margin-top:8px">提示：' + _esc("；".join(warns)) + "</p>")
    return "".join(parts)


# --------------------------------------------------------------------------- UI handlers (not exposed over MCP)
def do_scan(pdf_path: str, paper_type: str, online: bool, use_ocr: bool, deep: bool, vision: bool, state: dict):
    """Run the scan from the uploaded PDF in the web UI."""
    if not pdf_path:
        raise gr.Error("请先上传 PDF 文件")
    st = state or default_state()
    if deep and not (st.get("llm") or {}).get("api_key"):
        raise gr.Error("启用 LLM 深度审计前，请到“设置”页填写 LLM API Key")
    if use_ocr and not (st.get("ocr") or {}).get("api_key"):
        raise gr.Error("当前环境未安装本地 OCR（Tesseract），请先到“设置”页填写 OCR / 视觉模型 API Key")
    try:
        res = core.analyze_pdf_file(
            pdf_path, filename=os.path.basename(pdf_path), paper_type=paper_type,
            online=bool(online), use_ocr=bool(use_ocr), ocr_cfg=st.get("ocr"),
            llm_cfg=st.get("llm"), deep=bool(deep), vision=bool(vision), include_report=True,
        )
    except core.ScanError as exc:
        raise gr.Error(str(exc)) from exc
    stem = Path(os.path.basename(pdf_path)).stem or "paper"
    out = REPORT_DIR / f"{stem}.md"
    body = res.get("report_md") or ""
    if res.get("deep_audit_md"):
        body += "\n\n---\n\n## LLM 深度审计（辅助参考）\n\n" + res["deep_audit_md"]
    out.write_text(body, encoding="utf-8")
    return summary_html(res), res.get("report_md") or "", res.get("deep_audit_md") or "", str(out)


def save_settings(llm_protocol, llm_base, llm_key, llm_model, ocr_protocol, ocr_base, ocr_key, ocr_model, state):
    st = state or default_state()
    st["llm"] = _merge_input(st, "llm", llm_protocol, llm_base, llm_key, llm_model)
    st["ocr"] = _merge_input(st, "ocr", ocr_protocol, ocr_base, ocr_key, ocr_model)
    return st, "✅ 已保存到当前浏览器会话（仅服务端会话内存，不落盘、不写日志）"


def test_llm_conn(llm_protocol, llm_base, llm_key, llm_model, state):
    try:
        cfg = _merge_input(state or default_state(), "llm", llm_protocol, llm_base, llm_key, llm_model)
        reply = core.chat(cfg, [{"role": "user", "content": "ping. Reply with OK only."}], timeout=60)
        return f"✅ LLM 连接成功：{reply[:100]}"
    except Exception as exc:  # noqa: BLE001
        return f"❌ LLM 连接失败：{exc}"


def test_ocr_conn(ocr_protocol, ocr_base, ocr_key, ocr_model, state):
    try:
        cfg = _merge_input(state or default_state(), "ocr", ocr_protocol, ocr_base, ocr_key, ocr_model)
        if not cfg.get("api_key"):
            if core.ocr_available():
                return "✅ 未填 OCR Key，将使用服务器本地 Tesseract"
            return "❌ 未填 OCR Key，且当前环境未安装本地 Tesseract；请填写视觉模型 API Key"
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (360, 90), "white")
        ImageDraw.Draw(img).text((12, 30), "SCISLOP OCR TEST 12345", fill="black")
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        reply = core.chat(cfg, [{"role": "user", "content": "Read the text in this image. Reply with the text only."}],
                          images=[buf.getvalue()], timeout=90)
        return f"✅ OCR 视觉模型连接成功：{reply[:100]}"
    except Exception as exc:  # noqa: BLE001
        return f"❌ OCR 视觉模型连接失败：{exc}"


# --------------------------------------------------------------------------- MCP-callable endpoints
def scan_pdf(
    pdf_base64: str,
    filename: str = "paper.pdf",
    paper_type: str = "auto",
    online_citations: bool = True,
    max_refs: int = 25,
    use_ocr: bool = False,
    ocr_protocol: str = "",
    ocr_base_url: str = "",
    ocr_api_key: str = "",
    ocr_model: str = "",
    include_report: bool = True,
) -> str:
    """Run scislop-scan (offline-first AI-slop / research-integrity auditor) on a PDF.

    Args:
        pdf_base64: Base64-encoded PDF bytes (a data: URL prefix is tolerated).
        filename: Original filename for display only.
        paper_type: One of auto, empirical, theory, survey.
        online_citations: Verify references via OpenAlex + Crossref + arXiv (slower).
        max_refs: Maximum number of references to verify online.
        use_ocr: Force OCR first. Needs ocr_api_key (or server OCR_API_KEY) for a vision model,
            or a local Tesseract install.
        ocr_protocol: openai (OpenAI-compatible) or anthropic. Empty = server default.
        ocr_base_url: Vision model API base URL. Empty = server default.
        ocr_api_key: Vision model API key, sent per call, never stored. Empty = server default.
        ocr_model: Vision model name. Empty = server default.
        include_report: Include the full Markdown report in the result.

    Returns:
        A JSON string with ok, paper (score, grade, risk_level, security_gate, dual_track, dimensions,
        red_flags, action_items), report_md, warnings, ocr_used; or ok=false and error.
    """
    try:
        pdf = core._pdf_from_b64(pdf_base64)
        return _json(core.analyze_pdf_bytes(
            pdf, filename=filename, paper_type=paper_type, online=online_citations,
            max_refs=max_refs, use_ocr=use_ocr,
            ocr_cfg=_cfg_or_none(ocr_protocol, ocr_base_url, ocr_api_key, ocr_model),
            include_report=include_report,
        ))
    except Exception as exc:  # noqa: BLE001
        return _json({"ok": False, "error": str(exc)})


def deep_audit_pdf(
    pdf_base64: str,
    filename: str = "paper.pdf",
    llm_protocol: str = "openai",
    llm_base_url: str = "",
    llm_api_key: str = "",
    llm_model: str = "",
    vision: bool = False,
    paper_type: str = "auto",
    online_citations: bool = True,
    max_refs: int = 25,
    use_ocr: bool = False,
    ocr_protocol: str = "",
    ocr_base_url: str = "",
    ocr_api_key: str = "",
    ocr_model: str = "",
) -> str:
    """Scan a PDF with scislop-scan and then run an LLM deep audit (logic / method / claim-evidence).

    Args:
        pdf_base64: Base64-encoded PDF bytes (a data: URL prefix is tolerated).
        filename: Original filename for display only.
        llm_protocol: openai (OpenAI-compatible /chat/completions) or anthropic (/messages).
        llm_base_url: LLM API base URL (e.g. https://api.openai.com/v1).
        llm_api_key: LLM API key, sent per call, never stored.
        llm_model: LLM model name.
        vision: Also send up to 4 figure pages to a multimodal model.
        paper_type: One of auto, empirical, theory, survey.
        online_citations: Verify references via OpenAlex + Crossref + arXiv.
        max_refs: Maximum number of references to verify online.
        use_ocr: Force OCR first (needs ocr_api_key or server OCR config).
        ocr_protocol: OCR vision model protocol (openai or anthropic).
        ocr_base_url: OCR vision model API base URL.
        ocr_api_key: OCR vision model API key, sent per call, never stored.
        ocr_model: OCR vision model name.

    Returns:
        A JSON string with ok, paper, report_md, deep_audit_md, warnings, ocr_used; or ok=false and error.
    """
    try:
        pdf = core._pdf_from_b64(pdf_base64)
        llm_cfg = _cfg_or_none(llm_protocol, llm_base_url, llm_api_key, llm_model)
        if not llm_cfg or not llm_cfg.get("api_key"):
            return _json({"ok": False, "error": "deep_audit_pdf needs llm_api_key (or server LLM_API_KEY env)"})
        return _json(core.analyze_pdf_bytes(
            pdf, filename=filename, paper_type=paper_type, online=online_citations,
            max_refs=max_refs, use_ocr=use_ocr,
            ocr_cfg=_cfg_or_none(ocr_protocol, ocr_base_url, ocr_api_key, ocr_model),
            llm_cfg=llm_cfg, deep=True, vision=vision, include_report=True,
        ))
    except Exception as exc:  # noqa: BLE001
        return _json({"ok": False, "error": str(exc)})


def scislop_capabilities() -> str:
    """Return service capabilities, limits, default protocols/models and available tools (JSON string)."""
    cap = core.capabilities()
    cap["endpoints"] = {"ui": "/", "mcp": "/gradio_api/mcp/", "api": "/gradio_api/call/<endpoint>"}
    return _json(cap)


# --------------------------------------------------------------------------- Gradio layout
def build_demo() -> gr.Blocks:
    with gr.Blocks(title="scislop-scan · AI Slop 论文体检", fill_width=True) as demo:
        gr.Markdown(
            "# scislop-scan · AI Slop 论文体检\n"
            "上传 PDF → 本地快检（安全门禁、五维评分、统计重算、引用核验）→ 可选 OCR 与 LLM 深度审计。"
            " 引擎：[MoyLab/scislop-scan](https://github.com/MoyLab/scislop-scan)。"
            " 外部 MCP：`/gradio_api/mcp/`。"
        )
        settings_state = gr.State(default_state())

        with gr.Tab("快速检测"):
            with gr.Row():
                with gr.Column(scale=2):
                    pdf_in = gr.File(label="论文 PDF（≤40 MB）", file_types=[".pdf"], type="filepath")
                with gr.Column(scale=1):
                    paper_type = gr.Radio(["auto", "empirical", "theory", "survey"], value="auto",
                                          label="论文类型", info="theory/survey 豁免实证图件扣分")
                    online = gr.Checkbox(value=True, label="联网核验参考文献",
                                         info="OpenAlex + Crossref + arXiv；较慢，可关闭")
                    use_ocr = gr.Checkbox(value=False, label="强制 OCR（扫描件/图片型 PDF）",
                                          info="需在“设置”填写视觉模型 API Key")
                    deep = gr.Checkbox(value=False, label="LLM 深度审计（需设置 API Key）")
                    vision = gr.Checkbox(value=False, label="深度审计附带图表页截图（需多模态模型）")
                    scan_btn = gr.Button("开始检测", variant="primary")
            summary_out = gr.HTML('<div class="ss-note">尚未检测。纯本地引擎不需要任何 API Key。</div>')
            report_out = gr.Markdown(label="体检报告（Markdown）", show_copy_button=True)
            deep_out = gr.Markdown(label="LLM 深度审计（辅助参考）", show_copy_button=True)
            report_file = gr.File(label="下载报告（Markdown）", interactive=False)

            scan_btn.click(
                fn=do_scan,
                inputs=[pdf_in, paper_type, online, use_ocr, deep, vision, settings_state],
                outputs=[summary_out, report_out, deep_out, report_file],
                api_name=False,
            )

        with gr.Tab("设置 · LLM / OCR"):
            gr.Markdown(
                "API Key 只保存在当前服务端会话状态中（`gr.State`），不写盘、不写日志、不回显。"
                "OpenAI 兼容协议适用于 OpenAI / DeepSeek / 通义 / OpenRouter / vLLM / Ollama 等；"
                "HF Inference Router 用 `https://router.huggingface.co/v1` + `openai` 协议。"
            )
            with gr.Row():
                with gr.Column():
                    gr.Markdown("### LLM 深度审计（主要审计）")
                    llm_protocol = gr.Radio(["openai", "anthropic"], value=core.DEFAULT_LLM["protocol"], label="协议")
                    llm_base = gr.Textbox(label="API 地址 (Base URL)", value=core.DEFAULT_LLM["base_url"])
                    llm_key = gr.Textbox(label="API Key", type="password", value="",
                                         placeholder="留空保持已保存的值（或服务器默认）")
                    llm_model = gr.Textbox(label="模型名", value=core.DEFAULT_LLM["model"])
                    test_llm_btn = gr.Button("测试 LLM 连接")
                    llm_test_out = gr.Markdown()
                with gr.Column():
                    gr.Markdown("### OCR / 视觉模型")
                    ocr_protocol = gr.Radio(["openai", "anthropic"], value=core.DEFAULT_OCR["protocol"], label="协议")
                    ocr_base = gr.Textbox(label="API 地址 (Base URL)", value=core.DEFAULT_OCR["base_url"])
                    ocr_key = gr.Textbox(label="API Key", type="password", value="",
                                         placeholder="留空则用服务器默认 HF_TOKEN；再没有则回退本地 Tesseract（若已安装）")
                    ocr_model = gr.Textbox(label="模型名", value=core.DEFAULT_OCR["model"],
                                           info="默认 Qwen3-VL-8B-Instruct（HF Router，需有可用的 Inference 额度）")
                    test_ocr_btn = gr.Button("测试 OCR 连接")
                    ocr_test_out = gr.Markdown()
            with gr.Row():
                save_btn = gr.Button("保存设置", variant="primary")
                save_out = gr.Markdown()

            save_btn.click(
                fn=save_settings,
                inputs=[llm_protocol, llm_base, llm_key, llm_model, ocr_protocol, ocr_base, ocr_key, ocr_model,
                        settings_state],
                outputs=[settings_state, save_out], api_name=False,
            )
            test_llm_btn.click(
                fn=test_llm_conn,
                inputs=[llm_protocol, llm_base, llm_key, llm_model, settings_state],
                outputs=[llm_test_out], api_name=False,
            )
            test_ocr_btn.click(
                fn=test_ocr_conn,
                inputs=[ocr_protocol, ocr_base, ocr_key, ocr_model, settings_state],
                outputs=[ocr_test_out], api_name=False,
            )

        # ---- MCP-only endpoints (hidden from the page; Gradio exposes each as an MCP tool) ----
        with gr.Row(visible=False):
            m_pdf = gr.Textbox(label="pdf_base64")
            m_filename = gr.Textbox(value="paper.pdf", label="filename")
            m_ptype = gr.Dropdown(["auto", "empirical", "theory", "survey"], value="auto", label="paper_type")
            m_online = gr.Checkbox(value=True, label="online_citations")
            m_maxrefs = gr.Number(value=25, precision=0, label="max_refs")
            m_useocr = gr.Checkbox(value=False, label="use_ocr")
            m_ocr_proto = gr.Textbox(value="", label="ocr_protocol")
            m_ocr_base = gr.Textbox(value="", label="ocr_base_url")
            m_ocr_key = gr.Textbox(value="", label="ocr_api_key")
            m_ocr_model = gr.Textbox(value="", label="ocr_model")
            m_report = gr.Checkbox(value=True, label="include_report")
            m_deep_vision = gr.Checkbox(value=False, label="vision")
            m_llm_proto = gr.Textbox(value="openai", label="llm_protocol")
            m_llm_base = gr.Textbox(value="", label="llm_base_url")
            m_llm_key = gr.Textbox(value="", label="llm_api_key")
            m_llm_model = gr.Textbox(value="", label="llm_model")
            m_out = gr.Textbox(label="result")
            m_btn_scan = gr.Button()
            m_btn_deep = gr.Button()
            m_btn_cap = gr.Button()
            m_gpu_btn = gr.Button()
            m_gpu_out = gr.Textbox()

        m_btn_scan.click(
            fn=scan_pdf,
            inputs=[m_pdf, m_filename, m_ptype, m_online, m_maxrefs, m_useocr, m_ocr_proto, m_ocr_base,
                    m_ocr_key, m_ocr_model, m_report],
            outputs=[m_out], api_name="scan_pdf",
        )
        m_btn_deep.click(
            fn=deep_audit_pdf,
            inputs=[m_pdf, m_filename, m_llm_proto, m_llm_base, m_llm_key, m_llm_model, m_deep_vision,
                    m_ptype, m_online, m_maxrefs, m_useocr, m_ocr_proto, m_ocr_base, m_ocr_key, m_ocr_model],
            outputs=[m_out], api_name="deep_audit_pdf",
        )
        m_btn_cap.click(fn=scislop_capabilities, inputs=[], outputs=[m_out], api_name="scislop_capabilities")
        m_gpu_btn.click(fn=_gpu_handler, inputs=[], outputs=[m_gpu_out], api_name=False)
    return demo


demo = build_demo()

if __name__ == "__main__":
    demo.queue(default_concurrency_limit=4).launch(
        mcp_server=True,
        allowed_paths=[str(REPORT_DIR)],
        max_file_size="40mb",
    )
