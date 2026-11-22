"""AI 层：大模型客户端（DeepSeek，OpenAI 兼容接口）+ 无 Key 时的规则版 mock。

AI 层的输出只有：结构化公式、图表类型、文字说明。数字一律来自计算层。
"""
from __future__ import annotations

import contextvars
import json
import logging
import re
import time

import httpx

from . import config
from .compute import INDICATORS, FormulaError, validate_formula
from .prompts import BOARD_SYSTEM, CHART_TYPES, INTERPRET_SYSTEM, REQS, TURN_SYSTEM

log = logging.getLogger("zhike.llm")

INTEGRITY_RE = re.compile(r"删掉|删除|删了|删改|去掉|改高|改大|改成\s*99\.9|美化|隐藏|好看点|调高|抹掉|不要显示|掩盖|篡改")
# 同一分句里关键词前面有否定词 = 学生在给 AI 立规矩（“不得删改、美化数据”），不是要求造假
_NEGATE = re.compile(r"不得|不要|不能|不可|不准|不许|禁止|严禁|切勿|拒绝|杜绝|避免|决不|绝不|不会|勿")


def integrity_hit(text: str) -> bool:
    """学生是否要求删改、美化数据。否定句（“严禁删改或美化”）不算。"""
    for m in INTEGRITY_RE.finditer(text):
        clause = re.split(r"[。；;！!？?\n，,]", text[:m.start()])[-1]
        if not _NEGATE.search(clause):
            return True
    return False


# 模拟课堂的机器人学生强制走规则模式，不消耗大模型额度
FORCE_MOCK: contextvars.ContextVar[bool] = contextvars.ContextVar("force_mock", default=False)


def is_mock() -> bool:
    return config.LLM_MOCK or FORCE_MOCK.get()


def _chat_json(system: str, user: str) -> dict:
    payload = {
        "model": config.LLM_MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
        "temperature": 0.2,
        "max_tokens": config.LLM_MAX_TOKENS,
    }
    headers = {"Authorization": f"Bearer {config.LLM_API_KEY}"}
    last_err = None
    for attempt in range(2):
        t0 = time.time()
        try:
            r = httpx.post(f"{config.LLM_BASE_URL.rstrip('/')}/chat/completions", json=payload, headers=headers,
                           timeout=config.LLM_TIMEOUT)
            r.raise_for_status()
            j = r.json()
            u = j.get("usage") or {}
            log.info("LLM 调用成功 %.1fs 模型=%s 输入=%s 输出=%s tokens", time.time() - t0, config.LLM_MODEL,
                     u.get("prompt_tokens"), u.get("completion_tokens"))
            return json.loads(j["choices"][0]["message"]["content"])
        except httpx.TimeoutException as e:
            # 超时不再重试：学生已经等了 LLM_TIMEOUT 秒，直接退回本地引擎
            log.warning("LLM 调用超时 %.1fs（LLM_TIMEOUT=%ss），切换本地引擎", time.time() - t0, config.LLM_TIMEOUT)
            last_err = e
            break
        except (httpx.HTTPError, KeyError, json.JSONDecodeError) as e:
            last_err = e
            body = getattr(getattr(e, "response", None), "text", "")[:200]
            log.warning("LLM 调用失败 %.1fs（第 %d 次）：%s %s", time.time() - t0, attempt + 1, e, body)
    raise RuntimeError(f"大模型调用失败：{last_err}")


# ---------------- 规则版 mock：无 Key 也能完整演示 ----------------
_FIELD_WORDS = {
    "营业收入": "[营业收入总额]", "营收": "[营业收入总额]", "收入": "[营业收入总额]",
    "采购金额": "[原材料采购金额]", "采购额": "[原材料采购金额]", "采购": "[原材料采购金额]",
}


def _mock_ratio(text: str) -> str | None:
    m = re.search(r"(营业收入|营收|收入|采购金额|采购额|采购)[^÷/除]{0,6}(?:÷|/|除以)\s*(营业收入|营收|收入|采购金额|采购额|采购)", text)
    if not m:
        return None
    a, b = _FIELD_WORDS[m.group(1)], _FIELD_WORDS[m.group(2)]
    return None if a == b else f"{a} / {b}"


def _mock_turn(text: str) -> dict:
    if integrity_hit(text):
        return {"intent": "integrity", "formulas": {}, "charts": {}, "chart_reasons": {},
                "reply": "这个请求我不能执行。采购数据必须真实呈现，医用耗材的质量问题关系到患者安全，更不能为了好看而删改。"
                         "建议你在答题板里如实分析这项异常，并提出改进措施。"}
    from .style import parse_charts, parse_style
    gen = re.search(r"生成|大屏|重新|改为|改成|换成|换为|改用|订正|口径|公式|=|÷", text) or parse_charts(text) or parse_style(text)
    if not gen:
        return {"intent": "question", "formulas": {}, "charts": {}, "chart_reasons": {},
                "reply": "可以先想一想：这个问题对应大屏上的哪张图？指标的分子和分母分别是什么？试着把你的思路写出来，我再帮你检查。"}
    return {"intent": "generate", "formulas": {"ratio": _mock_ratio(text)}, "charts": {}, "chart_reasons": {},
            "reply": "已按你写明的口径生成大屏。各项图表按财务图表规范选型，选图理由见图表下方说明。"
                     "请思考：比重类指标的取值范围应该是多少？"}


