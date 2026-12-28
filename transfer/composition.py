"""Exploratory stress test. All permutations, including unsolved ones."""
from itertools import permutations
from .skills import solve,induce
from .challenge import LESSONS
from .evidence import HERE,STOP,check_batch,save
from time import perf_counter


def pool(f):
    if f=="nat":
        for x,y,z,w in permutations(["a*c","b*c","a*d","b*d"]):
            yield f"(a+b)*(c+d)=({x}+{y})+({z}+{w})"
    else:
        for x,y,z,w in permutations("EFGH"):
            yield (f"A -> B -> ((A & B) -> E) -> ((B & A) -> F) -> "
                   f"((A | C) -> G) -> ((D | B) -> H) -> ({x} & {y}) & ({z} & {w})")


def study():
    drafts={}
    trial=[]
    for f in LESSONS:
        bank=[induce(f,q,i+1,STOP)[1] for i,q in enumerate(LESSONS[f])]
        for t in pool(f):
            arms={}
            for label in ["examples","conventional","combined"]:
                start=perf_counter()
                p=solve(f,t,bank if label!="conventional" else [],label!="examples",STOP)
                if arms:
                    assert p["goal"]==goal
                goal=p["goal"]
                assert p["status"] in ("draft","unresolved")
                if p["status"]=="draft":
                    drafts[p["source_sha256"]]=p["source"]
                arms[label]=dict(used=p.get("used",[]),source=p.get("source_sha256"),
                                 seconds=perf_counter()-start,expansions=p["expansions"])
            trial.append(dict(family=f,text=t,goal=goal,arms=arms))
        print(f,{a:sum(bool(r["arms"][a]["source"]) for r in trial if r["family"]==f) for a in arms},flush=True)
    sources=list(drafts.values())
    evidence=[[check_batch(order[i:i+32]) for i in range(0,len(order),32)] for order in (sources,sources[::-1])]
    save(HERE/"composition.json",dict(rows=trial,checks=evidence))


if __name__=="__main__":
    assert __debug__ and input()=="ready"
    study()
