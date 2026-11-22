import os

os.environ["LLM_MOCK"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app import quiz  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)


def _key(kind):
    return {str(i): q["a"] for i, q in enumerate(quiz.BANK[kind])}


def test_questions_hide_answers():
    q = c.get("/api/quiz/pre").json()
    assert len(q["questions"]) == 9
    assert all("a" not in x and "why" not in x for x in q["questions"])


def test_submit_and_teacher_stats():
    c.post("/api/teacher/reset")
    a = c.post("/api/session", json={"name": "王子涵", "pc": "01号机"}).json()["sid"]
    b = c.post("/api/session", json={"name": "陈思远", "pc": "02号机"}).json()["sid"]

    # 缺题不能交
    assert c.post("/api/quiz/pre/submit", json={"sid": a, "answers": {"0": 0}}).status_code == 400

    wrong = _key("pre")
    wrong["3"] = 0        # 营收占比答错
    r = c.post("/api/quiz/pre/submit", json={"sid": a, "answers": wrong}).json()
    assert r["score"] == 89 and r["right"][3] is False and r["key"][3] == 1 and r["kp"]["营收占比"] == 0
    assert c.post("/api/quiz/pre/submit", json={"sid": a, "answers": wrong}).status_code == 400   # 不能重交
    assert c.get("/api/quiz/pre", params={"sid": a}).json()["result"]["score"] == 89

    c.post("/api/quiz/pre/submit", json={"sid": b, "answers": _key("pre")})
    post = _key("post")
    post["7"] = 2         # 道德题选“微调数据”
    c.post("/api/quiz/post/submit", json={"sid": a, "answers": post})

    ov = c.get("/api/teacher/overview").json()
    qz = ov["quiz"]
    assert qz["pre"]["submitted"] == 2 and qz["pre"]["avg"] == 94.5
    assert qz["pre"]["weakest"]["name"] == "营收占比" and qz["pre"]["weakest"]["rate"] == 50.0
    assert qz["pre"]["dist"] == [0, 0, 1, 1]
    assert qz["post"]["eth"][2] == 1 and qz["post"]["eth_right"] == 0
    assert qz["post"]["best_gain"]["name"] == "营收占比"
    me = next(x for x in ov["students"] if x["sid"] == a)
    assert me["pre"] == 89 and me["post"] == 88


def test_rejoin_replaces_old_session():
    c.post("/api/teacher/reset")
    c.post("/api/session", json={"name": "刘雅琪", "pc": "03号机"})
    c.post("/api/session", json={"name": "刘雅琪", "pc": "03号机"})
    ov = c.get("/api/teacher/overview").json()
    assert ov["joined"] == 1


def test_refresh_resumes_session():
    c.post("/api/teacher/reset")
    sid = c.post("/api/session", json={"name": "张宇航", "pc": "04号机"}).json()["sid"]
    c.post("/api/upload", data={"sid": sid, "use_sample": "true"})
    c.post("/api/chat", json={"sid": sid, "text": "营收占比 = 原材料采购金额 ÷ 营业收入总额 × 100%，生成大屏"})
    r = c.post("/api/session", json={"name": "张宇航", "pc": "04号机", "sid": sid}).json()
    assert r["sid"] == sid and r["resumed"]
    st = c.get(f"/api/session/{sid}/state").json()
    assert st["step"] == 3 and len(st["versions"]) == 1 and st["clean"]["rows"] == 18 and st["msgs"]
    assert c.get("/api/teacher/overview").json()["joined"] == 1


def test_multi_choice_question():
    c.post("/api/teacher/reset")
    qs = c.get("/api/quiz/pre").json()["questions"]
    i = next(k for k, q in enumerate(qs) if q["multi"])
    assert qs[i]["src"] == "课程题库"
    sid = c.post("/api/session", json={"name": "赵敏", "pc": "05号机"}).json()["sid"]
    ans = _key("pre")
    ans[str(i)] = [3, 2, 1]                     # 漏选 A
    r = c.post("/api/quiz/pre/submit", json={"sid": sid, "answers": ans}).json()
    assert r["right"][i] is False and r["key"][i] == [0, 1, 2, 3] and r["kp"]["采购成本"] == 0
    sid2 = c.post("/api/session", json={"name": "孙浩然", "pc": "06号机"}).json()["sid"]
    ans[str(i)] = [3, 0, 2, 1]                  # 顺序不同也算对
    assert c.post("/api/quiz/pre/submit", json={"sid": sid2, "answers": ans}).json()["score"] == 100
    c.post("/api/teacher/reset")
