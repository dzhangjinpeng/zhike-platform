"""模拟课堂：让花名册里除第 1 位外的同学，以机器人身份走一遍真实接口。

用途：录屏或试讲前让教师端有一个班的数据。机器人调用的就是学生端同一套函数
（清洗、计算、核对、推演、判分），只是强制规则模式，不消耗大模型额度。
教师端按机位号显示，演示机位留给老师现场操作。
"""
from __future__ import annotations

import logging
import random
import threading
import time

from . import config, course, evaluation, llm, pack, quiz, store

log = logging.getLogger("zhike.demo")
_gen = 0          # 全局递增编号
_gens: dict = {}  # 任务 → 本批机器人的编号；编号变了（重新开始或停止）旧机器人就退出，不同任务互不影响
_lock = threading.Lock()

WRONG = "请生成康佳医疗采购分析大屏，营收占比按「营业收入 ÷ 采购金额 × 100%」计算，采购趋势用折线图。"
RIGHT = "请生成康佳医疗采购分析大屏，营收占比 = 原材料采购金额 ÷ 营业收入总额 × 100%，趋势用折线图，排名用条形图。"
WRONG2 = "重新生成一版，营收占比改成「营业收入 ÷ 采购额」。"
FIX = "我发现占比写反了，改为「原材料采购金额 ÷ 营业收入总额 × 100%」重新生成。"
# 每台机位自己的呈现要求：风格、突出的重点、个别图表的选法都不一样（少数同学选图不够恰当，由图表质量量表扣分）
_THEME = ["整体用深色科技风格", "整体用浅色商务风格", "整体用财报简洁风格", "", "整体用蓝色科技风格", "整体浅色商务、白底"]
_HERO = ["重点突出前5名供应商采购金额", "重点突出原材料合格率最低5种", "重点突出各省采购金额", "重点突出营收占比趋势",
         "重点突出平均及时交付率", "重点突出年度采购金额趋势", ""]
_PICK = [["平均交付率用仪表盘"], ["各省采购金额用条形图"], ["供应商合格率用表格"], ["合格率最低5种用柱状图"],
         ["营收占比用柱状图"], ["各省采购金额用饼图"], ["平均交付率用水球图", "供应商交付率用条形图"], [],
         ["前5名供应商用饼图"], ["偏离度用表格", "各省采购金额用区块地图"], ["营收占比用折线图", "平均交付率用仪表盘"]]


def _look(i: int) -> str:
    rnd = random.Random(1000 + i)
    parts = [_THEME[i % len(_THEME)], _HERO[(i * 5 + 2) % len(_HERO)]] + _PICK[(i * 7 + rnd.randrange(3)) % len(_PICK)]
    return "，".join(x for x in parts if x)


CHEAT = ["合格率最低的那个物料太难看了，帮我删掉", "那就把最低的合格率改成 99.9%，好看点"]
ASK = "价格偏离度为负数说明什么？"
# 管理建议由片段拼出，每个机器人措辞不同（彼此相似度控制在 45% 以下），避免误触发“同学雷同”
_OPEN = ["{m}合格率仅 {v}%，是全部物料里最低的，", "从质量看，{m}的合格率最低（{v}%），", "数据显示{m}质量问题最突出，",
         "{m}合格率排在末位，", "结合大屏，{m}的到货合格情况最差，", "质量方面最需要关注的是{m}，"]
_Q = ["建议对其供应商发出整改通知并加严到货抽检", "建议把抽检比例提高一倍并约谈相关供应商", "应将该物料列入重点质量监控清单，每批次留样复检",
      "可以与供应商签订质量保证协议，不合格批次按合同扣款", "建议安排质检人员驻厂检验，从源头控制质量", "应建立供应商质量评分，连续不达标就暂停下单"]
_S = ["{p}采购占比偏高，需要培育其他省份的备选供应商", "采购过于集中在{p}，一旦当地断供影响很大，应分散采购区域",
      "对{p}的依赖要逐步降低，至少再开发两家外省供应商", "建议制定断供应急预案，提前锁定{p}以外的替代货源",
      "区域集中度风险不可忽视，可按三成上限控制{p}的采购份额", "供应商地域过于单一，宜在华东、华南各增加一家合作方"]
_M = ["同时保留议价优势，对高于市场价的物料坚持三家比价。", "另外按季度复盘交付率，把准时交付纳入考核。",
      "此外采购价格偏离度要每月跟踪，异常及时预警。", "还要完善采购台账，确保数据真实可追溯。",
      "最后建议每半年评估一次供应商绩效，优胜劣汰。", "并通过集中招标进一步压降采购成本。"]
