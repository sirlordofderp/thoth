"""Versioned, explicitly approved bridges. Scoped to the supplied conversation rows."""
import re
import propositions as logic
import relations as rel
from provision import digest

ORIGIN="Thoth relational lessons v1"
NAME=r"[a-z][a-z0-9_]{0,19}"
SCOPE={
    "affine":"t = a·s + b with a nonzero",
    "permutation":"all five shifts occur once",
    "open":"each source has its own fixed shift",
}
HELP=("Use residues 0–4. Example: teach link orbit affine: 0=1; 1 maps 4 to 2. "
      "Choose affine, permutation or open. Approve the preview, then ask link orbit shift 2 "
      "or link orbit at 2 does 4 map to 4? Try link orbit status or link orbit independent shift 2.")


def reply(status,answer,**data):
    return dict(origin=ORIGIN,status=status,answer=answer,**data)


def ledger(rows):
    pending,live,revision={},{},{}
    for row in rows:
        r=row["result"]
        if r["origin"]!=ORIGIN:
            continue
        action=r.get("event")
        if action=="preview":
            pending[row["id"]]=row
        elif action=="reject":
            pending.pop(r["preview"],None)
        elif action in ("approve","withdraw"):
            revision[r["name"]]=row["id"]
            if action=="withdraw":
                live.pop(r["target"])
                continue
            p=pending.pop(r["preview"])
            if (p["sha256"]!=r["preview_hash"] or
                    any(p["result"][k]!=r[k] for k in ("name","family","samples","replaces"))):
                raise ValueError("Approval no longer matches the preview.")
            if r["replaces"] is not None:
                live.pop(r["replaces"])
            live[row["id"]]=row
    return pending,live,revision


def snapshot(name,live,revision):
    rows=[row for row in live.values() if row["result"]["name"]==name]
    samples=[v for row in rows for v in row["result"]["samples"]]
    return dict(name=name,revision=revision.get(name),samples=samples,
                family=rows[0]["result"]["family"] if rows else None,
                supports=[[row["id"],row["sha256"]] for row in rows])


def preview(snap,family,samples,replaces,live):
    if snap["family"] and family!=snap["family"]:
        raise ValueError("This name has another active scope. Use a fresh name or withdraw its lessons first.")
    if len(snap["supports"])>=32 and replaces is None:
        raise ValueError("At most 32 active lessons per link.")
    retained=[obs for i,_ in snap["supports"] if i!=replaces for obs in live[i]["result"]["samples"]]
    r=rel.infer(family,retained+samples,[0])
    label=f"Replace #{replaces}" if replaces is not None else "Add lesson"
    outcome=f"{r['count']} compatible maps" if r["count"] else "CONFLICT. Approval will suspend conclusions."
    return reply("preview",f"{label} for {snap['name']} modulo 5. You assume {SCOPE[family]}.\n"+
                 "\n".join(map(rel.describe,samples))+f"\nAfter approval: {outcome}.\n"
                 "Use approve link #N or reject link #N with this preview number.",
                 event="preview",name=snap["name"],family=family,samples=samples,
                 prior=snap["revision"],replaces=replaces)


def details(snap,r,identify=False):
    ids=", ".join(f"#{i}" for i,h in snap["supports"])
    info=f"{snap['name']} · modulo 5 · {SCOPE[r['family']]}. {r['count']} compatible maps. Active lessons {ids}."
    if r["count"]==1 and r["witness"]:
        a,b=r["witness"]
        info+=f" The lessons determine t = ({a}·s + {b}) mod 5."
    if identify and r["next_input"] is not None:
        info+=f" To narrow the map, observe source {r['next_input']} (at most {r['worst_remaining']} maps would remain)."
    return info


def answer(snap,query,independent=False,menu=range(5),budget=2):
    family="open" if independent else snap["family"]
    r=rel.infer(family,snap["samples"],query)
    values=r["values"]
    if not values:
        line="Conflict. No map fits every active lesson under this assumption."
    elif len(values)>1:
        line="Unresolved. Possible answers: "+", ".join(str(x) for x in values)+"."
    else:
        value=values[0]
        if len(query)==1:
            line=f"Source {query[0]} gives target shift {value}."
        elif len(query)==2:
            line=f"At source {query[0]}, {query[1]} maps to {value}."
        else:
            line=f"{'Yes' if value else 'No'} under this scope."
        line+=" Conditional on the active lessons and declared family."
        if family=="affine":
            line+=" Ask check in Lean for the conditional theorem."
    if independent:
        line="Sharing off. "+line
    from workbench import recommend
    decision=recommend(family,snap["samples"],query,menu,budget)
    if r["status"]=="unresolved":
        i=decision["next_input"]
        if i is None:
            line+=f" Stopping because {decision['reason']}."
        else:
            line+=f" What shift does source {i} give? One observation, {decision['reason']}."
            if independent and snap["family"]!="open":
                line+=" This is a comparison only. The original lessons remain unchanged."
            else:
                line+=f" Use teach link {snap['name']} {snap['family']}: {i}=N with N from 0 to 4, then approve and repeat the question with the remaining budget."
    return reply(r["status"],line+"\n"+details(snap,r),snapshot=snap,query=query,
                 independent=independent,inference=r,decision=decision)


