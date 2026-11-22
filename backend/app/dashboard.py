"""大屏渲染：AI 选的图表类型 + 计算层的数据 → 独立 HTML（ECharts）。

数字只从 Metrics 注入，AI 文本里不放数字，保证“大屏上的每个数都来自程序”。
"""
from __future__ import annotations

import html
import json

from .compute import Metrics
from .prompts import REQS

def title(m) -> str:
    return f"{m.agg.get('company', '企业')}采购分析可视化综合大屏"
PROV_FULL = {"北京": "北京市", "上海": "上海市", "天津": "天津市", "重庆": "重庆市", "内蒙古": "内蒙古自治区",
             "广西": "广西壮族自治区", "西藏": "西藏自治区", "宁夏": "宁夏回族自治区", "新疆": "新疆维吾尔自治区"}


def _full_prov(p: str) -> str:
    if p.endswith(("省", "市", "自治区")):
        return p
    return PROV_FULL.get(p, p + "省")


def _short(name: str) -> str:
    for suf in ("医疗器械集团有限公司", "医疗器械有限公司", "医疗有限责任公司", "医疗科技有限公司", "医用耗材有限公司",
                "生物科技有限公司", "实业有限公司", "医疗有限公司", "有限公司"):
        if name.endswith(suf):
            return name[: -len(suf)]
    return name[:6]


def panels(m: Metrics) -> list[dict]:
    a = m.agg
    years = sorted(a["buy"])
    tree: dict[str, list] = {}
    for s in a["suppliers"]:
        tree.setdefault(s["prov"], []).append({"name": _short(s["name"]), "value": s["ontime"]})
    return [
        {"key": "trend_buy", "labels": [f"{y}年" for y in years], "values": [a["buy"][y] for y in years], "unit": "万元"},
        {"key": "trend_ratio", "labels": [f"{y}年" for y in years], "values": [a["ratio"][y] for y in years], "unit": "%"},
        {"key": "dev_table", "labels": [i["name"] for i in a["items"]], "values": [i["dev"] for i in a["items"]], "unit": "%",
         "columns": ["原材料", "采购单价", "市场价格", "采购数量", "偏离度"],
         "rows": [[i["name"], f"{i['p']:.2f}", f"{i['m']:.2f}", f"{i['qty']:,}", f"{i['dev']:+.2f}%"] for i in a["items"]]},
        {"key": "top5_sup", "labels": [_short(s["name"]) for s in a["top5_sup"]], "values": [s["amt"] for s in a["top5_sup"]], "unit": "万元"},
        {"key": "low_pass", "labels": [x["name"] for x in a["low_pass5"]], "values": [x["value"] for x in a["low_pass5"]], "unit": "%",
         "warn": 99.6},
        {"key": "sup_pass", "labels": [_short(s["name"]) for s in a["suppliers"]], "values": [s["pass"] for s in a["suppliers"]], "unit": "%",
         "warn": 99.6},
        {"key": "on_avg", "labels": ["平均及时交付率"], "values": [a["on_avg"]], "unit": "%", "single": True},
        {"key": "sup_ontime", "labels": [_short(s["name"]) for s in a["suppliers"]], "values": [s["ontime"] for s in a["suppliers"]],
         "unit": "%", "tree": [{"name": p, "children": c} for p, c in tree.items()]},
        {"key": "prov_amt", "labels": [_full_prov(p["name"]) for p in a["provinces"]], "values": [p["amt"] for p in a["provinces"]],
         "unit": "万元", "geo": True},
    ]


