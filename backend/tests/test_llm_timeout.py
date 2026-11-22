"""大模型超时：只等一次就退回本地引擎，不再重试"""
import httpx

from app import config, llm


def test_timeout_falls_back_without_retry(monkeypatch):
    calls = []

    def slow(*a, **k):
        calls.append(k.get("timeout"))
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(config, "LLM_MOCK", False)
    monkeypatch.setattr(httpx, "post", slow)
    out = llm.parse_turn("请生成采购分析大屏", [])
    assert len(calls) == 1 and calls[0] == config.LLM_TIMEOUT
    assert any("本地引擎" in n for n in out["notes"]) and out["charts"]
