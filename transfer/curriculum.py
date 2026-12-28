"""Deterministic original fixtures. Family cluster identity precedes surface variants."""
import random
import re
import json
from hashlib import sha256
from pathlib import Path
from .routes import show,parse_expr,move,prop

HERE=Path(__file__).resolve().parent
SEEDS=[371,593,887]


def key(s):
    return sha256(json.dumps(s,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def logic(i,v,negative):
    # Compose a distinct conjunction skeleton. Case conclusions must establish E.
    goal="E"
    for k in range(4):
        leaf=["F","H","(F & H)","(H & F)"][i//(4**k)%4]
        goal=f"({goal} & {leaf})" if k%2 else f"({leaf} & {goal})"
    arms=["(A | B)","(C | D)"]
    if v&1:
        arms.reverse()
    rules=["(A -> E)","(B -> E)"]
    if v&2:
        rules=["(A -> E)","(B -> (E & H))"]
    if negative:
        rules[1]=rules[1].replace("E","G")
    if v==6:
        arms=["A","(C -> D)"]
        rules=["(A -> G)" if negative else "(A -> E)","(B -> E)"]
    facts=["F","H"] if not v&4 else ["(H & F)"]
    if v==6:
        facts=["H","F"]
    return " -> ".join(arms+rules+facts+[goal])


def nat(i,v,negative):
    # Compose four layers with separate operator and bracketing signatures.
    t=("+","a","b")
    for k in range(4):
        j=(i//(4**k))%4
        x="cdef"[k]
        t=[("+",t,x),("+",x,t),("*",x,t),("+",("+",t,x),"a")][j]
    if v&1:
        t=("+",t,"0")
    if v&2:
        t=("*","g",t)
    if v&4:
        t=("+",("+","0","a"),t)
    u=t
    for _ in range(48):
        nxt=move(u,True)
        if not nxt:
            break
        u=nxt[0]
    if v%3==0:
        t=("+",t,"1")
        u=("+",u,"1")
    if negative:
        u=("+",u,"1")
    return show(t)+" = "+show(u)


def canonical(f,text):
    if f=="logic":
        tree,_=prop.parse(text)
        s=prop.render(tree)
    else:
        s="=".join(show(parse_expr(x)) for x in text.split("="))
    names={}
    return re.sub("[a-hA-H]",lambda m:str(names.setdefault(m[0],len(names)+2)),s)


def create():
    rng=random.Random(27511)
    sets={k:[] for k in ("train","validation","development")}
    for family,make in (("logic",logic),("nat",nat)):
        clusters=list(range(256))
        rng.shuffle(clusters)
        seen=set()
        for split,groups,neg in (("train",96,256),("validation",12,32),("development",32,64)):
            for negative,size in [(False,groups),(True,neg//8)]:
                for _ in range(size):
                    i=clusters.pop()
                    for v in range(8):
                        text=make(i,v,negative)
                        signature=canonical(family,text)
                        if signature in seen:
                            raise ValueError((family,i,v,signature))
                        seen.add(signature)
                        sets[split].append(dict(family=family,cluster=i,variant=v,text=text,negative=negative))
    return sets


def freeze():
    sets=create()
    manifest=dict(parent="companion",rights="Original local synthetic mathematics, generated locally",
        splits={k:dict(count=len(v),hash=key(v)) for k,v in sets.items()},seeds=SEEDS,
        features=16,hidden=6,epochs=8,limit=2500,rewrites=48,
        selection="validation regret, then linear, then lower seed",
        primary="verified first attempt at the same goal plus bounded conventional fallback",
        controls="cached typed nearest, fixed strategy, swapped labels, other family, source absent",
        criteria="TRAINING.md",bootstrap=3101,training_uses="positive checked comparisons only")
    for name,rows in sets.items():
        with (HERE/(name+".json")).open("x") as f:
            json.dump(rows,f,separators=(",",":"))
    with (HERE/"manifest.json").open("x") as f:
        json.dump(manifest,f,indent=2)
    print(manifest["splits"])


if __name__=="__main__":
    freeze()
