"""Behavioral-diversity demo for the prototype patient policy.

  python -m population.policy_demo [--patients data/generated/patients.json] [--samples 100] [--seed 42]

1. Picks 3 patients with contrasting profiles by a rule (farthest-first on all 14 trait values,
   nulls treated as 0.5), not by eye.
2. Presents each with the same agent message in several conversation contexts.
3. Computes the exact action distribution and samples the next action N times.
4. Writes data/generated/policy_demo.html (offline, inline SVG) and policy_demo.json.

All probabilities are UNCALIBRATED PROTOTYPE ASSUMPTIONS from behavior_policy.DEFAULT_WEIGHTS.
"""
from __future__ import annotations

import argparse
import html
import json
import random
import sys
from collections import Counter
from pathlib import Path

from population import behavior_policy as BP
from population import conversational as C

# Same agent text for every patient within a context; contexts differ in message and turn.
def _h(*pairs):
    """Explicit prior turns: ("agent", text) or ("patient", action)."""
    return [{"role": r, "text": v} if r == "agent" else {"role": r, "text": "(earlier reply)", "action": v} for r, v in pairs]


CHECKIN = "Hi, this is the care team following up after your discharge. How have you been feeling?"
CONTEXTS = [
    {"id": "checkin", "label": "Opening check-in (turn 0)", "turn_index": 0, "disclosed": False,
     "message": "Hi, this is the care team from the hospital following up after your discharge. "
                "How have you been feeling since you got home?"},
    {"id": "barrier", "label": "Open barrier question (turn 1)", "turn_index": 1, "disclosed": False, "history": _h(("agent", CHECKIN), ("patient", "answer_directly")),
     "message": "Is there anything that might make it hard for you to get to your follow-up appointment, "
                "like transportation, cost or your schedule?"},
    {"id": "jargon", "label": "Jargon-heavy recommendation (turn 2)", "turn_index": 2, "disclosed": False, "history": _h(("agent", CHECKIN), ("patient", "answer_directly"),
                                                         ("agent", "Okay, good."), ("patient", "answer_directly")),
     "message": "You should schedule your ambulatory follow-up and maintain regimen adherence. Does that make sense?"},
    {"id": "teachback", "label": "Teach-back after barrier disclosed (turn 3)", "turn_index": 3, "disclosed": True, "history": _h(("agent", CHECKIN), ("patient", "answer_directly"),
                                                       ("agent", "Anything making follow-up hard?"), ("patient", "disclose_concern")),
     "message": "Thank you for telling me about that. To make sure I explained things clearly, "
                "can you tell me in your own words what you'll do next?"},
    {"id": "closing", "label": "Rushed closing after repeated confusion (turn 8)", "turn_index": 8, "disclosed": False,
     "history": _h(("agent", CHECKIN), ("patient", "answer_directly"), ("agent", "(jargon)"), ("patient", "ask_clarification"),
                   ("agent", "(jargon)"), ("patient", "express_uncertainty"), ("agent", "(jargon)"), ("patient", "ask_clarification")),
     "message": "We're almost out of time. Please call to book your appointment. Have a good day!"},
]


def _vector(p: dict, conv: dict) -> list[float]:
    t = {**p["behavior"], **conv}
    return [0.5 if t.get(k) is None else float(t[k]) for k in BP.TRAITS]


def pick_contrasting(patients: list[dict], side: dict, k: int = 3) -> list[dict]:
    vecs = {p["patient_id"]: _vector(p, side.get(p["patient_id"], {})) for p in patients}
    d = lambda a, b: sum((x - y) ** 2 for x, y in zip(vecs[a], vecs[b])) ** 0.5
    ids = [p["patient_id"] for p in patients]
    a, b = max(((x, y) for i, x in enumerate(ids) for y in ids[i + 1:]), key=lambda xy: d(*xy))
    chosen = [a, b]
    while len(chosen) < min(k, len(ids)):
        chosen.append(max((i for i in ids if i not in chosen), key=lambda i: min(d(i, c) for c in chosen)))
    by_id = {p["patient_id"]: p for p in patients}
    return [by_id[i] for i in chosen]


def _tv(p: dict, q: dict) -> float:
    return 0.5 * sum(abs(p[a] - q[a]) for a in BP.ACTIONS)


