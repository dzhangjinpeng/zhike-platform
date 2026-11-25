"""4.2–4.4 大屏渲染：任务书规定的图表 + 学生要求的呈现方式 → 独立 HTML（ECharts）。

数字全部来自计算层（PackMetrics），AI 文本里不放数字；配色主题与 4.1 大屏共用。
"""
from __future__ import annotations

import html
import json

from ..dashboard import THEME_NAMES, THEMES
from .spec import CHART_NAMES, Task


def render(t: Task, m, charts: dict, reasons: dict, version: str, wrong_keys: list[str], style: dict | None = None) -> str:
    style = style or {}
    theme = style.get("theme") if style.get("theme") in THEMES else "dark"
    T = THEMES[theme]
    hero = style.get("hero")
    ins = t.insights(m)
    titles = {r.key: r.title for r in t.reqs}
    spec = []
    for p in t.panels(m):
        p = {**p, "title": titles[p["key"]], "ins": ins.get(p["key"], ""), "type": charts.get(p["key"]) or next(r.type for r in t.reqs if r.key == p["key"]),
             "why": reasons.get(p["key"], ""), "bad": p["key"] in wrong_keys, "hero": p["key"] == hero}
        spec.append(p)
    spec.sort(key=lambda x: not x["hero"])
    kpi = "".join(f'<div class="k"><span>{html.escape(n)}</span><b>{html.escape(v)}<i>{u}</i></b></div>' for n, v, u in t.kpis(m))
    status = "程序核对发现口径异常，请回到平台核对" if wrong_keys else "数据来自平台计算层"
    title = t.title
    years = t.years
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} {html.escape(version)}</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/echarts/5.5.0/echarts.min.js"></script>
<style>
:root{{--bg:{T["bg"]};--panel:{T["panel"]};--line:{T["line"]};--ink:{T["ink"]};--ink2:{T["ink2"]};--hi:{T["hi"]};--warn:{T["warn"]};--r:{T["radius"]}}}
*{{box-sizing:border-box}}html,body{{margin:0;background:{T["bgimg"]};background-color:var(--bg);color:var(--ink);
font-family:"PingFang SC","Microsoft YaHei",system-ui,sans-serif;min-height:100%}}
header{{text-align:center;padding:16px 12px 6px}}header h1{{margin:0;font-size:24px;letter-spacing:3px;{T["h1"]}}}
header p{{margin:6px 0 0;font-size:12px;color:var(--ink2)}}header p b{{color:{'var(--warn)' if wrong_keys else 'var(--hi)'};font-weight:600}}
main{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));grid-auto-flow:dense;gap:12px;padding:12px 16px 18px}}
.p.hero{{grid-column:span 2;grid-row:span 2;border-color:var(--hi)}}.p.hero .c{{min-height:470px}}.p.hero h3{{font-size:16px}}
.p.hero h3 .hb{{font-size:11px;font-weight:600;color:var(--hi);border:1px solid var(--hi);border-radius:4px;padding:0 6px;margin-left:4px}}
@media(max-width:900px){{main{{grid-template-columns:1fr}}.p.hero{{grid-column:auto;grid-row:auto}}}}
.p{{background:var(--panel);border:1px solid var(--line);border-radius:var(--r);padding:10px 12px 8px;display:flex;flex-direction:column;min-height:290px}}
.p.bad{{border-color:var(--warn);box-shadow:0 0 0 1px var(--warn) inset}}
.p h3{{margin:0 0 4px;font-size:13.5px;display:flex;align-items:center;gap:6px}}.p h3::before{{content:"";width:3px;height:13px;border-radius:2px;background:var(--hi);flex:none}}
.p.bad h3::after{{content:"口径异常";margin-left:auto;font-size:11px;color:#fff;background:var(--warn);border-radius:4px;padding:1px 6px;flex:none}}
.c{{flex:1;min-height:220px}}.why{{font-size:11px;color:var(--ink2);line-height:1.5;margin-top:4px}}
.ty{{font-size:10.5px;color:var(--ink2);border:1px solid var(--line);border-radius:4px;padding:0 5px;margin-left:auto;font-weight:400;flex:none}}
.p.bad .ty{{margin-left:6px}}
table{{width:100%;border-collapse:collapse;font-size:12.5px}}th,td{{padding:4px 6px;border-bottom:1px solid var(--line);text-align:right}}
th:first-child,td:first-child{{text-align:left}}th{{color:var(--ink2);font-weight:500;position:sticky;top:0;background:{T["th"]}}}
.tw{{overflow:auto;max-height:230px}}
footer{{text-align:center;font-size:11px;color:var(--ink2);padding:0 0 14px}}
.kpi{{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:10px;padding:8px 16px 0}}
@media(max-width:900px){{.kpi{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
.k{{background:var(--panel);border:1px solid var(--line);border-radius:var(--r);padding:8px 12px}}.k span{{display:block;font-size:11.5px;color:var(--ink2)}}
.k b{{font-size:19px;font-weight:700;color:{T["kv"]};font-variant-numeric:tabular-nums}}.k i{{font-style:normal;font-size:11px;color:var(--ink2);margin-left:3px}}
.ins{{font-size:12px;color:{T["ins"]};margin:0 0 2px;line-height:1.5}}.ins::before{{content:"看点  ";color:{T["insTag"]};font-weight:700}}
</style></head><body>
<header><h1>{html.escape(title)}</h1><p>{years[0]}–{years[-1]} · {html.escape(t.unit_note)} · 版本 {html.escape(version)} · <b>{status}</b></p></header>
<div class="kpi">{kpi}</div>
<main id="grid"></main>
<footer>{THEME_NAMES[theme]}风格 · 图表类型按任务书要求与学生提示词绘制，全部数值由平台程序计算（计算层与 AI 层分离）</footer>
<script>
const SPEC={json.dumps(spec, ensure_ascii=False)};
const NAMES={json.dumps(CHART_NAMES, ensure_ascii=False)};
const T={json.dumps(T, ensure_ascii=False)};const C=T.pal;
const AX={{axisLine:{{lineStyle:{{color:T.axis}}}},axisLabel:{{color:T.ink2,fontSize:10.5}},splitLine:{{lineStyle:{{color:T.split}}}}}};
const TT={{trigger:"item",backgroundColor:T.tip,borderColor:T.line,textStyle:{{color:T.ink,fontSize:12}}}};
const fmt=(v,u)=>v==null?"—":u==="%"?(+v).toFixed(2)+"%":u==="次"?(+v).toFixed(2)+" 次":(+v).toLocaleString("zh-CN",{{minimumFractionDigits:2,maximumFractionDigits:2}});
const LG={{top:0,textStyle:{{color:T.ink2,fontSize:10.5}},itemWidth:12,itemHeight:8,type:"scroll"}};
function first(p){{return p.series[0].data}}
function warnLine(p,h){{return p.warn?{{silent:true,symbol:"none",lineStyle:{{color:T.warn,type:"dashed",width:1.5}},
  label:{{color:T.warnInk,fontSize:10,formatter:p.warn+"%",position:"end"}},data:[h?{{xAxis:p.warn}}:{{yAxis:p.warn}}]}}:undefined}}
function axisOpt(p,h,rot){{const cat={{type:"category",data:p.cats,inverse:!!h,...AX,axisLabel:{{...AX.axisLabel,interval:0,rotate:rot?30:0,
  formatter:x=>String(x).length>7&&!h?String(x).slice(0,7)+"…":x}}}};
  const val={{type:"value",scale:!p.zero&&p.unit!=="万元",...AX,axisLabel:{{...AX.axisLabel,formatter:x=>p.unit==="%"?x+"%":x>=10000?(x/10000)+"万":x}}}};return [cat,val]}}
function lineOpt(p,area){{const multi=p.series.length>1;const [cat,val]=axisOpt(p,false,false);
  return{{color:C,legend:multi?LG:undefined,tooltip:{{...TT,trigger:"axis",valueFormatter:v=>fmt(v,p.unit)}},grid:{{top:multi?34:22,left:62,right:18,bottom:24}},xAxis:cat,yAxis:val,
  series:p.series.map((s,i)=>({{name:s.name,type:"line",data:s.data,smooth:.3,symbolSize:7,lineStyle:{{width:multi?2:3,color:p.bad&&i===0?T.warn:undefined}},
  areaStyle:area?{{opacity:multi?.18:.3}}:undefined,label:{{show:p.series.length<=2,color:T.ink,fontSize:10,position:"top",formatter:x=>fmt(x.value,p.unit)}},
  markLine:i===0&&p.zero?{{silent:true,symbol:"none",lineStyle:{{color:T.ink2,type:"dashed"}},label:{{show:false}},data:[{{yAxis:0}}]}}:undefined}}))}}}}
function barOpt(p,h){{const multi=p.series.length>1;const rot=!h&&(p.cats.length>5||p.cats.some(x=>String(x).length>5));const [cat,val]=axisOpt(p,h,rot);
  val.axisLabel.show=!h;if(p.warn){{const all=p.series.flatMap(s=>s.data).filter(v=>v!=null);val.min=Math.max(0,Math.floor(Math.min(...all,p.warn)/10)*10-10);val.scale=false}}
  return{{color:C,legend:multi?LG:undefined,tooltip:{{...TT,trigger:"axis",valueFormatter:v=>fmt(v,p.unit)}},
  grid:{{top:multi?34:22,left:h?120:56,right:h?78:(p.warn?40:14),bottom:rot?64:24}},xAxis:h?val:cat,yAxis:h?cat:val,
  series:p.series.map((s,i)=>({{name:s.name,type:"bar",barMaxWidth:multi?16:24,data:s.data.map(v=>({{value:v,itemStyle:{{color:!multi&&p.warn&&v<p.warn?T.warn:multi?undefined:(p.bad?T.warn:C[0]),
  borderRadius:h?[0,4,4,0]:[4,4,0,0]}}}})),label:{{show:!multi||p.cats.length<=3,color:T.ink,fontSize:10,position:h?"right":"top",formatter:x=>fmt(x.value,p.unit)}},
  labelLayout:{{hideOverlap:true}},markLine:i===0?warnLine(p,h):undefined}}))}}}}
function pieOpt(p,rose){{const many=p.cats.length>10;const d=p.cats.map((n,i)=>({{name:n,value:first(p)[i]}})).filter(x=>x.value!=null);
  return{{color:C,tooltip:{{...TT,formatter:x=>x.name+"："+fmt(x.value,p.unit)+(p.unit==="%"?"":"（"+x.percent+"%）")}},
  series:[{{type:"pie",radius:rose?["12%","72%"]:many?["22%","62%"]:["32%","66%"],roseType:rose?"radius":undefined,center:["50%","54%"],data:d,
  itemStyle:{{borderColor:T.bg,borderWidth:1}},label:{{color:T.ink,fontSize:many?9.5:10.5,formatter:x=>(String(x.name).length>8?String(x.name).slice(0,8)+"…":x.name)+" "+(p.pct?fmt(x.value,"%"):x.percent+"%")}},
  labelLayout:{{hideOverlap:true}}}}]}}}}
function treeOpt(p){{return{{color:C,tooltip:{{...TT,formatter:x=>x.name+"："+fmt(x.value,p.unit)}},series:[{{type:"treemap",roam:false,nodeClick:false,breadcrumb:{{show:false}},
  width:"96%",height:"86%",top:10,itemStyle:{{borderColor:T.bg,borderWidth:2,gapWidth:2}},data:p.cats.map((n,i)=>({{name:n,value:first(p)[i]}})),
  label:{{fontSize:11,formatter:x=>x.name+"\\n"+fmt(x.value,p.unit)}}}}]}}}}
function comboOpt(p){{const [cat,val]=axisOpt(p,false,false);val.scale=false;
  return{{color:C,legend:LG,tooltip:{{...TT,trigger:"axis"}},grid:{{top:52,left:56,right:52,bottom:24}},xAxis:cat,
  yAxis:[{{...val,name:"%",nameTextStyle:{{color:T.ink2,fontSize:10}}}},{{type:"value",name:p.unit2||"",nameTextStyle:{{color:T.ink2,fontSize:10}},...AX,splitLine:{{show:false}}}}],
  series:p.series.map(s=>s.right?{{name:s.name,type:"line",yAxisIndex:1,data:s.data,symbolSize:8,lineStyle:{{width:3,color:T.top}},itemStyle:{{color:T.top}},
    label:{{show:true,color:T.ink,fontSize:10,formatter:x=>(+x.value).toFixed(2)}}}}:{{name:s.name,type:"bar",data:s.data,barMaxWidth:14}})}}}}
const TRI="path://M0,10 L5,0 L10,10 Z";
function pyrOpt(p){{const multi=p.series.length>1;const [cat,val]=axisOpt(p,false,false);val.scale=false;
  return{{color:C,legend:multi?LG:undefined,tooltip:{{...TT,trigger:"axis",valueFormatter:v=>fmt(v,p.unit)}},grid:{{top:multi?34:22,left:50,right:14,bottom:24}},xAxis:cat,yAxis:val,
  series:p.series.map((s,i)=>({{name:s.name,type:"pictorialBar",symbol:TRI,barCategoryGap:"30%",barGap:"8%",data:s.data,
  itemStyle:{{opacity:.92,color:new echarts.graphic.LinearGradient(0,0,1,0,[{{offset:0,color:C[i%C.length]}},{{offset:.5,color:"#ffffff"}},{{offset:1,color:C[i%C.length]}}])}},
  label:{{show:true,position:"top",color:T.ink,fontSize:10,formatter:x=>(+x.value).toFixed(2)}}}}))}}}}
function tableHTML(p){{return `<div class="tw"><table><thead><tr><th>项目</th>${{p.series.map(s=>`<th>${{s.name}}</th>`).join("")}}</tr></thead><tbody>${{p.cats.map((c,i)=>`<tr><td>${{c}}</td>${{p.series.map(s=>`<td>${{fmt(s.data[i],p.unit)}}</td>`).join("")}}</tr>`).join("")}}</tbody></table></div>`}}
async function mapOpt(p){{
  try{{const r=await fetch("https://geo.datav.aliyun.com/areas_v3/bound/100000_full.json");echarts.registerMap("china",await r.json());
    const v=first(p).filter(x=>x!=null);
    return{{tooltip:{{...TT,formatter:x=>x.name+"："+(x.value?fmt(x.value,p.unit)+(p.unit==="万元"?" 万元":""):"无数据")}},
      visualMap:{{min:Math.min(...v),max:Math.max(...v),left:6,bottom:6,itemHeight:70,calculable:false,textStyle:{{color:T.ink2,fontSize:10}},inRange:{{color:T.map}}}},
      series:[{{type:"map",map:"china",roam:false,zoom:1.15,center:[108,34],label:{{show:false}},itemStyle:{{areaColor:T.mapArea,borderColor:T.mapLine}},
      emphasis:{{label:{{show:true,color:T.ink}},itemStyle:{{areaColor:T.top}}}},data:p.cats.map((n,i)=>({{name:n,value:first(p)[i]}}))}}]}};
  }}catch(e){{return treeOpt(p)}}
}}
async function opt(p){{const t=p.type;
  if(t==="line")return lineOpt(p,false);if(t==="area")return lineOpt(p,true);if(t==="bar")return barOpt(p,false);if(t==="hbar")return barOpt(p,true);
  if(t==="pie")return pieOpt(p,false);if(t==="rose")return pieOpt(p,true);if(t==="treemap")return treeOpt(p);
  if(t==="combo")return p.series.some(s=>s.right)?comboOpt(p):barOpt(p,false);if(t==="pyramid")return pyrOpt(p);
  if(t==="map")return p.geo?await mapOpt(p):barOpt(p,false);return barOpt(p,false)}}
const grid=document.getElementById("grid");let CH=[];addEventListener("resize",()=>CH.forEach(c=>c.resize()));
SPEC.forEach(async p=>{{
  const el=document.createElement("section");el.className="p"+(p.bad?" bad":"")+(p.hero?" hero":"");
  el.innerHTML=`<h3>${{p.title}}${{p.hero?'<span class="hb">重点</span>':""}}<span class="ty">${{NAMES[p.type]||p.type}}</span></h3>`+(p.ins?`<div class="ins">${{p.ins}}</div>`:"");grid.appendChild(el);
  if(p.type==="table")el.insertAdjacentHTML("beforeend",tableHTML(p));
  else{{const box=document.createElement("div");box.className="c";el.appendChild(box);const o=await opt(p);const ch=echarts.init(box);ch.setOption(o);CH.push(ch);}}
  if(p.why)el.insertAdjacentHTML("beforeend",`<div class="why">选图说明：${{p.why}}</div>`);
}});
</script></body></html>"""