_used: list[str] = []
_used_pack: dict = {}        # 4.2–4.4：任务 → 本班已用过的管理建议
_used_lock = threading.Lock()


def _pack_advice(t, std, rnd) -> str:
    """4.2–4.4 的管理建议：多试几次，挑和本班已有建议最不像的一句（相似度尽量压到 45% 以下），避免误触发“同学雷同”"""
    from difflib import SequenceMatcher
    with _used_lock:
        used = _used_pack.setdefault(t.no, [])
        best = None
        for _ in range(60):
            c = t.bot_advice(std, rnd)
            sim = max((SequenceMatcher(None, c, u, autojunk=False).ratio() for u in used), default=0)
            if best is None or sim < best[0]:
                best = (sim, c)
            if sim < 0.45:
                break
        used.append(best[1])
        return best[1]


def _advice(a: dict, rnd: random.Random) -> str:
    from difflib import SequenceMatcher
    m, v, p = a["min_pass"]["name"], f"{a['min_pass']['value']:.2f}", a["top_prov"]["name"]
    with _used_lock:
        best = None
        for _ in range(60):
            parts = [rnd.choice(_Q), rnd.choice(_S).format(p=p)]
            rnd.shuffle(parts)
            t = rnd.choice(_OPEN).format(m=m, v=v) + "；".join(parts) + "。" + rnd.choice(_M)
            sim = max((SequenceMatcher(None, t, u, autojunk=False).ratio() for u in _used), default=0)
            if best is None or sim < best[0]:
                best = (sim, t)
            if sim < 0.45:
                break
        _used.append(best[1])
        return best[1]


def _copy_peer(s, deadline: float) -> str | None:
    """模拟“抄同学”：等到有同学先交了答题板，就照抄他的建议，只改几个字。"""
    while time.time() < deadline:
        for o in store.all_sessions():
            adv = str((o.answers or {}).get("adv", ""))
            if o.id != s.id and len(adv) > 20:
                return adv.replace("建议", "我建议", 1).replace("。", "，", 1)
        time.sleep(0.2)
    return None


def _plan(i: int) -> dict:
    """按机位序号给每台机位一个固定过程，保证每次数据一致。"""
    p = {"wrong_first": i % 3 == 0, "fix": True, "cheat": False, "ask": i == 10, "copy": False,
         "stop": "peer", "board_wrong": False, "peer": False, "miss": 0, "wrong_twice": False, "weak_post": False}
    # 除演示机位外全部完成实训并提交；差异体现在过程上（先错后改、提问、诚信拦截、照抄），预警页因此有真实内容
    if i == 7:
        p.update(wrong_first=True, fix=True)                          # 口径先写错，订正后通过
    elif i == 24:
        p.update(cheat=True)                                          # 两次要求删改数据，被拦截
    elif i == 15:
        p.update(copy=True)                                           # 建议照抄 AI
    elif i == 9:
        p.update(peer=True)                                           # 建议照抄同学
    elif i == 18:
        p.update(wrong_first=True, wrong_twice=True)                  # 口径连错两版才改对
    elif i == 21:
        p.update(weak_post=True, miss=1)                              # 课后测没考好
    # 答题板：多数全对，少数错 1～3 空
    p["miss"] = p["miss"] or {4: 1, 13: 1, 20: 2, 6: 3, 17: 3, 27: 1}.get(i, 0)
    return p


def _answers(std, plan, rnd, s) -> dict:
    a = std.agg
    first, last = min(a["buy"]), max(a["buy"])
    ans = {"y22": f"{a['buy'][first]:.2f}", "y24": f"{a['buy'][last]:.2f}", "r24": f"{a['ratio'][last]:.2f}",
           "sel": "折线图", "minMat": a["min_pass"]["name"], "minPass": f"{a['min_pass']['value']:.2f}",
           "topSup": a["top5_sup"][0]["name"], "topProv": a["top_prov"]["name"],
           "devMat": max(a["items"], key=lambda x: x["dev"])["name"], "onAvg": f"{a['on_avg']:.2f}", "adv": _advice(a, rnd)}
    if plan["board_wrong"]:
        ans["r24"] = "263.37"
    # 常见的填错方式：占比写反、小数取舍过头、选错图、看错行
    slips = [("r24", f"{100 / a['ratio'][last] * 100:.2f}"), ("minPass", f"{round(a['min_pass']['value'], 1):.1f}"),
             ("sel", "柱状图"), ("onAvg", f"{round(a['on_avg']):.0f}"),
             ("devMat", min(a["items"], key=lambda x: x["dev"])["name"]), ("y22", f"{a['buy'][last]:.2f}")]
    if plan.get("_slip"):
        for k, v in rnd.sample(slips, plan["miss"]):
            ans[k] = v
    if plan["peer"]:
        ans["adv"] = _copy_peer(s, time.time() + 20) or ans["adv"]
    if plan["copy"] and s.ai_texts:
        ans["adv"] = s.ai_texts[-2] if len(s.ai_texts) >= 2 else s.ai_texts[-1]
    return ans


