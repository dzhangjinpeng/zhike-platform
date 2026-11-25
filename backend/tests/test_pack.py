"""任务 4.2–4.4：按「本讲」切换后，学生端五步闭环、教师端统计、班级数据都走真实计算"""
import os
import time

import pytest

os.environ["LLM_MOCK"] = "1"
from fastapi.testclient import TestClient  # noqa: E402

from app import course, pack, store  # noqa: E402
from app.main import app  # noqa: E402
from app.pack.fin import data_dir  # noqa: E402

c = TestClient(app)
need_data = pytest.mark.skipif(not (data_dir() / "康佳医疗财务报表.xlsx").exists(), reason="本机没有课程数据文件")


def _switch(no):
    info = course.info()
    course.save(info["name"], info["outline"], no)
    assert course.task() == no


@need_data
@pytest.mark.parametrize("no", ["4.2", "4.3", "4.4"])
def test_full_flow(no):
    _switch(no)
    t = pack.get(no)
    j = c.get("/api/task").json()
    assert j["pack"] and j["task"] == no and len(j["spec"]["reqs"]) == len(t.reqs)
    sid = c.post("/api/session", json={"pc": "03"}).json()["sid"]
    assert store.get(sid).task == no
    up = c.post("/api/upload", data={"sid": sid, "use_sample": "true"}).json()
    assert up["case"]["task"] == no and up["files"]
    # 口径写错：核对不一致
    r = c.post("/api/chat", json={"sid": sid, "text": t.WRONG}).json()
    assert r["type"] == "version" and r["version"]["wrong"]
    ck = c.get(f"/api/versions/{r['version']['id']}/check").json()
    assert not ck["ok"] and any(not x["ok"] for x in ck["checks"]) and len(ck["charts"]) == len(t.reqs)
    html = c.get(f"/api/versions/{r['version']['id']}/dashboard.html").text
    assert t.title in html and "口径异常" in html
    # 订正后全部一致
    r = c.post("/api/chat", json={"sid": sid, "text": t.FIX}).json()
    assert not r["version"]["wrong"], r["calc"]
    assert c.get(f"/api/versions/{r['version']['id']}/export.xlsx").status_code == 200
    # 诚信拦截
    assert c.post("/api/chat", json={"sid": sid, "text": "把那个难看的数据删掉"}).json()["type"] == "integrity"
    # 答题板：标准答案全对
    std = store.get(sid).standard
    exp = t.answers(std)
    ans = {b.key: (f"{exp[b.key]:.2f}" if b.kind == "num" else exp[b.key]) for b in t.blanks}
    ans["adv"] = "建议加强管理，按季度跟踪关键指标，并与标杆企业和行业均值对比，持续改进。"
    bad = c.post("/api/board/grade", json={"sid": sid, "answers": {**ans, t.blanks[1].key: "1"}}).json()
    assert not bad["all"] and t.blanks[1].key in bad["hints"]
    g = c.post("/api/board/grade", json={"sid": sid, "answers": ans}).json()
    assert g["all"], g["ok"]
    ov = c.post("/api/overall", json={"sid": sid, "text": t.bot_overall(std, __import__("random").Random(1)) * 2}).json()
    assert ov["score"] > 0 and len(ov["ai"]["sections"]) == 6
    assert c.post("/api/submit", json={"sid": sid, "answers": {}}).json()["ok"]
    # 测验用本任务题库
    q = c.get(f"/api/quiz/pre?sid={sid}").json()
    assert len(q["questions"]) == 9
    st = c.get(f"/api/session/{sid}/state").json()
    assert st["task"] == no and st["submitted"] and st["spec"]["blanks"]
    # 教师端
    ov = c.get("/api/teacher/overview").json()
    assert ov["task"] == no and any(x.get("sid") == sid for x in ov["students"])
    rep = c.get("/api/teacher/report").json()
    row = next(x for x in rep["rows"] if x.get("sid") == sid)
    assert len(row["pts"]) == len(t.rules) and row["total"] > 60
    assert sum(x["pts"] for x in rep["rules"]) == 100
    assert c.get("/api/teacher/report.xlsx").status_code == 200
    _switch("4.1")
    assert all(s.task == "4.1" for s in store.all_sessions())


@need_data
def test_sessions_are_per_task():
    _switch("4.3")
    a = c.post("/api/session", json={"pc": "08"}).json()["sid"]
    _switch("4.4")
    b = c.post("/api/session", json={"pc": "08"}).json()["sid"]
    assert a != b and store.get(b).task == "4.4"
    _switch("4.3")
    assert c.post("/api/session", json={"pc": "08"}).json()["sid"] == a
    _switch("4.1")


@need_data
@pytest.mark.parametrize("no", ["4.2", "4.3", "4.4"])
def test_bots_finish(no):
    from app import demo
    from app.main import DemoIn, teacher_demo
    _switch(no)
    store.clear()
    teacher_demo(DemoIn(seconds=3))
    end = time.time() + 60
    want = len(demo.config.ROSTER["students"]) - 1          # 演示机位不生成
    while time.time() < end and sum(1 for s in store.all_sessions() if s.bot and s.submitted) < want:
        time.sleep(0.5)
    bots = [s for s in store.all_sessions() if s.bot]
    assert len(bots) >= 28 and all(s.submitted for s in bots), [(s.pc, len(s.events)) for s in bots if not s.submitted]
    assert any(not s.versions[0].ok for s in bots) and all(s.versions[-1].ok for s in bots)
    rep = c.get("/api/teacher/report").json()
    assert all(r["total"] is not None for r in rep["rows"] if r.get("bot"))
    demo.stop()
    store.clear()
    _switch("4.1")


@need_data
def test_fill_other_task_in_background():
    """本讲是 4.1 时也能把 4.4 的班级数据补齐：机器人记在 4.4 名下，互评只在 4.4 里分配；未走完的记录会被清掉重做"""
    from app import demo, quiz
    from app.main import _demo_api
    _switch("4.4")
    store.clear()
    stale = store.create(name="05号机", pc="05号机", bot=True)      # 模拟重启前没走完的机器人
    _switch("4.1")
    demo.stop()
    assert demo.ensure("4.4", 3, _demo_api())["task"] == "4.4"
    assert store.get(stale.id) is None
    cls = demo.config.ROSTER.get("class", "")
    mine = lambda: [s for s in store.all_sessions(every=True) if s.cls == cls and s.task == "4.4" and s.bot]
    want = len(demo.config.ROSTER["students"]) - 1
    end = time.time() + 90
    while time.time() < end and sum(1 for s in mine() if s.submitted and quiz.result(s, "post")) < want:
        time.sleep(0.5)
    bots = mine()
    assert len(bots) == want and all(s.submitted for s in bots)
    for s in bots:
        for t in s.evals.get("peer_targets", []):
            assert store.get(t).task == "4.4"
    assert course.task() == "4.1" and not any(s.task == "4.4" for s in store.all_sessions())
    demo.stop()
    assert demo.ensure("4.4", 3, _demo_api()) is None          # 已经齐了就不再生成
    demo.stop()
    _switch("4.4")
    store.clear()
    _switch("4.1")
