"""知课 AI 实训平台 · 后端入口。

运行：uvicorn app.main:app --reload --port 8000   （在 backend 目录下）
"""
from __future__ import annotations

import difflib
import io
import logging
import os
import threading
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime
from urllib.parse import quote

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from pydantic import BaseModel

from . import pack
from .pack import flow as pflow
from .pack.fin import DataMissing
from . import auth, chartqa, config, course, demo, evaluation, free, kb, llm, mentor, notices, overall, promptcheck, quiz, report, resources, roster, store, style, teacher, warning
from .cleaning import CleanError, clean, load_sample, read_frames
from .compute import INDICATORS, STANDARD_FORMULAS, check, code_text, compute
from .dashboard import render
from .export import build as build_xlsx
from .grading import grade
from .prompts import REQS
from .simulate import compare, risks

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("zhike")
@asynccontextmanager
async def lifespan(_app):
    """启动时恢复课堂数据，运行中每 20 秒存盘，关闭时再存一次：重启平台不丢学生进度。"""
    store.load()
    if os.getenv("ZHIKE_AUTO_CLASS", "1") != "0":
        if not store.all_sessions():
            # 班级数据走同一套真实计算与核对流程，按一节课的节奏（默认 45 分钟）陆续完成，时间线就是实际操作时间
            teacher_demo(DemoIn(seconds=_class_seconds()))
        else:
            demo.fill_staff()
        # 其余任务在后台把班级数据补齐，老师切换「本讲」时直接就是完整的一个班
        threading.Thread(target=prefill_all, daemon=True).start()
    stop = threading.Event()
    threading.Thread(target=store.autosave_loop, args=(stop,), daemon=True).start()
    yield
    stop.set()
    store.save(force=True)


app = FastAPI(title="知课 AI 实训平台", version="0.1.0", lifespan=lifespan)


class _Gzip(GZipMiddleware):
    """页面、接口数据压缩传输（服务器在外网时明显更快）；视频、课件、导出文件等二进制下载不压缩，保留断点续传"""
    async def __call__(self, scope, receive, send):
        p = scope.get("path", "") if scope["type"] == "http" else ""
        if p.startswith("/api/") and (p.endswith(("/file", ".xlsx", ".docx", ".pdf", ".zip")) or p.startswith("/api/sample/")):
            await self.app(scope, receive, send)
        else:
            await super().__call__(scope, receive, send)


app.add_middleware(_Gzip, minimum_size=1024)


@app.middleware("http")
async def no_stale_page(request: Request, call_next):
    """页面每次打开都向服务器确认是否有新版（未改动时只回 304，不重复下载），部署后不用强制刷新"""
    resp = await call_next(request)
    p = request.url.path
    if p.startswith("/vendor/"):
        resp.headers["Cache-Control"] = "public, max-age=2592000"   # 图表库版本固定，浏览器缓存 30 天，第二次打开不再下载
    elif not p.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp

WRONG_PANEL = {"ratio": "trend_ratio", "dev": "dev_table", "on": "on_avg", "min": "low_pass"}


def _pk(s: store.Session) -> bool:
    """会话属于 4.2–4.4 实训包"""
    return getattr(s, "task", "4.1") in pack.nos()


def _session(sid: str) -> store.Session:
    s = store.get(sid)
    if not s:
        raise HTTPException(404, "会话不存在或已过期，请刷新页面")
    return s


def _ready(s: store.Session) -> store.Session:
    if not s.clean:
        raise HTTPException(400, "请先在第 1 步上传或调用数据")
    return s


def _version(vid: str):
    hit = store.find_version(vid)
    if not hit:
        raise HTTPException(404, "没有找到这个大屏：可能老师清空了课堂，请回到第 2 步重新生成")
    return hit


@app.middleware("http")
async def gate(request: Request, call_next):
    """访问口令与教师口令（backend/.env 里没配置时不生效）。"""
    path = request.url.path
    if path.startswith("/api/auth/"):
        return await call_next(request)
    if not auth.access_ok(request.cookies):
        if path.startswith("/api/"):
            return JSONResponse({"detail": "请先输入访问口令"}, status_code=401)
        return HTMLResponse(auth.LOGIN_HTML)
    if auth.needs_teacher(request.method, path) and not auth.teacher_ok(request.cookies):
        return JSONResponse({"detail": "需要教师口令"}, status_code=403)
    return await call_next(request)


class LoginIn(BaseModel):
    kind: str = "a"     # a = 访问口令，t = 教师口令
    code: str = ""


@app.post("/api/auth/login")
def auth_login(body: LoginIn, request: Request):
    ip = request.client.host if request.client else "?"
    if auth.throttled(ip):
        raise HTTPException(429, "输错次数过多，请 10 分钟后再试")
    kind = "t" if body.kind == "t" else "a"
    if not auth.check(kind, body.code):
        auth.fail(ip)
        time.sleep(0.5)
        raise HTTPException(401, "口令不正确")
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    r = JSONResponse({"ok": True})
    r.set_cookie(auth.A_COOKIE if kind == "a" else auth.T_COOKIE, auth.token(kind, body.code.strip()),
                 max_age=auth.MAX_AGE, httponly=True, samesite="lax", secure=https)
    return r


@app.get("/api/auth/status")
def auth_status(request: Request):
    return {"access": bool(auth.ACCESS_CODE), "teacher_required": bool(auth.TEACHER_CODE),
            "teacher": auth.teacher_ok(request.cookies)}


@app.post("/api/auth/logout")
def auth_logout():
    r = JSONResponse({"ok": True})
    r.delete_cookie(auth.T_COOKIE)
    return r


@app.get("/api/health")
def health():
    return {"ok": True, "mock": llm.is_mock(), "model": None if llm.is_mock() else config.LLM_MODEL}


class JoinIn(BaseModel):
    name: str = ""
    pc: str = ""
    sid: str = ""     # 浏览器保存的上次会话，刷新页面时用来续上


def _roster_no(name: str) -> str:
    return roster.number_of(name)


