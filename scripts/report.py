"""Render the design note into a self-contained, printable Chinese document."""
from base64 import b64encode
import csv
import json
import re
import subprocess
from html import escape
from itertools import groupby

from dependencies import BUILD, ROOT

STYLE = """
:root{--paper:#faf9f4;--ink:#183532;--sea:#136859;--rule:#d7dfd9;--dim:#57706a}
*{box-sizing:border-box}
html{scroll-padding-top:28px}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.91 -apple-system,"PingFang SC",system-ui,sans-serif;font-variant-numeric:tabular-nums}
a{color:var(--sea);text-underline-offset:4px;text-decoration-thickness:1px;text-decoration-color:#7daea2}
a:hover{text-decoration-color:currentColor}a:focus-visible{outline:3px solid #79c1d7;outline-offset:4px}
h1,h2,h3,h4,p,ul,ol{margin:0}
body>header{background:#143935;color:#f5f6ee}
.wrap{max-width:1136px;margin:auto;padding:0 48px}
.headline{display:flex;align-items:center;gap:12px;padding:28px 0 24px;border-bottom:1px solid #41605a;font-size:14px;letter-spacing:.1px}
.headline em{font-style:normal;font-weight:650;margin-left:auto;color:#ccddd6}
.headline span{color:#b8ccc6}
h1{font:650 clamp(31px,4.4vw,54px)/1.3 "Songti SC",serif;letter-spacing:-.035em;padding:43px 0 22px}
header p{color:#d7e6df;max-width:855px;padding:0 0 35px;font-size:16px}
header p strong{color:#e5f198}
.stats{display:grid;grid-template-columns:repeat(4,1fr);border-top:1px solid #41605a}
.stats div{display:flex;align-items:baseline;gap:10px;padding:17px 0;color:#c8dad3;font-size:14px}
.stats b{font:500 30px/1.3 "Avenir Next",sans-serif;color:#e5f198;letter-spacing:-1px}
main.wrap{display:grid;grid-template-columns:188px minmax(0,1fr);gap:58px;align-items:start;padding-block:46px 110px}
nav{position:sticky;top:28px;padding-top:4px;display:grid;gap:6px}
nav a{font-size:14px;text-decoration:none;display:flex;gap:12px;align-items:baseline;padding:7px 0;color:var(--dim)}
nav a b,h2 b{font:500 .95em "Avenir Next",system-ui;color:#68827a}
nav a.on,nav a:hover{color:#0b4c40;font-weight:600}
nav a.on b{color:var(--sea);font-weight:700}
h2{display:flex;align-items:baseline;gap:14px;font-size:25px;line-height:1.35;padding:30px 0 3px;border-top:1px solid var(--rule);margin-top:48px}
h2:first-child{margin-top:0;padding-top:0;border:0}
h2 b{font-size:21px}
h3{font-size:19px;line-height:1.5;margin:30px 0 0;color:var(--sea)}
h4{font-size:16px;line-height:1.5;margin:22px 0 0;color:#204c45;font-weight:650}
p,ol,ul{margin-top:15px}header p{margin-top:0}
li{padding-left:3px;margin-top:12px}
ol,ul{padding-left:21px}::marker{color:var(--sea)}
strong{font-weight:640}p,li,td{overflow-wrap:anywhere}
blockquote{margin:18px 0 0;padding:12px 16px;border-left:3.5px solid var(--sea);background:#edf4f0;border-radius:0 8px 8px 0;color:#214842;font-size:15px}
blockquote p{margin-top:0}
code{font:85% ui-monospace,monospace;background:#e7eee8;padding:.1em .25em;border-radius:4px;color:#224e49}
.diagram{margin:20px 0;overflow-x:auto;border:1px solid var(--rule);border-radius:12px;break-inside:avoid}
.diagram button{display:block;border:0;padding:0;width:100%;background:transparent;cursor:zoom-in}
.diagram button:focus-visible{outline:3px solid #2165a3;outline-offset:-3px}
.diagram img{display:block;width:100%;height:auto}
@media screen{.diagram button[aria-pressed=true]{min-width:1040px;cursor:zoom-out}}
.table{overflow-x:auto;margin:22px 0 18px;border:1px solid var(--rule);border-radius:9px;background:#fffffc}
table{font-size:14px;border-spacing:0;line-height:1.72;width:100%;min-width:535px}
th,td{padding:11px 14px;text-align:left;vertical-align:top}
td{border-top:1px solid #e2e8e2}
td:first-child{color:#144739;font-weight:570;min-width:105px}
th{background:#e2ede6;color:#18473b;font-weight:620}
tr:nth-child(even){background:#f4f7f3}
.trials{margin:20px 0;line-height:1.55;font-size:13px;font-variant-numeric:tabular-nums}
.trials figcaption{display:flex;justify-content:space-between;gap:8px;color:var(--dim);margin-bottom:12px}
.trials .plots{display:flex;flex-wrap:wrap;gap:12px}
.trials .cluster{display:flex;gap:2px;flex-wrap:wrap;min-width:0;flex:var(--n) 1 calc(var(--n)*25px)}
.cluster strong{font-size:13px;text-align:center;flex:0 0 100%}
.trials button{position:relative;flex:1;min-width:0;height:151px;letter-spacing:-.3px;padding:0;cursor:pointer;
  appearance:none;background:transparent;border:0;border-radius:5px;color:var(--dim);font:inherit;font-size:12px}
.trials button:hover,.trials button[aria-pressed=true]{background:#deebe5;color:var(--ink)}
.trials button:focus-visible{outline:2px solid #2165a3;outline-offset:1px}
.trials button span{display:block;position:absolute;width:100%;bottom:3px;text-align:center}
.trials button i{position:absolute;bottom:26px;width:60%;height:calc(var(--flags)*2px);
  background:#98b6b0;border-radius:3px 3px 0 0;max-width:46px;left:50%;transform:translateX(-50%)}
.trials button b{position:absolute;bottom:calc(29px + var(--flags)*2px);left:0;width:100%;color:var(--ink);font-weight:550}
.trials button.won i{background:#117761}
.trials button[aria-pressed=true] span{font-weight:700}
.trials output{display:block;margin-top:12px;background:#e5eee9;border-radius:8px;padding:12px 15px;color:#244b43;
  white-space:pre-line;line-height:1.85;min-height:5.45em}
.duel summary{cursor:pointer;padding:12px 0 4px;font-weight:600;color:var(--sea)}
.duel .table{margin:8px 0}
.duel table{min-width:0;font-size:13px;line-height:1.55;white-space:nowrap}
.duel th,.duel td{padding:4px 10px;text-align:right;min-width:0}
.duel td:first-child,.duel th:first-child{min-width:0;text-align:center}
.duel span{color:#536e66;font-weight:400}
.duel td.drop{font-weight:650;color:#99431f}
.duel caption{text-align:left;color:var(--dim);padding:6px 10px}
@media(max-width:520px){
 .duel table{font-size:12px}
 .duel th,.duel td{padding:4px 3px}
}
@media(max-width:360px){.duel td span{display:block}}
@media(max-width:930px){
 .wrap{padding-inline:28px}
 main.wrap{display:block;padding-block:20px 70px}
 nav{position:static;grid-template-columns:repeat(3,1fr);gap:2px 12px;padding-bottom:18px;border-bottom:1px solid var(--rule);margin-bottom:30px}
 nav a{white-space:nowrap;font-size:13px;gap:8px}
}
@media(max-width:655px){
 .wrap{padding-inline:18px}
 body{font-size:15px}
 .headline{font-size:12px;padding-block:18px;gap:8px}
 .headline span{display:none}
 h1{padding-block:27px 16px}
 h2{font-size:22px}
 header p{font-size:14px;padding-bottom:20px}
 .stats{grid-template-columns:repeat(2,1fr);padding:9px 0}
 .stats div{font-size:13px;padding-block:4px}
 .stats b{font-size:24px}
 nav{grid-template-columns:repeat(2,1fr)}
 nav a{font-size:12px;white-space:normal}
 th,td{padding:9px}
}
@media print{
 body{font-size:10.5pt;line-height:1.6;background:white}
 body>header,.stats b,.stats div,header p,header p strong,.headline em,.headline span{background:white;color:black}
 .wrap{max-width:none;padding:0}
 nav{display:none}
 main.wrap{display:block;padding:12px 0}
 h1{font-size:25pt;padding:12px 0}
 h2,h3,h4{break-after:avoid;margin-top:18px;padding-top:12px;font-size:14pt}
 h4{font-size:11.5pt;margin-top:12px;padding-top:0}
 .diagram,.table{overflow:visible}
 table{min-width:0;font-size:9pt}
 th,td{padding:5px}
 tr{break-inside:avoid}
 .trials{break-inside:avoid;print-color-adjust:exact}
 .trials .cluster{flex-basis:0}
 .trials button,.trials .cluster strong{font-size:8pt}
 .duel{display:none}
}
"""


