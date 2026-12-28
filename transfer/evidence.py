"""Only regenerate closed terms from the two fixed grammars. Never load executable proofs."""
import json,sys,time,threading,os,tempfile
from pathlib import Path
from .curriculum import HERE,key
from .routes import attempt,cost,features,prop
from bridge import LEAN,run
from provision import digest,RECEIPT

STOP=threading.Event()


def save(path,data):
    tmp=path.with_suffix(".part")
    tmp.write_bytes((json.dumps(data,sort_keys=True,separators=(",",":"))+"\n").encode())
    tmp.replace(path)


def records(split):
    meta=json.loads((HERE/"manifest.json").read_bytes())
    rows=json.loads((HERE/(split+".json")).read_bytes())
    if key(rows)!=meta["splits"][split]["hash"]:
        raise ValueError("Split drift")
    return rows


def check_batch(sources,stop=STOP):
    compiler=digest(LEAN.read_bytes())
    if compiler!=json.loads(RECEIPT.read_bytes())["compiler_sha256"]:
        raise ValueError("Lean mismatch")
    lines=[]
    expected=[]
    for i,source in enumerate(sources):
        name="transfer_goal_"+str(i)
        lines.append(source.replace("thoth_goal",name))
        expected.append(f"'{name}' does not depend on any axioms")
    payload="\n".join(lines).encode()
    start=time.monotonic()
    with tempfile.TemporaryDirectory() as td:
        (Path(td)/"Batch.lean").write_bytes(payload)
        rc,out,err=run([LEAN,"-j1","Batch.lean"],td,stop,limit=90,
                       env={k:v for k,v in os.environ.items() if not k.upper().startswith("LEAN")})
    if rc or err or out.decode().splitlines()!=expected:
        raise RuntimeError((rc,err[:200],[line for line in out.decode(errors="replace").splitlines()
                                if "does not depend" not in line][:10]))
    return dict(compiler=compiler,input=digest(payload),stdout=digest(out),n=len(sources),
                seconds=time.monotonic()-start,ordered=[digest(s.encode()) for s in sources])


def trace(split,out):
    rows=records(split)
    material=[]
    drafts={}
    started=time.monotonic()
    for i,row in enumerate(rows):
        f,t=row["family"],row["text"]
        pair=[attempt(f,t,o,STOP) for o in (0,1)]
        assert pair[0]["goal"]==pair[1]["goal"]
        for r in pair:
            if row["negative"]:
                assert r["status"]=="refuted",(i,r["status"],t)
            elif r["status"]=="draft":
                drafts[r["source_sha256"]]=r["source"]
            else:
                assert r["status"]=="unresolved"
        material.append(dict(id=i,family=f,negative=row["negative"],x=features(f,t),
            costs=[cost(r) for r in pair],calls=[r.get("search_calls",0) for r in pair],
            sources=[r.get("source_sha256") for r in pair],goal=key(pair[0]["goal"])))
    print(split,len(drafts),"distinct drafts",round(time.monotonic()-started,2),flush=True)
    verified=[]
    sources=list(drafts.values())
    for i in range(0,len(sources),96):
        block=sources[i:i+96]
        path=out/(split+str(i)+".json")
        if path.exists():
            receipt=json.loads(path.read_bytes())
            assert receipt["ordered"]==[digest(s.encode()) for s in block] and receipt["compiler"]==digest(LEAN.read_bytes())
        else:
            receipt=check_batch(block)
            save(path,receipt)
        verified.append(receipt)
        if i%480==0:
            print(i,receipt["seconds"],flush=True)
    save(out/(split+".json"),dict(rows=material,verified=verified,seconds=time.monotonic()-started))


if __name__=="__main__":
    if not __debug__ or input()!="ready":
        raise RuntimeError("Use job launcher")
    out=HERE/"receipts"
    out.mkdir(exist_ok=True)
    for name in ("train","validation"):
        trace(name,out)