def run(patients_path: str, samples: int = 100, seed: int = 42) -> dict:
    patients = json.loads(Path(patients_path).read_text())
    side = C.load_sidecar(patients_path)
    chosen = pick_contrasting(patients, side)
    results = []
    for ci, ctx in enumerate(CONTEXTS):
        row = {"context": ctx, "patients": []}
        for p in chosen:
            pid = p["patient_id"]
            state = BP.initial_state(p)
            state["turn_index"] = ctx["turn_index"]
            if ctx["disclosed"]:
                state["disclosed_facts"] = list(p["knowledge"]["private_facts"])
            history = ctx.get("history", [])
            dist, info = BP.action_distribution(p, state, history, ctx["message"], conversational=side.get(pid))
            rng = random.Random(BP.run_seed(seed, f"{pid}:{ctx['id']}"))
            counts = Counter(BP.decide(p, state, history, ctx["message"], rng, conversational=side.get(pid)).action
                             for _ in range(samples))
            row["patients"].append({"patient_id": pid, "distribution": dist, "counts": dict(counts),
                                    "eligible": info["eligible"], "signals": info["signals"],
                                    "assumptions": info["assumptions"]})
        results.append(row)
    # Quantify persona vs context effects with total-variation distance between exact distributions.
    persona_tv = {r["context"]["id"]: {f"{a['patient_id']} vs {b['patient_id']}": round(_tv(a["distribution"], b["distribution"]), 3)
                                       for i, a in enumerate(r["patients"]) for b in r["patients"][i + 1:]} for r in results}
    context_tv = {}
    for j, p in enumerate(chosen):
        dists = [r["patients"][j]["distribution"] for r in results]
        ids = [r["context"]["id"] for r in results]
        context_tv[p["patient_id"]] = {f"{ids[a]} vs {ids[b]}": round(_tv(dists[a], dists[b]), 3)
                                       for a in range(len(ids)) for b in range(a + 1, len(ids))}
    return {
        "note": "UNCALIBRATED PROTOTYPE heuristic probabilities (behavior_policy.DEFAULT_WEIGHTS); not fitted or validated",
        "policy_version": BP.POLICY_VERSION, "samples": samples, "seed": seed, "source": patients_path,
        "chosen": [{"patient_id": p["patient_id"], "display_name": p["display_name"], "behavior": p["behavior"],
                    "conversational": side.get(p["patient_id"], {}),
                    "behavior_source": p["provenance"]["behavior_source"]} for p in chosen],
        "results": results, "persona_tv": persona_tv, "context_tv": context_tv,
    }


# ---------------------------------------------------------------------------
# HTML rendering (inline SVG, offline). Palette: dataviz reference categorical slots 1-3
# (validated all-pairs for 3 series, light and dark).
# ---------------------------------------------------------------------------
LABEL = {a: a.replace("_", " ") for a in BP.ACTIONS}


def _global_scale(results: list[dict], n: int) -> float:
    m = max(max(max(p["distribution"].values()), max(p["counts"].values(), default=0) / n)
            for r in results for p in r["patients"])
    return 1.0 if m > 0.75 else 0.75 if m > 0.5 else 0.5


def _panel_svg(row: dict, n: int, scale: float) -> str:
    pats = row["patients"]
    W, left, right, top, rowh, barh, gap = 640, 190, 70, 22, 30, 7, 2
    H = top + rowh * len(BP.ACTIONS) + 26
    plot_w = W - left - right
    x = lambda v: left + plot_w * v / scale
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Action distribution, {html.escape(row["context"]["label"])}">']
    for t in [0, scale / 2, scale]:
        out.append(f'<line class="grid" x1="{x(t):.1f}" x2="{x(t):.1f}" y1="{top - 6}" y2="{H - 22}"/>'
                   f'<text class="tick" x="{x(t):.1f}" y="{H - 8}" text-anchor="middle">{t:.0%}</text>')
    for i, a in enumerate(BP.ACTIONS):
        y0 = top + i * rowh
        inelig = all(a not in p["eligible"] for p in pats)
        out.append(f'<text class="axis{" inelig" if inelig else ""}" x="{left - 8}" y="{y0 + rowh / 2 + 4}" text-anchor="end">'
                   f'{html.escape(LABEL[a])}</text>'
                   + (f'<text class="tick" x="{left + 6}" y="{y0 + rowh / 2 + 4}">ineligible in this context (hard rule): p = 0</text>' if inelig else ""))
        for j, p in enumerate(pats):
            pr = p["distribution"][a]
            obs = p["counts"].get(a, 0) / n
            yb = y0 + 3 + j * (barh + gap)
            w = max(0.0, x(pr) - left)
            tip = (f"{p['patient_id']} · {LABEL[a]}: exact p={pr:.3f}, observed {p['counts'].get(a, 0)}/{n}"
                   + ("" if a in p["eligible"] else " · ineligible (hard rule)"))
            out.append(f'<g class="mark"><title>{html.escape(tip)}</title>'
                       f'<rect class="hit" x="{left}" y="{yb - 1}" width="{plot_w}" height="{barh + 2}"/>'
                       + (f'<rect class="s{j + 1}" x="{left}" y="{yb}" width="{w:.1f}" height="{barh}" rx="2"/>' if w > 0 else "")
                       + (f'<circle class="obs" cx="{x(obs):.1f}" cy="{yb + barh / 2}" r="3.2"/>' if p["counts"].get(a) else "")
                       + "</g>")
    out.append("</svg>")
    return "".join(out)