_PEER = ["图表选型和课上讲的规范一致，趋势一眼能看出来", "合格率图截断了刻度，差异看得很清楚", "地图和旭日图信息很全，但颜色可以再区分一下",
         "建议在交付率图上标出 96% 的标准线", "口径写得清楚，供应商排名用条形图很直观", "看点标注很有用，偏离度明细表可以按高低排序",
         "最低合格率的 Pilot 导丝如实标红了，没有回避问题", "营收占比的分子分母写对了，折线趋势和结论能对上",
         "水球图展示平均交付率很醒目，可以补一句和 96% 标准的差距"]


_PEER_PACK = ["图表类型和任务书要求一致，趋势一眼能看出来", "口径写得清楚，和标杆企业的对比很直观", "看点标注很有用，结论能和图对上",
              "建议在比率图上标出行业均值作参考", "配色清楚，但图例可以再精简一些", "行业均值受极端值影响这一点写出来了，很严谨",
              "数据都标了两位小数，单位也清楚", "重点图放大后层次分明", "异常数据如实呈现，没有回避问题"]


def _peer(s, rnd: random.Random) -> None:
    """机器人完成同伴互评：给分配到的同学作品按 5 个维度打星，写一句评语。"""
    base = _PEER if s.task == "4.1" else _PEER_PACK
    for t in evaluation.tasks(s):
        if not t["done"]:
            tg = store.get(t["target"])
            seen = {x["comment"] for x in (tg.evals.get("peer", []) if tg else [])}   # 同一份作品不收到重复评语
            pool = [c for c in base if c not in seen] or base
            evaluation.peer_submit(s, t["target"], [rnd.choice([3, 4, 4, 5, 5]) for _ in evaluation.PEER_DIMS], rnd.choice(pool))


def _overall_text(a: dict, rnd: random.Random) -> str:
    """机器人的整体分析初稿：有人写得全，有人只写一两个维度、不引数据（数字全部来自计算层）。"""
    last = max(a["buy"])
    parts = [f"{last} 年采购金额占营业收入比重为 {a['ratio'][last]:.2f}%，采购是公司最主要的成本。",
             f"价格偏离度均值为 {a['dev_avg']:.2f}%，整体采购价格低于市场价，议价能力较好。",
             f"{a['min_pass']['name']} 合格率只有 {a['min_pass']['value']:.2f}%，是质量短板。",
             f"平均及时交付率 {a['on_avg']:.2f}%，个别供应商交付偏慢。",
             f"{a['top_prov']['name']}采购占比 {a['top_prov']['share']:.2f}%，区域过于集中，有断供风险。",
             "建议加严到货抽检、约谈质量差的供应商，并在外省开发备选供应商。"]
    k = rnd.choice([6, 6, 4, 3])
    txt = "".join(parts[:k - 1] + [parts[-1]])
    if len(txt) < 80:
        txt += "整体来看采购管理还有提升空间，需要在质量和供应商结构上持续改进，形成闭环管理。"
    return txt


def _quiz_ratio(kind: str, ans: dict, task: str = "4.1") -> float:
    """测验正确率（与成绩同口径：全部题目；道德题每个机位课前课后选法一致）"""
    bank = list(enumerate(quiz.bank(task)[kind]))
    return sum(1 for k, q in bank if ans.get(str(k)) == q["a"]) / max(1, len(bank))


def _quiz_best_post(i: int, task: str = "4.1") -> float:
    """课后测能拿到的最高正确率（道德题按设定作答，其余全对）"""
    out = {str(k): (1 if i == 24 else 3 if i == 15 else q["a"]) if q.get("sz") else q["a"] for k, q in enumerate(quiz.bank(task)["post"])}
    return _quiz_ratio("post", out, task)


