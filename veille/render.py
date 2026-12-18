"""Génère le site : une seule page HTML, filtrable, sans dépendance externe."""
from __future__ import annotations

import html
import json
from pathlib import Path

from . import config

CATEGORIES = [config.REGLEMENTATION, config.JURISPRUDENCE, config.RECOMMANDATIONS, config.ETUDES]

PAGE = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>Veille santé au travail</title>
<style>
:root{--bg:#fafaf8;--fg:#1d1d1b;--muted:#6b6b66;--line:#e4e3de;--card:#fff;--accent:#1f5f8b}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--fg:#ecebe6;--muted:#9a9993;--line:#2c2c2a;--card:#1e1e1c;--accent:#7fb6dc}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:14px 20px;z-index:2}
h1{font-size:19px;margin:0 0 10px}main{max-width:860px;margin:0 auto;padding:8px 20px 60px}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.chip{border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:99px;padding:4px 12px;font-size:14px;cursor:pointer}
.chip[aria-pressed=true]{background:var(--accent);border-color:var(--accent);color:#fff}
input[type=search]{flex:1;min-width:180px;padding:6px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);font-size:14px}
h2{font-size:14px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em;margin:28px 0 8px}
article{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:8px 0}
article a{color:var(--fg);font-weight:600;text-decoration:none}article a:hover{color:var(--accent);text-decoration:underline}
.meta{font-size:13px;color:var(--muted);margin-bottom:4px}.cat{color:var(--accent);font-weight:600}
.sum{margin:6px 0 0;font-size:15px;white-space:pre-line}.alert{background:var(--card);border:1px solid #c0392b;border-left-width:4px;border-radius:8px;padding:8px 12px;margin:12px 0;font-size:14px}.empty{color:var(--muted);padding:40px 0;text-align:center}
footer{font-size:12px;color:var(--muted);margin-top:40px}
</style></head><body>
<header><h1>Veille santé au travail</h1>
<div class="bar" id="cats"></div>
<div class="bar" style="margin-top:8px"><input type="search" id="q" placeholder="Rechercher (amiante, inaptitude, VLEP…)"></div>
</header>
<main><div id="alerts"></div><div id="list"></div><footer id="foot"></footer></main>
<script>
const ITEMS=__ITEMS__, CATS=__CATS__, STATE=__STATE__;
let cat=null;
const $=s=>document.querySelector(s), esc=s=>(s||"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function chips(){const b=$("#cats");b.innerHTML="";[null,...CATS].forEach(c=>{const e=document.createElement("button");e.className="chip";
e.textContent=c||"Tout";e.setAttribute("aria-pressed",c===cat);e.onclick=()=>{cat=c;chips();draw()};b.appendChild(e)})}
function fmt(d){return new Date(d+"T12:00:00").toLocaleDateString("fr-FR",{weekday:"long",day:"numeric",month:"long",year:"numeric"})}
function draw(){const q=$("#q").value.trim().toLowerCase();let last="",h="";
const xs=ITEMS.filter(i=>(!cat||i.category===cat)&&(!q||(i.title+" "+(i.summary||"")+" "+i.source).toLowerCase().includes(q)));
for(const i of xs){if(i.date!==last){h+=`<h2>${fmt(i.date)}</h2>`;last=i.date}
h+=`<article><div class="meta"><span class="cat">${esc(i.category)}</span> · ${esc(i.source)}</div>
<a href="${esc(i.url)}" target="_blank" rel="noopener">${esc(i.title)}</a>${i.summary?`<p class="sum">${esc(i.summary)}</p>`:""}</article>`}
$("#list").innerHTML=h||'<p class="empty">Aucun élément.</p>'}
$("#alerts").innerHTML=(STATE.alerts||[]).map(a=>`<div class="alert">⚠️ ${esc(a)}</div>`).join("");$("#q").oninput=draw;chips();draw();
$("#foot").textContent="Dernière mise à jour : "+new Date(STATE.last_run).toLocaleString("fr-FR")+" · "+ITEMS.length+" éléments · Résumés générés par IA : vérifier la source avant toute décision.";
</script></body></html>"""


def render(items: list[dict], state: dict, out: Path) -> None:
    out.mkdir(exist_ok=True)
    public = [{k: i.get(k) for k in ("title", "url", "date", "source", "category", "summary")} for i in items]
    dump = lambda o: json.dumps(o, ensure_ascii=False).replace("</", "<\\/")
    page = (PAGE.replace("__ITEMS__", dump(public)).replace("__CATS__", dump(CATEGORIES))
                .replace("__STATE__", dump({"last_run": state.get("last_run"), "alerts": state.get("alerts", [])})))
    (out / "index.html").write_text(page, encoding="utf-8")
