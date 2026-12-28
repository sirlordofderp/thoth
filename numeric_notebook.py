"""Explicit, thread-local model versions. Training is the only weight-changing operation."""
import re
import numeric_net as nn


def result(status,answer,**data):
    return dict(origin=nn.ORIGIN,status=status,answer=answer,**data)


def ledger(rows):
    pending={}
    trained={}
    active={}
    for row in rows:
        r=row["result"]
        if r["origin"]!=nn.ORIGIN:
            continue
        event=r.get("event")
        if event=="preview":
            pending[row["id"]]=row
        if event in ("train","reject"):
            pending.pop(r["preview"],None)
        if event=="train":
            trained[row["id"]]=row
            active[r["name"]]=row["id"]
        if event=="restore":
            active[r["name"]]=r["version"]
        if event=="retire":
            trained.pop(r["version"],None)
            if active.get(r["name"])==r["version"]:
                del active[r["name"]]
    return pending,trained,active


def read_model(row,by_id):
    r=row["result"]
    ref=by_id.get(r["preview"])
    if (not ref or ref["sha256"]!=r["preview_hash"] or ref["result"].get("name")!=r["name"]
        or nn.fingerprint(r["model"])!=r["model_hash"]
        or r["model"]["examples"]!=nn.fingerprint(ref["result"]["examples"])):
        raise ValueError("The training record no longer matches this version.")
    return r["model"],ref["result"]["examples"]


def handle(q,rows,stop):
    if not re.match(r"(?:(?:teach|train|predict|reject|restore|retire) network\b|network status\b)",q):
        return None
    try:
        return route(q,rows,stop)
    except ValueError as exc:
        return result("clarify",str(exc))


def route(q,rows,stop):
    pending,trained,active=ledger(rows)
    by_id={row["id"]:row for row in rows}
    if m:=re.fullmatch(rf"teach network ({nn.NAME})\s*:\s*(.+)",q):
        name=m[1]
        samples=nn.examples(m[2])
        show="\n".join(f"{', '.join(map(str,x))} → {y}" for x,y in samples)
        change=f"Training will replace active #{active[name]}." if name in active else "No active version."
        return result("preview",f"Proposed examples for {name}\n{show}\n{change} "
                      "Use train network #N or reject network #N with this turn number. "
                      "All examples and weights stay in this conversation history.",
                      event="preview",examples=samples,name=name,prior=active.get(name))
    if m:=re.fullmatch(r"(train|reject) network #([0-9]+)",q):
        i=int(m[2])
        if i not in pending:
            raise ValueError("Choose a pending preview in this conversation.")
        r=pending[i]["result"]
        name=r["name"]
        if m[1]=="reject":
            return result("rejected","Preview rejected. No weights changed.",event="reject",preview=i,name=name)
        if active.get(name)!=r["prior"]:
            raise ValueError("Active version changed. Preview these examples again before replacing it.")
        model=nn.fit(r["examples"],stop)
        count=sum(map(len,model["params"]))
        return result("trained",f"Trained {name} from #{i} with {count} parameters. "
                      f"Mean absolute error on training examples was {model['mae']:.5g}. "
                      "Accuracy on new inputs is unknown. Use predict network "+name+"(inputs).",
                      event="train",name=name,preview=i,preview_hash=pending[i]["sha256"],
                      model=model,model_hash=nn.fingerprint(model))
    if m:=re.fullmatch(r"(retire|restore) network #([0-9]+)",q):
        i=int(m[2])
        if i not in trained:
            raise ValueError("Choose a non-retired trained version in this conversation.")
        name=trained[i]["result"]["name"]
        if m[1]=="restore":
            read_model(trained[i],by_id)
            message=f"Activated {name} #{i}."
        else:
            message=f"Retired {name} #{i}. Historical entries remain. No automatic fallback."
        return result("updated",message,event=m[1],version=i,name=name)
    if m:=re.fullmatch(rf"network status ({nn.NAME})",q):
        name=m[1]
        versions=[f"#{i}" for i,row in trained.items() if row["result"]["name"]==name]
        previews=[f"#{i}" for i,row in pending.items() if row["result"]["name"]==name]
        current=f"#{active[name]}" if name in active else "none"
        return result("reference",f"{name} active {current}. Available versions {', '.join(versions) or 'none'}. "
                      f"Pending {', '.join(previews) or 'none'}.",name=name)
    if m:=re.fullmatch(rf"predict network ({nn.NAME})\(([^()]*)\)\??",q):
        name=m[1]
        x=nn.inputs(m[2])
        if name not in active:
            raise ValueError("No active trained version here. Preview and train examples first.")
        i=active[name]
        model,samples=read_model(trained[i],by_id)
        estimates=nn.estimate(model,samples,x)
        note="This is a training input." if estimates["seen"] else "New input inside the training box."
        return result("estimate",f"{name} #{i} estimates {estimates['neural']:.6g}. "
                      f"Affine fit {estimates['affine']:.6g}, local interpolation {estimates['local']:.6g}. "
                      f"{note} Approximation only. The samples may fit many rules.",
                      name=name,version=i,inputs=x,estimates=estimates,
                      model_hash=trained[i]["result"]["model_hash"])
    raise ValueError("Try teach network bowl: -2=4; -1=1; 0=0; 1=1; 2=4 or network status bowl.")
