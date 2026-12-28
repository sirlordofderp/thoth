"""Preview state is derived exclusively from this conversation's committed events."""
import json,re,time,threading
import lean_digest
from .curriculum import HERE,key
from .routes import prop,attempt,cost,features
from .policy import fit,samples,choice,regret
from .score import falsifies
from provision import digest

ORIGIN="Thoth proof lessons"
HELP="""Teach proof logic (A | B) -> (C | D) -> (A -> E) -> (B -> E) -> E
Teach proof nat a*((b+c)+d) = a*b+(a*c+a*d)
Review proof lessons, then approve proofs #1,#2 using actual lesson IDs.
Approval confirms permission for local training. Train proofs builds an inactive candidate.
Activate proofs #4, compare proof nat a*(b+(c+0)) = a*b+a*c
Withdraw proof #1 disables dependent weights. Train proofs again to rebuild.
Restore proofs #4 selects a supported checkpoint. Activate proofs off returns to fixed search.
Compare proof lean NAME reads the latest open snapshot."""


def version():
    return key([digest((HERE.parent/s).read_bytes().replace(b"\r\n",b"\n")) for s in
                ("transfer/routes.py","transfer/policy.py","propositions.py","transfer/notebook.py")])


def reply(answer,status="reference",**fields):
    return dict(origin=ORIGIN,status=status,answer=answer,**fields)


def reconstruct(r):
    fresh=attempt(r["family"],r["statement"],r["order"],threading.Event())
    if fresh["goal"]!=r["goal"] or fresh["status"]!="draft":
        raise ValueError("Cannot reconstruct proof.")
    return fresh["source"].encode()


def state(rows):
    events={r["id"]:r["result"] for r in rows if r["result"]["origin"]==ORIGIN}
    live=set()
    active="off"
    for r in events.values():
        if "approval" in r:
            live.update(r["approval"])
        if "withdraw" in r:
            live.discard(r["withdraw"])
        if "activate" in r:
            active=r["activate"]
        if isinstance(active,int) and not live.issuperset(events[active]["supports"]):
            active="off"
    return events,live,active


def load(which,events,live):
    if which=="off":
        return None
    r=events.get(which,{})
    if not r.get("supports") or not live.issuperset(r["supports"]) or r["code"]!=version() or key(r["model"])!=r["child"]:
        raise ValueError("Checkpoint missing, stale or withdrawn. Rebuild from approved proofs.")
    return r["model"]


def compare(f,t,teach,model,active,stop):
    start=time.perf_counter()
    pair=[attempt(f,t,i,stop) for i in (0,1)]
    if pair[0]["goal"]!=pair[1]["goal"]:
        raise ValueError("Goal mismatch.")
    x=features(f,t)
    i=choice(model,f,x) if model and f in model["heads"] else 1
    checks={}
    for r in pair:
        if r["status"]=="draft":
            h=r["source_sha256"]
            if h not in checks:
                checks[h]=prop.check_generated(dict(r),stop)
            if checks[h]["status"]!="checked":
                return reply("Lean check incomplete. No lesson recorded.","unresolved",checks=checks[h]["checks"])
        elif r["status"]=="refuted":
            if not falsifies(f,t,r["counterexample"]):
                raise ValueError("Witness mismatch.")
            return dict(r,origin=ORIGIN,answer=r["goal"]+"\n"+r["answer"]+" No training label.")
    j=i if "source" in pair[i] else 1-i
    if "source" not in pair[j]:
        return reply("Both orders exhausted the supported search. No conclusion.","unresolved",goal=pair[0]["goal"])
    r=dict(checks[pair[j]["source_sha256"]],order=j,origin=ORIGIN,statement=t,family=f)
    costs=list(map(cost,pair))
    labels=("first split","last split") if f=="logic" else ("outer first","inner first")
    details=[dict(strategy=labels[k],calls=p.get("search_calls"),proof=p.get("source_sha256"),
                  status="checked" if "source" in p else "unresolved") for k,p in enumerate(pair)]
    summary=" | ".join(f"{d['strategy']} {d['calls']} steps ({d['status']})" for d in details)
    why=("Constructive proof using introductions and the available premises." if f=="logic"
         else "Equality by transitivity and congruence. Rewrites "+str([s[1] for s in r["trace"]]))
    r.update(strategies=details,selected=i,active=active,costs=costs,seconds=time.perf_counter()-start,
             audits={h:v["checks"] for h,v in checks.items()})
    note=f"Fixed order is {labels[1]}. Selected {labels[i]} with model {active}."
    if j!=i:
        note+=" Fallback used."
    if teach:
        if costs[0]==costs[1] or len(checks)<2:
            note="No training pair. Equal cost or incomplete alternatives."
        else:
            r.update(lesson=True,x=x,negative=False,sources=[p["source_sha256"] for p in pair],code=version())
            note=f"Pending lesson. Prefer {labels[int(costs[1]<costs[0])]} by steps plus proof length. Approve only if authorized."
    r["answer"]+="\n"+summary+"\n"+note+"\n"+why
    return r


