#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["scipy>=1.13"]
# ///
"""Build anonymised data.json for time-use-charts/index.html.

Inputs (private, on graphene; never published):
  ~/code/tds-network-games/.private/realtime/time-use-charts/<session>/  room events, submissions
  ~/code/exam/.private/ga4-q3-grading-2026-12-02/                     rubric, aliases, idea audit
  ~/r2/files/pages/tds-2026-09-ga4-q3-time-use-charts/                public anonymised gallery
Output: ../data.json (no emails, no room ids; posters use public gallery ids P001..P206).
Poster images are served from the public gallery on files.s-anand.net, not copied here.
Prints the headline numbers so they can be checked against the narrative.
"""

import csv
import json
import statistics as st
from datetime import datetime
from pathlib import Path

from scipy.stats import pearsonr, spearmanr

csv.field_size_limit(10**9)
HOME = Path.home()
GAME = HOME / "code/tds-network-games/.private/realtime/time-use-charts"
GRADE = HOME / "code/exam/.private/ga4-q3-grading-2026-12-02"
GALLERY = HOME / "r2/files/pages/tds-2026-09-ga4-q3-time-use-charts"
OUT = Path(__file__).resolve().parent.parent
SESSIONS = sorted(p.name for p in GAME.iterdir() if p.is_dir())
ROLES = ["designer", "writer", "reviewer"]


def tsv(path):
    return list(csv.DictReader(open(path, encoding="utf-8"), delimiter="\t"))