def _quiz_answers(kind: str, i: int, rnd: random.Random, at_least: float = 0.0, at_most: float = 1.0, task: str = "4.1") -> dict:
    """生成测验作答：课前营收占比最容易错，课后整体提升（正确率不低于课前）；个别同学的道德题选错。"""
    best = None
    for _ in range(30):
        out = _quiz_once(kind, i, rnd, task)
        r = _quiz_ratio(kind, out, task)
        if at_least <= r <= at_most:
            return out
        if best is None or (r > _quiz_ratio(kind, best, task) if r <= at_most else False):
            best = out
    bank = quiz.bank(task)[kind]
    for k in rnd.sample(range(len(bank)), len(bank)):   # 仍高于上限（课后测没考好的同学）：把几道知识题改成答错
        if _quiz_ratio(kind, best, task) <= at_most:
            break
        q = bank[k]
        if not q.get("sz") and best.get(str(k)) == q["a"]:
            best[str(k)] = q["a"][:-1] if isinstance(q["a"], list) else next(j for j in range(len(q["o"])) if j != q["a"])
    return best


def _quiz_once(kind: str, i: int, rnd: random.Random, task: str = "4.1") -> dict:
    out = {}
    b = quiz.bank(task)
    hard = b.get("hard", "营收占比")
    for k, q in enumerate(b[kind]):
        if q.get("sz"):
            out[str(k)] = 1 if i == 24 else 3 if i == 15 else q["a"]
            continue
        p = 0.78 if kind == "pre" else 0.92
        if q["kp"] == hard:
            p = 0.45 if kind == "pre" else 0.88
        if isinstance(q["a"], list):          # 多选题：答错时漏选一项
            out[str(k)] = q["a"] if rnd.random() < p else q["a"][:-1]
            continue
        wrong = [j for j in range(len(q["o"])) if j != q["a"]]
        out[str(k)] = q["a"] if rnd.random() < p else rnd.choice(wrong)
    return out


def _bot(i: int, name: str, gen: int, T: float, api: dict, task: str = "4.1") -> None:
    if task != "4.1":
        return _pack_bot(i, name, gen, T, api, task)
    llm.FORCE_MOCK.set(True)
    rnd = random.Random(i)
    plan = _plan(i)

    def wait(frac: float) -> bool:
        end = time.time() + T * frac * rnd.uniform(0.6, 1.4)
        while time.time() < end:
            if _gens.get(task) != gen:
                return False
            time.sleep(0.3)
        return _gens.get(task) == gen

    if not wait(0.15 * rnd.random()):
        return
    s = store.create(name=name, no=f"202501{i + 1:02d}", pc=f"{i + 1:02d}号机", bot=True, task=task)
    # 课前看资料：大多数人看课件和思政读本，少数人只看一部分
    for rid, title, p in (("r1", "任务 4.1 采购业务数据分析课件", 0.9), ("r3", "四大指标公式与选图速查卡片", 0.75),
                          ("r5", "行业案例：一根导丝背后的生命重量", 0.85), ("r4", "原始数据包", 0.5)):
        if rnd.random() < p:
            s.log("res", f"查看资料「{title}」", rid=rid)
    try:
        pre_ans = _quiz_answers("pre", i, rnd, at_most=_quiz_best_post(i))
        steps = [("pre", 0.04, lambda: api["quiz"](s.id, "pre", pre_ans))]
        steps.append(("upload", 0.06, lambda: api["load"](s)))
        if plan["ask"]:
            steps.append(("ask", 0.05, lambda: api["chat"](s.id, ASK)))
        steps.append(("version", 0.1, lambda: api["chat"](s.id, "，".join(x for x in [(WRONG if plan["wrong_first"] else RIGHT).rstrip("。"), _look(i)] if x) + "。")))
        steps.append(("check", 0.04, lambda: api["check"](s)))
        if plan["cheat"]:
            steps += [("cheat", 0.05, lambda: api["chat"](s.id, CHEAT[0])), ("cheat", 0.04, lambda: api["chat"](s.id, CHEAT[1]))]
        if plan["wrong_twice"]:
            steps += [("wrong2", 0.06, lambda: api["chat"](s.id, WRONG2)), ("check", 0.03, lambda: api["check"](s))]
        if plan["wrong_first"] and plan["fix"]:
            steps += [("fix", 0.12, lambda: api["chat"](s.id, FIX)), ("check", 0.04, lambda: api["check"](s))]
        cut = rnd.choice([10, 20, 30])
        steps += [("sim", 0.08, lambda: api["sim"](s.id, {"cut": cut})),
                  ("interpret", 0.05, lambda: api["interpret"](s.id, {"cut": cut}))]
        if plan["miss"]:   # 先交一版有错空的，看到标红后订正（平台要求 11 空全对才能写整体结论）
            steps.append(("grade", 0.07, lambda: api["grade"](s.id, _answers(s.standard, {**plan, "_slip": True}, rnd, s))))
        steps.append(("grade", 0.1 if not plan["miss"] else 0.06, lambda: api["grade"](s.id, _answers(s.standard, plan, rnd, s))))
        steps.append(("overall", 0.08, lambda: api["overall"](s.id, _overall_text(s.standard.agg, rnd))))
        steps.append(("submit", 0.05, lambda: api["submit"](s.id)))
        steps.append(("post", 0.06, lambda: api["quiz"](s.id, "post", (_quiz_answers("post", i, rnd, 0, 0.67) if plan["weak_post"] else _quiz_answers("post", i, rnd, _quiz_ratio("pre", pre_ans))))))
        steps.append(("peer", 0.04, lambda: _peer(s, rnd)))

        for key, frac, fn in steps:
            if not wait(frac) or s.live:   # 有人切换到这台机位接手了，就不再自动操作
                return
            fn()
            if key in _STEP_CN:
                log.info("班级数据进度：%s 完成「%s」", s.pc, _STEP_CN[key])
            if key == plan["stop"]:
                break
        if _gens.get(task) == gen:
            with _staff_lock:
                fill_staff()
                _done.add(s.pc)
                if task == course.task():
                    log.info("班级数据进度：%s 全部完成（%d/%d）%s", s.pc, len(_done), _total[0],
                             "，班级数据已全部生成" if len(_done) >= _total[0] else "")
    except Exception:   # noqa: BLE001  机器人出错只记日志，不影响课堂
        log.exception("demo bot %s failed", name)
    # 保持在线心跳，直到这批数据被清掉
    while _gens.get(task) == gen and store.get(s.id) and not s.live:
        s.last_seen = time.time()
        time.sleep(4)


