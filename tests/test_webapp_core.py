"""webapp/ 接入层的回归测试（Gradio 不是必需依赖；缺 pymupdf/requests 时跳过）.

覆盖:
1. prepare_space.py 组装出的 Space 目录布局与 requirements 脱平台依赖;
2. core.py 的 engine 目录解析、文本→PDF→scan.py 离线链路;
3. OpenAI 兼容 / Anthropic 两种协议与图片消息体（本地 mock HTTP 服务）;
4. 深度审计调用与错误路径（无 Key、非法 base64）。
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WEBAPP_DIR = REPO_ROOT / "webapp"

try:
    import pymupdf as fitz  # type: ignore
    import requests  # noqa: F401
except ImportError:  # 可选依赖未安装（上游 CI 只装 poppler-utils）
    fitz = None


def _load_core():
    spec = importlib.util.spec_from_file_location("scislop_webapp_core", WEBAPP_DIR / "core.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SAMPLE_TEXT = """Abstract
We study how reviewers detect low-quality manuscripts. Existing detectors give a single score without evidence. We propose an explainable pipeline and evaluate it on 343 papers.
Introduction
Large language models are increasingly used to draft scientific text. Reviewers need concrete evidence at the sentence level. Our contributions are a probe suite, a scoring rubric, and an evaluation protocol.
Method
We extract text from PDFs, compute lexical and structural signals, and calibrate thresholds on held-out data. We report accuracy 0.94 and F1 0.91 with three random seeds.
Results
Table 1 shows our method improves F1 by 0.12 over the baseline. Figure 1 plots the score distribution. Ablations in Table 2 remove each module.
Discussion
Structural signals carry most of the signal. A limitation is that the corpus covers only computer science.
Conclusion
We presented an explainable screening pipeline that supports human review.
"""


class PrepareSpaceTests(unittest.TestCase):
    def test_prepare_space_layout(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "space"
            proc = subprocess.run(
                [sys.executable, str(WEBAPP_DIR / "prepare_space.py"), "--out", str(out)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
            for rel in ("app.py", "core.py", "requirements.txt", "README.md",
                        "scislop-scan/scripts/scan.py", "scislop-scan/LICENSE",
                        "scislop-scan/UPSTREAM_COMMIT"):
                self.assertTrue((out / rel).is_file(), f"missing {rel}")
            readme = (out / "README.md").read_text(encoding="utf-8")
            self.assertTrue(readme.startswith("---\n"))
            self.assertIn("sdk: gradio", readme)
            reqs = [ln.strip() for ln in (out / "requirements.txt").read_text(encoding="utf-8").lower().splitlines()
                    if ln.strip() and not ln.strip().startswith("#")]
            for packaged in ("gradio", "spaces", "huggingface_hub"):
                self.assertFalse(any(ln.startswith(packaged) for ln in reqs), f"platform package in requirements: {packaged}")


class MockHandler(BaseHTTPRequestHandler):
    last = None

    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("content-length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        MockHandler.last = {"path": self.path,
                            "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body}
        if self.path.endswith("/messages"):
            out = {"content": [{"type": "text", "text": "MOCK_ANTHROPIC"}]}
        else:
            out = {"choices": [{"message": {"role": "assistant", "content": "MOCK_OPENAI"}}]}
        raw = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


@unittest.skipUnless(fitz is not None, "webapp optional deps (pymupdf/requests) not installed")
class WebappCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core = _load_core()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}/v1"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.pdf = os.path.join(cls.tmp.name, "sample.pdf")
        doc = fitz.open()
        page = doc.new_page()
        y = 50
        for line in SAMPLE_TEXT.splitlines():
            if y > 790:
                page = doc.new_page()
                y = 50
            page.insert_text((40, y), line[:115], fontsize=8.5)
            y += 11
        doc.save(cls.pdf)
        doc.close()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.tmp.cleanup()

    def test_engine_dir_resolves_to_repo_scripts(self):
        self.assertEqual(self.core.SCISLOP_DIR.resolve(), REPO_ROOT.resolve())
        self.assertTrue(self.core.SCAN_SCRIPT.is_file())
        self.assertTrue(self.core.capabilities()["engine_present"])

    def test_text_pdf_roundtrip_and_scan(self):
        out = os.path.join(self.tmp.name, "from_text.pdf")
        self.core.text_to_pdf(SAMPLE_TEXT, out)
        self.assertGreater(len(self.core.pdf_text(out).strip()), 200)
        bundle, md = self.core.run_scan_file(out, online=False)
        self.assertIn("SciSlop", md)
        self.assertIsNotNone(bundle["papers"][0]["total_score"])

    def test_openai_protocol_and_images(self):
        cfg = {"protocol": "openai", "base_url": self.base, "api_key": "sk-test", "model": "mock"}
        reply = self.core.chat(cfg, [{"role": "user", "content": "hi"}], images=[b"\xff\xd8fakejpeg"])
        self.assertEqual(reply, "MOCK_OPENAI")
        last = MockHandler.last
        self.assertTrue(last["path"].endswith("/chat/completions"))
        self.assertEqual(last["headers"].get("authorization"), "Bearer sk-test")
        self.assertEqual(last["body"]["model"], "mock")
        self.assertEqual(last["body"]["messages"][0]["content"][1]["type"], "image_url")

    def test_anthropic_protocol(self):
        cfg = {"protocol": "anthropic", "base_url": self.base, "api_key": "ak-test", "model": "claude-mock"}
        reply = self.core.chat(cfg, [{"role": "system", "content": "sys"},
                                     {"role": "user", "content": "hi"}], images=[b"\xff\xd8fake"])
        self.assertEqual(reply, "MOCK_ANTHROPIC")
        last = MockHandler.last
        self.assertTrue(last["path"].endswith("/messages"))
        self.assertEqual(last["headers"].get("x-api-key"), "ak-test")
        self.assertEqual(last["body"]["system"], "sys")
        self.assertEqual(last["body"]["messages"][0]["content"][0]["type"], "image")

    def test_deep_audit_and_error_paths(self):
        cfg = {"protocol": "openai", "base_url": self.base, "api_key": "sk-test", "model": "mock"}
        md = self.core.deep_audit(self.pdf, cfg, {"total_score": 70}, vision=True)
        self.assertEqual(md, "MOCK_OPENAI")
        with self.assertRaises(self.core.ScanError):
            self.core.chat({"protocol": "openai", "base_url": self.base, "api_key": "", "model": "mock"},
                           [{"role": "user", "content": "hi"}])
        with self.assertRaises(self.core.ScanError):
            self.core._pdf_from_b64("aGVsbG8=")

    def test_analyze_offline(self):
        res = self.core.analyze_pdf_file(self.pdf, online=False, include_report=True)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["paper"]["dimensions"]), 5)
        self.assertIn("total_score", res["paper"])


if __name__ == "__main__":
    unittest.main()