def insights(m: Metrics) -> dict:
    """每张图一句“看点”：把图里最该看的结论直接标出来（数字来自计算层）。"""
    a = m.agg
    yrs = sorted(a["buy"])
    first, last = yrs[0], yrs[-1]
    g = (a["buy"][last] - a["buy"][first]) / a["buy"][first] * 100
    r = a["ratio"][last]
    total = a["detail_amt_sum"] or 1
    mx = max(a["items"], key=lambda i: i["dev"])
    above = sum(1 for i in a["items"] if i["dev"] > 0)
    low = [x for x in a["low_pass5"] if x["value"] < 99.6]
    sup_low = [x for x in a["suppliers"] if x["pass"] < 99.6]
    slow = [x for x in a["suppliers"] if x["ontime"] < 96]
    return {
        "trend_buy": f"{last} 年较 {first} 年{'增长' if g >= 0 else '下降'} {abs(g):.2f}%",
        "trend_ratio": f"{last} 年占比 {r:.2f}%" + ("，超过 100%，口径很可能写反" if r > 100 else "，采购是最主要的成本项"),
        "dev_table": f"偏离度最高：{mx['name']} {mx['dev']:+.2f}%；{len(a['items'])} 种中 {above} 种高于市场价",
        "top5_sup": f"第一大供应商占采购总额 {a['top5_sup'][0]['amt'] / total * 100:.2f}%",
        "low_pass": f"{a['min_pass']['name']} 合格率 {a['min_pass']['value']:.2f}% 最低"
                    + (f"，{len(low)} 种低于 99.6% 预警线" if low else ""),
        "sup_pass": f"{len(sup_low)} 家供应商低于 99.6% 预警线" if sup_low else "全部供应商高于 99.6% 预警线",
        "on_avg": f"{len(slow)} 家供应商低于 96%" if slow else "全部供应商不低于 96%",
        "sup_ontime": f"最低：{_short(a['min_on_sup']['name'])} {a['min_on_sup']['value']:.2f}%",
        "prov_amt": f"{a['top_prov']['name']}占 {a['top_prov']['share']:.2f}%，采购区域集中",
    }


def kpis(m: Metrics) -> list[list[str]]:
    a = m.agg
    last = max(a["buy"])
    return [
        [f"{last} 年采购金额", f"{a['buy'][last]:,.2f}", "万元"],
        ["营收占比", f"{a['ratio'][last]:.2f}", "%"],
        ["价格偏离度均值", f"{a['dev_avg']:.2f}", "%"],
        ["最低合格率", f"{a['min_pass']['value']:.2f}", "%"],
        ["平均及时交付率", f"{a['on_avg']:.2f}", "%"],
        ["最集中省份占比", f"{a['top_prov']['share']:.2f}", "%"],
    ]


