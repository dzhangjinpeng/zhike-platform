"""仿真推演：在计算层基础上改变参数重算。AI 只解读这里的结果。"""
from __future__ import annotations

from .compute import Metrics

BASE_PARAMS = {"price": 0.0, "rev": 0.0, "cut": 0.0, "prem": 6.0, "qual": None}
NEW_SUPPLIER_ONTIME = 93.0   # 临时转单供应商的预估及时交付率


def simulate(m: Metrics, params: dict) -> dict:
    a = m.agg
    p = {**BASE_PARAMS, **{k: v for k, v in params.items() if v is not None}}
    if p["qual"] is None:
        p["qual"] = a["min_pass"]["value"]
    last = max(a["buy"])
    k = 1 + p["price"] / 100
    c = p["cut"] / 100
    top = a["top_prov"]["name"]
    items = m.items
    top_amt = float(items.loc[items["省/自治区"] == top, "采购金额"].sum())

    base_buy = a["buy"][last]
    prem_cost = top_amt * c * (p["prem"] / 100) * k
    amt = base_buy * k + prem_cost
    rev = a["rev"][last] * (1 + p["rev"] / 100)
    dev = float(((items["采购单价"] * k - items["市场价格"]) / items["市场价格"]).mean() * 100)
    ontime = items.apply(lambda r: (1 - c) * r["ontime"] + c * NEW_SUPPLIER_ONTIME if r["省/自治区"] == top else r["ontime"],
                         axis=1).mean()
    # 集中度与大屏、答题板同一口径：分母用采购明细合计（明细合计≠全年采购额，混用会出现两个不同的占比）
    det = float(items["采购金额"].sum())
    share = top_amt * (1 - c) * k / (det * k + prem_cost) * 100
    bad = round(a["min_pass"]["qty"] * (1 - p["qual"] / 100))
    return {
        "params": p,
        "amt": round(amt, 2), "ratio": round(amt / rev * 100, 2), "dev": round(dev, 2), "on": round(float(ontime), 2),
        "share": round(share, 2), "bad": int(bad), "extra": round(amt - base_buy, 2), "prem_cost": round(prem_cost, 2),
        "saving": round(base_buy * max(0.0, -p["price"]) / 100, 2),
    }


def compare(m: Metrics, params: dict) -> dict:
    base = simulate(m, {})
    scen = simulate(m, params)
    a = m.agg
    rows = [
        {"name": f"{max(a['buy'])} 年采购金额", "base": base["amt"], "scen": scen["amt"], "unit": "万元", "better": -1},
        {"name": "采购金额占营业收入比重", "base": base["ratio"], "scen": scen["ratio"], "unit": "%", "better": -1},
        {"name": "价格偏离度均值", "base": base["dev"], "scen": scen["dev"], "unit": "%", "better": -1},
        {"name": "平均及时交付率", "base": base["on"], "scen": scen["on"], "unit": "%", "better": 1},
        {"name": "第一大省份采购集中度", "base": base["share"], "scen": scen["share"], "unit": "%", "better": -1},
        {"name": f"{a['min_pass']['name']} 不合格件数", "base": base["bad"], "scen": scen["bad"], "unit": "支", "better": -1},
    ]
    return {"base": base, "scen": scen, "rows": rows,
            "ratio_series": [a["ratio"][y] for y in sorted(a["ratio"])] + [scen["ratio"]],
            "ratio_labels": [f"{y}年" for y in sorted(a["ratio"])] + [f"{max(a['ratio'])} 推演"]}


def risks(m: Metrics, cmp: dict) -> list[str]:
    """程序生成的风险点：只指出位置和程度，不给结论。"""
    b, s, p = cmp["base"], cmp["scen"], cmp["scen"]["params"]
    out = []
    if s["ratio"] - b["ratio"] > 0.3:
        out.append(f"成本风险：采购金额占营收比重升至 {s['ratio']:.2f}%（+{s['ratio'] - b['ratio']:.2f} 个百分点），利润空间被压缩。")
    if p["price"] < 0:
        out.append(f"“唯低价”风险：单价下调可节约 {s['saving']:,.2f} 万元，但要警惕供应商以降低质量换取低价。")
    if p["cut"] > 0:
        out.append(f"断供风险：第一大省份断供 {p['cut']:.0f}% 后，平均及时交付率降至 {s['on']:.2f}%，转单溢价新增成本 {s['prem_cost']:,.2f} 万元。")
    if s["bad"] > b["bad"]:
        out.append(f"质量风险：{m.agg['min_pass']['name']}不合格件数从 {b['bad']} 支增至 {s['bad']} 支，每一支都可能用在患者身上，必须如实披露。")
    if p["rev"] < 0:
        out.append(f"营收风险：营收下滑 {abs(p['rev']):.0f}% 时，采购成本占比被动抬升，需同步压降采购成本。")
    if not out:
        out.append("当前参数与实际数据一致。请调整参数或选择一个情景后再解读。")
    return out