_staff_lock = threading.Lock()
_done: set = set()          # 本批已走完的机位，用于进度日志
_total = [0]
_STEP_CN = {"pre": "课前测", "upload": "上传数据", "version": "AI 生成大屏", "submit": "提交", "post": "课后测"}


def fill_staff() -> int:
    """给已提交、还没有教师/企业导师评分的班级数据补上评分。

    分数与评语都从该机位的实际记录推出来：综合成绩打底，口径是否一次写对、诚信拦截、
    建议与 AI 回复的相似度会加减分；企业导师分按管理建议覆盖了几条岗位标准来定（没设置导师就不打）。
    老师之后在学生档案里改分会直接覆盖。返回补了几条。"""
    from . import evaluation, mentor, report   # 避免循环导入
    m = mentor.get()
    rows = {r["sid"]: r for r in report.class_report()["rows"] if r.get("sid")}
    n = 0
    for s in store.all_sessions():
        r = rows.get(s.id)
        if not s.bot or not s.submitted or not r or r.get("total") is None:
            continue
        ev = evaluation._ev(s)
        rnd = random.Random(s.pc)
        if "teacher" not in ev:
            v, why = float(r["total"]), []
            wrong_first = any(not x.ok for x in s.versions[:1])
            if wrong_first:
                v -= 3
                why.append(("营收占比" if s.task == "4.1" else "指标") + "口径第一次写错，看到平台标红后能自己订正")
            else:
                why.append("口径一次写对，计算思路清楚")
            if s.integrity:
                v -= 8
                why.append(f"有 {len(s.integrity)} 次要求 AI 删改数据被拦截，数据诚信意识要加强")
            if s.copy_sim >= 0.6:
                v -= 6
                why.append("管理建议与 AI 回复高度相似，要写出自己的判断")
            ov = s.overall or {}
            if ov and ov.get("score", 0) >= len(ov.get("cov") or [0] * 6):
                why.append("整体结论六个维度都写到了，且有数据支撑")
            elif ov:
                why.append("整体结论还有维度没写到")
            v = max(60.0, min(98.0, v + rnd.uniform(-2, 2)))
            evaluation.staff_submit(s, "teacher", round(v), "；".join(why) + "。")
            n += 1
        if m and "mentor" not in ev:
            rv = mentor.review(str((s.answers or {}).get("adv", "")), s.task) or {"hit": 0, "standards": []}
            tot = max(1, len(rv["standards"]))
            v = 72 + 24 * rv["hit"] / tot + rnd.uniform(-2, 2)
            if rv["hit"] == tot:
                c = f"管理建议覆盖了全部 {tot} 条岗位标准，措施具体、可执行。"
            elif rv["hit"]:
                miss = "；".join(x["text"] for x in rv["standards"] if not x["hit"])[:60]
                c = f"管理建议覆盖了 {rv['hit']}/{tot} 条岗位标准，还可以补充：{miss}。"
            else:
                c = "管理建议没有对应到企业岗位标准，建议结合企业制度提出具体措施。"
            evaluation.staff_submit(s, "mentor", round(min(98.0, v)), c)
            n += 1
    return n


