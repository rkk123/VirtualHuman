"""Developer viewer for generated patients (Person 1 inspection tool, not the product UI).

  python -m population.viewer [--input data/generated/patients.json] [--output data/generated/viewer.html]

Writes one self-contained static HTML file (no server, no network) with the
patient JSON embedded. The product UI lives in ui/ (Person 3).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from population.contract import validate_profiles

TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Virtual patient viewer</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1f;--mute:#6b6b70;--line:#e4e4e0;--acc:#2f5d8a;--warn:#9a5b00;--priv:#7a2e3a}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:var(--bg);color:var(--ink)}
header{padding:14px 22px;border-bottom:1px solid var(--line);background:var(--card);display:flex;gap:16px;align-items:baseline;flex-wrap:wrap}
header h1{font-size:17px;margin:0}.badge{font-size:12px;padding:2px 8px;border-radius:10px;background:#fdf1dc;color:var(--warn);border:1px solid #f0d9ae}
.wrap{display:grid;grid-template-columns:290px 1fr;min-height:calc(100vh - 52px)}
nav{border-right:1px solid var(--line);background:var(--card);overflow:auto}
nav input{width:calc(100% - 24px);margin:12px;padding:7px 9px;border:1px solid var(--line);border-radius:6px;font:inherit}
.item{padding:10px 14px;border-top:1px solid var(--line);cursor:pointer}.item:hover{background:#f2f4f7}.item.on{background:#e9eff6;border-left:3px solid var(--acc);padding-left:11px}
.item b{display:block}.item small{color:var(--mute)}
main{padding:22px;overflow:auto;max-width:1100px;min-width:0}
@media (max-width:900px){.wrap{grid-template-columns:210px 1fr}.trait{grid-template-columns:120px 1fr 40px}dl{grid-template-columns:95px 1fr}}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px}
.card h3{margin:0 0 10px;font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:var(--mute)}
h2{margin:0 0 4px}.sub{color:var(--mute);margin-bottom:16px}
.trait{display:grid;grid-template-columns:150px 1fr 44px;gap:10px;align-items:center;margin:7px 0}
.bar{height:9px;background:#eceae5;border-radius:5px;overflow:hidden}.bar i{display:block;height:100%;background:var(--acc)}
.null{color:var(--mute);font-style:italic;font-size:12px}.src{grid-column:1/-1;color:var(--mute);font-size:11.5px;margin:-4px 0 4px}
ul{margin:0;padding-left:18px}li{margin:3px 0}
.k-priv li{color:var(--priv)}.k-unc li{color:var(--warn)}
.chips span{display:inline-block;background:#eef1f5;border-radius:12px;padding:2px 9px;margin:2px 4px 2px 0;font-size:12.5px}
.chips.bar-chips span{background:#f7e8ea;color:var(--priv)}
dl{display:grid;grid-template-columns:130px 1fr;gap:4px 10px;margin:0}dt{color:var(--mute)}dd{margin:0}
details{margin-top:16px}pre{background:#fbfbfa;border:1px solid var(--line);border-radius:8px;padding:12px;overflow:auto;font-size:12px}
.legend{font-size:12px;color:var(--mute);margin-top:6px}
</style></head><body>
<header><h1>Virtual patient viewer</h1><span class="badge">SYNTHETIC DATA. Not real patients.</span>
<span class="sub" id="meta"></span></header>
<div class="wrap"><nav><input id="q" placeholder="Filter by id, condition, barrier…"><div id="list"></div></nav><main id="detail"></main></div>
<script>
const PATIENTS = __DATA__;
const TRAITS=["health_literacy_proxy","medical_trust","anxiety","information_seeking","self_efficacy","digital_engagement","disclosure_propensity"];
const esc=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const ul=(xs,cls="")=>xs.length?`<ul class="${cls}">${xs.map(x=>`<li>${esc(x)}</li>`).join("")}</ul>`:'<span class="null">none</span>';
const chips=(xs,cls="")=>`<div class="chips ${cls}">${xs.map(x=>`<span>${esc(x)}</span>`).join("")||'<span class="null">none</span>'}</div>`;
let sel=0;
document.getElementById("meta").textContent=`${PATIENTS.length} patients, source file __SRC__`;
function list(){
  const q=document.getElementById("q").value.toLowerCase();
  document.getElementById("list").innerHTML=PATIENTS.map((p,i)=>({p,i})).filter(({p})=>!q||JSON.stringify([p.patient_id,p.clinical.conditions,p.clinical.barriers]).toLowerCase().includes(q))
   .map(({p,i})=>`<div class="item ${i===sel?"on":""}" data-i="${i}"><b>${esc(p.display_name)}</b><small>${esc(p.patient_id)} · ${p.clinical.age_years}y · ${esc(p.clinical.barriers.join(", "))}</small></div>`).join("");
  document.querySelectorAll(".item").forEach(el=>el.onclick=()=>{sel=+el.dataset.i;list();show();});
}
function show(){
  const p=PATIENTS[sel];if(!p){document.getElementById("detail").innerHTML="<p>No patients.</p>";return;}
  const c=p.clinical,b=p.behavior,k=p.knowledge,pv=p.provenance;
  const traits=TRAITS.map(t=>{const v=b[t];return `<div class="trait"><span>${t.replace(/_/g," ")}</span>${v==null?'<span class="null">null (not measured)</span><span></span>':`<div class="bar"><i style="width:${v*100}%"></i></div><span>${v.toFixed(2)}</span>`}<div class="src">${esc(pv.trait_sources[t]||"")}</div></div>`}).join("");
  document.getElementById("detail").innerHTML=`
  <h2>${esc(p.display_name)}</h2><div class="sub">${esc(p.patient_id)} · scenario <b>${esc(c.scenario_id)}</b> · mode <b>${esc(pv.population_mode)}</b></div>
  <div class="grid">
   <div class="card"><h3>Clinical ground truth</h3><dl>
     <dt>Age</dt><dd>${c.age_years}</dd>
     <dt>Conditions</dt><dd>${chips(c.conditions)}</dd>
     <dt>Symptoms</dt><dd>${chips(c.symptoms)}</dd>
     <dt>Barriers</dt><dd>${chips(c.barriers,"bar-chips")}</dd>
     <dt>Medications</dt><dd>${ul(c.medications.map(m=>`${m.name}: ${m.instructions}`))}</dd>
     <dt>Discharge</dt><dd>${esc(c.discharge_summary)}</dd></dl></div>
   <div class="card"><h3>Behavioral profile</h3>${traits}<div class="legend">0 = low, 1 = high. Engineering proxies, not validated scales.</div></div>
   <div class="card"><h3>Patient knowledge</h3>
     <p><b>Goal:</b> ${esc(k.goal)}</p>
     <p><b>Knows</b></p>${ul(k.known_facts)}
     <p><b>Unsure about</b> <span class="null">(not authoritative)</span></p>${ul(k.uncertain_facts,"k-unc")}
     <p><b>Beliefs</b></p>${ul(k.beliefs)}
     <p><b>Private, withheld at first</b></p>${ul(k.private_facts,"k-priv")}</div>
   <div class="card"><h3>Provenance</h3><dl>
     <dt>Clinical source</dt><dd>${esc(pv.clinical_source)}</dd>
     <dt>Behavior source</dt><dd>${esc(pv.behavior_source)}</dd>
     <dt>Survey cycle</dt><dd>${pv.survey_cycle==null?'<span class="null">none</span>':esc(pv.survey_cycle)}</dd>
     <dt>Population mode</dt><dd>${esc(pv.population_mode)}</dd>
     <dt>Seed</dt><dd>${pv.seed}</dd></dl></div>
  </div>
  <details><summary>Raw JSON</summary><pre>${esc(JSON.stringify(p,null,2))}</pre></details>`;
}
document.getElementById("q").oninput=list;
document.addEventListener("keydown",e=>{if(e.target.id==="q")return;if(e.key==="ArrowDown"||e.key==="j")sel=Math.min(sel+1,PATIENTS.length-1);else if(e.key==="ArrowUp"||e.key==="k")sel=Math.max(sel-1,0);else return;list();show();});
list();show();
</script></body></html>
"""


def render(profiles: list[dict], source: str = "data/generated/patients.json") -> str:
    # Escape "</" so embedded strings can't close the <script> tag.
    data = json.dumps(profiles).replace("</", "<\\/")
    return TEMPLATE.replace("__SRC__", json.dumps(source)[1:-1].replace("`", "")).replace("__DATA__", data)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Render generated patients to a static HTML viewer.")
    p.add_argument("--input", default="data/generated/patients.json")
    p.add_argument("--output", default="data/generated/viewer.html")
    a = p.parse_args(argv)
    try:
        profiles = validate_profiles(json.loads(Path(a.input).read_text()))
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(profiles, a.input))
    print(f"wrote {out.resolve()} ({len(profiles)} patients)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