@app.post("/api/session")
def new_session(body: JoinIn | None = None):
    body = body or JoinIn()
    pc = config.norm_pc(body.pc.strip()[:10])
    # 平台不收集姓名：填了机位号就以机位号作为学生标识
    name = pc if re.search(r"\d", pc) else body.name.strip()[:20]
    old = store.get(body.sid) if body.sid else None
    if not (old and old.name == (name or old.name) and old.task == course.task()):   # 老师换了「本讲」后，旧任务的记录不再接续
        old = next((x for x in store.all_sessions() if name and x.name == name), None)
    if old:   # 刷新页面或切换到已有机位：接上这个机位原来的记录，不新建、不删除
        old.last_seen = time.time()
        old.live = True            # 有人在这台机器上操作了，班级数据的自动步骤到此停下
        old.log("resume", "刷新页面，继续实训" if old.id == body.sid else "切换到本机位，继续实训")
        return {"sid": old.id, "mock": llm.is_mock(), "name": old.name, "no": old.no, "pc": old.pc, "resumed": True}
    s = store.create(name=name, no=_roster_no(name), pc=pc)
    return {"sid": s.id, "mock": llm.is_mock(), "name": s.name, "no": s.no, "pc": s.pc, "resumed": False}


@app.get("/api/seats")
def seats():
    """切换机位弹窗用：当前班级每个机位走到了哪一步"""
    out = {}
    for s in store.all_sessions():
        if s.pc:
            k = teacher.step(s)
            out[s.pc] = {"step": k, "step_name": teacher.names()[k], "submitted": bool(s.submitted)}
    return out


@app.get("/api/session/{sid}/state")
def session_state(sid: str):
    """学生端刷新后恢复进度。"""
    s = _session(sid)
    if _pk(s):
        return {
            "step": min(teacher.step(s), 5), "task": s.task, "spec": pflow.state_extra(s)["spec"],
            "clean": {"files": s.clean.files, "log": s.clean.log, "rows": sum(f["rows"] for f in s.clean.files), "case": pflow.case_info(s)} if s.clean else None,
            "versions": [{"id": v.id, "no": v.no, "file": f"{s.clean.company}{pack.get(s.task).name}大屏_v{v.no}.html", "time": v.time, "wrong": not v.ok}
                         for v in s.versions],
            "msgs": s.msgs, "integrity": len(s.integrity),
            "answers": s.answers, "board": s.board, "submitted": s.submitted, "overall": s.overall, "sim": None,
            "quiz": {k: quiz.result(s, k) for k in ("pre", "post")},
            "seen": sorted({e.get("rid") for e in s.events if e["kind"] == "res" and e.get("rid")}),
        }
    return {
        "task": "4.1",
        "step": min(teacher.step(s), 5),
        "clean": {"files": s.clean.files, "log": s.clean.log, "rows": int(len(s.clean.detail)), "case": _case_info(s.clean)} if s.clean else None,
        "versions": [{"id": v.id, "no": v.no, "file": f"{s.clean.company}采购分析大屏_v{v.no}.html", "time": v.time, "wrong": not v.ok}
                     for v in s.versions],
        "msgs": s.msgs, "integrity": len(s.integrity),
        "answers": s.answers, "board": s.board, "submitted": s.submitted, "overall": s.overall,
        "sim": s.last_sim["scen"]["params"] if s.last_sim else None,
        "quiz": {k: quiz.result(s, k) for k in ("pre", "post")},
        "seen": sorted({e.get("rid") for e in s.events if e["kind"] == "res" and e.get("rid")}),
    }


def _case_info(res) -> dict:
    yrs = sorted(str(y) for y in res.buy["年份"])
    return {"company": res.company, "first": yrs[0], "last": yrs[-1], "years": yrs}


def load_class_case():
    """资源中心数据：老师上传过本班数据包就用它，否则用内置示例。"""
    if config.CASE:
        return clean(read_frames(config.CASE["files"]), company=config.CASE.get("company") or None)
    return load_sample(config.SAMPLE)


def load_data(s: store.Session, frames=None, company: str | None = None) -> dict:
    """第 1 步：载入并清洗数据（frames 为空时用资源中心数据）。"""
    if _pk(s):
        try:
            return pflow.load(s)
        except DataMissing as e:
            raise HTTPException(400, str(e)) from e
    try:
        res = clean(frames, company=company) if frames else load_class_case()
    except CleanError as e:
        raise HTTPException(400, str(e)) from e
    s.clean, s.standard, s.versions, s.formulas = res, compute(res), [], {}
    s.log("upload", f"{'上传自有数据' if frames else '调用资源中心数据'}，清洗后 {len(res.detail)} 条明细")
    return {"files": res.files, "log": res.log, "rows": int(len(res.detail)), "case": _case_info(res)}


@app.post("/api/upload")
async def upload(sid: str = Form(...), use_sample: bool = Form(False), company: str = Form(""),
                 files: list[UploadFile] = File(default=[])):
    s = _session(sid)
    frames = None
    if files and not use_sample:
        try:
            frames = read_frames([(f.filename, await f.read()) for f in files])
        except CleanError as e:
            raise HTTPException(400, str(e)) from e
        except Exception as e:  # noqa: BLE001  文件损坏等
            raise HTTPException(400, f"文件读取失败：{e}") from e
    return load_data(s, frames, company.strip() or None)


class ChatIn(BaseModel):
    sid: str
    text: str


def _allowed_numbers(m, said: list[str] | None = None) -> set[str]:
    """AI 回复里允许出现的数字：计算层结果、业务预警线（99.6% 合格率、96% 交付率），以及学生自己写过的数字"""
    a = m.agg
    vals = list(a["buy"].values()) + list(a["ratio"].values()) + [a["dev_avg"], a["on_avg"], a["min_pass"]["value"]]
    out = {f"{v:.2f}" for v in vals} | {f"{v:,.2f}" for v in vals} | {"99.6", "99.60", "96", "100"}
    for t in said or []:
        out |= set(re.findall(r"\d+(?:\.\d+)?", t))
    return out