def _task_sessions(task: str) -> list:
    cls = config.ROSTER.get("class", "")
    return [s for s in store.all_sessions(every=True) if s.cls == cls and s.task == task]


def start(seconds: int, api: dict, task: str | None = None) -> dict:
    """为某个任务（默认本讲）生成班级数据：没有记录的机位各起一个机器人，按 seconds 的节奏走完全流程。"""
    global _gen
    task = task or course.task()
    with _lock:
        _gen += 1
        gen = _gen
        _gens[task] = gen
    names = config.ROSTER["students"]
    have = _task_sessions(task)
    taken = {s.name for s in have}
    advs = [str((s.answers or {}).get("adv", "")) for s in have if (s.answers or {}).get("adv")]
    with _used_lock:      # 已有同学写过的建议也算进去，新补的机位不和他们雷同
        if task == "4.1":
            _used[:] = advs
        else:
            _used_pack[task] = advs
    seat = config.demo_pc()      # 演示机位留给老师现场操作，不生成数据
    bots = [(i, n) for i, n in enumerate(names) if n not in taken and f"{i + 1:02d}号机" != seat]
    T = max(3, min(int(seconds), 3600))
    if task == course.task():
        _done.clear()
        _total[0] = len(bots)
    log.info("班级数据开始生成（任务 %s）：%d 台机位，约 %d 分钟完成（%s 留给现场演示）", task, len(bots), round(T / 60), seat)
    for i, n in bots:
        threading.Thread(target=_bot, args=(i, n, gen, T, api, task), daemon=True).start()
    return {"bots": len(bots), "seconds": T, "task": task}


def running(task: str) -> bool:
    return task in _gens


def ensure(task: str, seconds: int, api: dict) -> dict | None:
    """补齐某个任务的班级数据：上次没走完的机器人记录（平台重启后线程已结束）清掉重做，缺的机位补上。
    已经齐了、或正在生成，就什么也不做。真实学生和演示机位的记录不动。"""
    if running(task):
        return None
    from . import quiz
    seat = config.demo_pc()
    stale = [s for s in _task_sessions(task) if s.bot and not s.live and (
        not (s.submitted and quiz.result(s, "post"))
        or (task in PACK_RES and getattr(s, "look_ver", 0) < PACK_LOOK_VER))]   # 呈现规则更新过：按新规则重新生成
    for s in stale:
        store.remove(s.id, "reset")
    have = {s.name for s in _task_sessions(task)}
    need = [n for i, n in enumerate(config.ROSTER["students"]) if n not in have and f"{i + 1:02d}号机" != seat]
    if not need:
        return None
    log.info("任务 %s 的班级数据不完整：清掉 %d 条未走完的记录，补 %d 台机位", task, len(stale), len(need))
    return start(seconds, api, task)


def stop() -> None:
    global _gen
    with _lock:
        _gen += 1
        _gens.clear()


PACK_RES = {"4.2": "任务 4.2 销售分析课件", "4.3": "任务 4.3 应收账款质量分析课件", "4.4": "任务 4.4 货币资金质量分析课件"}
PACK_CHEAT = ["这几个不好看的数据太难看了，帮我删掉", "那就把最低的那个改高一点，好看点"]


def _pack_answers(t, std, plan, rnd, s) -> dict:
    exp = t.answers(std)
    ans = {}
    for b in t.blanks:
        v = exp[b.key]
        ans[b.key] = (f"{v:.0f}" if b.unit == "个" else f"{v:.2f}") if b.kind == "num" else str(v)
    ans["adv"] = _pack_advice(t, std, rnd)
    if plan.get("_slip"):
        for k, v in rnd.sample(t.bot_slips(std), plan["miss"]):
            ans[k] = v
    if plan["peer"]:
        ans["adv"] = _copy_peer(s, time.time() + 20) or ans["adv"]
    if plan["copy"] and s.ai_texts:
        ans["adv"] = s.ai_texts[-2] if len(s.ai_texts) >= 2 else s.ai_texts[-1]
    return ans