def dispatch(s,rows,stop):
    cmd=s.lower()
    events,live,active=state(rows)
    if cmd in ("proof lessons","review proof lessons"):
        lines=[f"Active {active}. Approved {sorted(live)}."]
        for n,r in events.items():
            if r.get("lesson"):
                lines.append(f"#{n} {r['goal']} / costs {r['costs']}")
            if r.get("child"):
                lines.append(f"#{n} trained on {r['supports']}")
        return reply("\n".join(lines+[HELP]))
    if cmd.startswith("approve proofs "):
        tokens=cmd[15:].split(",")
        if not all(re.fullmatch(r"#\d+",a.strip()) for a in tokens):
            raise ValueError("Use approve proofs #1,#2.")
        ids=sorted({int(a.strip()[1:]) for a in tokens})
        if any(not events.get(n,{}).get("lesson") for n in ids):
            raise ValueError("Only pending proof comparisons can be approved.")
        return reply(f"Approved for local training {ids}. No weights changed.",approval=ids)
    if m:=re.fullmatch(r"withdraw proof #(\d+)",cmd):
        n=int(m[1])
        if n not in live:
            raise ValueError("Select an approved lesson.")
        affected=[i for i,r in events.items() if n in r.get("supports",[])]
        return reply(f"Lesson #{n} withdrawn. Disabled {affected}. Independent proofs remain valid. Rebuild with train proofs.",withdraw=n)
    if cmd=="train proofs":
        code=version()
        items=[]
        for n in sorted(live):
            r=events[n]
            if r["code"]!=code or r["source_sha256"]!=digest(reconstruct(r)):
                raise ValueError("Lesson changed. Review again.")
            for i,h in enumerate(r["sources"]):
                p=attempt(r["family"],r["statement"],i,stop)
                if p.get("source_sha256")!=h or len(r["audits"][h])!=2 or cost(p)!=r["costs"][i]:
                    raise ValueError("Cannot reproduce lesson.")
            if not any(r["goal"]==a["goal"] for a in items):
                items.append(r)
        data=samples(items)
        model=fit(data,593,6,stop)
        after=regret(model,items)
        before=sum(r["costs"][1]-min(r["costs"]) for r in items)
        return reply(f"Inactive checkpoint. {len(items)} unique examples. Training regret {before:.2f} to {after:.2f}. Use activate proofs #ID.",
                     model=model,child=key(model),parent="fresh-593",prior=active,code=code,features=16,
                     supports=sorted(live),lineage=[key(events[n]) for n in sorted(live)],before=before,after=after)
    if m:=re.fullmatch(r"(?:restore|activate) proofs (off|#\d+)",cmd):
        which=int(m[1][1:]) if m[1].startswith("#") else m[1]
        load(which,events,live)
        return reply(f"Proof comparison model {which}. Previous {active}.",activate=which)
    source=None
    if m:=re.fullmatch(r"(teach|compare) proof (logic|nat|lean) (.+)",s,re.I):
        teach,f,t=m[1].lower()=="teach",m[2].lower(),m[3]
        if f=="lean":
            files=lean_digest.snapshots(rows)
            if teach or not files:
                raise ValueError("Open a Lean file first. File statements are comparison only.")
            source=lean_digest.extract(max(files.values(),key=lambda a:a["id"]),t,stop)
            f,t="logic",source["body"]
    elif m:=re.fullmatch(r"For natural numbers, prove (.+)",s,re.I):
        teach,f,t=False,"nat",m[1].rstrip(".")
    elif m:=re.fullmatch(r"Given (.+), prove (.+)",s,re.I):
        parts=[a.strip() for a in m[1].split(",")]+[m[2].rstrip(".")]
        if any(" and " in a.lower() and " or " in a.lower() for a in parts):
            raise ValueError("Group the mixed premises with explicit parentheses in compare proof logic.")
        teach,f,t=False,"logic"," -> ".join("("+a+")" for a in parts)
    else:
        return None
    result=compare(f,t,teach,load(active,events,live),active,stop)
    result["support_ids"]=events[active]["supports"] if isinstance(active,int) else []
    if result['support_ids']:
        result['answer']+='\nApproved lessons '+str(result['support_ids'])
    if source:
        result.update(snapshot=source,answer="Reconstructed statement only. File unverified.\n"+result["answer"])
    return result


def handle(text,rows,stop):
    try:
        return dispatch(text.strip(),rows,stop)
    except (ValueError,RecursionError) as e:
        return reply(str(e)+" Try proof lessons.","clarify")