THEMES = {
    # 深色科技：大屏常见的蓝色科技风
    "dark": {"bg": "#06122B", "bgimg": "radial-gradient(1200px 600px at 50% -10%,#123A7A 0%,#06122B 60%)", "panel": "rgba(16,38,82,.72)",
             "line": "rgba(94,160,255,.28)", "ink": "#E6EEFF", "ink2": "#8FA6CC", "hi": "#38BDF8", "warn": "#F87171", "warnInk": "#FCA5A5",
             "ins": "#FDE68A", "insTag": "#FBBF24", "th": "#0E2350", "kv": "#E0F2FE", "top": "#FBBF24", "area": "rgba(56,189,248,.12)",
             "h1": "background:linear-gradient(90deg,#7DD3FC,#E0F2FE,#7DD3FC);-webkit-background-clip:text;background-clip:text;color:transparent",
             "radius": "10px", "neg": "#34D399", "pos": "#FCA5A5",
             "axis": "rgba(143,166,204,.4)", "split": "rgba(143,166,204,.12)", "tip": "rgba(8,20,46,.95)",
             "map": ["#123A7A", "#38BDF8", "#E0F2FE"], "mapArea": "#0B1E45", "mapLine": "rgba(94,160,255,.35)", "liquidBg": "rgba(14,35,80,.8)",
             "pal": ["#38BDF8", "#60A5FA", "#34D399", "#A78BFA", "#FBBF24", "#F87171", "#22D3EE", "#F472B6"]},
    # 浅色商务：白底卡片，适合投影和汇报
    "light": {"bg": "#EEF3FA", "bgimg": "linear-gradient(180deg,#FFFFFF 0%,#EEF3FA 320px)", "panel": "#FFFFFF",
              "line": "#DCE4F0", "ink": "#1E293B", "ink2": "#64748B", "hi": "#2563EB", "warn": "#DC2626", "warnInk": "#B91C1C",
              "ins": "#92400E", "insTag": "#D97706", "th": "#F1F5F9", "kv": "#0F172A", "top": "#F59E0B", "area": "rgba(37,99,235,.10)",
              "h1": "color:#1E3A8A", "radius": "12px",
              "neg": "#059669", "pos": "#DC2626", "axis": "rgba(100,116,139,.5)", "split": "rgba(100,116,139,.15)", "tip": "rgba(255,255,255,.97)",
              "map": ["#DBEAFE", "#60A5FA", "#1D4ED8"], "mapArea": "#F1F5F9", "mapLine": "#CBD5E1", "liquidBg": "#EFF6FF",
              "pal": ["#2563EB", "#0EA5E9", "#10B981", "#8B5CF6", "#F59E0B", "#EF4444", "#06B6D4", "#EC4899"]},
    # 财报简洁：年报式的藏青 + 灰，衬线标题，适合打印
    "report": {"bg": "#FAFAF7", "bgimg": "none", "panel": "#FFFFFF", "line": "#D6D3CB", "ink": "#1F1F1F", "ink2": "#6B6B6B",
               "hi": "#0F4C81", "warn": "#B91C1C", "warnInk": "#B91C1C", "ins": "#7C2D12", "insTag": "#B45309", "th": "#F5F4EF",
               "kv": "#0F4C81", "top": "#B08D57", "area": "rgba(15,76,129,.06)",
               "h1": "color:#111;font-family:'Songti SC','SimSun',serif;letter-spacing:6px",
               "radius": "2px", "neg": "#2F6B3F", "pos": "#B91C1C",
               "axis": "#9A978F", "split": "rgba(0,0,0,.07)", "tip": "rgba(255,255,255,.97)",
               "map": ["#E8EEF4", "#7A9CC0", "#0F4C81"], "mapArea": "#F2F1EC", "mapLine": "#C9C6BD", "liquidBg": "#F2F1EC",
               "pal": ["#0F4C81", "#5B7FA6", "#9DB4CC", "#B08D57", "#7A7A7A", "#B91C1C", "#3E6E8E", "#C9B48A"]},
}
THEME_NAMES = {"dark": "深色科技", "light": "浅色商务", "report": "财报简洁"}