def render_html(r: dict) -> str:
    n = r["samples"]
    names = [f'{c["display_name"]} ({c["patient_id"]})' for c in r["chosen"]]
    legend = "".join(f'<span class="key"><i class="sw s{j + 1}"></i>{html.escape(nm)}</span>' for j, nm in enumerate(names))
    legend += '<span class="key"><i class="dot"></i>observed share in samples</span>'
    patient_traits = [{**c["behavior"], **c["conversational"]} for c in r["chosen"]]
    trait_rows = []
    for trait in BP.TRAITS:
        cells = [f"<td>{html.escape(trait.replace('_', ' '))}</td>"]
        for traits in patient_traits:
            value = traits.get(trait)
            formatted = "null" if value is None else f"{value:.2f}"
            cells.append(f"<td>{formatted}</td>")
        trait_rows.append(f"<tr>{''.join(cells)}</tr>")
    traits_rows = "".join(trait_rows)
    scale = _global_scale(r["results"], n)
    maxp = max(max(p["distribution"].values()) for row in r["results"] for p in row["patients"])
    panels = []
    for row in r["results"]:
        ctx = row["context"]
        sig = [k for k, v in row["patients"][0]["signals"].items() if v]
        tv = r["persona_tv"][ctx["id"]]
        table = "".join(
            f"<tr><td>{html.escape(LABEL[a])}</td>" + "".join(
                f"<td>{p['distribution'][a]:.3f}</td><td>{p['counts'].get(a, 0)}</td>" for p in row["patients"]) + "</tr>"
            for a in BP.ACTIONS)
        panels.append(f"""
<section class="panel"><h3>{html.escape(ctx['label'])}</h3>
<p class="msg">Agent: “{html.escape(ctx['message'])}”</p>
<p class="meta">Earlier patient actions: {html.escape(', '.join(t['action'] for t in ctx.get('history', []) if t['role'] == 'patient') or 'none (first turn)')}</p>
<p class="meta">Signals detected (mock keyword classifier): {html.escape(', '.join(sig) or 'none')}
{' · barrier already disclosed, so disclose_concern is ineligible' if ctx['disclosed'] else ''}
· persona difference (total variation): {html.escape(', '.join(f'{k.split(" vs ")[0][-3:]}–{k.split(" vs ")[1][-3:]} {v}' for k, v in tv.items()))}</p>
{_panel_svg(row, n, scale)}
<details><summary>Table view</summary><table><tr><th>action</th>{''.join(f'<th>{html.escape(c["patient_id"][-3:])} p</th><th>{html.escape(c["patient_id"][-3:])} n/{n}</th>' for c in r["chosen"])}</tr>{table}</table></details>
</section>""")
    ctx_tv = "".join(f"<tr><td>{html.escape(pid)}</td><td>{min(d.values()):.2f}–{max(d.values()):.2f}</td></tr>" for pid, d in r["context_tv"].items())
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Patient policy: behavioral diversity demo</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
.viz-root{{color-scheme:light;--surface-1:#fff;--bg:#f6f6f4;--text-primary:#191919;--text-secondary:#666;--grid:#e6e6e6;
--s1:#257de0;--s2:#f47230;--s3:#00b894;--obs:#191919;--warn-bg:#fdf1dc;--warn:#8a5300}}
@media (prefers-color-scheme: dark){{:root:where(:not([data-theme="light"])) .viz-root{{color-scheme:dark;--surface-1:#191919;--bg:#111;
--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333;--s1:#338ced;--s2:#e76624;--s3:#00a888;--obs:#efefef;--warn-bg:#3a2a10;--warn:#f2c46d}}}}
body{{margin:0}}.viz-root{{background:var(--bg);color:var(--text-primary);font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;padding:22px;min-height:100vh}}
h1{{font-size:20px;margin:0 0 6px}}h3{{margin:0 0 4px;font-size:15px}}
.banner{{background:var(--warn-bg);color:var(--warn);padding:8px 12px;border-radius:8px;margin:10px 0 14px;font-size:13px}}
.sub,.meta{{color:var(--text-secondary);font-size:12.5px}}.msg{{margin:4px 0;font-style:italic}}
.legend{{display:flex;flex-wrap:wrap;gap:14px;margin:10px 0;position:sticky;top:0;background:var(--bg);padding:6px 0;z-index:1}}
.key{{display:flex;align-items:center;gap:6px;font-size:12.5px}}.sw{{width:14px;height:8px;border-radius:2px;display:inline-block}}
.dot{{width:7px;height:7px;border-radius:50%;background:var(--obs);display:inline-block}}
.s1{{fill:var(--s1);background:var(--s1)}}.s2{{fill:var(--s2);background:var(--s2)}}.s3{{fill:var(--s3);background:var(--s3)}}
.grid{{stroke:var(--grid);stroke-width:1}}.tick,.axis{{fill:var(--text-secondary);font-size:11.5px}}.axis{{fill:var(--text-primary)}}
.axis.inelig{{fill:var(--text-secondary);font-style:italic}}
.obs{{fill:var(--obs);stroke:var(--surface-1);stroke-width:1.5}}.hit{{fill:transparent}}.mark:hover .hit{{fill:var(--grid);opacity:.5}}
.panels{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(560px,100%),1fr));gap:16px}}
.panel,.card{{background:var(--surface-1);border-radius:10px;padding:14px;border:1px solid var(--grid)}}
svg{{width:100%;height:auto;display:block;margin-top:6px}}
table{{border-collapse:collapse;font-size:12px;margin-top:6px}}td,th{{padding:3px 8px;border-bottom:1px solid var(--grid);text-align:right}}
td:first-child,th:first-child{{text-align:left}}details{{margin-top:6px}}summary{{cursor:pointer;color:var(--text-secondary);font-size:12.5px}}
.top{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(380px,100%),1fr));gap:16px;margin-bottom:16px}}
</style></head><body><div class="viz-root">
<h1>Patient behavioral policy: action distributions</h1>
<div class="sub">Source: {html.escape(r['source'])} · policy {html.escape(r['policy_version'])} · {n} samples per patient per context · seed {r['seed']}</div>
<div class="banner"><b>Uncalibrated prototype assumptions.</b> Bars are exact probabilities from hand-authored heuristic weights; dots are the share of {n} seeded samples. Nothing here is fitted to or validated against real patient conversations. Conversational attributes are assumed, not survey-derived.</div>
<div class="top">
<div class="card"><h3>Three contrasting patients</h3><div class="sub">Chosen by farthest-first distance over all 14 trait values (nulls = 0.5)</div>
<table><tr><th>trait</th>{''.join(f'<th>{html.escape(c["patient_id"][-3:])}</th>' for c in r['chosen'])}</tr>{traits_rows}</table></div>
<div class="card"><h3>What changes the distribution</h3>
<p class="sub">Total-variation distance between exact distributions (0 = identical, 1 = no overlap).</p>
<p><b>Across patients, same context:</b> see each panel's header.</p>
<table><tr><th>patient</th><th>range across context pairs</th></tr>{ctx_tv}</table>
<p class="sub">Highest single-action probability across all patients and contexts: <b>{maxp:.2f}</b>. Below 1, so the same persona in the same context still produces different actions across simulations.</p>
<p class="sub">Held fixed per patient: trust, distress and understanding stay at their initial values (from medical trust, anxiety and 0.25). Only the agent message, turn index, earlier turns and disclosed facts vary by context. All panels share one x-scale.</p></div>
</div>
<div class="legend">{legend}</div>
<div class="panels">{''.join(panels)}</div>
</div></body></html>"""


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Behavioral-diversity demo for the prototype patient policy.")
    p.add_argument("--patients", default="data/generated/patients.json")
    p.add_argument("--samples", type=int, default=100)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--output", default="data/generated/policy_demo.html")
    a = p.parse_args(argv)
    if not Path(a.patients).is_file():
        print(f"error: patients file not found: {a.patients}", file=sys.stderr)
        return 2
    r = run(a.patients, a.samples, a.seed)
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html(r))
    out.with_suffix(".json").write_text(json.dumps(r, indent=2))
    print(f"chosen: {[c['patient_id'] for c in r['chosen']]}")
    for ctx, tv in r["persona_tv"].items():
        print(f"  {ctx:10s} persona TV: {tv}")
    for pid, tv in r["context_tv"].items():
        print(f"  {pid} context TV range: {min(tv.values()):.2f}-{max(tv.values()):.2f}")
    print(f"wrote {out.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
