"""Finite typed proof graph. A learned score can only reorder constructor choices."""
from collections import defaultdict
from dataclasses import dataclass

import choice_net
import propositions as logic

ROUNDS=8
LIMIT=16
WIDTH=8


@dataclass(frozen=True)
class Edge:
    fn: str
    args: tuple
    paired: bool=False

    def emit(self,terms):
        if self.paired:
            terms=[f"(And.intro {terms[0]} {terms[1]})"]
        return "("+" ".join([self.fn,*terms])+")"


def atom(x):
    return isinstance(x,str) and len(x)==1


def arrow(x):
    return isinstance(x,tuple) and x[0]=="→"


def graph(text):
    tree,names=logic.parse(text)
    goal=tree
    facts={}
    edges=defaultdict(list)
    bindings=[]
    while arrow(goal):
        _,premise,goal=goal
        h=f"_h{len(bindings)}"
        bindings.append(h)
        if atom(premise):
            facts.setdefault(premise,h)
            continue
        if not arrow(premise):
            raise ValueError("Expected a fact or rule")
        _,a,b=premise
        if atom(a) and atom(b):
            edges[b].append(Edge(h,(a,)))
        elif atom(a) and arrow(b) and atom(b[1]) and atom(b[2]):
            edges[b[2]].append(Edge(h,(a,b[1])))
        elif atom(b) and isinstance(a,tuple) and a[0]=="∧" and atom(a[1]) and atom(a[2]):
            edges[b].append(Edge(h,a[1:],True))
        else:
            raise ValueError("Unsupported rule")

    def visit(g):
        if atom(g) or g in edges:
            return
        if not isinstance(g,tuple) or g[0] not in ("∧","∨"):
            raise ValueError("Unsupported conclusion")
        _,a,b=g
        visit(a)
        visit(b)
        if g[0]=="∧":
            edges[g].append(Edge("And.intro",(a,b)))
        else:
            edges[g].extend([Edge("Or.inl",(a,)),Edge("Or.inr",(b,))])
    visit(goal)
    return tree,names,bindings,goal,facts,dict(edges)


def observation(values,e):
    a=values.get(e.args[0],0.)
    b=values.get(e.args[1],0.) if len(e.args)==2 else 1.
    return (a,b,1.)


def propagate(facts,edges,mode,model,rounds,stop):
    values={f:1. for f in facts}
    scores={}
    updates=0
    for _ in range(rounds):
        if stop.is_set():
            raise logic.Cancelled()
        new={f:1. for f in facts}
        for target,choices in edges.items():
            if target in facts:
                continue
            for e in choices:
                a,b,bias=observation(values,e)
                if mode=="exact":
                    v=.9*a*b
                elif mode=="available":
                    v=a+b
                elif mode=="first":
                    v=0.
                else:
                    v=choice_net.forward(model,(a,b,bias))[0]
                    v=max(0.,min(1.,v))
                scores[e]=v
                new[target]=max(v,new.get(target,0.))
                updates+=1
        values=new
    return scores,updates


def solve(parsed,mode,model,stop,rounds=ROUNDS,limit=LIMIT):
    tree,names,bindings,goal,facts,edges=parsed
    if mode in ("first","available"):
        rounds=1
    if mode=="exact":
        rounds=len(edges)+1
    scores,updates=propagate(facts,edges,mode,model,rounds,stop)
    calls=0
    def descend(g,path):
        nonlocal calls
        if stop.is_set():
            raise logic.Cancelled()
        if calls>=limit:
            raise logic.Exhausted()
        calls+=1
        if g in facts:
            return facts[g],[]
        if g in path:
            return None
        for e in sorted(edges.get(g,()),key=lambda e:-scores[e]):
            terms=[]
            trace=[dict(goal=logic.render(g),action=e.fn,needs=[logic.render(x) for x in e.args])]
            for x in e.args:
                result=descend(x,path|{g})
                if not result:
                    break
                terms.append(result[0])
                trace.extend(result[1])
            else:
                return e.emit(terms),trace
        return None
    try:
        found=descend(goal,frozenset())
    except logic.Exhausted:
        found=None
    r=dict(origin="Thoth proof graph",policy=mode,rounds=rounds,updates=updates,search_calls=calls,
           search_budget=limit,goal="∀ "+" ".join(names)+" : Prop, "+logic.render(tree),
           assumptions="Arbitrary propositions. Constructive core logic.",variables=names)
    if not found:
        return dict(r,status="unresolved",answer="No derivation within this graph budget. No refutation claimed.")
    term,trace=found
    if bindings:
        term="fun "+" ".join(bindings)+" => "+term
    src=f"theorem thoth_goal ({' '.join(names)} : Prop) : {logic.render(tree)} :=\n  {term}\n#print axioms thoth_goal\n"
    return dict(r,status="draft",source=src,source_sha256=logic.digest(src.encode()),
                trace=trace,answer="Draft only. No Lean verdict.")
