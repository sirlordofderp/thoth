"""Version-bound, human-directed finite goal episodes over schema-1 turns."""
import re
from copy import deepcopy
import relation_notebook as book
import relations
from workbench import recommend

ORIGIN = "LIFT goal v1"


def reply(status, text, **fields):
    return dict(origin=ORIGIN, status=status, answer=text, **fields)


def latest(rows):
    return next((row for row in reversed(rows) if "episode" in row["result"]), None)


def active(rows, name):
    _, live, rev = book.ledger(rows)
    return book.snapshot(name, live, rev)


def render(e, event):
    snap = e["base"]
    samples = snap["samples"] + e["observations"]
    family = snap["family"]
    query = e["query"]
    fit = relations.infer(family, samples, query)
    left = e["grant"] - e["spent"]
    d = recommend(family, samples, query, e["menu"], left)
    status = fit["status"]
    if event == "decline":
        status, line = "stopped", "Declined. Reservation released."
    elif event == "invalidate":
        status, line = "historical", "Link evidence changed. Start a new goal explicitly."
    elif status == "conditional":
        line = f"Under these lessons the answer is {fit['values'][0]}."
    elif status == "conflict":
        line = "Conflict between the recorded observations and assumptions."
    elif d["next_input"] is None:
        line = "Unresolved. Stopping because "+d["reason"]+"."
    else:
        status = "pending"
        i = d["next_input"]
        line = (f"What shift does source {i} give? {d['reason'].capitalize()}. "
                "Use reply #N VALUE with this turn number, or decline #N.")
        if d["reason"]!="direct observation" and d.get("immediately_resolved")!="1":
            line += " A useful sequence is possible. Success is not guaranteed."
    e["pending"] = d["next_input"] if status=="pending" else None
    e["reserved"] = int(status=="pending")
    e["remaining"] = left-e["reserved"]
    e["values"] = fit["values"] if status not in ("historical","stopped") else []
    line += (f"\n{e['goal']} under {family} modulo 5, link revision #{snap['revision']}."
             f"\nGranted {e['grant']}   Spent {e['spent']}   Reserved {e['reserved']}   Free {e['remaining']}.")
    return reply(status,line,episode=e,action=event)


def handle(q, rows):
    if not re.match(r"(?:start goal\b|reply #|decline #|correct observation #|goal status$|stop goal$)",q):
        return None
    old = latest(rows)
    e = deepcopy(old["result"]["episode"]) if old else None
    if q.startswith("start goal"):
        m = re.fullmatch(rf"start goal link ({book.NAME}) (.+) using (none|[0-4](?:,[0-4]){{0,4}}) budget ([01248])",q)
        if not m:
            return reply("clarify","Try start goal link orbit shift 3 using 1,2,3 budget 2.")
        if old and old["result"]["status"]=="pending":
            return reply("clarify",f"First reply or decline #{old['id']}.")
        snap = active(rows,m[1])
        if not snap["family"]:
            return reply("clarify","Approve a named link lesson first.")
        try:
            query = relations.parse_query(m[2])
        except ValueError as exc:
            return reply("clarify",str(exc))
        menu = [] if m[3]=="none" else sorted(set(map(int,m[3].split(","))))
        return render(dict(goal=m[1]+" "+m[2],base=snap,query=query,menu=menu,grant=int(m[4]),
                           spent=0,observations=[],ledger=[],parent=None),"start")
    if not e:
        return reply("clarify","No goal episode in this conversation.")
    status = old["result"]["status"]
    if status in ("historical","stopped"):
        return reply("reference",old["result"]["answer"])
    e["parent"] = old["id"]
    if active(rows,e["base"]["name"]) != e["base"]:
        return render(e,"invalidate")
    if q=="goal status":
        return reply("reference",f"Goal turn #{old['id']}\n"+old["result"]["answer"])
    if q=="stop goal":
        q=f"decline #{old['id']}"
    m = re.fullmatch(r"(reply|decline|correct observation) #([0-9]+)(?: ([0-4]))?",q)
    if not m or int(m[2])!=old["id"] or (m[1]=="decline")!=(m[3] is None):
        return reply("clarify",f"Use current turn #{old['id']} and one allowed value. No charge.")
    action = m[1]
    if action=="decline":
        return render(e,action)
    if e["spent"]>=e["grant"]:
        return reply("unresolved","Budget exhausted. No observation accepted.")
    v = int(m[3])
    if action=="reply":
        if not e["reserved"]:
            return reply("clarify","No observation pending.")
        s = e["pending"]
        e["observations"].append([s,v])
    else:
        if not e["observations"]:
            return reply("clarify","No episode observation to correct.")
        s = e["observations"][-1][0]
        e["observations"][-1] = [s,v]
    e["spent"] += 1
    e["ledger"].append(dict(turn=old["id"],action=action,source=s,value=v,units=1,bits=3))
    return render(e,action)
