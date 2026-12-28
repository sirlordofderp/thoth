import json,time,sys
from .evidence import HERE,STOP,save,key,records,digest
from .policy import samples,fit,regret

FAMILIES=("logic","nat")


def checked(split):
    receipt=json.loads((HERE/"receipts"/(split+".json")).read_bytes())
    rows=receipt["rows"]
    assert len(rows)==len(records(split))
    assert {s for r in rows for s in r["sources"] if s}=={s for b in receipt["verified"] for s in b["ordered"]}
    return rows


def train():
    trainset,val=checked("train"),checked("validation")
    data=samples(trainset)
    results=[]
    for seed in json.loads((HERE/"manifest.json").read_bytes())["seeds"]:
        for width in (0,6):
            start=time.perf_counter()
            m=fit(data,seed,width,STOP)
            results.append(dict(model=m,parameters=16*width+sum(map(len,m["heads"].values())),
                seconds=time.perf_counter()-start,regret=regret(m,val)))
    best=min(results,key=lambda r:(r["regret"],r["model"]["width"],r["model"]["seed"]))
    model=best["model"]
    fixed={f:min((0,1),key=lambda i:sum(r["costs"][i] for r in val if r["family"]==f)) for f in FAMILIES}
    controls={f:fit([d for d in data if d[0]==f],model["seed"],6,STOP) for f in FAMILIES}
    controls["inverted"]=fit([(f,x,1-y) for f,x,y in data],model["seed"],model["width"],STOP)
    files=["manifest.json","policy.py","routes.py","curriculum.py","fit.py","evidence.py"]
    package=dict(model=model,fixed=fixed,python=sys.version,inputs=[key(trainset),key(val)],
        files={p:digest((HERE/p).read_bytes()) for p in files},counts={f:sum(d[0]==f for d in data) for f in FAMILIES})
    save(HERE/"fit.json",dict(results=results,controls=controls))
    save(HERE/"checkpoint.json",package)
    save(HERE/"selection.json",dict(checkpoint=key(package)))
    print(package["counts"],fixed,best["parameters"],best["regret"],model["seed"],key(package))


if __name__=="__main__":
    assert __debug__ and input()=="ready"
    train()
