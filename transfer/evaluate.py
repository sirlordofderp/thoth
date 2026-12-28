import json
from .evidence import HERE,trace,records,attempt,STOP,save,check_batch,key,digest
from .fit import checked


def replay():
    out=HERE/"receipts"
    assert key(json.loads((HERE/"checkpoint.json").read_bytes()))==json.loads((HERE/"selection.json").read_bytes())["checkpoint"]
    trace("development",out)
    sources={}
    for r,row in zip(checked("development"),records("development")):
        for i,s in enumerate(r["sources"]):
            if s:
                src=attempt(row["family"],row["text"],i,STOP)["source"]
                assert digest(src.encode())==s
                sources[s]=src
    drafts=list(reversed(list(sources.values())))
    receipts=[]
    for i in range(0,len(drafts),96):
        receipts.append(check_batch(drafts[i:i+96]))
    save(out/"replay.json",receipts)


if __name__=="__main__":
    assert __debug__ and input()=="ready"
    replay()
