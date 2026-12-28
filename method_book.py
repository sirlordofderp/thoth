"""Approved affine methods are immutable descriptions. Only replay current lessons."""
import json
from fractions import Fraction
import re
import lessons
from provision import digest

ORIGIN = "Notebook method v1"


def reply(status,answer,**data):
    return dict(origin=ORIGIN,status=status,answer=answer,**data)


def fingerprint(obj):
    return digest(json.dumps(obj,sort_keys=True,separators=(",",":")).encode())


def resolve(rows,name):
    # Reconstruct from the notebook, never evaluate stored code or source text.
    r=lessons.handle(name+"(0)",rows)
    if not r or r.get("kind")!="composition" or not r.get("order_identified"):
        return None
    method=dict(schema=1,name=name,input="integer",domain=[-999999,999999],output="rational",
                operation="compose",pool=r["pool"],steps=[
                    dict(name=n,operation="affine",slope=r["affine_rules"][n][0],
                         offset=r["affine_rules"][n][1]) for n in r["order"]],
                applicability="Only while active supervised examples uniquely identify these affine steps.")
    hashes={row["id"]:row["sha256"] for row in rows}
    evidence=[dict(turn=i,sha256=hashes[i]) for i in r["support"]]
    return dict(method=method,method_sha256=fingerprint(method),evidence=evidence)


def handle(command,rows):
    q=command.removesuffix("?").strip()
    if not (q=="skills" or re.match(r"(?:preview|approve|reject|use|retire) skill\b",q)):
        return None
    records={t["id"]:t["result"] for t in rows if t["result"]["origin"]==ORIGIN}
    closed={r["preview_id"] for r in records.values() if r["status"] in ("approved","rejected")}
    retired={r["skill_id"] for r in records.values() if r["status"]=="retired"}
    if q=="skills":
        lines=[]
        for i,r in records.items():
            if r["status"]=="approved":
                name=r["method"]["name"]
                current=None if i in retired else resolve(rows,name)
                state="retired" if i in retired else ("available" if current and current["method"]==r["method"] else "stale")
                lines.append(f"#{i}  {name}  {state}")
        return reply("inventory","\n".join(lines) or "No approved skills. Try preview skill mix.")
    if m:=re.fullmatch(rf"preview skill ({lessons.NAME})",q):
        snapshot=resolve(rows,m[1])
        if not snapshot:
            return reply("unknown","Teach a composition with a unique order first. No method saved.")
        steps=" then ".join(f"{s['name']}(x) = ({s['slope']}) × x + ({s['offset']})" for s in snapshot["method"]["steps"])
        ids=", ".join("#"+str(e["turn"]) for e in snapshot["evidence"])
        return reply("preview",f"{m[1]} · integer input up to six digits, exact rational output. "
                     f"Apply {steps}. Supported by {ids}. Conditional on active affine lessons. "
                     "Use approve skill #ID or reject skill #ID with this turn number.",**snapshot)
    if m:=re.fullmatch(r"(approve|reject|retire) skill #([0-9]{1,15})",q):
        action,i=m[1],int(m[2])
        prior=records.get(i,{})
        if action=="retire":
            if prior.get("status")!="approved" or i in retired:
                return reply("unknown","No active approval with that ID in this notebook.")
            return reply("retired",f"Retired skill #{i}. Original lessons remain.",skill_id=i)
        if prior.get("status")!="preview" or i in closed:
            return reply("unknown","Choose an undecided preview in this notebook.")
        if action=="reject":
            return reply("rejected",f"Rejected preview #{i}. No skill activated.",preview_id=i)
        current=resolve(rows,prior["method"]["name"])
        if not current or any(prior[k]!=v for k,v in current.items()):
            return reply("stale","The method or its evidence changed. Preview it again.")
        return reply("approved","Method saved. Use this approval number in use skill #ID(7).",
                     preview_id=i,**current)
    if m:=re.fullmatch(rf"use skill #([0-9]{{1,15}})\(({lessons.INT})\)",q):
        i,x=int(m[1]),int(m[2])
        prior=records.get(i,{})
        if prior.get("status")!="approved" or i in retired:
            return reply("unknown","No active approval with that ID in this notebook.")
        current=resolve(rows,prior["method"]["name"])
        if not current or current["method"]!=prior["method"] or current["method_sha256"]!=prior["method_sha256"]:
            return reply("stale","This version is no longer uniquely supported. Check lessons before reuse.",skill_id=i)
        value=Fraction(x)
        trace=[]
        for step in current["method"]["steps"]:
            y=value*Fraction(step["slope"])+Fraction(step["offset"])
            trace.append(f"{step['name']}({value}) = {y}")
            value=y
        detail=", ".join(trace)+". Current support: "+", ".join("#"+str(e["turn"]) for e in current["evidence"])+"."
        return reply("predicted",f"{value} under the saved affine assumptions. {detail}",
                     explanation=f"Revalidated skill #{i}. {detail}",prediction=str(value),
                     skill_id=i,input=x,evidence_changed=current["evidence"]!=prior["evidence"],**current)
    return reply("clarify","Try preview skill mix, approve skill #ID, use skill #ID(7), or retire skill #ID.")
