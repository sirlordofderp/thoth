"""Matched counterfactual replay. Each legal route is materialized once per goal."""
from collections import Counter
import random,statistics,time,json
from .fit import checked,FAMILIES
from .policy import choice,fit,samples
from .evidence import HERE,STOP,save,records,attempt,key
from .routes import prop,parse_expr


def falsifies(f,t,env):
    def truth(x):
        if isinstance(x,str):
            return dict(env,True_=True,False_=False)[x+"_" if x in ("True","False") else x]
        op,a,b=x
        u,v=truth(a),truth(b)
        return {"→":u<=v,"∨":max(u,v),"∧":min(u,v),"↔":u==v}[op]
    def value(x):
        if isinstance(x,str):
            return env[x] if x in env else int(x)
        op,a,b=x
        return value(a)+value(b) if op=="+" else value(a)*value(b)
    if f=="logic":
        return not truth(prop.parse(t)[0])
    return len({value(parse_expr(s)) for s in t.split("=")})==2


def paired(items,a,b):
    counts=Counter()
    clusters={}
    for r in items:
        x,y=(int(r["arms"][m]["ok"]) for m in (a,b))
        counts[str(x)+str(y)]+=1
        clusters.setdefault(r["cluster"],[]).append(x-y)
    d=list(map(statistics.mean,clusters.values()))
    assert len(d)==32 and all(len(c)==8 for c in clusters.values())
    rng=random.Random(3101)
    lower=sorted(sum(rng.choices(d,k=len(d)))/len(d) for _ in range(10000))[124]
    return dict(counts=dict(counts),delta=statistics.mean(d),lower=lower,
                min_leave_one_out=(sum(d)-max(d))/(len(d)-1),clusters=clusters)


def main():
    cp=json.loads((HERE/"checkpoint.json").read_bytes())
    assert key(cp)==json.loads((HERE/"selection.json").read_bytes())["checkpoint"]
    train=checked("train")
    assert key(train)==cp["inputs"][0]
    data=samples(train)
    controls=json.loads((HERE/"fit.json").read_bytes())["controls"]
    m=cp["model"]
    cold=fit(data,m["seed"],6,STOP,epochs=0)
    rows=checked("development")
    assert {s for r in rows for s in r["sources"] if s}=={s for b in json.loads(
        (HERE/"receipts/replay.json").read_bytes()) for s in b["ordered"]}
    report=[]
    for r,row in zip(rows,records("development")):
        f,t,x=row["family"],row["text"],r["x"]
        d=dict(id=r["id"],cluster=row["cluster"],family=f)
        if r["negative"]:
            v=attempt(f,t,0,STOP)["counterexample"]
            assert falsifies(f,t,v)
            report.append(dict(d,counterexample=v))
            continue
        start=time.perf_counter_ns()
        i=choice(m,f,x)
        d["inference_ns"]=time.perf_counter_ns()-start
        near=min((sum((u-v)**2 for u,v in zip(y,x)),k,z)
                 for k,(g,y,z) in enumerate(data) if f==g)
        orders=dict(trained=i,fixed=cp["fixed"][f],withheld=0,nearest=near[2],
            cold=choice(cold,f,x),separate=choice(controls[f],f,x),
            inverted=choice(controls["inverted"],f,x),other=choice(m,"logic" if f=="nat" else "nat",x))
        arms=d["arms"]={}
        for name,o in orders.items():
            first=bool(r["sources"][o])
            j=o if first else 1-o
            arms[name]=dict(order=o,first=first,ok=bool(r["sources"][j]),
                calls=r["calls"][o]+(0 if first else r["calls"][j]),proxy=r["costs"][o])
        report.append(d)
    summary={}
    for f in FAMILIES:
        group=[r for r in report if r["family"]==f]
        pos=[r for r in group if "arms" in r]
        assert len(group)==320 and len(pos)==256
        stats={}
        for name in pos[0]["arms"]:
            stats[name]={k:sum(r["arms"][name][k] for r in pos) for k in ("first","ok","calls","proxy","order")}
        summary[f]=dict(stats=stats,negatives=len(group)-len(pos),
            median_inference_ns=statistics.median(r["inference_ns"] for r in pos),
            comparisons={b:paired(pos,"trained",b) for b in ("fixed","withheld")})
        print(f,stats["trained"],stats["fixed"])
    save(HERE/"scores.json",dict(summary=summary,goals=report))


if __name__=="__main__":
    assert __debug__ and input()=="ready"
    main()