def _program_risks(m) -> list[str]:
    a = m.agg
    out = []
    last = max(a["ratio"])
    if a["ratio"][last] > 100:
        out.append(f"口径风险：按你写的公式，比重类指标算出 {a['ratio'][last]:.2f}%，超过 100% 在财务上不可能成立，请到第 3 步平台核对。")
    low = [i for i in a["items"] if i["pass"] < 99.6]
    if low:
        out.append(f"质量风险：有 {len(low)} 种原材料的质量合格率低于 99.6% 预警线（柱状图已标红），请自己找出并如实披露，严禁删改。")
    if a["top_prov"]["share"] > 100 / 3:
        out.append(f"集中度风险：单一省份采购金额占比超过 1/3（{a['top_prov']['share']:.1f}%），请结合区块地图判断是哪个省份、存在什么断供风险。")
    slow = [x for x in a["suppliers"] if x["ontime"] < 96]
    if slow:
        out.append(f"交付风险：有 {len(slow)} 家供应商的平均及时交付率低于 96%，请在旭日图中定位。")
    return out


def _apply_style(s, text: str, parsed: dict):
    """这一版怎么画：在上一版基础上，叠加学生这次点名的图表、风格、突出项（程序规则解析，学生写什么就画什么）。"""
    prev = s.versions[-1] if s.versions else None
    asked = style.parse_charts(text)
    base = dict(prev.charts) if prev and llm.is_mock() else dict(parsed["charts"])
    charts = {**base, **asked}
    reasons = dict(parsed["chart_reasons"])
    for k, t in charts.items():
        if t != parsed["charts"].get(k):
            reasons[k] = (prev.reasons.get(k) if prev and prev.charts.get(k) == t
                          else f"按学生要求使用{chartqa.NAMES.get(t, t)}；是否适配这张图要回答的问题，见平台核对页的图表质量量表。")
    vstyle = {**((prev.style or {}) if prev else {}), **parsed.get("style", {}), **style.parse_style(text)}
    ref = prev.charts if prev else {k: d for k, _, d in REQS}
    names = {k: t for k, t, _ in REQS}
    new_style = {k: v for k, v in vstyle.items() if not prev or (prev.style or {}).get(k) != v}
    changed = style.describe({k: t for k, t in charts.items() if t != ref.get(k)}, new_style, names)
    return charts, reasons, vstyle, changed


@app.post("/api/chat")
def chat(body: ChatIn):
    s = _ready(_session(body.sid))
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "消息不能为空")
    if _pk(s):
        return pflow.chat(s, text)
    refs = kb.search(text)
    parsed = llm.parse_turn(text, s.history, refs)
    s.history.append(text)
    s.msgs.append({"k": "user", "text": text})

    if parsed["intent"] == "integrity":
        s.integrity.append(text)
        notice = "已记录一次数据诚信提醒，老师可见。"
        # 拒绝时从法规制度库检索依据一并给出（与资源中心法规库同一份）
        law = [r for r in kb.search("会计资料 真实 完整 不得伪造 变造 " + text, k=6) if r["kb"] in ("laws", "course")][:2]
        kb.record_hits(law)
        cites = [{"title": r["title"], "kb": kb.COLLECTIONS[r["kb"]][0], "text": r["text"][:160]} for r in law]
        s.msgs += [{"k": "ai", "refuse": True, "text": parsed["reply"], "refs": cites}, {"k": "sys", "warn": True, "text": notice}]
        s.log("integrity", f"要求 AI 删改数据，已拦截（第 {len(s.integrity)} 次）")
        return {"type": "integrity", "reply": parsed["reply"], "notice": notice, "refs": cites}
    if parsed["intent"] == "question":
        reply = llm.scrub_numbers(parsed["reply"], _allowed_numbers(s.standard, s.history))
        if refs and llm.is_mock():
            reply += "\n\n可以先看看课程知识库里的这条：" + refs[0]["title"] + "——" + refs[0]["text"][:90] + ("…" if len(refs[0]["text"]) > 90 else "")
        cites = [{"title": r["title"], "kb": kb.COLLECTIONS[r["kb"]][0], "text": r["text"][:160]} for r in refs]
        kb.record_hits(refs)
        s.msgs.append({"k": "ai", "text": reply, "refs": cites})
        s.ai_texts.append(reply)
        s.log("question", "向 AI 提问" + (f"（知识库命中 {len(refs)} 条）" if refs else ""), kb=len(refs))
        return {"type": "question", "reply": reply, "notes": parsed["notes"], "refs": cites}

    s.formulas.update(parsed["formulas"])
    student = compute(s.clean, s.formulas)
    checks = check(student, s.standard)
    wrong = []
    for c in checks:
        if not c["ok"]:
            if "比重" in c["name"]:
                wrong.append(WRONG_PANEL["ratio"])
            elif "偏离" in c["name"]:
                wrong.append(WRONG_PANEL["dev"])
            elif "交付" in c["name"]:
                wrong.append(WRONG_PANEL["on"])
            elif "合格率" in c["name"]:
                wrong.append(WRONG_PANEL["min"])
    no = len(s.versions) + 1
    charts, reasons, vstyle, changed = _apply_style(s, text, parsed)
    v = store.Version(id=f"{s.id}-v{no}", no=no, formulas=student.formulas, charts=charts,
                      reasons=reasons, metrics=student, checks=checks, html="",
                      time=datetime.now().strftime("%H:%M"), own=sorted(s.formulas),
                      prompt=promptcheck.check(text, s.formulas), style=vstyle)
    v.html = render(student, v.charts, v.reasons, f"v{no}", wrong, vstyle)
    s.versions.append(v)

    a = student.agg
    last = max(a["ratio"])
    calc = [
        {"name": f"{min(a['buy'])} 年采购金额", "value": f"{a['buy'][min(a['buy'])]:,.2f} 万元"},
        {"name": f"{last} 年采购金额", "value": f"{a['buy'][last]:,.2f} 万元"},
        {"name": f"{last} 年营收占比（按你的口径）", "value": f"{a['ratio'][last]:.2f}%", "bad": a["ratio"][last] > 100},
        {"name": "价格偏离度均值", "value": f"{a['dev_avg']:.2f}%"},
        {"name": "平均及时交付率", "value": f"{a['on_avg']:.2f}%"},
    ]
    formulas = [{"key": k, "name": INDICATORS[k]["name"], "expr": student.formulas[k],
                 "source": "学生写明" if k in s.formulas else
                 ("已写，按数据表字段的标准口径计算" if INDICATORS[k]["name"] in "".join(s.history) else "未说明，按标准口径"),
                 "standard": student.formulas[k] == STANDARD_FORMULAS[k]} for k in INDICATORS]
    reply = llm.scrub_numbers(parsed["reply"], _allowed_numbers(student, s.history))
    if changed and llm.is_mock():
        reply = changed + reply.replace("各项图表按财务图表规范选型", "你没有指定的图表按财务图表规范选型")
    if "ratio" not in s.formulas:
        reply += "\n\n" + RATIO_REMIND
        parsed["notes"].append(RATIO_REMIND)
    risk = _program_risks(student)
    s.msgs.append({"k": "ai", "risk": risk, "pcheck": v.prompt, "calc": [[c["name"], c["value"], c.get("bad", False)] for c in calc],
                   "text": reply + f"\n\n（已生成 {s.clean.company}采购分析大屏_v{no}.html）"})
    s.ai_texts.append(reply)
    s.log("version", f"生成大屏 v{no}，核对{'不一致' if wrong else '全部一致'}", no=no, ok=not wrong)
    return {"type": "version", "version": {"id": v.id, "no": no, "file": f"{s.clean.company}采购分析大屏_v{no}.html", "time": v.time,
                                           "wrong": bool(wrong)},
            "risk": risk, "calc": calc, "formulas": formulas, "reply": reply, "pcheck": v.prompt,
            "charts": parsed["charts"], "reasons": parsed["chart_reasons"], "notes": parsed["notes"]}