def ms(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000


def r1(x):
    return None if x is None else round(x, 1)


# ---- public gallery (anonymised) and private joins ----
public = json.load(open(GALLERY / "results.json"))
alias = json.load(open(GRADE / "gallery-build/aliases.private.json"))["posters"]
rubric = {r["room_id"]: alias[r["poster_id"]] for r in tsv(GRADE / "poster-final-rubric.tsv")}
pitches = tsv(GRADE / "idea-audit/pitch-evaluations.private.tsv")
decisions = tsv(GRADE / "idea-audit/room-decisions.tsv")

# ---- rooms: event timelines in minutes from session start ----
rooms, room_info = [], {}
for si, session in enumerate(SESSIONS):
    start = json.load(open(GAME / session / "session.json"))["config"]["starts_at"]
    subs = {json.loads(l)["room_id"]: json.loads(l) for l in open(GAME / session / "submissions.jsonl")}
    for path in sorted((GAME / session / "rooms").glob("*.events.jsonl")):
        rid = path.name.removesuffix(".events.jsonl")
        sub, events = subs[rid], [json.loads(l) for l in open(path)]
        mins = lambda t: (t - start) / 60000
        first_idea, voted = {}, set()
        for e in events:
            if e["type"] == "idea" and e["data"].get("text", "").strip():
                first_idea.setdefault(e["actor"], mins(e["at"]))
            if e["type"] == "vote":
                voted.add(e["actor"])
        consensus = mins(ms(sub["consensus_at"])) if sub.get("consensus_at") else None
        submitted = mins(ms(sub["submitted"]["at"])) if sub.get("submitted") else None
        chat = [0] * 46
        for e in events:
            if e["type"] == "chat":
                chat[min(45, int(mins(e["at"])))] += 1
        images = [r1(mins(e["at"])) for e in events if e["type"] == "image"]
        writes = [mins(e["at"]) for e in events if e["type"] == "text"]
        reviews = [mins(e["at"]) for e in events if e["type"] == "feedback"]
        pre_msgs = sum(1 for e in events if e["type"] == "chat" and consensus and mins(e["at"]) < consensus)
        all_ideas = all(m["idea_submitted"] for m in sub["members"])
        room = {
            "s": si,
            "t": sub["theme"],
            "n": sub["size"],
            "ideas": [r1(first_idea[k]) for k in sorted(first_idea)],
            "c": r1(consensus),
            "img": images,
            "w": r1(min(writes)) if writes else None,
            "rv": r1(min(reviews)) if reviews else None,
            "sub": r1(submitted),
            "chat": chat,
            "pre": pre_msgs,
            "all": all_ideas,
            "silent": len(sub["members"]) - len(voted),
            "p": rubric.get(rid) if submitted else None,
            "role": ROLES[sub["selected_seat"]] if sub.get("selected_seat") is not None else None,
        }
        rooms.append(room)
        room_info[rid] = room

# ---- posters ----
pos = {s["id"]: s for s in public["stories"]}
proom = {r["p"]: r for r in rooms if r["p"]}
posters = []
for s in public["stories"]:
    r, w = proom[s["id"]], s["weighted"]
    posters.append({
        "id": s["id"], "theme": s["theme"], "title": s["title"], "sub": s["subtitle"], "text": s["narrative"],
        "ai": s["ai_story"],
        "pref": round(w["preference"] / 40 * 100), "uniq": round(w["uniqueness"] / 30 * 100),
        "comp": round(w["comprehension"] / 30 * 100), "total": round(s["score"] * 10, 1),
        "wins": s["wins"], "losses": s["losses"], "ties": s["ties"], "readers": s["readers"],
        "near": s["nearest"]["id"], "sim": round(s["nearest"]["similarity"] * 100, 1),
        "pre": r["pre"], "c": r["c"], "sub_at": r["sub"], "uploads": len(r["img"]),
        "first_img": r1(min(r["img"]) - r["c"]) if r["img"] and r["c"] else None,
    })
assert len(posters) == 206 and len(proom) == 206

# ---- ideas (no text; numbers only) ----
QUOTED = {"work without pay": "“work without pay”", "kitchen sink": "“a woman getting drown in a spiral inside the kitchen sink”"}
ideas = []
for p in pitches:
    label = next((v for k, v in QUOTED.items() if k in p["text"].lower() and len(p["text"]) < 120), None)
    ideas.append({
        "nov": round(float(p["novelty"]) * 100, 2), "q": round(float(p["score"]) / 20 * 100),
        "o": round(float(p["originality"]) / 4 * 100), "ch": p["chosen"] == "True",
        "role": p["role"], "t": p["theme"], **({"label": label} if label else {}),
    })

# ---- headline statistics (printed for verification) ----
S = {}
S["rooms"] = len(rooms)
S["consensus"] = sum(r["c"] is not None for r in rooms)
S["submitted"] = sum(r["sub"] is not None for r in rooms)
full = [r for r in rooms if r["all"] and r["n"] == 3]
part = [r for r in rooms if not (r["all"] and r["n"] == 3)]
S["full_done"], S["full_n"] = sum(r["sub"] is not None for r in full), len(full)
S["part_done"], S["part_n"] = sum(r["sub"] is not None for r in part), len(part)
nocons = [r for r in rooms if r["c"] is None]
S["nocons"], S["nocons_silent"] = len(nocons), sum(r["silent"] > 0 for r in nocons)
S["msgs"] = sum(sum(r["chat"]) for r in rooms)

# selection by within-room submission order (rooms reaching consensus with 3 non-blank ideas)
by_room = {}
for p in pitches:
    by_room.setdefault(p["room"], []).append(p)
order = [0, 0, 0]
role_sel = {k: [0, 0] for k in ROLES}
eligible = 0
for rid, ps in by_room.items():
    if len(ps) != 3 or ps[0]["consensus"] != "True":
        continue
    eligible += 1
    for i, p in enumerate(sorted(ps, key=lambda p: float(p["idea_at"]))):
        order[i] += p["chosen"] == "True"
    for p in ps:
        role_sel[p["role"]][0] += p["chosen"] == "True"
        role_sel[p["role"]][1] += 1
S["order_n"] = eligible
S["order"] = [round(x / eligible * 100) for x in order]
S["role_sel"] = {k: round(a / b * 100) for k, (a, b) in role_sel.items()}

# persuasion signals before the first vote (first_pitch flags) and overall
def rate(rows, key):
    yes = [p for p in rows if float(p[key]) > 0]
    no = [p for p in rows if float(p[key]) == 0]
    pct = lambda xs: round(sum(p["chosen"] == "True" for p in xs) / len(xs) * 100)
    return {"yes": pct(yes), "no": pct(no), "n_yes": len(yes)}

cons = [p for p in pitches if p["consensus"] == "True"]
S["ready"] = rate(cons, "ready")
S["source"] = rate(cons, "source")
S["challenge"] = rate(cons, "challenge")

# editorial decisions
dec = [d for d in decisions]
S["dec_n"] = len(dec)
S["dec_random"] = round(st.mean(float(d["random"]) for d in dec) / 20 * 100)
S["dec_actual"] = round(st.mean(float(d["actual"]) for d in dec) / 20 * 100)
S["dec_best"] = round(st.mean(float(d["best"]) for d in dec) / 20 * 100)
S["dec_better_rejected"] = sum(float(d["delta"]) > 0 for d in dec)
S["dec_tied"] = sum(float(d["delta"]) == 0 for d in dec)
S["dec_robust"] = sum(d["robust"] == "True" for d in dec)
S["dec_strong"] = sum(float(d["delta"]) >= 3 for d in dec)  # 3/20 = 15 pp

# uniqueness flaw
nov = [float(p["novelty"]) for p in pitches]
S["nov_q_rho"] = round(spearmanr(nov, [float(p["score"]) for p in pitches]).statistic, 2)
S["nov_o_rho"] = round(spearmanr(nov, [float(p["originality"]) for p in pitches]).statistic, 2)

# poster criteria correlations
P = {k: [p[k] for p in posters] for k in ("pref", "uniq", "comp", "total")}
S["r_pref_comp"] = round(pearsonr(P["pref"], P["comp"]).statistic, 2)
S["r_pref_uniq"] = round(pearsonr(P["pref"], P["uniq"]).statistic, 2)
S["r_uniq_comp"] = round(pearsonr(P["uniq"], P["comp"]).statistic, 2)

# process vs quality (Spearman with total poster score)
def rho(key):
    xs = [(p[key], p["total"]) for p in posters if p[key] is not None]
    return round(spearmanr(*zip(*xs)).statistic, 2)

S["rho_pre"] = rho("pre")
S["rho_uploads"] = rho("uploads")
S["rho_sub"] = rho("sub_at")
S["rho_first_img"] = rho("first_img")
S["rho_consensus"] = rho("c")
S["median_c"] = r1(st.median(r["c"] for r in rooms if r["c"]))
S["median_sub"] = r1(st.median(r["sub"] for r in rooms if r["sub"]))
S["median_msgs"] = st.median(sum(r["chat"]) for r in rooms if r["sub"])
S["comp_ge3"] = round(sum(p["comp"] >= 75 for p in posters) / len(posters) * 100)

# messages-before-consensus quartile bins vs poster score
bins = [(0, 4), (5, 9), (10, 16), (17, 10**6)]
S["pre_bins"] = [
    {"lo": lo, "hi": hi, "n": len(xs), "score": round(st.mean(xs), 1)}
    for lo, hi in bins
    for xs in [[p["total"] for p in posters if lo <= p["pre"] <= hi]]
]

# ---- curated "be the editor" rounds: public poster for the chosen idea + anonymised rejected pitches ----
EDITOR_ROOMS = [
    "time-use-charts-20261113-1800--r026",
    "time-use-charts-20261112-2100--r062",
    "time-use-charts-20261113-1800--r028",
    "time-use-charts-20261112-2100--r030",
    "time-use-charts-20261112-2100--r071",
]
def trim(text, n=230):
    text = " ".join(text.replace("*", "").replace("#", "").split())
    return text if len(text) <= n else text[: text.rfind(" ", 0, n)] + "…"

rounds = []
for rid in EDITOR_ROOMS:
    ps = sorted(by_room[rid], key=lambda p: float(p["idea_at"]))
    rounds.append({
        "theme": ps[0]["theme"], "poster": room_info[rid]["p"],
        "pitches": [{"role": p["role"], "text": trim(p["text"]), "q": round(float(p["score"]) / 20 * 100),
                     "chosen": p["chosen"] == "True", "words": int(float(p["pre_words"]))} for p in ps],
    })

json.dump({"stats": S, "posters": posters, "rooms": rooms, "ideas": ideas, "rounds": rounds},
          open(OUT / "data.json", "w"), separators=(",", ":"), ensure_ascii=False)
print(json.dumps(S, indent=1))
print("data.json", (OUT / "data.json").stat().st_size, "bytes")
