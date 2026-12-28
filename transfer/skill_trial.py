"""Development only. Rebuild each proof, exact checker output twice per distinct source."""
from .skills import solve,induce
from .evidence import attempt,HERE,STOP,check_batch,json,key,save
from .challenge import cases,LESSONS,IRRELEVANT
from .score import falsifies
from collections import Counter
import time


def study():
    plan=json.loads((HERE/"challenge-plan.json").read_bytes())
    rows=cases()
    assert rows==json.loads((HERE/"challenge-set.json").read_bytes()) and key(rows)==plan["hash"]
    assert LESSONS==plan["examples"] and IRRELEVANT==plan["control"]
    banks={}
    seeds=[]
    for label,examples in [("examples",LESSONS),("irrelevant",IRRELEVANT)]:
        for f,ts in examples.items():
            bank=banks[label,f]=[]
            for i,t in enumerate(ts,1):
                r,rule=induce(f,t,i,STOP)
                assert rule
                bank.append(rule)
                seeds.append(r["source"])
    teaching=[check_batch(seeds),check_batch(seeds[::-1])]
    drafts={}
    results=[]
    for i,row in enumerate(rows):
        f,t=row["family"],row["text"]
        arms={}
        for name in plan["arms"]:
            start=time.perf_counter()
            if name.startswith("old"):
                p=attempt(f,t,int(name[-1]),STOP)
                base=p
            else:
                bank=banks.get(("examples" if name=="combined" else name,f),[])
                p=solve(f,t,bank,name in ("conventional","combined"),STOP,base)
            if not arms:
                goal=p["goal"]
            assert p["goal"]==goal
            a=arms[name]=dict(status=p["status"],seconds=time.perf_counter()-start,
                expansions=p.get("expansions",p.get("search_calls",0)),matches=p.get("match_calls",0),
                used=p.get("used",[]))
            if p["status"]=="draft":
                assert not row["negative"]
                drafts[p["source_sha256"]]=p["source"]
                a["source"]=p["source_sha256"]
            elif p["status"]=="refuted":
                assert row["negative"] and falsifies(f,t,p["counterexample"])
                a["witness"]=p["counterexample"]
            else:
                assert p["status"]=="unresolved"
        results.append(dict(id=i,goal=key(goal),arms=arms))
        if i%80==79:
            print(i+1,len(drafts),flush=True)
    checks=[]
    for sources in [list(drafts.values()),list(drafts.values())[::-1]]:
        checks.append([check_batch(sources[i:i+64]) for i in range(0,len(sources),64)])
    summary={}
    for f in LESSONS:
        pos=[r["arms"] for r,row in zip(results,rows) if row["family"]==f and not row["negative"]]
        neg=[r["arms"] for r,row in zip(results,rows) if row["family"]==f and row["negative"]]
        count=lambda a:sum("source" in r[a] for r in pos)
        misses=[r for r in pos if not any("source" in r[a] for a in ("old0","old1"))]
        summary[f]=dict(proofs={a:count(a) for a in plan["arms"]},both_missed=len(misses),
            recovered=sum("source" in r["examples"] for r in misses),
            uses=sum(bool(r["examples"]["used"]) for r in pos),
            negatives=sum(all("witness" in x for x in r.values()) for r in neg),
            extras=sum("source" in r["combined"] and "source" not in r["conventional"] for r in pos),
            losses=sum("source" not in r["combined"] and "source" in r["conventional"] for r in pos))
    print(summary)
    save(HERE/"challenge-results.json",dict(summary=summary,teaching=teaching,checks=checks,results=results))


if __name__=="__main__":
    assert __debug__ and input()=="ready"
    study()