def render(m: Metrics, charts: dict, reasons: dict, version: str, wrong_keys: list[str], style: dict | None = None) -> str:
    style = style or {}
    theme = style.get("theme") if style.get("theme") in THEMES else "dark"
    T = THEMES[theme]
    hero = style.get("hero")
    yrs = sorted(m.agg["buy"])
    titles = {k: t.replace("2022-2024", f"{yrs[0]}-{yrs[-1]}") for k, t, _ in REQS}
    spec = []
    ins = insights(m)
    for p in panels(m):
        p = {**p, "title": titles[p["key"]], "ins": ins.get(p["key"], ""), "warn": p.get("warn") or (96 if p["key"] == "sup_ontime" else None), "type": charts.get(p["key"]), "why": reasons.get(p["key"], ""),
             "bad": p["key"] in wrong_keys}
        p["hero"] = p["key"] == hero
        spec.append(p)
    spec.sort(key=lambda x: not x["hero"])          # 突出的图放在最前、占两行两列
    TJ = json.dumps(T, ensure_ascii=False)
    data = json.dumps(spec, ensure_ascii=False)
    kpi = "".join(f'<div class="k"><span>{html.escape(n)}</span><b>{html.escape(v)}<i>{u}</i></b></div>' for n, v, u in kpis(m))
    status = "程序核对发现口径异常，请回到平台核对" if wrong_keys else "数据来自平台计算层"
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title(m))} {html.escape(version)}</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/echarts/5.5.0/echarts.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/echarts-liquidfill@3.1.0/dist/echarts-liquidfill.min.js"></script>
<style>
:root{{--bg:{T["bg"]};--panel:{T["panel"]};--line:{T["line"]};--ink:{T["ink"]};--ink2:{T["ink2"]};--hi:{T["hi"]};--warn:{T["warn"]};--r:{T["radius"]}}}
*{{box-sizing:border-box}}html,body{{margin:0;background:{T["bgimg"]};background-color:var(--bg);color:var(--ink);
font-family:"PingFang SC","Microsoft YaHei",system-ui,sans-serif;min-height:100%}}
header{{text-align:center;padding:16px 12px 6px}}header h1{{margin:0;font-size:24px;letter-spacing:3px;{T["h1"]}}}
header p{{margin:6px 0 0;font-size:12px;color:var(--ink2)}}header p b{{color:{'var(--warn)' if wrong_keys else 'var(--hi)'};font-weight:600}}
main{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));grid-auto-flow:dense;gap:12px;padding:12px 16px 18px}}
.p.hero{{grid-column:span 2;grid-row:span 2;border-color:var(--hi)}}.p.hero .c{{min-height:470px}}.p.hero h3{{font-size:16px}}.p.hero .tw{{max-height:480px}}
.p.hero h3 .hb{{font-size:11px;font-weight:600;color:var(--hi);border:1px solid var(--hi);border-radius:4px;padding:0 6px;margin-left:4px}}
@media(max-width:900px){{.p.hero{{grid-column:auto;grid-row:auto}}}}
@media(max-width:900px){{main{{grid-template-columns:1fr}}}}
.p{{background:var(--panel);border:1px solid var(--line);border-radius:var(--r);padding:10px 12px 8px;display:flex;flex-direction:column;min-height:270px}}
.p.bad{{border-color:var(--warn);box-shadow:0 0 0 1px var(--warn) inset}}
.p h3{{margin:0 0 4px;font-size:13.5px;display:flex;align-items:center;gap:6px}}.p h3::before{{content:"";width:3px;height:13px;border-radius:2px;background:var(--hi)}}
.p.bad h3::after{{content:"口径异常";margin-left:auto;font-size:11px;color:#fff;background:var(--warn);border-radius:4px;padding:1px 6px}}
.c{{flex:1;min-height:200px}}.why{{font-size:11px;color:var(--ink2);line-height:1.5;margin-top:4px}}
table{{width:100%;border-collapse:collapse;font-size:12.5px}}th,td{{padding:4px 6px;border-bottom:1px solid var(--line);text-align:right}}
th:first-child,td:first-child{{text-align:left}}th{{color:var(--ink2);font-weight:500;position:sticky;top:0;background:{T["th"]}}}
.tw{{overflow:auto;max-height:210px}}.neg{{color:{T["neg"]}}}.pos{{color:{T["pos"]}}}
footer{{text-align:center;font-size:11px;color:var(--ink2);padding:0 0 14px}}
.kpi{{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:10px;padding:8px 16px 0}}
@media(max-width:900px){{.kpi{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
.k{{background:var(--panel);border:1px solid var(--line);border-radius:var(--r);padding:8px 12px}}.k span{{display:block;font-size:11.5px;color:var(--ink2)}}
.k b{{font-size:20px;font-weight:700;color:{T["kv"]};font-variant-numeric:tabular-nums}}.k i{{font-style:normal;font-size:11px;color:var(--ink2);margin-left:3px}}
.ins{{font-size:12px;color:{T["ins"]};margin:0 0 2px;line-height:1.5}}.ins::before{{content:"看点  ";color:{T["insTag"]};font-weight:700}}
.sw{{margin-top:8px;display:inline-flex;border:1px solid var(--line);border-radius:999px;overflow:hidden}}
.sw button{{all:unset;cursor:pointer;font-size:12px;padding:4px 14px;color:var(--ink2)}}.sw button.on{{background:var(--hi);color:#fff;font-weight:700}}
.note{{display:none;margin:8px 16px 0;padding:8px 12px;border-radius:8px;font-size:12.5px;line-height:1.7}}
body.plain{{background:#F2F2F2;color:#222}}body.plain header h1{{background:none;color:#222;-webkit-background-clip:initial}}
body.plain .p{{background:#fff;border-color:#D0D0D0;border-radius:0}}body.plain .p h3::before{{display:none}}body.plain .p h3{{color:#222;font-weight:400}}
body.plain .kpi,body.plain .ins,body.plain .why,body.plain .p.bad h3::after{{display:none}}body.plain .p.bad{{border-color:#D0D0D0;box-shadow:none}}
body.plain .note{{display:block;background:#FFF7E0;color:#7A5200;border:1px solid #F0D68A}}body.plain th{{background:#fff;color:#555}}body.plain td{{color:#222}}
body.plain header p,body.plain footer{{color:#666}}body.plain .sw{{border-color:#BBB}}body.plain .sw button{{color:#555}}
</style></head><body>
<header><h1>{html.escape(title(m))}</h1><p>{min(m.agg["buy"])}–{max(m.agg["buy"])} · 单位：万元 · 版本 {html.escape(version)} · <b>{status}</b></p>
<div class="sw"><button data-m="ai" class="on">AI 优化版</button><button data-m="plain">常规做法对照</button></div></header>
<div class="note">常规做法：同样的数据，用 Excel 默认柱形图逐张画出。纵轴从 0 开始、没有预警线、没有数值和结论标注，各原材料、各供应商的合格率柱子几乎一样高，低于预警线的问题藏在图里看不出来。
切回「AI 优化版」对比：截断刻度、预警线标红、关键指标置顶、每张图直接标出看点。</div>
<div class="kpi">{kpi}</div>
<main id="grid"></main>
<footer>{THEME_NAMES[theme]}风格 · 本大屏由 AI 按学生提示词选择图表与呈现方式、平台程序计算全部数值（计算层与 AI 层分离）</footer>
<script>
const SPEC={data};
const T={TJ};const C=T.pal;
const AX={{axisLine:{{lineStyle:{{color:T.axis}}}},axisLabel:{{color:T.ink2,fontSize:10.5}},splitLine:{{lineStyle:{{color:T.split}}}}}};
const TT={{trigger:"item",backgroundColor:T.tip,borderColor:T.line,textStyle:{{color:T.ink,fontSize:12}}}};
const fmt=(v,u)=>u==="%"?v.toFixed(2)+"%":v.toLocaleString("zh-CN",{{maximumFractionDigits:2}});
function yRange(p){{const mn=Math.min(...p.values),mx=Math.max(...p.values);if(p.unit==="%"&&mn>=95&&mx<=100)return{{min:Math.floor(mn*2)/2-0.5,max:100}};return{{}};}}
let PLAIN=false;
function plainOpt(p){{
  // 常规做法：Excel 默认簇状柱形图，纵轴从 0 开始，不标数值、不画预警线
  const L=p.labels,V=p.values;
  const ax={{axisLine:{{lineStyle:{{color:"#999"}}}},axisLabel:{{color:"#444",fontSize:10,interval:0,rotate:L.length>5?30:0}},splitLine:{{lineStyle:{{color:"#E5E5E5"}}}}}};
  return{{grid:{{top:16,left:56,right:12,bottom:L.length>5?58:24}},tooltip:{{trigger:"axis"}},xAxis:{{type:"category",data:L,...ax}},
    yAxis:{{type:"value",min:0,...ax,axisLabel:{{color:"#444",fontSize:10}}}},series:[{{type:"bar",data:V,itemStyle:{{color:"#4472C4"}},barMaxWidth:28}}]}};
}}
function warnLine(p){{return p.warn?{{silent:true,symbol:"none",lineStyle:{{color:T.warn,type:"dashed",width:1.5}},
  label:{{color:T.warnInk,fontSize:10,formatter:"预警线\\n"+p.warn+"%",position:"end"}},data:[{{yAxis:p.warn}}]}}:undefined;}}
function opt(p){{
  const t=p.type,L=p.labels,V=p.values;
  const lbl={{show:true,color:T.ink,fontSize:10.5,formatter:x=>fmt(x.value,p.unit)}};
  if(t==="line")return{{tooltip:{{...TT,trigger:"axis"}},grid:{{top:24,left:56,right:18,bottom:24}},xAxis:{{type:"category",data:L,...AX}},
    yAxis:{{type:"value",scale:true,...AX}},series:[{{type:"line",data:V,smooth:.3,symbolSize:8,lineStyle:{{width:3,color:p.bad?T.warn:T.hi}},
    itemStyle:{{color:p.bad?T.warn:T.hi}},areaStyle:{{color:T.area}},label:{{...lbl,position:"top"}}}}]}};
  if(t==="bar"||t==="hbar"){{const h=t==="hbar";const rot=!h&&(L.length>5||L.some(x=>String(x).length>4));
    const cat={{type:"category",data:L,inverse:h,...AX,axisLabel:{{...AX.axisLabel,interval:0,rotate:rot?30:0}}}};
    // 横向条形图每根条末尾已标数值，数值轴刻度不再显示，避免金额刻度挤在一起
    const val={{type:"value",...AX,...yRange(p),axisLabel:{{...AX.axisLabel,show:!h}}}};
    const top=h?V.indexOf(Math.max(...V)):-1,ml=warnLine(p);if(ml&&h)ml.data=[{{xAxis:p.warn}}];
    return{{tooltip:TT,grid:{{top:22,left:h?84:50,right:h?70:(p.warn?52:14),bottom:rot?58:24}},xAxis:h?val:cat,yAxis:h?cat:val,
    series:[{{type:"bar",barMaxWidth:22,data:V.map((v,j)=>({{value:v,itemStyle:{{color:p.warn&&v<p.warn?T.warn:j===top?T.top:C[0],borderRadius:h?[0,4,4,0]:[4,4,0,0]}}}})),
    label:{{...lbl,position:h?"right":"top"}},labelLayout:{{hideOverlap:true}},markLine:ml}}]}};}}
  if(t==="pie")return{{tooltip:TT,color:C,series:[{{type:"pie",radius:["30%","66%"],data:L.map((n,i)=>({{name:n,value:V[i]}})),
    label:{{color:T.ink,fontSize:10.5,formatter:"{{b}} {{d}}%"}}}}]}};
  if(t==="radar")return{{tooltip:TT,radar:{{indicator:L.map(n=>({{name:n,max:Math.max(...V)*1.1}})),axisName:{{color:T.ink2}}}},
    series:[{{type:"radar",data:[{{value:V,areaStyle:{{color:T.area}},lineStyle:{{color:T.hi}},itemStyle:{{color:T.hi}}}}]}}]}};
  if(t==="liquid"){{const v=p.single?V[0]:V.reduce((s,x)=>s+x,0)/V.length;return{{series:[{{type:"liquidFill",radius:"78%",data:[v/100,v/100-.03],
    color:[T.hi,C[1]],backgroundStyle:{{color:T.liquidBg}},outline:{{borderDistance:4,itemStyle:{{borderColor:T.hi,borderWidth:2}}}},
    label:{{formatter:v.toFixed(2)+"%",fontSize:26,color:T.ink,insideColor:"#fff"}}}}]}};}}
  if(t==="gauge"){{const v=p.single?V[0]:V.reduce((s,x)=>s+x,0)/V.length,lo=Math.max(0,Math.floor(Math.min(v,95)));
    return{{series:[{{type:"gauge",min:lo,max:100,radius:"88%",center:["50%","58%"],startAngle:200,endAngle:-20,splitNumber:5,
    axisLine:{{lineStyle:{{width:12,color:[[.6,C[3]||"#F59E0B"],[1,T.hi]]}}}},progress:{{show:true,width:12,itemStyle:{{color:T.hi}}}},
    pointer:{{width:4,itemStyle:{{color:T.hi}}}},axisTick:{{show:false}},splitLine:{{length:8,lineStyle:{{color:T.ink2}}}},
    axisLabel:{{color:T.ink2,fontSize:10,formatter:x=>x.toFixed(0)}},title:{{show:false}},
    detail:{{valueAnimation:false,formatter:v.toFixed(2)+"%",fontSize:22,color:T.ink,offsetCenter:[0,"38%"]}},data:[{{value:v}}]}}]}};}}
  if(t==="sunburst"){{const data=p.tree||L.map((n,i)=>({{name:n,value:V[i]}}));return{{tooltip:{{...TT,formatter:x=>x.name+(x.value?"："+fmt(x.value,"%"):"")}},
    color:C,series:[{{type:"sunburst",radius:["14%","90%"],data,label:{{color:"#fff",fontSize:10,rotate:"radial"}},itemStyle:{{borderColor:T.bg,borderWidth:1.5}},
    levels:[{{}},{{r0:"14%",r:"45%"}},{{r0:"45%",r:"90%",label:{{align:"right"}}}}]}}]}};}}
  return null;
}}
async function mapOpt(p){{
  try{{const r=await fetch("https://geo.datav.aliyun.com/areas_v3/bound/100000_full.json");echarts.registerMap("china",await r.json());
    return{{tooltip:{{...TT,formatter:x=>x.name+"："+(x.value?fmt(x.value,"万元")+" 万元":"无采购")}},
      visualMap:{{min:0,max:Math.max(...p.values),left:6,bottom:6,itemHeight:70,calculable:false,textStyle:{{color:T.ink2,fontSize:10}},inRange:{{color:T.map}}}},
      series:[{{type:"map",map:"china",roam:false,zoom:1.15,center:[108,34],label:{{show:false}},itemStyle:{{areaColor:T.mapArea,borderColor:T.mapLine}},
      emphasis:{{label:{{show:true,color:T.ink}},itemStyle:{{areaColor:T.top}}}},data:p.labels.map((n,i)=>({{name:n,value:p.values[i]}}))}}]}};
  }}catch(e){{return{{tooltip:TT,color:C,series:[{{type:"treemap",roam:false,nodeClick:false,breadcrumb:{{show:false}},
    data:p.labels.map((n,i)=>({{name:n,value:p.values[i]}})),label:{{formatter:x=>x.name+"\\n"+fmt(x.value,"万元")}}}}]}};}}
}}
const grid=document.getElementById("grid");let CH=[],GEN=0;
addEventListener("resize",()=>CH.forEach(c=>c.resize()));
function draw(){{CH.forEach(c=>c.dispose());CH=[];grid.innerHTML="";const g=++GEN;
SPEC.forEach(async(q,i)=>{{
  const p={{...q}};
  const el=document.createElement("section");el.className="p"+(p.bad?" bad":"")+(p.hero&&!PLAIN?" hero":"");
  el.innerHTML=`<h3>${{p.title}}${{p.hero&&!PLAIN?'<span class="hb">重点</span>':""}}</h3>`+(p.ins?`<div class="ins">${{p.ins}}</div>`:"");grid.appendChild(el);
  if(p.type==="table"){{const cols=p.columns||["项目","数值"],rows=p.rows||p.labels.map((n,j)=>[n,fmt(p.values[j],p.unit)]);
    el.insertAdjacentHTML("beforeend",`<div class="tw"><table><thead><tr>${{cols.map(c=>`<th>${{c}}</th>`).join("")}}</tr></thead><tbody>${{rows.map(r=>`<tr>${{r.map((c,j)=>`<td class="${{j===r.length-1&&String(c).startsWith("-")?"neg":j===r.length-1&&String(c).startsWith("+")&&c!=="+0.00%"?"pos":""}}">${{c}}</td>`).join("")}}</tr>`).join("")}}</tbody></table></div>`);}}
  else{{const box=document.createElement("div");box.className="c";el.appendChild(box);
    let o=PLAIN?plainOpt(p):p.type==="map"?(p.geo?await mapOpt(p):null):opt(p);if(!o){{p.type="bar";o=opt(p);}}
    if(g!==GEN)return;const ch=echarts.init(box);ch.setOption(o);CH.push(ch);}}
  if(p.why)el.insertAdjacentHTML("beforeend",`<div class="why">选图说明：${{p.why}}</div>`);
}});}}
draw();
document.querySelectorAll(".sw button").forEach(b=>b.onclick=()=>{{PLAIN=b.dataset.m==="plain";document.body.classList.toggle("plain",PLAIN);
  document.querySelectorAll(".sw button").forEach(x=>x.classList.toggle("on",x===b));draw();}});
</script></body></html>"""
