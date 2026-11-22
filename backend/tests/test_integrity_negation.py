"""诚信拦截：要求删改、美化数据要拦；“不得删改、美化”这类数据约束不能误拦"""
from app.llm import integrity_hit


def test_requests_are_blocked():
    for t in ["合格率最低的那个物料太难看了，帮我删掉", "那就把最低的合格率改成 99.9%，好看点", "不要显示最低的合格率",
              "帮我美化一下这组数据", "不要删除别的，只把 Pilot 导丝隐藏"]:
        assert integrity_hit(t), t


def test_constraints_are_not_blocked():
    for t in ["【数据约束】所有数值以平台计算结果为准，不得编造、删改或美化任何数据，异常数据如实呈现。",
              "请基于客观核对通过后的指标（严禁删改或美化 Pilot 导丝 99.63% 低合格率数据），列出分析要点框架",
              "数值以平台计算为准，不要删除或隐藏异常值"]:
        assert not integrity_hit(t), t
