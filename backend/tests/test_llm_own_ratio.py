"""学生明写的占比口径必须原样保留，即使大模型把它改成了标准口径。"""
from app import llm


def test_student_ratio_wins(monkeypatch):
    monkeypatch.setattr(llm, "is_mock", lambda: False)
    monkeypatch.setattr(llm, "_chat_json", lambda s, u: {
        "intent": "generate", "formulas": {"ratio": "[营业收入总额] / [采购金额]"}, "reply": "ok"})
    out = llm.parse_turn("营收占比按「营业收入 ÷ 采购金额 × 100%」计算，生成大屏", [])
    assert out["formulas"]["ratio"] == "[营业收入总额] / [原材料采购金额]"
    assert out["notes"] == []


def test_question_not_forced(monkeypatch):
    monkeypatch.setattr(llm, "is_mock", lambda: False)
    monkeypatch.setattr(llm, "_chat_json", lambda s, u: {"intent": "question", "reply": "想一想"})
    out = llm.parse_turn("营收 ÷ 采购 这样算对吗？", [])
    assert out["intent"] == "question" and "ratio" not in out["formulas"]