def embed_diagram(match):
    name, alt = match.groups()
    data = b64encode((ROOT/"docs/diagrams"/name).read_bytes()).decode("ascii")
    return ('<figure class="diagram"><button type="button" aria-pressed="false" title="切换架构图大小">'
            f'<img src="data:image/svg+xml;base64,{data}" alt="{alt}"></button></figure>')


def round_index(waves):
    result = {}
    for w in waves:
        index = result.setdefault((w["run"], int(w["round"])), [])
        if len(index) != int(w["wave"]) or len(index) > 20:
            raise ValueError("Unexpected wave order")
        index.append([int(w[k]) for k in ("sun", "cannons", "mowers", "shots")])
    return result


def trial_chart(records, film, waves=None):
    records = list(records)
    rounds = round_index(waves) if waves is not None else {}
    reference = next((r["run"] for r in records if r["policy"] == film["policy"] and r["result"] == "goal"
                      and int(r["shots"]) == film["confirmed"].get("fire", 0)), None)
    labels = {"classic":"经典八炮", "rear":"后置八炮", "ten":"十炮", "guarded":"十炮护后排"}
    groups, seen = [], set()
    selected = None
    for formation, rows in groupby(records, key=lambda r: r["formation"]):
        buttons = []
        for row in rows:
            n = int(row["run"].removeprefix("match"))
            score = int(row["flags"])
            won = row["result"]=="goal"
            if (n in seen or row["engine"]!=film["engine"] or not 0 <= score <= 50
                    or won != (score==50) or row["result"] not in {"lost","goal"}):
                raise ValueError("Inconsistent trial list")
            seen.add(n)
            outcome = "达标" if won else "失守"
            summary = f'第 {n} 局 · {row["policy"].removeprefix("roof-")} · {labels[formation]} · {score} 旗{outcome}'
            last = (f'最后观测在第 {row["lastRound"]} 轮第 {row["lastWave"]} 波，'
                    f'{int(row["lastSun"]):,} 阳光、{row["lastCannons"]} 门炮、{row["lastMowers"]} 辆清理车。'
                    f'全局确认开炮 {int(row["shots"]):,} 次。')
            detail = escape(summary+"\n"+last)
            active = row["run"] == reference
            if active:
                selected = detail
            attrs = ""
            if waves is not None:
                stage = int(row["lastRound"])
                own = rounds.get((row["run"],stage), [])
                ref = rounds.get((reference,stage), []) if not active else []
                if (len(own) != int(row["lastWave"])+1 or (reference and not active and len(ref) != 21)
                        or own[-1][:3] != [int(row[k]) for k in ("lastSun","lastCannons","lastMowers")]):
                    raise ValueError("Inconsistent round comparison")
                data = json.dumps([own,ref[:len(own)]],separators=(",",":"))
                attrs = f'data-round="{stage}" data-id="{n}" data-waves="{data}" '
            buttons.append(f'<button type="button" aria-label="{escape(summary)}" '
                           f'aria-pressed="{str(active).lower()}" data-detail="{detail}" '
                           f'{attrs}'
                           f'class="{"won" if won else "lost"}" style="--flags:{score}">'
                           f'<b>{score}</b><i></i><span>{n}</span></button>')
        groups.append(f'<div class="cluster" style="--n:{len(buttons)}"><strong>{labels[formation]}</strong>'
                      + "".join(buttons) + "</div>")
    if not seen:
        raise ValueError("No recorded attempts")
    table = ""
    if waves is not None:
        ref = int(reference.removeprefix("match")) if reference else ""
        table = (f'<details hidden class="duel" data-ref="{ref}"><summary></summary><div class="table">'
                 '<table><caption>每波最后一次观测与本波确认开炮次数</caption>'
                 '<thead><tr><th>波次</th><th>阳光</th><th>炮数</th><th>清理车</th><th>开炮</th></tr></thead>'
                 '<tbody></tbody></table></div></details>')
    return ('<figure class="trials"><figcaption><b>完成旗数</b><span>点选局号查看终局阵地</span></figcaption>'
            '<div class="plots">' + "".join(groups) + '</div>'
            '<output aria-live="polite">' + (selected or "请选择一局") + '</output>' + table + '</figure>')


