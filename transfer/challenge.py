"""Prospective development workloads. Do not select only incumbent misses."""
from .curriculum import HERE,key
from .evidence import save
import random

LESSONS={
    "nat":["a*b=b*a","a+b=b+a","(a+b)*c=a*c+b*c","(a*b)*c=a*(b*c)"],
    "logic":["A -> B -> ((A & B) -> C) -> C",
             "A -> ((A | B) -> C) -> C","B -> ((A | B) -> C) -> C"]}
IRRELEVANT={"nat":["a*1=a"],"logic":["A -> A"]}


def cases():
    rows=[]
    for f in LESSONS:
        seen=set()
        for group in range(32):
            for j in range(10):
                neg=j>=8
                if f=="nat":
                    u=["a+b","a*b","a*0","a+1"][group%4]
                    v=["c*d","c+d","c+1","c*1"][group//4%4]
                    x,y=f"({u})",f"({v})"
                    a,b=[
                        (f"{x}*{y}",f"{y}*{x}"),
                        (f"{x}+{y}",f"{y}+{x}"),
                        (f"({x}+{y})*e",f"{x}*e+{y}*e"),
                        (f"({x}*{y})*e",f"{x}*({y}*e)"),
                        (f"{x}*{y}+e",f"e+{y}*{x}"),
                        (f"({x}+{y})*e",f"e*{y}+e*{x}"),
                        (f"({x}*{y})*e",f"e*({y}*{x})"),
                        (f"({x}+{y})*e",f"{y}*e+{x}*e"),
                        (f"{x}*{y}",f"{y}*{x}+1"),
                        (f"{x}+{y}",f"{y}+{x}+1")][j]
                    wrap="f+({})" if group<16 else "f*({})"
                    t=wrap.format(a)+"="+wrap.format(b)
                else:
                    rng=random.Random(921+group)
                    edges=["CD","DC","EF","FE","CE","EC","FD","DF"]
                    rng.shuffle(edges)
                    facts=["A","B"] if j in (0,1,2,3,8) else ["A" if j in (4,5,9) else "B"]
                    premise=["A & B","B & A","A & B","B & A","A | B","A | B","A | B","A | B","A & B","A | B"][j]
                    if neg:
                        premise="A & G" if j==8 else "B | G"
                    goal=["H","H","H & B","A & H","H","H & A","H","B & H","H","H"][j]
                    rules=[f"({p} -> {q})" for p,q in edges]
                    rules.insert(4,f"(({premise}) -> H)")
                    t=" -> ".join(facts+rules+[goal])
                assert t not in seen
                seen.add(t)
                rows.append(dict(family=f,cluster=group,index=j,negative=neg,text=t))
    return rows


if __name__=="__main__":
    data=cases()
    save(HERE/"challenge-set.json",data)
    save(HERE/"challenge-plan.json",dict(parent="companion",hash=key(data),examples=LESSONS,
        control=IRRELEVANT,arms=["old0","old1","irrelevant","examples","conventional","combined"],
        primary="Lean verified gains over both orders and separately over conventional, same 2500 expansions",
        exclusions="No post hoc exclusions. 256 positive and 64 negative per family. Synthetic development only.",
        warning="Logic groups shuffle distractors. Not independent. No gate or significance claims."))