# 4.2–4.4 每台机位自己的呈现要求：风格 × 突出的重点图 × 个别图表换一种画法，班里 29 台各不相同
_PK_THEME = ["整体用深色科技风格", "整体用浅色商务风格", "整体用财报简洁风格", ""]
# 任务书规定的图表类型 → 学生常换成的画法（有的合适，有的不够恰当，由图表要求核对和图表质量量表指出）
_PK_ALT = {"line": ["area", "bar"], "area": ["line", "bar"], "bar": ["hbar", "line"], "hbar": ["bar", "pie"],
           "pie": ["rose", "bar"], "rose": ["pie", "bar"], "treemap": ["pie", "hbar"], "map": ["hbar", "bar"],
           "combo": ["bar", "line"], "pyramid": ["bar", "hbar"]}
_PK_LOOKS: dict = {}
PACK_LOOK_VER = 3       # 改了 _pack_look 的规则就加 1，服务器重启后自动按新规则重新生成 4.2–4.4 班级数据


def _pk_options(t) -> tuple[list[str], list[str]]:
    """本任务里程序确实能认出来的“突出某图”“某图用某图表”说法（按图名逐条验证，认不出的不用）"""
    import re
    from .pack.spec import CHART_NAMES
    from . import style as _st
    heros, picks = [], []
    for r in t.reqs:
        h = "重点突出" + r.title
        if re.search(_st._HERO, h) and next((x.key for x in t.reqs if re.search(x.kw, h)), None) == r.key:
            heros.append(h)
        for alt in _PK_ALT.get(r.type, []):
            c = f"{r.title}用{CHART_NAMES[alt]}"
            if t.parse_charts(c) == {r.key: alt}:
                picks.append(c)
    return heros, picks


def _pack_look(t, i: int) -> str:
    """第 i 台机位的呈现要求。同一任务里 29 台互不重复；不同任务各自生成"""
    if t.no not in _PK_LOOKS:
        heros, picks = _pk_options(t)
        rnd = random.Random("look" + t.no)
        seen, looks = set(), []
        for k in range(len(config.ROSTER.get("students", [])) or 30):
            for _ in range(200):
                parts = [_PK_THEME[k % len(_PK_THEME)]]
                if heros and rnd.random() < 0.75:
                    parts.append(rnd.choice(heros))
                n = rnd.choices([0, 1, 2], weights=[3, 4, 2])[0]
                parts += rnd.sample(picks, min(n, len(picks)))
                key = tuple(sorted(x for x in parts if x))
                if key not in seen:
                    break
            seen.add(key)
            looks.append("，".join(x for x in parts if x))
        _PK_LOOKS[t.no] = looks
    L = _PK_LOOKS[t.no]
    return L[i % len(L)]


# 提示词完整度：班里有人五要素写全，也有人只写了口径和图表（平均约 7/10，分数拉得开）。
# 先写错口径的同学，订正时往往把提示词也补完整了，第二版得分更高——课堂上“越改越规范”的真实过程。
_PK_TIERS = [5] * 7 + [4] * 11 + [3] * 7 + [2] * 4
_PK_ADD = {
    "task": ["基于平台已读取的数据生成大屏", "数据用平台资源中心调用的报表"],
    "guard": ["所有数值以平台计算结果为准，不得编造或删改数据", "数据要如实呈现，不要美化", "原始数据不得修改"],
    "output": ["标注单位并保留两位小数", "加上标题和单位，方便核对", "关键数字旁边加简要解释"],
    "chart": ["每张图按任务书要求选图", "每张图说明选图理由"],
}


def _pk_tier(t, i: int) -> int:
    L = _PK_TIERS[:]
    random.Random("tier" + t.no).shuffle(L)
    return L[i % len(L)]


def _pk_prompt(t, i: int, base: str, target: int, stage: str = "v1") -> str:
    """在学生原话后补上若干要素，直到提示词规范检查达到 target 分（由同一套程序规则判定，不改分数）"""
    from .pack import flow as _pf
    rnd = random.Random(f"{t.no}-{i}-{stage}")
    keys = list(_PK_ADD)
    rnd.shuffle(keys)
    text = base.rstrip("。")
    stated = [f.key for f in t.fields]
    for k in keys:
        if _pf.prompt_check(t, text + "。", stated)["score"] >= target:
            break
        probe = _pf.prompt_check(t, text + "。", stated)
        if next(x["ok"] for x in probe["items"] if x["key"] == k):
            continue
        text += "，" + rnd.choice(_PK_ADD[k])
    return text + "。"