def main():
    prefix = BUILD/"report"
    cli = prefix/"node_modules/.bin/marked"
    if not cli.exists():
        prefix.mkdir(exist_ok=True, parents=True)
        subprocess.run(["npm", "install", "--prefix", prefix, "--no-save", "--ignore-scripts",
                        "--cache", BUILD/"npm-cache", "--no-fund", "--no-audit", "marked@15.0.12"], check=True)
    src = ROOT/"docs/design.md"
    html = subprocess.check_output([cli, src], text=True)
    html = re.sub(r'<p><img src="diagrams/([a-z0-9-]+\.svg)" alt="([^"]+)"></p>', embed_diagram, html)
    if re.search(r'<img\s+src="(?!data:)', html):
        raise ValueError("Design images must be embedded for offline reading")
    cover, body = html.split("<h2>", 1)
    items = []
    def heading(match):
        number, name = match.groups()
        items.append(f'<a href="#s{number}"><b>{number}</b>{escape(name)}</a>')
        return f'<h2 id="s{number}"><b>{number}</b>{escape(name)}</h2>'
    body = re.sub(r'<h2>(\d+)\s+([^<]+)</h2>', heading, "<h2>"+body)
    if not items:
        raise RuntimeError("Missing numbered headings")
    body = body.replace("<table>", '<div class="table"><table>').replace("</table>", "</table></div>")
    record = json.loads((ROOT/"benchmarks/wasm.json").read_text())
    if "<!-- trials -->" in body:
        with (ROOT/"benchmarks/wasm-attempts.csv").open(newline="") as f, \
                (ROOT/"benchmarks/wasm-endings.csv").open(newline="") as g:
            body = body.replace("<!-- trials -->", trial_chart(csv.DictReader(f), record["film"], csv.DictReader(g)))
    final = record["rows"][-1]["flags"]
    stats = "".join(f"<div><b>{n}</b>{s}</div>" for n, s in [
        (final, "实机完成旗数"), (record["film"]["decks"], "轮选卡"),
        (record["film"]["waves"], "波进攻"), (record["film"]["confirmed"].get("fire", 0), "次确认开炮")])
    icon = b64encode((ROOT/"playground/mark.svg").read_bytes()).decode("ascii")
    result = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<link rel="icon" href="data:image/svg+xml;base64,{icon}">