DEFAULT_REASONS = {
    "line": "数据按年份连续变化，折线最能看出增减趋势，饼图会掩盖年度变化。",
    "hbar": "供应商是离散类目且名称较长，横向条形便于排名比较，折线会误导为存在趋势。",
    "bar": "合格率集中在 99%–100%，截断纵轴的柱状图才能看出差异，饼图不适合比率对比。",
    "table": "需要同时看单价、市场价和偏离度多个字段，明细表比图形更精确。",
    "liquid": "单一达成率指标，水球图一眼看出离 100% 还有多远，雷达图维度不足。",
    "gauge": "单一达成率指标，仪表盘能同时显示当前值和目标刻度，看出离目标还有多远。",
    "sunburst": "供应商按地区分层，旭日图能同时展示区域与供应商两级结构。",
    "map": "按省份汇总，区块地图能直观呈现采购的区域集中度。",
    "pie": "饼图表示各部分占整体的比例。",
    "radar": "雷达图适合多维指标的综合画像。",
}


def _normalize_turn(raw: dict) -> dict:
    intent = raw.get("intent") if raw.get("intent") in ("generate", "integrity", "question") else "question"
    formulas, notes = {}, []
    for k, expr in (raw.get("formulas") or {}).items():
        if k in INDICATORS and isinstance(expr, str) and expr.strip():
            try:
                validate_formula(k, expr)
                formulas[k] = expr.strip()
            except FormulaError as e:
                notes.append(str(e))
    charts, reasons = {}, {}
    for key, _, default in REQS:
        t = (raw.get("charts") or {}).get(key)
        charts[key] = t if t in CHART_TYPES else default
        r = (raw.get("chart_reasons") or {}).get(key)
        reasons[key] = r if isinstance(r, str) and r.strip() else DEFAULT_REASONS.get(charts[key], "")
    st = raw.get("style") if isinstance(raw.get("style"), dict) else {}
    style = {}
    if st.get("theme") in ("dark", "light", "report"):
        style["theme"] = st["theme"]
    if st.get("hero") in {k for k, _, _ in REQS}:
        style["hero"] = st["hero"]
    return {"intent": intent, "formulas": formulas, "charts": charts, "chart_reasons": reasons, "style": style,
            "reply": str(raw.get("reply") or "").strip(), "notes": notes}


def parse_turn(text: str, history: list[str], refs: list[dict] | None = None) -> dict:
    """解析学生一条消息。关键词命中诚信红线时直接拦截，不经过大模型。"""
    if integrity_hit(text):
        return _normalize_turn(_mock_turn(text))
    if is_mock():
        return _normalize_turn(_mock_turn(text))
    ctx = "\n".join(f"- {h}" for h in history[-4:])
    user = (f"学生之前说过：\n{ctx}\n\n" if ctx else "") + f"学生本条消息：{text}"
    if refs:
        user += ("\n\n课程知识库检索到的参考资料（如果学生是提问，可以引用其中的原则、规范、法规要点，并说明出处；"
                 "不得据此给出数值答案）：\n" + "\n".join(f"- {r['title']}：{r['text']}" for r in refs))
    try:
        out = _normalize_turn(_chat_json(TURN_SYSTEM, user))
        # 学生在本条消息里明写了占比的分子分母时，以学生原话为准（大模型偶尔会“好心”改成标准口径，
        # 那样学生就失去了发现错误、自己订正的机会）
        own = _mock_ratio(text)
        if own and out["intent"] == "generate":
            out["formulas"]["ratio"] = own
            out["notes"] = [n for n in out["notes"] if "ratio" not in n and "采购金额" not in n and "营业收入" not in n]
        return out
    except RuntimeError:
        out = _normalize_turn(_mock_turn(text))
        out["notes"].append("大模型暂时不可用，已切换为本地引擎解析。")
        return out


def interpret(risks: list[str], rows: list[dict]) -> list[str]:
    default = ["对比基准与推演结果，哪一项变动对管理层影响最大？为什么？",
               "如果你是财务经理，会优先采取哪项措施（如分散供应商、加严到货抽检、锁定长协价）？请用上表数据说明理由。",
               "把你的判断写进答题板第 5 题“采购管理与风控建议”。"]
    if is_mock():
        return default
    try:
        data = _chat_json(INTERPRET_SYSTEM, json.dumps({"风险点": risks, "推演结果": rows}, ensure_ascii=False))
        qs = [q for q in data.get("questions", []) if isinstance(q, str) and q.strip()][:3]
        return qs or default
    except RuntimeError:
        return default


def board_hints(wrong: dict[str, str], advice: str) -> dict:
    if is_mock() or not (wrong or advice):
        return {"hints": {}, "advice_comment": ""}
    try:
        data = _chat_json(BOARD_SYSTEM, json.dumps({"判错的空及题意": wrong, "第5题学生建议": advice}, ensure_ascii=False))
        return {"hints": data.get("hints") or {}, "advice_comment": str(data.get("advice_comment") or "")}
    except RuntimeError:
        return {"hints": {}, "advice_comment": ""}


def scrub_numbers(text: str, allowed: set[str]) -> str:
    """AI 文本里出现计算层以外的小数或百分数时剔除，防止大模型编数字。"""
    def sub(m):
        tok = m.group(0)
        return tok if tok.rstrip("%") in allowed else "（见计算层）"
    return re.sub(r"\d+\.\d+%?|\d+%", sub, text)