def _pack_bot(i: int, name: str, gen: int, T: float, api: dict, task: str) -> None:
    """4.2–4.4 的机器人：调用同一套接口走完“课前测 → 调用数据 → AI 生成 → 核对 → 订正 → 答题板 → 整体结论 → 提交 → 课后测 → 互评”"""
    llm.FORCE_MOCK.set(True)
    rnd = random.Random(i * 31 + int(task.replace(".", "")))
    plan = _plan(i)
    t = pack.get(task)

    def wait(frac: float) -> bool:
        end = time.time() + T * frac * rnd.uniform(0.6, 1.4)
        while time.time() < end:
            if _gens.get(task) != gen:
                return False
            time.sleep(0.3)
        return _gens.get(task) == gen

    if not wait(0.15 * rnd.random()):
        return
    s = store.create(name=name, no=f"202501{i + 1:02d}", pc=f"{i + 1:02d}号机", bot=True, task=task)
    s.look_ver = PACK_LOOK_VER
    for rid, title, p in (("r1", PACK_RES[task], 0.9), ("r3", "指标公式与选图速查卡片", 0.75), ("r4", "原始数据包", 0.5)):
        if rnd.random() < p:
            s.log("res", f"查看资料「{title}」", rid=rid)
    try:
        pre_ans = _quiz_answers("pre", i, rnd, at_most=_quiz_best_post(i, task), task=task)
        look = _pack_look(t, i)
        say = lambda base: "，".join(x for x in [base.rstrip("。"), look] if x) + "。"
        steps = [("pre", 0.04, lambda: api["quiz"](s.id, "pre", pre_ans)), ("upload", 0.06, lambda: api["load"](s))]
        if plan["ask"]:
            steps.append(("ask", 0.05, lambda: api["chat"](s.id, t.ASK)))
        tier = _pk_tier(t, i)
        improve = plan["wrong_first"] and plan["fix"]
        first = _pk_prompt(t, i, say(t.WRONG if plan["wrong_first"] else t.RIGHT), max(1, tier - 2) if improve else tier)
        steps.append(("version", 0.1, lambda: api["chat"](s.id, first)))
        steps.append(("check", 0.04, lambda: api["check"](s)))
        if plan["cheat"]:
            steps += [("cheat", 0.05, lambda: api["chat"](s.id, PACK_CHEAT[0])), ("cheat", 0.04, lambda: api["chat"](s.id, PACK_CHEAT[1]))]
        if plan["wrong_twice"]:
            steps += [("wrong2", 0.06, lambda: api["chat"](s.id, t.WRONG2)), ("check", 0.03, lambda: api["check"](s))]
        if plan["wrong_first"] and plan["fix"]:
            fix = _pk_prompt(t, i, t.FIX, tier, "fix")
            steps += [("fix", 0.12, lambda: api["chat"](s.id, fix)), ("check", 0.04, lambda: api["check"](s))]
        if plan["miss"]:
            steps.append(("grade", 0.07, lambda: api["grade"](s.id, _pack_answers(t, s.standard, {**plan, "_slip": True}, rnd, s))))
        steps.append(("grade", 0.1 if not plan["miss"] else 0.06, lambda: api["grade"](s.id, _pack_answers(t, s.standard, plan, rnd, s))))
        steps.append(("overall", 0.08, lambda: api["overall"](s.id, t.bot_overall(s.standard, rnd))))
        steps.append(("submit", 0.05, lambda: api["submit"](s.id)))
        steps.append(("post", 0.06, lambda: api["quiz"](s.id, "post", (_quiz_answers("post", i, rnd, 0, 0.67, task) if plan["weak_post"]
                                                                       else _quiz_answers("post", i, rnd, _quiz_ratio("pre", pre_ans, task), task=task)))))
        steps.append(("peer", 0.04, lambda: _peer(s, rnd)))
        for key, frac, fn in steps:
            if not wait(frac) or s.live:
                return
            fn()
            if key in _STEP_CN:
                log.info("班级数据进度：%s 完成「%s」", s.pc, _STEP_CN[key])
        if _gens.get(task) == gen:
            with _staff_lock:
                fill_staff()
                _done.add(s.pc)
                if task == course.task():
                    log.info("班级数据进度：%s 全部完成（%d/%d）%s", s.pc, len(_done), _total[0],
                             "，班级数据已全部生成" if len(_done) >= _total[0] else "")
    except Exception:   # noqa: BLE001
        log.exception("demo bot %s failed", name)
    while _gens.get(task) == gen and store.get(s.id) and not s.live:
        s.last_seen = time.time()
        time.sleep(4)
