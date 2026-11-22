"""大屏页面脚本必须能被解析（防止 Python 字符串里的转义把 JS 弄坏）"""
import os
import re
import shutil
import subprocess
import tempfile

import pytest

os.environ["LLM_MOCK"] = "1"

from app import config  # noqa: E402
from app.cleaning import load_sample  # noqa: E402
from app.compute import compute  # noqa: E402
from app.dashboard import render  # noqa: E402
from app.prompts import REQS  # noqa: E402


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_dashboard_script_parses():
    m = compute(load_sample(config.SAMPLE))
    html = render(m, {k: t for k, _, t in REQS}, {}, "v1", [])
    js = re.findall(r"<script>(.*?)</script>", html, re.S)[-1]
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(js)
    try:
        r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    finally:
        os.unlink(f.name)
    assert "看点" in html and "常规做法对照" in html and "预警线" in html