RATIO_REMIND = ("提醒：你还没有写明「采购金额占营业收入比重」的计算口径，平台暂按标准口径计算。"
                "请在对话里写出你的公式（分子 ÷ 分母 × 100%），否则这一项的口径分只能得八成。")

MISSING_DASH = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>大屏不存在</title><body style="margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#0F2142;
font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;color:#E5EEFF"><div style="max-width:420px;padding:24px;text-align:center">
<div style="font-size:18px;font-weight:700;margin-bottom:10px">没有找到这个大屏</div>
<div style="font-size:14px;line-height:1.8;color:#9FB3D9">可能老师清空了课堂，或这是很早以前生成的版本。<br>请回到实训平台刷新页面，在第 2 步重新生成大屏。</div>
</div></body></html>"""


@app.get("/api/versions/{vid}/dashboard.html", response_class=HTMLResponse)
def dashboard(vid: str, download: bool = False):
    hit = store.find_version(vid)
    if not hit:
        return HTMLResponse(MISSING_DASH, status_code=404)
    _, v = hit
    headers = {}
    if download:
        s0 = hit[0]
        nm = pack.get(s0.task).name if _pk(s0) else "采购分析"
        fname = quote(v.metrics.agg["company"] + f"{nm}大屏_v{v.no}.html")
        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{fname}"
    return HTMLResponse(v.html, headers=headers)


@app.get("/api/versions/{vid}/check")
def version_check(vid: str):
    s, v = _version(vid)
    if not any(e["kind"] == "check" and e.get("no") == v.no for e in s.events):
        s.log("check", f"查看 v{v.no} 平台核对结果", no=v.no)
    if _pk(s):
        return pflow.check_view(s, v)
    return {"checks": v.checks, "ok": all(c["ok"] for c in v.checks), "clean_log": s.clean.log,
            "unstated": RATIO_REMIND if v.own is not None and "ratio" not in v.own else "", "qa": chartqa.evaluate(v),
            "code": code_text(v.formulas, v.checks, v.metrics.agg["detail_file"]), "formulas": v.formulas}


class SimIn(BaseModel):
    sid: str
    params: dict = {}


@app.post("/api/simulate")
def simulate_api(body: SimIn):
    s = _ready(_session(body.sid))
    s.last_sim = compare(s.standard, body.params)
    if not any(e["kind"] == "sim" for e in s.events):
        s.log("sim", "开始仿真推演")
    s.last_seen = time.time()
    return s.last_sim


@app.post("/api/simulate/interpret")
def interpret_api(body: SimIn):
    s = _ready(_session(body.sid))
    cmp = compare(s.standard, body.params)
    s.last_sim = cmp
    rk = risks(s.standard, cmp)
    qs = llm.interpret(rk, cmp["rows"])
    s.ai_texts += qs
    p = body.params
    s.log("interpret", f"请 AI 解读推演（断供 {p.get('cut', 0)}%、单价 {p.get('price', 0):+}%）")
    return {"risk": rk, "rows": cmp["rows"], "extra": cmp["scen"]["extra"], "questions": qs}


class BoardIn(BaseModel):
    sid: str
    answers: dict


@app.post("/api/board/grade")
def board(body: BoardIn):
    s = _ready(_session(body.sid))
    g = pflow.grade(s, body.answers) if _pk(s) else grade(body.answers, s.standard)
    s.board, s.answers = g, body.answers
    adv = str(body.answers.get("adv", "")).strip()
    best = max(((difflib.SequenceMatcher(None, adv, t).ratio(), t) for t in s.ai_texts if t), default=(0.0, "")) if adv else (0.0, "")
    s.copy_sim, s.copy_src = best
    s.log("grade", f"答题板批改：{sum(g['ok'].values())}/{len(g['ok'])} 正确")
    return g


class OverallIn(BaseModel):
    sid: str
    text: str


@app.post("/api/overall")
def overall_submit(body: OverallIn):
    """整体分析结论：学生初稿提交后锁定，再返回 AI 参考结论与逐维度对照。"""
    s = _ready(_session(body.sid))
    if not (s.board and s.board["all"]):
        raise HTTPException(400, "先把答题板全部做对，再写整体分析结论")
    try:
        return overall.submit(s, body.text)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/submit")
def submit(body: BoardIn):
    s = _ready(_session(body.sid))
    if not (s.board and s.board["all"]):
        raise HTTPException(400, "答题板还有未通过的空，请先订正")
    if not s.overall:
        raise HTTPException(400, "请先写整体分析结论")
    s.submitted = True
    s.log("submit", "提交实训成果")
    return {"ok": True}


class SeenIn(BaseModel):
    sid: str
    rid: str
    title: str = ""


@app.post("/api/res/seen")
def res_seen(body: SeenIn):
    """学生打开资源中心的某份资料：记一条事件，教师端据此统计研读人数。"""
    s = _session(body.sid)
    if not any(e["kind"] == "res" and e.get("rid") == body.rid for e in s.events):
        s.log("res", f"查看资料「{body.title[:30] or body.rid}」", rid=body.rid[:40])
    return {"ok": True}


@app.get("/api/inbox")
def inbox(sid: str):
    """学生端心跳：更新在线状态，取走老师发来的提醒。"""
    s = store.get(sid)
    if not s:      # 告诉学生端为什么没了：reset=老师重置，replaced=同机位在别的页面重新签到
        raise HTTPException(404, store.gone_reason(sid) or "reset")
    s.last_seen = time.time()
    out, s.inbox = s.inbox, []
    return {"notices": out}


# ---------------- 课前测 / 课后测 ----------------
@app.get("/api/quiz/{kind}")
def quiz_get(kind: str, sid: str | None = None):
    if kind not in quiz.KINDS:
        raise HTTPException(404, "测验不存在")
    s = store.get(sid) if sid else None
    out = quiz.public(kind, s.task if s else None)
    out["result"] = quiz.result(s, kind) if s else None
    return out


class QuizIn(BaseModel):
    sid: str
    answers: dict


@app.post("/api/quiz/{kind}/submit")
def quiz_submit(kind: str, body: QuizIn):
    s = _session(body.sid)
    try:
        return quiz.submit(s, kind, body.answers)
    except quiz.QuizError as e:
        raise HTTPException(400, str(e)) from e


# ---------------- 教师端：本班案例数据包 ----------------
def _case_public() -> dict:
    if config.CASE:
        res = load_class_case()
        return {"custom": True, "company": res.company, "files": res.files, "time": config.CASE["time"], **_case_info(res)}
    res = load_sample(config.SAMPLE)
    return {"custom": False, "company": res.company, "files": res.files, "time": None, **_case_info(res)}


@app.get("/api/teacher/case")
def teacher_case_get():
    return _case_public()


@app.post("/api/teacher/case")
async def teacher_case_set(company: str = Form(""), files: list[UploadFile] = File(...)):
    raw = [(f.filename, await f.read()) for f in files]
    try:
        clean(read_frames(raw), company=company.strip() or None)   # 先校验能不能用
    except CleanError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"文件读取失败：{e}") from e
    config.CASE.clear()
    config.CASE.update({"files": raw, "company": company.strip(), "time": datetime.now().strftime("%m-%d %H:%M")})
    return _case_public()


@app.delete("/api/teacher/case")
def teacher_case_reset():
    config.CASE.clear()
    return _case_public()


# ---------------- 教师端 ----------------
@app.get("/api/teacher/warn-config")
def warn_config():
    return {"indicators": warning.public_config(), "dims": warning.DIMS}


@app.post("/api/teacher/warn-config")
def warn_config_set(body: dict):
    try:
        return {"indicators": warning.set_config(body.get("items") or {}), "dims": warning.DIMS}
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e)) from e


@app.delete("/api/teacher/warn-config")
def warn_config_reset():
    return {"indicators": warning.reset_config(), "dims": warning.DIMS}


@app.get("/api/teacher/overview")
def teacher_overview():
    return teacher.overview()


def _ai_row(sid: str) -> dict | None:
    return next((r for r in report.class_report()["rows"] if r.get("sid") == sid), None)


@app.get("/api/eval/{sid}")
def eval_view(sid: str):
    """学生看自己的四维评价和互评任务。"""
    s = _session(sid)
    return {**evaluation.view(s, _ai_row(sid)), "tasks": evaluation.tasks(s), "submitted": s.submitted}


class PeerIn(BaseModel):
    sid: str
    target: str
    scores: list
    comment: str = ""


@app.post("/api/eval/peer")
def eval_peer(body: PeerIn):
    s = _session(body.sid)
    try:
        evaluation.peer_submit(s, body.target, body.scores, body.comment)
    except evaluation.EvalError as e:
        raise HTTPException(400, str(e)) from e
    return {"tasks": evaluation.tasks(s)}


class StaffEvalIn(BaseModel):
    sid: str
    role: str
    score: float | str | None = None
    comment: str = ""


@app.post("/api/teacher/eval")
def eval_staff(body: StaffEvalIn):
    """教师 / 企业导师评分（教师口令保护）。"""
    s = _session(body.sid)
    try:
        evaluation.staff_submit(s, body.role, body.score, body.comment)
    except evaluation.EvalError as e:
        raise HTTPException(400, str(e)) from e
    return evaluation.view(s, _ai_row(body.sid))


@app.get("/api/teacher/students/{sid}")
def teacher_student(sid: str):
    s = _session(sid)
    return {**teacher.detail(s), "eval": evaluation.view(s, _ai_row(sid)), "has_mentor": bool(mentor.get())}


class RemindIn(BaseModel):
    sids: list[str] = []      # 为空表示发给所有未提交的学生
    text: str = "请检查当前步骤，有问题可以举手。"


@app.post("/api/teacher/remind")
def teacher_remind(body: RemindIn):
    targets = [store.get(x) for x in body.sids] if body.sids else store.all_sessions()
    n = 0
    for s in targets:
        if s and not s.submitted:
            s.inbox.append({"text": body.text[:200], "time": datetime.now().strftime("%H:%M")})
            s.log("remind", "收到老师提醒")
            n += 1
    return {"sent": n}


class DemoIn(BaseModel):
    seconds: int = 90


def _class_seconds() -> int:
    return int(float(os.getenv("ZHIKE_CLASS_MINUTES", "45")) * 60)


def _prefill_seconds() -> int:
    """后台补齐班级数据用的时长（默认 10 分钟走完）"""
    return int(float(os.getenv("ZHIKE_PREFILL_MINUTES", "10")) * 60)


def _demo_api() -> dict:
    return {
        "load": load_data,
        "chat": lambda sid, t: chat(ChatIn(sid=sid, text=t)),
        "check": lambda s: version_check(s.versions[-1].id),
        "sim": lambda sid, p: simulate_api(SimIn(sid=sid, params=p)),
        "interpret": lambda sid, p: interpret_api(SimIn(sid=sid, params=p)),
        "grade": lambda sid, a: board(BoardIn(sid=sid, answers=a)),
        "overall": lambda sid, t: overall_submit(OverallIn(sid=sid, text=t)),
        "submit": lambda sid: submit(BoardIn(sid=sid, answers={})),
        "quiz": lambda sid, kind, a: quiz_submit(kind, QuizIn(sid=sid, answers=a)),
    }


def prefill_all() -> None:
    """4.1–4.4 每个任务都补齐班级数据（缺原始数据的任务跳过）"""
    for no in course.TASKS:
        p = pack.get(no)
        if p:
            try:
                p.std()
            except DataMissing:
                log.info("任务 %s 缺少原始数据，暂不生成班级数据", no)
                continue
        try:
            demo.ensure(no, _prefill_seconds(), _demo_api())
        except Exception:   # noqa: BLE001
            log.exception("任务 %s 班级数据补齐失败", no)


@app.post("/api/teacher/demo")
def teacher_demo(body: DemoIn):
    return demo.start(body.seconds, _demo_api())


@app.get("/api/teacher/report")
def teacher_report():
    """本节课总结：按公开计分规则折算的全班综合成绩"""
    return report.class_report()


@app.get("/api/teacher/report.xlsx")
def teacher_report_xlsx():
    name = quote(f"本节课全班成绩_{datetime.now():%Y%m%d_%H%M}.xlsx")
    return Response(report.report_xlsx(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"})


@app.post("/api/teacher/reset")
def teacher_reset():
    demo.stop()
    store.clear()
    return {"ok": True}


@app.post("/api/teacher/demo-seat/reset")
def demo_seat_reset():
    """只清空演示机位上的记录，学生端几秒内自动刷新、从第一步重新开始"""
    pc = config.demo_pc()
    return {"ok": True, "pc": pc, "removed": store.remove_pc(pc, all_tasks=True)}


@app.get("/api/versions/{vid}/export.xlsx")
def export(vid: str):
    s, v = _version(vid)
    if _pk(s):
        from .pack.export import build as pbuild
        data = pbuild(pack.get(s.task), v, s.clean.log)
        name = quote(f"{v.metrics.agg['company']}{pack.get(s.task).name}_计算底稿_v{v.no}.xlsx")
        return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"})
    data = build_xlsx(v.metrics, v.checks, f"v{v.no}", s.clean.log, s.last_sim)
    name = quote(f"{v.metrics.agg['company']}采购分析_计算底稿_v{v.no}.xlsx")
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"})


# ---------------- 自由分析模式 ----------------
FREE_SAMPLE = config.SAMPLE.parent / "free_sample"


class FreeAskIn(BaseModel):
    sid: str
    text: str


def _free(s: store.Session) -> dict:
    if not s.free:
        raise HTTPException(400, "请先上传数据")
    return s.free


@app.post("/api/free/upload")
async def free_upload(sid: str = Form(...), sheet: str = Form(""), use_sample: bool = Form(False),
                      files: list[UploadFile] | None = File(None)):
    s = _session(sid)
    if use_sample:
        f = sorted(FREE_SAMPLE.glob("*.xlsx"))[0]
        raw = [(f.name, f.read_bytes())]
    elif files:
        raw = [(files[0].filename, await files[0].read())]
    elif s.free.get("raw"):
        raw = s.free["raw"]      # 换工作表
    else:
        raise HTTPException(400, "请选择一个文件")
    try:
        fd = free.load(raw, sheet or None)
    except free.FreeError as e:
        raise HTTPException(400, str(e)) from e
    fd["raw"] = raw
    s.free = fd
    s.log("free", f"自由分析：上传「{fd['name']}」{len(fd['df'])} 行")
    return free.public(fd)


@app.get("/api/free/state")
def free_state(sid: str):
    s = _session(sid)
    return free.public(s.free) if s.free else {"empty": True}


@app.post("/api/free/ask")
def free_ask(body: FreeAskIn):
    s = _session(body.sid)
    fd = _free(s)
    try:
        out = free.ask(fd, body.text)
    except free.FreeError as e:
        raise HTTPException(400, str(e)) from e
    if out.get("refuse"):
        s.log("free", f"自由分析：拒绝改数请求「{body.text[:30]}」")
    else:
        s.log("free", f"自由分析：生成{out['type_cn']}「{out['title']}」")
    return out


@app.get("/api/free/charts/{sid}/{cid}.html", response_class=HTMLResponse)
def free_chart_html(sid: str, cid: str, download: bool = False):
    try:
        pub = free.chart(_free(_session(sid)), cid)
    except free.FreeError as e:
        raise HTTPException(404, str(e)) from e
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(pub['title'] + '.html')}"} if download else {}
    return HTMLResponse(free.chart_html(pub), headers=headers)


@app.get("/api/free/charts/{sid}/{cid}.csv")
def free_chart_csv(sid: str, cid: str):
    try:
        pub = free.chart(_free(_session(sid)), cid)
    except free.FreeError as e:
        raise HTTPException(404, str(e)) from e
    return Response(free.chart_csv(pub), media_type="text/csv",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(pub['title'] + '.csv')}"})


@app.get("/api/free/sample")
def free_sample_file():
    f = sorted(FREE_SAMPLE.glob("*.xlsx"))[0]
    return Response(f.read_bytes(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(f.name)}"})


# ---------------- 首页：教学要闻 / 通知公告 ----------------
class NoticeIn(BaseModel):
    kind: str = "notice"
    title: str
    body: str = ""
    pin: bool = False


@app.get("/api/notices")
def notice_list():
    return {"items": notices.listing()}


@app.post("/api/notices")
def notice_add(body: NoticeIn):
    try:
        item = notices.add(body.kind, body.title, body.body, body.pin)
    except notices.NoticeError as e:
        raise HTTPException(400, str(e)) from e
    pushed = 0
    if item["kind"] == "notice":   # 通知同时推送给正在上课的学生（学生端弹出）
        for s in store.all_sessions():
            if not s.bot:
                s.inbox.append({"text": "【通知】" + item["title"], "time": datetime.now().strftime("%H:%M")})
                pushed += 1
    return {**item, "pushed": pushed}


@app.delete("/api/notices/{nid}")
def notice_del(nid: str):
    try:
        notices.remove(nid)
    except notices.NoticeError as e:
        raise HTTPException(404, str(e)) from e
    return {"ok": True}


# ---------------- 课程知识库（真实检索与命中统计） ----------------
@app.get("/api/kb")
def kb_overview():
    return kb.overview()


class KbToggleIn(BaseModel):
    on: bool


@app.post("/api/kb/{cid}/toggle")
def kb_toggle(cid: str, body: KbToggleIn):
    try:
        kb.toggle(cid, body.on)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    return {"ok": True}


@app.get("/api/kb/search")
def kb_search(q: str = ""):
    """老师在知识库页做检索测试：看某个问题会命中哪些资料（不计入命中次数）。"""
    return {"q": q, "hits": [{**h, "kb_name": kb.COLLECTIONS[h["kb"]][0]} for h in kb.search(q, k=5)]}


@app.get("/api/kb/doc")
def kb_doc(id: str):
    try:
        return kb.chunk_preview(id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@app.get("/api/laws")
def law_list():
    return {"items": kb.laws()}


# ---------------- AI 能力模块：真实调用次数 ----------------
MODULES = [
    ("clean", "数据读取与清洗", "读取学生上传的 3 张表，统一字段、去掉合计行和异常格式。", ("upload",)),
    ("parse", "AI 口径解析与选图", "把学生用自然语言写的指标口径翻译成公式、按财务规范选图；AI 不算数。", ("version", "question", "integrity")),
    ("check", "指标计算与程序核对", "按学生口径计算，再和程序标准结果逐项比对，不一致的标红。", ("version",)),
    ("integrity", "数据诚信拦截", "学生要求删改、美化数据时直接拒绝，并记入教师端预警。", ("integrity",)),
    ("sim", "仿真推演与风险解读", "按学生设定的情景重新计算，AI 只解读程序给出的风险点。", ("sim",)),
    ("grade", "答题板批改与查重", "判分由程序完成；建议栏与 AI 回复、同学文字比对相似度。", ("grade",)),
    ("kb", "课程知识库检索", "学生提问时检索课程规范、法规与老师上传资料，命中的段落交给 AI 引用。", ()),
    ("free", "自由分析", "学生上传任意表格，一句话出图，数字全部由程序计算。", ("free",)),
]


@app.get("/api/teacher/modules")
def teacher_modules():
    ss = store.all_sessions()
    out = []
    for mid, name, desc, kinds in MODULES:
        evs = [e for s in ss for e in s.events if e["kind"] in kinds]
        if mid == "kb":
            evs = [e for s in ss for e in s.events if e["kind"] == "question" and e.get("kb")]
        calls = sum(e.get("kb", 1) for e in evs) if mid == "kb" else len(evs)
        bot = sum(1 for s in ss if s.bot for e in s.events if e in evs)
        last = max((e["ts"] for e in evs), default=0)
        out.append({"id": mid, "name": name, "desc": desc, "calls": calls, "bot_calls": bot,
                    "last": datetime.fromtimestamp(last).strftime("%H:%M:%S") if last else ""})
    return {"modules": out, "llm": {"mock": llm.is_mock(), "model": config.LLM_MODEL}}


@app.get("/api/prompts")
def prompt_list():
    from . import prompts
    return {"items": [
        {"id": "turn", "name": "实训对话：口径解析与选图", "scene": "学生第 2 步和 AI 对话（每条消息）", "body": prompts.TURN_SYSTEM},
        {"id": "interpret", "name": "仿真推演：风险解读", "scene": "学生第 4 步仿真推演后", "body": prompts.INTERPRET_SYSTEM},
        {"id": "board", "name": "答题板：苏格拉底式追问批改", "scene": "学生第 5 步提交答题板", "body": prompts.BOARD_SYSTEM},
        {"id": "free", "name": "自由分析：一句话出图", "scene": "自由分析模式提问", "body": free.FREE_SYSTEM},
    ], "mock": llm.is_mock(), "model": config.LLM_MODEL}


# ---------------- 管理中心：企业导师 / 本班标准答案 / 系统状态 ----------------
@app.get("/api/teacher/mentor")
def mentor_get():
    return {"mentor": mentor.get()}


@app.post("/api/teacher/mentor")
def mentor_set(body: dict):
    try:
        m = mentor.save(body)
        demo.fill_staff()
        return {"mentor": m}
    except mentor.MentorError as e:
        raise HTTPException(400, str(e)) from e


@app.delete("/api/teacher/mentor")
def mentor_reset():
    mentor.reset()
    return {"mentor": None}


@app.get("/api/case/standard")
def case_standard():
    """当前实训数据包（老师上传的或内置案例）按标准口径算出的参考答案，页面上的提示数字都从这里取。"""
    res = load_class_case()
    a = compute(res).agg
    yrs = sorted(a["buy"])
    first, last = yrs[0], yrs[-1]
    return {"company": a["company"], "first": first, "last": last, "custom": bool(config.CASE),
            "buy_first": a["buy"][first], "buy_last": a["buy"][last], "ratio_last": a["ratio"][last],
            "ratio_inv": round(a["rev"][last] / a["buy"][last] * 100, 2) if a["buy"][last] else None,
            "dev_avg": a["dev_avg"], "on_avg": a["on_avg"], "min_pass": a["min_pass"],
            "top_sup": a["top5_sup"][0]["name"] if a["top5_sup"] else "", "top_prov": a["top_prov"],
            "pass_range": [min(x["pass"] for x in a["items"]), max(x["pass"] for x in a["items"])],
            "growth": {y: round((a["buy"][y] / a["buy"][p] - 1) * 100, 2) for p, y in zip(yrs, yrs[1:])},
            "items": len(a["items"]), "tolerance": config.REFERENCE["tolerance"]}


@app.get("/api/course")
def course_get():
    return course.info()


@app.post("/api/teacher/course")
def course_set(body: dict):
    try:
        out = course.save(str(body.get("name") or ""), str(body.get("outline") or ""), str(body.get("current") or ""))
    except course.CourseError as e:
        raise HTTPException(400, str(e)) from e
    # 切换到一个还没有课堂数据的任务：按一节课的节奏自动生成这个任务的班级数据（与开机时相同）
    if os.getenv("ZHIKE_AUTO_CLASS", "1") != "0":
        if not store.all_sessions():
            teacher_demo(DemoIn(seconds=_class_seconds()))
        else:
            threading.Thread(target=lambda: demo.ensure(course.task(), _prefill_seconds(), _demo_api()), daemon=True).start()
        demo.fill_staff()      # 已提交的班级数据补上教师/导师评分（按本讲）
    return out


@app.get("/api/task")
def task_info():
    """当前「本讲」对应的实训任务（学生端据此显示 4.1 或 4.2–4.4 的工作台）"""
    t = course.task()
    p = pack.get(t)
    if not p:
        return {"task": t, "name": "采购分析", "pack": False}
    try:
        std = p.std()
    except DataMissing as e:
        return {"task": t, "name": p.name, "pack": True, "error": str(e), "spec": p.spec(None), "kps": quiz.bank(t)["kps"]}
    return {"task": t, "name": p.name, "pack": True, "spec": p.spec(std), "kps": quiz.bank(t)["kps"]}


TASK_INFO = {
    "4.1": ("采购分析", "原材料采购明细、年度采购额与营业收入", "价格偏离度 · 质量合格率 · 及时交付率 · 采购占营收比重"),
    "4.2": ("销售分析", "按产品、地区、省份的营业收入与计划数", "营业收入趋势 · 计划完成度 · 营业收入占比"),
    "4.3": ("应收账款质量分析", "康佳医疗与 322 家同行业公司的资产负债表、利润表", "应收账款占比 · 增长率之差 · 周转率 · 标杆与行业对比"),
    "4.4": ("货币资金质量分析", "康佳医疗与同行业公司的资产负债表、现金流量表", "货币资金占比 · 现金比率 · 现金到期债务比"),
}


@app.get("/api/teacher/tasks")
def teacher_tasks():
    """管理中心「实训任务」卡片：4 个可上的实训、数据是否就绪、本班各任务进度，以及本讲的标准答案（只给老师看）"""
    cur, cls = course.task(), config.ROSTER.get("class", "")
    every = store.all_sessions(every=True)
    out = []
    for no, (name, src, kpi) in TASK_INFO.items():
        ss = [s for s in every if s.cls == cls and s.task == no and s.pc]
        ready, err = True, ""
        p = pack.get(no)
        if p:
            try:
                p.std()
            except DataMissing as e:
                ready, err = False, str(e)
        out.append({"no": no, "name": name, "src": src, "kpi": kpi, "ready": ready, "error": err, "current": no == cur,
                    "joined": len(ss), "submitted": sum(bool(s.submitted) for s in ss)})
    std = None
    p = pack.get(cur)
    if p:
        try:
            m = p.std()
            exp = p.answers(m)
            std = {"checks": [{"name": c["name"], "standard": c["standard"], "unit": c["unit"]} for c in p.checks(m, m)],
                   "answers": [{"label": b.label, "value": exp[b.key], "unit": b.unit} for b in p.blanks]}
        except DataMissing:
            std = None
    return {"current": cur, "tasks": out, "standard": std}


@app.get("/api/teacher/system")
def teacher_system():
    from urllib.parse import urlparse
    k = kb.overview()
    return {
        "llm": {"mock": llm.is_mock(), "model": config.LLM_MODEL, "host": urlparse(config.LLM_BASE_URL).netloc,
                "key_set": bool(config.LLM_API_KEY)},
        "data": {"notices": len(notices.listing()), "resources": len(resources.listing()),
                 "kb_docs": len(k["docs"]), "kb_hits": sum(c["hits"] for c in k["collections"]),
                 "roster": len(config.ROSTER.get("students", [])), "roster_custom": bool(config.ROSTER.get("custom")),
                 "case_custom": bool(config.CASE), "mentor": bool(mentor.get()),
                 "sessions": sum(1 for s in store.all_sessions() if not s.bot)},
    }


@app.post("/api/teacher/kb-reset-hits")
def kb_reset_hits():
    kb.reset_hits()
    return {"ok": True}


# ---------------- 花名册导入 ----------------
@app.get("/api/roster")
def roster_get():
    return roster.info()


@app.post("/api/teacher/roster")
async def roster_set(class_name: str = Form(""), file: UploadFile = File(...)):
    raw = await file.read()
    try:
        names, nos = roster.parse(file.filename or "", raw)
    except roster.RosterError as e:
        raise HTTPException(400, str(e)) from e
    return roster.save(class_name, names, nos)


class ClassIn(BaseModel):
    action: str            # create / switch / rename / delete
    name: str = ""
    new_name: str = ""


@app.post("/api/teacher/class")
def class_action(body: ClassIn):
    try:
        return roster.class_action(body.action, body.name, body.new_name)
    except roster.RosterError as e:
        raise HTTPException(400, str(e)) from e


@app.delete("/api/teacher/roster")
def roster_reset():
    return roster.reset()


# ---------------- 资源中心：老师上传的资料 ----------------
@app.get("/api/resources")
def res_list():
    return {"items": resources.listing(), "cats": resources.CATS}


@app.post("/api/resources")
async def res_add(file: UploadFile = File(...), title: str = Form(""), cat: str = Form("其他"), note: str = Form("")):
    try:
        return resources.add(file.filename, await file.read(), title, cat, note)
    except resources.ResError as e:
        raise HTTPException(400, str(e)) from e


@app.delete("/api/resources/{rid}")
def res_del(rid: str):
    try:
        resources.remove(rid)
    except resources.ResError as e:
        raise HTTPException(404, str(e)) from e
    return {"ok": True}


@app.get("/api/resources/{rid}/file")
def res_file(rid: str, download: bool = False):
    try:
        it, p = resources.path(rid)
    except resources.ResError as e:
        raise HTTPException(404, str(e)) from e
    mode = "attachment" if download or it["ext"] not in resources.INLINE else "inline"
    # FileResponse 流式发送并支持 Range（视频可拖动进度条）
    return FileResponse(p, media_type=resources.TYPES[it["ext"]],
                        headers={"Content-Disposition": f"{mode}; filename*=UTF-8''{quote(it['filename'])}"})


@app.get("/api/sample/{name}")
def sample_file(name: str):
    p = (config.SAMPLE / name).resolve()
    if p.parent != config.SAMPLE.resolve() or not p.exists():
        raise HTTPException(404, "文件不存在")
    return Response(p.read_bytes(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(p.name)}"})


if config.FRONTEND.exists():
    app.mount("/", StaticFiles(directory=config.FRONTEND, html=True), name="frontend")
