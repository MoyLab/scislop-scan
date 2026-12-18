# Web UI 与 MCP 服务（可选）

`webapp/` 把 scislop-scan 的离线引擎包装成两个可选入口，核心 CLI / Agent Skill 用法不变：

- **Gradio 页面** `/`：上传 PDF → 安全门禁 + 五维评分 + 红旗项 / 核对清单；在“设置 · LLM / OCR”页配置 LLM 深度审计与 OCR 视觉模型的协议、地址、API Key、模型名。
- **MCP（streamable HTTP）** `/gradio_api/mcp/`：同一套能力暴露为 MCP 工具，供外部 Agent 调用（Gradio 内置 MCP Server）。

默认只做纯本地扫描，不需要任何 API Key；只有扫描件 OCR 与 LLM 深度审计需要用户自己配置的模型服务。实现见 [app.py](./app.py) 与 [core.py](./core.py)。

## 本地运行

```bash
pip install -r webapp/requirements.txt
python webapp/app.py
```

- 页面：`http://127.0.0.1:7860`
- MCP：`http://127.0.0.1:7860/gradio_api/mcp/`
- 端口用环境变量 `GRADIO_SERVER_PORT` 修改；`SCISLOP_DIR` 可指定引擎仓库目录（默认自动使用本仓库根目录的 `scripts/scan.py`，Space 打包布局用 `scislop-scan/scripts/`）。
- 本机装有 Tesseract（`chi_sim+eng`）时，未配置 OCR Key 也能对扫描件做 OCR。
- 环境变量 `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` / `LLM_PROTOCOL` 与 `OCR_API_KEY` / `OCR_BASE_URL` / `OCR_MODEL` / `OCR_PROTOCOL` 可作为未填写的默认值；不设置时全部为空。

## MCP 工具

Gradio 用函数名生成工具名；部署到名为 `scislop-scan-space` 的 Space 后，实际工具名带 Space 前缀（先用 `list_tools` 确认）：

| 工具 | 作用 |
| :--- | :--- |
| `scislop_scan_space_scan_pdf` | 扫描 PDF（base64），返回评分、五维、红旗、报告 Markdown |
| `scislop_scan_space_deep_audit_pdf` | 扫描 + LLM 深度审计（需 `llm_api_key`） |
| `scislop_scan_space_scislop_capabilities` | 能力、限制、默认协议 / 模型 |

MCP 客户端配置示例（支持 streamable HTTP 的客户端；本地与服务端二选一改 URL）：

```json
{
  "mcpServers": {
    "scislop-scan": {
      "type": "http",
      "url": "https://YOUR_NAMESPACE-scislop-scan-space.hf.space/gradio_api/mcp/"
    }
  }
}
```

`scan_pdf` 参数：`pdf_base64`（PDF 的 base64，允许 `data:` 前缀）、`filename`、`paper_type`（`auto` / `empirical` / `theory` / `survey`）、`online_citations`、`max_refs`、`use_ocr`、`ocr_protocol`、`ocr_base_url`、`ocr_api_key`、`ocr_model`、`include_report`。

`deep_audit_pdf` 参数：`pdf_base64`、`filename`、`llm_protocol`（`openai` / `anthropic`）、`llm_base_url`、`llm_api_key`、`llm_model`、`vision`（是否附最多 4 张含图页面截图，需多模态模型），以及 `paper_type`、`online_citations`、`max_refs`、`use_ocr` 与 `ocr_*` 参数。

工具返回 JSON 字符串（`ok`、`paper`、`report_md`、`warnings`、`ocr_used`，深度审计另有 `deep_audit_md`）；失败时为 `{"ok": false, "error": "..."}`。API Key 仅随单次请求传入，不入库、不写日志；PDF 内容只会在用户启用 OCR / 深度审计时发送给用户指定的模型服务。

## OCR 与 LLM 设置

- **OCR / 视觉模型**：扫描件或图片型 PDF 可勾选“强制 OCR”；正文过少（`INSUFFICIENT_TEXT`）时会自动 OCR。页面渲染为图片后逐页调用视觉模型转录成 Markdown，再写回文本 PDF 交给引擎。默认地址 `https://router.huggingface.co/v1`、默认模型 `Qwen/Qwen3-VL-8B-Instruct`（HF Inference Router 需要可用的推理额度，也可改成任意 OpenAI / Anthropic 兼容的视觉模型服务）。
- **LLM 深度审计**：把扫描器信号与论文正文（截断 30000 字符）发给大模型，输出逻辑 / 方法落地 / 主张-证据一致性 / 图表 / 修改清单。协议支持 `openai`（`POST {base_url}/chat/completions`，适用于 OpenAI、DeepSeek、通义、OpenRouter、vLLM、Ollama 等）与 `anthropic`（`POST {base_url}/messages`）。
- 页面设置保存在 Gradio 会话状态（`gr.State`），刷新页面即失效；LLM 审计是辅助判断，不替代人工评审。

## 部署到 Hugging Face Space

```bash
python webapp/prepare_space.py --out dist/scislop-scan-space
```

生成的目录包含 `app.py`、`core.py`、`requirements.txt`（Space 版，不列平台托管的 gradio / spaces / huggingface_hub）、带 frontmatter 的 `README.md`，以及裁剪后的上游引擎 `scislop-scan/scripts/` 与 LICENSE。把它上传到一个 **Gradio SDK** Space 即可：

- 新建 Space 时选择 Gradio SDK；免费个人账号需选 `zero-a10g`（ZeroGPU）硬件（免费账号只能托管 ZeroGPU Gradio Space）。
- `app.py` 在 `spaces` 包可用时自动注册一个隐藏的 `@spaces.GPU` no-op 事件处理器以满足 ZeroGPU 启动检查；真实扫描 / OCR / 审计全部在 CPU 执行，不消耗 GPU 配额。
- Gradio SDK 运行时不含 `poppler-utils` 与 Tesseract：PDF 探测自动走上游的 PyMuPDF 回退，扫描件 OCR 需要视觉模型 API Key。需要 poppler 的细节信号时，可在本地 CLI 或自带 Docker 环境运行。

## 已知边界

- 联网引文核验依赖 OpenAlex / Crossref / arXiv 的连通性；超时或失败会在结果里给出 `warnings` 并回退离线模式。
- 大 PDF（默认上限 40 MB）、超长正文（默认 30000 字符）与 OCR 页数（默认 30 页）有硬上限，可用环境变量 `SCISLOP_SCAN_TIMEOUT`、`SCISLOP_OCR_MAX_PAGES`、`SCISLOP_LLM_MAX_CHARS` 调整。
- 当前只是网页/Agent 接入层，不改变上游评分与检测逻辑；评分结果仍应与人工复核结合。
