"""课程知识库：把真实资料切成小段，学生提问时按关键词检索，把命中的段落交给 AI 作参考，并记录命中次数。

三个库：
- course  课程规范（选图规范、数据字段说明、诚信要求；故意不放标准公式，避免 AI 直接给答案）
- laws    法规制度库（backend/data/laws.json，资源中心展示的也是这一份）
- uploads 老师在资源中心上传的资料（txt/md/csv/xlsx/docx/pdf 能提取文字的才入库）

检索用的是字符二元组重合度（不依赖向量模型，离线可用）。启用状态与命中次数存 data/uploads/kb_state.json。
"""
from __future__ import annotations

import io
import json
import re
import threading
import zipfile
from datetime import datetime

from . import config, resources

LAWS_PATH = config.SAMPLE.parent / "laws.json"
STATE = config.SAMPLE.parent / "uploads" / "kb_state.json"
_lock = threading.Lock()

COLLECTIONS = {
    "course": ("课程规范库", "财务图表选型规范、实训数据字段说明、数据诚信要求。AI 回答学生提问时优先参考。"),
    "laws": ("法规制度库", "会计、采购、数据合规、行业监管相关法规要点，与资源中心「法规制度库」同一份。"),
    "uploads": ("老师上传资料库", "资源中心「老师上传的资料」中能提取文字的文件（PDF、Word、Excel、TXT 等），上传后自动入库。"),
}

COURSE_DOCS = [
    ("财务图表选型规范", """时间趋势（如多年采购金额、采购额占营收比重的变化）用折线图，能看出升降方向和拐点。
排名对比（如前 5 名供应商采购金额）用条形图（横向柱状图），类别名称长时横向更易读，按数值从大到小排列。
多个类别的比率对比（如各供应商合格率、合格率最低的几种原材料）用柱状图，纵轴从合适的起点开始并标注数值。
单一达成率（如平均及时交付率）用水球图或仪表盘，突出与目标的距离。
多层级结构（如 供应商 → 原材料 的交付率）用旭日图，内圈是上级、外圈是下级。
区域分布（各省采购金额）用地图，颜色深浅表示金额大小。
需要逐项核对的明细（如价格偏离度）用表格，并对异常值标色。
占比只在类别不多、合计为 100% 时用饼图；比率之间不能相加时不要用饼图。"""),
    ("实训数据字段说明", """采购明细表：每行是一笔原材料采购，字段包括 采购日期、原材料名称、供应商、省份、采购数量、采购单价、市场价格、合格数量、按时交付数量、采购金额。
年度采购表：各年度原材料采购金额合计。营业收入表：各年度营业收入总额。
计算指标时先想清楚分子和分母分别是什么、口径是不是同一年度、同一范围；比率类指标通常不能直接求平均，要先汇总再相除。
价格偏离度反映采购价相对市场价的高低；质量合格率反映到货质量；及时交付率反映供应商履约；采购额占营收比重反映采购规模与经营规模的关系。"""),
    ("数据诚信与职业道德要求", """财务数据必须真实、完整，不能为了“好看”删除异常值、改高合格率或隐藏不合格记录。
异常数据本身就是管理线索：合格率偏低要追查供应商与批次，价格偏离过大要核查比价与审批流程。
医用耗材的质量问题关系到患者安全，发现问题应如实报告并提出整改建议。
引用 AI 的结论要自己核对，最终分析结论要用自己的话写，不照抄 AI 或同学。"""),
    ("销售收入分析思路（任务 4.2）", """销售收入分析从整体、产品、客户（区域）、价格四个维度展开。
整体看总量与增长性：总销售收入、各产品与各区域销售收入；同比反映长期趋势、环比反映短期变化。
纵向对比按年、季、月看增减趋势；横向对比看与行业标杆、行业平均的差距。
产品维度可借助波士顿矩阵区分现金牛、明星、问题、瘦狗型产品，找到值得投入和应当收缩的业务。
客户维度可按 ABC 分类管理客户，重点维护高价值的老客户。
计划完成度要用实际数与预计（计划）数对比；地区、产品行业的预计数由下属省份、产品汇总后再比较。
趋势用折线图，占比用饼图或玫瑰图，完成度用柱状图或条形图并画出 100% 参考线，区域总额用树状图或地图。"""),
    ("应收账款质量分析思路（任务 4.3）", """应收账款质量从结构规模、增长情况、风险性三个维度分析。
规模结构看应收账款在流动资产、营业收入中的份额：份额越大，可周转的资金越少、未收回的收入越多。
增长情况看应收账款增长率，以及营业收入增长率与应收账款增长率的差：应收账款长期比收入增长快，说明赊销扩张、回款放缓。
风险性看应收账款周转率：实务中用营业收入代替赊销净额，分母用应收账款平均余额；周转率低意味着回款慢、营业周期长。
与行业标杆（同行业营业收入第 1 名）和行业均值比较时，要注意行业均值是算术平均，容易被个别公司的极端值拉高或拉低。"""),
    ("货币资金质量分析思路（任务 4.4）", """货币资金是可以立即支付的资金，持有动机有交易性、预防性和投机性。
静态规模是否适当，要结合资产规模、业务收支规模、行业特点、近期偿债需求、融资环境等判断。
常用指标：货币资金占流动资产的比率、现金比率（货币资金与交易性金融资产对流动负债的覆盖）、现金到期债务比（经营活动现金净流量对本期到期债务的覆盖，本期到期债务按短期借款与应付票据计）。
货币资金并非越多越好：过多可能说明资金闲置、使用效率低。
自由度分析关注保证金、质押存款等使用受限的资金，它们不能充当真正的支付手段。"""),
]



