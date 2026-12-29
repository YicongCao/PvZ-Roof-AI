"""Render the design note into a self-contained, printable Chinese document."""
import json
import re
import subprocess
from html import escape

from dependencies import BUILD, ROOT

STYLE = """
:root{--paper:#faf9f4;--ink:#183532;--sea:#136859;--rule:#d7dfd9;--dim:#57706a}
*{box-sizing:border-box}
html{scroll-padding-top:28px}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.91 -apple-system,"PingFang SC",system-ui,sans-serif;font-variant-numeric:tabular-nums}
a{color:var(--sea);text-underline-offset:4px;text-decoration-thickness:1px;text-decoration-color:#7daea2}
a:hover{text-decoration-color:currentColor}a:focus-visible{outline:3px solid #79c1d7;outline-offset:4px}
h1,h2,h3,p,ul,ol{margin:0}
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
p,ol,ul{margin-top:15px}header p{margin-top:0}
li{padding-left:3px;margin-top:12px}
ol,ul{padding-left:21px}::marker{color:var(--sea)}
strong{font-weight:640}p,li,td{overflow-wrap:anywhere}
code{font:85% ui-monospace,monospace;background:#e7eee8;padding:.1em .25em;border-radius:4px;color:#224e49}
.table{overflow-x:auto;margin:22px 0 18px;border:1px solid var(--rule);border-radius:9px;background:#fffffc}
table{font-size:14px;border-spacing:0;line-height:1.72;width:100%;min-width:535px}
th,td{padding:11px 14px;text-align:left;vertical-align:top}
td{border-top:1px solid #e2e8e2}
td:first-child{color:#144739;font-weight:570;min-width:105px}
th{background:#e2ede6;color:#18473b;font-weight:620}
tr:nth-child(even){background:#f4f7f3}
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
 h2,h3{break-after:avoid;margin-top:18px;padding-top:12px;font-size:14pt}
 .table{overflow:visible}
 table{min-width:0;font-size:9pt}
 th,td{padding:5px}
 tr{break-inside:avoid}
}
"""


def main():
    prefix = BUILD/"report"
    cli = prefix/"node_modules/.bin/marked"
    if not cli.exists():
        prefix.mkdir(exist_ok=True, parents=True)
        subprocess.run(["npm", "install", "--prefix", prefix, "--no-save", "--ignore-scripts",
                        "--cache", BUILD/"npm-cache", "--no-fund", "--no-audit", "marked@15.0.12"], check=True)
    src = ROOT/"docs/design.md"
    html = subprocess.check_output([cli, src], text=True)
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
    final = record["rows"][-1]["flags"]
    stats = "".join(f"<div><b>{n}</b>{s}</div>" for n, s in [
        (final, "实机完成旗数"), (record["film"]["decks"], "轮选卡"),
        (record["film"]["waves"], "波进攻"), (record["film"]["confirmed"].get("fire", 0), "次确认开炮")])
    result = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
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
</script></body></html>"""
    dest = ROOT/"dist/design.html"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(result)
    print(dest)


if __name__ == "__main__":
    main()
