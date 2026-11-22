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


def render(m: Metrics, charts: dict, reasons: dict, version: str, wrong_keys: list[str]) -> str:
    yrs = sorted(m.agg["buy"])
    titles = {k: t.replace("2022-2024", f"{yrs[0]}-{yrs[-1]}") for k, t, _ in REQS}
    spec = []
    for p in panels(m):
        p = {**p, "title": titles[p["key"]], "type": charts.get(p["key"]), "why": reasons.get(p["key"], ""),
             "bad": p["key"] in wrong_keys}
        spec.append(p)
    data = json.dumps(spec, ensure_ascii=False)
    status = "程序核对发现口径异常，请回到平台核对" if wrong_keys else "数据来自平台计算层"
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title(m))} {html.escape(version)}</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/echarts/5.5.0/echarts.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/echarts-liquidfill@3.1.0/dist/echarts-liquidfill.min.js"></script>
<style>
:root{{--bg:#06122B;--panel:rgba(16,38,82,.72);--line:rgba(94,160,255,.28);--ink:#E6EEFF;--ink2:#8FA6CC;--hi:#38BDF8;--warn:#F87171}}
*{{box-sizing:border-box}}html,body{{margin:0;background:radial-gradient(1200px 600px at 50% -10%,#123A7A 0%,var(--bg) 60%);color:var(--ink);
font-family:"PingFang SC","Microsoft YaHei",system-ui,sans-serif;min-height:100%}}
header{{text-align:center;padding:16px 12px 6px}}header h1{{margin:0;font-size:24px;letter-spacing:3px;background:linear-gradient(90deg,#7DD3FC,#E0F2FE,#7DD3FC);
-webkit-background-clip:text;background-clip:text;color:transparent}}
header p{{margin:6px 0 0;font-size:12px;color:var(--ink2)}}header p b{{color:{'var(--warn)' if wrong_keys else 'var(--hi)'};font-weight:600}}
main{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;padding:12px 16px 18px}}
@media(max-width:900px){{main{{grid-template-columns:1fr}}}}
.p{{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 12px 8px;display:flex;flex-direction:column;min-height:270px}}
.p.bad{{border-color:var(--warn);box-shadow:0 0 0 1px var(--warn) inset}}
.p h3{{margin:0 0 4px;font-size:13.5px;display:flex;align-items:center;gap:6px}}.p h3::before{{content:"";width:3px;height:13px;border-radius:2px;background:var(--hi)}}
.p.bad h3::after{{content:"口径异常";margin-left:auto;font-size:11px;color:#fff;background:var(--warn);border-radius:4px;padding:1px 6px}}
.c{{flex:1;min-height:200px}}.why{{font-size:11px;color:var(--ink2);line-height:1.5;margin-top:4px}}
table{{width:100%;border-collapse:collapse;font-size:12.5px}}th,td{{padding:4px 6px;border-bottom:1px solid rgba(94,160,255,.14);text-align:right}}
th:first-child,td:first-child{{text-align:left}}th{{color:var(--ink2);font-weight:500;position:sticky;top:0;background:#0E2350}}
.tw{{overflow:auto;max-height:210px}}.neg{{color:#34D399}}.pos{{color:#FCA5A5}}
footer{{text-align:center;font-size:11px;color:var(--ink2);padding:0 0 14px}}
</style></head><body>
<header><h1>{html.escape(title(m))}</h1><p>{min(m.agg["buy"])}–{max(m.agg["buy"])} · 单位：万元 · 版本 {html.escape(version)} · <b>{status}</b></p></header>
<main id="grid"></main>
<footer>本大屏由 AI 选择图表、平台程序计算全部数值（计算层与 AI 层分离）</footer>
<script>
const SPEC={data};
const C=["#38BDF8","#60A5FA","#34D399","#A78BFA","#FBBF24","#F87171","#22D3EE","#F472B6"];
const AX={{axisLine:{{lineStyle:{{color:"rgba(143,166,204,.4)"}}}},axisLabel:{{color:"#8FA6CC",fontSize:10.5}},splitLine:{{lineStyle:{{color:"rgba(143,166,204,.12)"}}}}}};
const TT={{trigger:"item",backgroundColor:"rgba(8,20,46,.95)",borderColor:"rgba(94,160,255,.4)",textStyle:{{color:"#E6EEFF",fontSize:12}}}};
const fmt=(v,u)=>u==="%"?v.toFixed(2)+"%":v.toLocaleString("zh-CN",{{maximumFractionDigits:2}});
function yRange(p){{const mn=Math.min(...p.values),mx=Math.max(...p.values);if(p.unit==="%"&&mn>=95&&mx<=100)return{{min:Math.floor(mn*2)/2-0.5,max:100}};return{{}};}}
function opt(p){{
  const t=p.type,L=p.labels,V=p.values;
  const lbl={{show:true,color:"#E6EEFF",fontSize:10.5,formatter:x=>fmt(x.value,p.unit)}};
  if(t==="line")return{{tooltip:{{...TT,trigger:"axis"}},grid:{{top:24,left:56,right:18,bottom:24}},xAxis:{{type:"category",data:L,...AX}},
    yAxis:{{type:"value",scale:true,...AX}},series:[{{type:"line",data:V,smooth:.3,symbolSize:8,lineStyle:{{width:3,color:p.bad?"#F87171":"#38BDF8"}},
    itemStyle:{{color:p.bad?"#F87171":"#38BDF8"}},areaStyle:{{color:"rgba(56,189,248,.12)"}},label:{{...lbl,position:"top"}}}}]}};
  if(t==="bar"||t==="hbar"){{const h=t==="hbar";const rot=!h&&(L.length>5||L.some(x=>String(x).length>4));
    const cat={{type:"category",data:L,inverse:h,...AX,axisLabel:{{...AX.axisLabel,interval:0,rotate:rot?30:0}}}};
    // 横向条形图每根条末尾已标数值，数值轴刻度不再显示，避免金额刻度挤在一起
    const val={{type:"value",...AX,...yRange(p),axisLabel:{{...AX.axisLabel,show:!h}}}};
    return{{tooltip:TT,grid:{{top:22,left:h?84:50,right:h?70:14,bottom:rot?58:24}},xAxis:h?val:cat,yAxis:h?cat:val,
    series:[{{type:"bar",barMaxWidth:22,data:V.map(v=>({{value:v,itemStyle:{{color:p.warn&&v<p.warn?"#F87171":C[0],borderRadius:h?[0,4,4,0]:[4,4,0,0]}}}})),
    label:{{...lbl,position:h?"right":"top"}},labelLayout:{{hideOverlap:true}}}}]}};}}
  if(t==="pie")return{{tooltip:TT,color:C,series:[{{type:"pie",radius:["30%","66%"],data:L.map((n,i)=>({{name:n,value:V[i]}})),
    label:{{color:"#E6EEFF",fontSize:10.5,formatter:"{{b}} {{d}}%"}}}}]}};
  if(t==="radar")return{{tooltip:TT,radar:{{indicator:L.map(n=>({{name:n,max:Math.max(...V)*1.1}})),axisName:{{color:"#8FA6CC"}}}},
    series:[{{type:"radar",data:[{{value:V,areaStyle:{{color:"rgba(56,189,248,.25)"}},lineStyle:{{color:"#38BDF8"}}}}]}}]}};
  if(t==="liquid"){{const v=p.single?V[0]:V.reduce((s,x)=>s+x,0)/V.length;return{{series:[{{type:"liquidFill",radius:"78%",data:[v/100,v/100-.03],
    color:["#38BDF8","#0EA5E9"],backgroundStyle:{{color:"rgba(14,35,80,.8)"}},outline:{{borderDistance:4,itemStyle:{{borderColor:"#38BDF8",borderWidth:2}}}},
    label:{{formatter:v.toFixed(2)+"%",fontSize:26,color:"#E6EEFF",insideColor:"#fff"}}}}]}};}}
  if(t==="sunburst"){{const data=p.tree||L.map((n,i)=>({{name:n,value:V[i]}}));return{{tooltip:{{...TT,formatter:x=>x.name+(x.value?"："+fmt(x.value,"%"):"")}},
    color:C,series:[{{type:"sunburst",radius:["14%","90%"],data,label:{{color:"#fff",fontSize:10,rotate:"radial"}},itemStyle:{{borderColor:"#06122B",borderWidth:1.5}},
    levels:[{{}},{{r0:"14%",r:"45%"}},{{r0:"45%",r:"90%",label:{{align:"right"}}}}]}}]}};}}
  return null;
}}
async function mapOpt(p){{
  try{{const r=await fetch("https://geo.datav.aliyun.com/areas_v3/bound/100000_full.json");echarts.registerMap("china",await r.json());
    return{{tooltip:{{...TT,formatter:x=>x.name+"："+(x.value?fmt(x.value,"万元")+" 万元":"无采购")}},
      visualMap:{{min:0,max:Math.max(...p.values),left:6,bottom:6,itemHeight:70,calculable:false,textStyle:{{color:"#8FA6CC",fontSize:10}},inRange:{{color:["#123A7A","#38BDF8","#E0F2FE"]}}}},
      series:[{{type:"map",map:"china",roam:false,zoom:1.15,center:[108,34],label:{{show:false}},itemStyle:{{areaColor:"#0B1E45",borderColor:"rgba(94,160,255,.35)"}},
      emphasis:{{label:{{show:true,color:"#fff"}},itemStyle:{{areaColor:"#FBBF24"}}}},data:p.labels.map((n,i)=>({{name:n,value:p.values[i]}}))}}]}};
  }}catch(e){{return{{tooltip:TT,color:C,series:[{{type:"treemap",roam:false,nodeClick:false,breadcrumb:{{show:false}},
    data:p.labels.map((n,i)=>({{name:n,value:p.values[i]}})),label:{{formatter:x=>x.name+"\\n"+fmt(x.value,"万元")}}}}]}};}}
}}
const grid=document.getElementById("grid");
SPEC.forEach(async(p,i)=>{{
  const el=document.createElement("section");el.className="p"+(p.bad?" bad":"");
  el.innerHTML=`<h3>${{p.title}}</h3>`;grid.appendChild(el);
  if(p.type==="table"){{const cols=p.columns||["项目","数值"],rows=p.rows||p.labels.map((n,j)=>[n,fmt(p.values[j],p.unit)]);
    el.insertAdjacentHTML("beforeend",`<div class="tw"><table><thead><tr>${{cols.map(c=>`<th>${{c}}</th>`).join("")}}</tr></thead><tbody>${{rows.map(r=>`<tr>${{r.map((c,j)=>`<td class="${{j===r.length-1&&String(c).startsWith("-")?"neg":j===r.length-1&&String(c).startsWith("+")&&c!=="+0.00%"?"pos":""}}">${{c}}</td>`).join("")}}</tr>`).join("")}}</tbody></table></div>`);}}
  else{{const box=document.createElement("div");box.className="c";el.appendChild(box);
    let o=p.type==="map"?(p.geo?await mapOpt(p):null):opt(p);if(!o){{p.type="bar";o=opt(p);}}
    const ch=echarts.init(box);ch.setOption(o);addEventListener("resize",()=>ch.resize());}}
  if(p.why)el.insertAdjacentHTML("beforeend",`<div class="why">选图说明：${{p.why}}</div>`);
}});
</script></body></html>"""