<title>屋顶无尽 · 50 旗训练方案</title><style>{STYLE}</style></head>
<body><header><div class="wrap">
<div class="headline"><b>Garden Hub</b><span>×</span><b>PvZ-Emulator</b><em>训练与验证方案</em></div>
{cover}<div class="stats">{stats}</div></div></header>
<main class="wrap"><nav aria-label="目录">{''.join(items)}</nav><article>{body}</article></main>
<script>
const heads=Array.from(document.querySelectorAll('h2')),links=document.querySelectorAll('nav a')
function locate(){{
 let top=0
 heads.forEach((el,i)=>{{if(el.getBoundingClientRect().top<100)top=i}})
 links.forEach((el,i)=>el.classList.toggle('on',i===top))
}}
addEventListener('scroll',locate,{{passive:true}})
locate()
for(const button of document.querySelectorAll('.diagram button')){{
  button.onclick=()=>button.setAttribute('aria-pressed',String(button.getAttribute('aria-pressed')!=='true'))
  button.onkeydown=event=>{{
    if(event.key==='Escape')button.setAttribute('aria-pressed','false')
  }}
}}
const trials=document.querySelector('.trials')
if(trials){{
  const buttons=trials.querySelectorAll('button')
  const duel=trials.querySelector('.duel')
  function showTrial(item){{
    for(const b of buttons)b.setAttribute('aria-pressed',String(item===b))
    trials.querySelector('output').textContent=item.dataset.detail
    if(!duel)return
    const [own,ref]=JSON.parse(item.dataset.waves)
    const label=duel.querySelector('summary')
    const table=duel.querySelector('tbody')
    label.textContent='第 '+item.dataset.round+' 轮逐波'+(ref.length?'对照':'记录')+'　第 '+item.dataset.id+' 局'
    if(ref.length)label.appendChild(document.createElement('span')).textContent=' / 第 '+duel.dataset.ref+' 局'
    table.replaceChildren()
    own.forEach((values,i)=>{{
      const tr=table.insertRow()
      tr.insertCell().textContent=i||'出怪前'
      values.forEach((value,j)=>{{
        const cell=tr.insertCell()
        cell.textContent=value.toLocaleString('zh-CN')
        if((j===1||j===2)&&i>0&&value<own[i-1][j])cell.className='drop'
        if(ref[i])cell.appendChild(document.createElement('span')).textContent=' / '+ref[i][j].toLocaleString('zh-CN')
      }})
    }})
    duel.hidden=false
  }}
  for(const item of buttons)item.addEventListener('click',()=>showTrial(item))
  const selected=trials.querySelector('[aria-pressed=true]')
  if(selected)showTrial(selected)
}}
</script></body></html>"""
    dest = ROOT/"dist/design.html"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(result)
    print(dest)


if __name__ == "__main__":
    main()