def draft(record,live,revision):
    old=record["snapshot"]
    snap=snapshot(old["name"],live,revision)
    if snap!=old:
        raise ValueError("Evidence changed. Ask the question again before checking or exporting.")
    if record["independent"] or snap["family"]!="affine":
        raise ValueError("Only affine questions support Lean replay here.")
    q=record["query"]
    fresh=answer(snap,q)
    if fresh["inference"]!=record["inference"] or fresh["status"]!="conditional":
        raise ValueError("No current, uniquely supported answer to check.")
    goal,source=rel.theorem(snap["samples"],q)
    fresh.update(goal=goal,source=source,source_sha256=digest(source.encode()),status="draft")
    return fresh


def reconstruct(record,rows):
    _,live,revision=ledger(rows)
    fresh=draft(record,live,revision)
    if record["goal"]!=fresh["goal"]:
        raise ValueError("The stored and reconstructed goals differ.")
    return fresh["source"].encode()


def route(q,rows,previous,stop):
    pending,live,revision=ledger(rows)
    if q=="link help":
        return reply("reference",HELP)
    if m:=re.fullmatch(rf"teach link ({NAME}):\s*(.+)",q):
        return reply("clarify",f"Which scope for {m[1]}? Choose affine, permutation or open. "
                     f"Use teach link {m[1]} SCOPE: {m[2]}")
    if m:=re.fullmatch(rf"teach link ({NAME}) (affine|permutation|open):\s*(.+)",q):
        return preview(snapshot(m[1],live,revision),m[2],rel.parse_examples(m[3]),None,live)
    if m:=re.fullmatch(r"correct link #([0-9]+):\s*(.+)",q):
        i=int(m[1])
        if i not in live:
            raise ValueError("Choose an active approval in this conversation.")
        old=live[i]["result"]
        return preview(snapshot(old["name"],live,revision),old["family"],rel.parse_examples(m[2]),i,live)
    if m:=re.fullmatch(r"(approve|reject) link #([0-9]+)",q):
        i=int(m[2])
        if i not in pending:
            raise ValueError("Choose a pending link preview in this conversation.")
        if m[1]=="reject":
            return reply("rejected","Discarded the preview. No active change.",event="reject",preview=i)
        p=pending[i]["result"]
        if revision.get(p["name"])!=p["prior"]:
            raise ValueError("The link changed. Make a new preview.")
        return reply("approved",f"Approved #{i} for {p['name']}. Use link {p['name']} status to inspect the active lessons.",
                     event="approve",preview=i,preview_hash=pending[i]["sha256"],
                     **{k:p[k] for k in ("name","family","samples","replaces")})
    if m:=re.fullmatch(r"withdraw link #([0-9]+)",q):
        i=int(m[1])
        if i not in live:
            raise ValueError("Choose an active approval in this conversation.")
        name=live[i]["result"]["name"]
        return reply("withdrawn",f"Withdrew #{i} from {name}. Earlier checks remain historical.",
                     event="withdraw",name=name,target=i)
    if m:=re.fullmatch(rf"link ({NAME}) (.+)",q):
        snap=snapshot(m[1],live,revision)
        if not snap["family"]:
            return reply("unresolved","No active lessons for this name in this conversation.")
        if m[2]=="status":
            r=rel.infer(snap["family"],snap["samples"],[0])
            lines=[f"#{i} "+", ".join(map(rel.describe,live[i]["result"]["samples"])) for i,_ in snap["supports"]]
            return reply("reference",details(snap,r,identify=True)+"\n"+"\n".join(lines))
        text=m[2]
        menu,budget=range(5),2
        if options:=re.fullmatch(r"(.+?) using (none|[0-4](?:,[0-4]){0,4}) budget ([01248])",text):
            text=options[1]
            menu=[] if options[2]=="none" else list(map(int,options[2].split(",")))
            budget=int(options[3])
        return answer(snap,rel.parse_query(text.removeprefix("independent ")),text.startswith("independent "),menu,budget)
    check=re.fullmatch(r"check link #([0-9]+)",q)
    if q=="check in lean" or check:
        entry=previous if not check else next((row for row in rows if row["id"]==int(check[1])),None)
        if not entry or entry["result"]["origin"]!=ORIGIN or "query" not in entry["result"]:
            raise ValueError("Choose a link question in this conversation.")
        r=draft(entry["result"],live,revision)
        summary=r["answer"].split(" Ask check in Lean")[0]
        logic.check_generated(r,stop)
        if r["status"]=="checked":
            r["answer"]=summary+f"\nLean checked consistency and the conditional answer twice for {r['snapshot']['name']} revision #{r['snapshot']['revision']}. The assumptions remain user supplied."
        return r
    raise ValueError(HELP)


def handle(q,rows,previous,stop):
    q=q.removesuffix("?").strip()
    if m:=re.fullmatch(rf"what is the shift (?:at|for) (?:source )?([0-4]) (?:in|under) ({NAME})",q):
        q=f"link {m[2]} shift {m[1]}"
    if not (re.match(r"(?:(?:teach|approve|reject|withdraw|correct|check) )?link\b",q)
            or q=="check in lean" and previous and previous["result"]["origin"]==ORIGIN):
        return None
    try:
        return route(q,rows,previous,stop)
    except ValueError as exc:
        return reply("clarify",str(exc))