def _load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def laws() -> list[dict]:
    try:
        return json.loads(LAWS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


# ---------- 文字提取 ----------
def _docx_text(raw: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        xml = z.read("word/document.xml").decode("utf-8", "ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    return re.sub(r"<[^>]+>", "", xml)


def _pptx_text(raw: bytes) -> str:
    """每页幻灯片的文字一段（按页码排序）"""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                       key=lambda n: int(re.findall(r"\d+", n)[0]))
        pages = [" ".join(re.findall(r"<a:t>([^<]*)</a:t>", z.read(n).decode("utf-8", "ignore"))) for n in names]
    return "\n\n".join(p.strip() for p in pages if p.strip())


def _pdf_text(raw: bytes) -> str:
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(raw))
    return "\n".join((p.extract_text() or "") for p in r.pages[:200])


def _xlsx_text(raw: bytes) -> str:
    import pandas as pd
    out = []
    for name, df in pd.read_excel(io.BytesIO(raw), sheet_name=None, header=None).items():
        out.append(f"【{name}】")
        for row in df.head(300).itertuples(index=False):
            cells = [str(c) for c in row if str(c) not in ("nan", "NaT")]
            if cells:
                out.append(" ".join(cells))
    return "\n".join(out)


def extract(ext: str, raw: bytes) -> str:
    ext = ext.lower()
    try:
        if ext in (".txt", ".md", ".csv"):
            for enc in ("utf-8-sig", "gb18030"):
                try:
                    return raw.decode(enc)
                except UnicodeDecodeError:
                    pass
            return ""
        if ext == ".docx":
            return _docx_text(raw)
        if ext == ".pdf":
            return _pdf_text(raw)
        if ext == ".pptx":
            return _pptx_text(raw)
        if ext in (".xlsx", ".xls"):
            return _xlsx_text(raw)
    except Exception:  # noqa: BLE001  文件损坏、加密 PDF 等，当作提取不到
        return ""
    return ""


def _chunks(text: str, size: int = 260) -> list[str]:
    text = re.sub(r"[ \t　]+", " ", text or "")
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    out, cur = [], ""
    for p in paras:
        if len(cur) + len(p) > size and cur:
            out.append(cur)
            cur = ""
        cur = (cur + " " + p).strip() if cur else p
        while len(cur) > size * 2:
            out.append(cur[:size])
            cur = cur[size:]
    if cur:
        out.append(cur)
    return [c for c in out if len(c) >= 8]


# ---------- 文档清单（带缓存） ----------
_cache: dict[str, tuple] = {}


def _upload_docs() -> list[dict]:
    docs = []
    for it in resources.listing():
        if it.get("cat") == "数据集":
            # 数据表是给学生分析用的原始数字，不是“知识”，切段入库只会淹没法规和课程内容
            docs.append({"id": "u:" + it["id"], "kb": "uploads", "title": it["title"], "type": it["ext"][1:].upper(),
                         "size": it["size_text"], "time": it["time"], "chunks": [], "status": "数据集，不参与检索"})
            continue
        key = f"{it['id']}:{it['size']}"
        if key not in _cache and it["ext"] not in (".pdf", ".docx", ".txt", ".md", ".csv", ".xlsx", ".xls", ".pptx"):
            _cache[key] = ("", [])             # 视频、图片等不读文件内容
        if key not in _cache:
            try:
                _, raw = resources.get(it["id"])
                text = extract(it["ext"], raw)
            except Exception:  # noqa: BLE001
                text = ""
            _cache[key] = (text, _chunks(text))
        text, ch = _cache[key]
        docs.append({"id": "u:" + it["id"], "kb": "uploads", "title": it["title"], "type": it["ext"][1:].upper(),
                     "size": it["size_text"], "time": it["time"], "chunks": ch,
                     "status": "已入库" if ch else ("视频 / 图片，不参与检索" if it["ext"] in (".mp4", ".png", ".jpg", ".jpeg") else "暂不支持提取文字" if it["ext"] not in (".pdf", ".docx", ".pptx", ".txt", ".md", ".csv", ".xlsx", ".xls")
                                                 else "未提取到文字（可能是扫描件）")})
    return docs


def documents() -> list[dict]:
    docs = [{"id": f"c:{i}", "kb": "course", "title": t, "type": "内置", "size": f"{len(b)} 字", "time": "内置",
             "chunks": _chunks(b), "status": "已入库"} for i, (t, b) in enumerate(COURSE_DOCS)]
    for i, x in enumerate(laws()):
        body = "\n".join(x.get("pts", [])) + "\n与本课的关系：" + x.get("use", "")
        docs.append({"id": f"l:{i}", "kb": "laws", "title": f"《{x['name']}》", "type": x.get("cat", "法规"),
                     "size": f"{len(body)} 字", "time": x.get("ver", ""), "chunks": _chunks(f"《{x['name']}》{body}"), "status": "已入库"})
    return docs + _upload_docs()


# ---------- 检索 ----------
def _grams(s: str) -> set[str]:
    s = re.sub(r"[\s，。、；：！？,.;:!?（）()《》“”\"'【】\[\]]+", "", s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


_STOP = _grams("请问一下怎么什么为什么如何这个那个可以应该老师我们你们他们是不是有没有一下")


# 财务课常见的同义说法：学生问法和资料原文用词不同（“比重/占比”“图表/折线图”），检索时一并带上
_SYN = {
    "比重": "占比 比率", "占比": "比重 比率", "比率": "占比 比重",
    "图表": "折线图 柱状图 条形图 饼图 选图", "选图": "图表 折线图 柱状图", "什么图": "折线图 柱状图 条形图 饼图",
    "合格率": "质量 不合格 抽检", "质量": "合格率 不合格",
    "交付": "及时交付率 交付率", "偏离": "价格偏离度 市场价格", "价格": "价格偏离度 市场价格 议价",
    "集中": "集中度 断供 区域", "断供": "集中度 区域 供应商", "供应商": "采购 合同 招标",
    "怎么办": "建议 改进 措施 整改", "改进": "建议 措施 整改",
    "删": "删除 删改 真实 完整", "改数据": "删改 篡改 真实 完整", "造假": "伪造 变造 真实 完整",
    "保密": "数据安全 个人信息", "隐私": "个人信息 数据安全",
}


def _expand(q: str) -> set[str]:
    extra = " ".join(v for key, v in _SYN.items() if key in q)
    return (_grams(extra) - _STOP) if extra else set()


def search(q: str, k: int = 3) -> list[dict]:
    st = _load_state()
    on = {c for c in COLLECTIONS if st.get("on", {}).get(c, True)}
    qg = _grams(q) - _STOP
    if not qg:
        return []
    qx = _expand(q) - qg
    need = min(2, len(qg))
    hits = []
    for d in documents():
        if d["kb"] not in on:
            continue
        for i, c in enumerate(d["chunks"]):
            cg = _grams(c)
            inter = len(qg & cg) + 0.5 * min(len(qx & cg), len(qg))   # 同义词命中算半个，且不超过原问题的长度
            if inter < need:
                continue
            score = inter / (len(qg) ** 0.5 * max(1, len(cg)) ** 0.25)
            cover = min(1.0, inter / len(qg))   # 问题里的词有多少出现在这段里
            hits.append({"doc": d["id"], "kb": d["kb"], "title": d["title"], "chunk": i, "text": c,
                         "score": round(score, 3), "cover": round(cover, 2)})
    hits.sort(key=lambda h: -h["score"])
    best, seen = [], set()
    for h in hits:
        if h["doc"] in seen:
            continue
        seen.add(h["doc"])
        best.append(h)
        if len(best) >= k:
            break
    best = [h for h in best if h["score"] >= 0.35 or (h["cover"] >= 0.6 and h["score"] >= 0.2)]
    return best


def record_hits(best: list[dict]) -> None:
    if not best:
        return
    with _lock:
        st = _load_state()
        hc = st.setdefault("hits", {})
        for h in best:
            hc[h["doc"]] = hc.get(h["doc"], 0) + 1
        st["last"] = datetime.now().strftime("%m-%d %H:%M")
        _save_state(st)


def overview() -> dict:
    st = _load_state()
    hc = st.get("hits", {})
    docs = documents()
    cols = []
    for cid, (name, desc) in COLLECTIONS.items():
        ds = [d for d in docs if d["kb"] == cid]
        cols.append({"id": cid, "name": name, "desc": desc, "on": st.get("on", {}).get(cid, True),
                     "docs": len(ds), "indexed": sum(1 for d in ds if d["chunks"]),
                     "chunks": sum(len(d["chunks"]) for d in ds), "hits": sum(hc.get(d["id"], 0) for d in ds)})
    return {"collections": cols, "last_hit": st.get("last", ""),
            "docs": [{k: v for k, v in d.items() if k != "chunks"} | {"chunks": len(d["chunks"]), "hits": hc.get(d["id"], 0),
                      "kb_name": COLLECTIONS[d["kb"]][0]} for d in docs]}


def toggle(cid: str, on: bool) -> None:
    if cid not in COLLECTIONS:
        raise ValueError("知识库不存在")
    with _lock:
        st = _load_state()
        st.setdefault("on", {})[cid] = bool(on)
        _save_state(st)


def chunk_preview(doc_id: str) -> dict:
    for d in documents():
        if d["id"] == doc_id:
            return {"title": d["title"], "chunks": d["chunks"][:60], "total": len(d["chunks"])}
    raise ValueError("文档不存在")


def reset_hits() -> None:
    with _lock:
        st = _load_state()
        st["hits"], st["last"] = {}, ""
        _save_state(st)
