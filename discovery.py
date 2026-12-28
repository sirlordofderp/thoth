"""Finite read-once synthesis. Only the fixed operators below can run."""
from functools import lru_cache
from itertools import combinations, product
from operator import add, sub, mul, and_, or_, xor
import re

from bridge import Cancelled


def then(x,y):
    result=0
    for k in range(3):
        row=(y >> (3*k)) & 7
        for i in range(3):
            if x & (1 << (3*i+k)):
                result |= row << (3*i)
    return result


OPS={"int":("+","-","*"),"bit":("and","or","xor"),"rel":("and","or","then")}
RUN=dict(zip(("+","-","*","and","or","xor","then"),(add,sub,mul,and_,or_,xor,then)))
BOUNDS={"int":(-999,999),"bit":(0,1),"rel":(0,511)}
ORIGIN="typed discovery v1"
LIMIT=32


def show(t):
    if isinstance(t,int):
        return "abcd"[t]
    op,l,r=t
    return f"({show(l)} {op} {show(r)})"


@lru_cache(None)
def trees(domain,args):
    if len(args)==1:
        return args
    result=[]
    for size in range(1,len(args)):
        for left in combinations(args,size):
            right=tuple(i for i in args if i not in left)
            for op in OPS[domain]:
                if op not in ("-","then") and left>right:
                    continue
                for l,r in product(trees(domain,left),trees(domain,right)):
                    result.append((op,l,r))
    return tuple(result)


def run(t,x):
    if isinstance(t,int):
        return x[t]
    op,l,r=t
    return RUN[op](run(l,x),run(r,x))


def normalize(t):
    """Recover the formal parameters in traversal order."""
    args=[]
    def visit(node):
        if isinstance(node,int):
            args.append(node)
            return len(args)-1
        op,l,r=node
        return op,visit(l),visit(r)
    return visit(t),args


@lru_cache(None)
def patterns(t):
    if isinstance(t,int):
        return ()
    _,l,r=t
    pat,args=normalize(t)
    if len(args)==3:
        # Canonicalize the side of a commutative outer operator.
        op,u,v=pat
        if isinstance(u,int) and op not in ("-","then"):
            pat,_=normalize((op,v,u))
        return (show(pat),)
    return patterns(l)+patterns(r)


def ordered(domain,n,approved):
    pool=trees(domain,tuple(range(n)))
    if approved:
        return sorted(pool,key=lambda t:approved.isdisjoint(patterns(t)))
    return pool


def fits(t,examples):
    return all(run(t,x)==y for x,y in examples)


def search(pool,examples,stop):
    for t in pool:
        if stop.is_set():
            raise Cancelled()
        if fits(t,examples):
            yield t


def state(rows):
    data={}
    previews={}
    accepted=set()
    for row in rows:
        r=row["result"]
        if r.get("origin")!=ORIGIN:
            continue
        if "sample" in r:
            data[row["id"]]=(row["sha256"],r["sample"])
        if "forgot" in r:
            data.pop(r["forgot"],None)
        if "proposal" in r:
            previews[row["id"]]=r["proposal"]
        if "approved" in r:
            accepted.add(r["approved"])
        if "retired" in r:
            accepted.discard(r["retired"])
    groups={}
    for i,(h,s) in data.items():
        groups.setdefault(s["name"],[]).append((i,h,s))
    return groups,previews,accepted


def examples(group):
    return [(s["x"],s["y"]) for _,_,s in group]


def refs(group):
    return [[i,h] for i,h,_ in group]


def valid(proposal,groups):
    return all(refs(groups.get(name,[]))==ids for name,ids in proposal["support"].items())


def mine(groups,stop,skip):
    # Arithmetic pilot. Require different parent programs and different input sets.
    seen={}
    for name,group in groups.items():
        s=group[0][2]
        if s["domain"]!="int" or len(s["x"])!=4 or len(group)<2:
            continue
        xs=examples(group)
        winners=list(search(trees("int",(0,1,2,3)),xs,stop))
        if len(winners)!=1:
            continue
        t=winners[0]
        for node in t[1:]:
            if isinstance(node,int):
                continue
            pat,args=normalize(node)
            if len(args)!=3:
                continue
            if isinstance(pat[1],int) and pat[0]!="-":
                pat,args=normalize((node[0],node[2],node[1]))
            grid=product(range(-2,3),repeat=4)
            if any(run(node,x)!=run(pat,[x[i] for i in args]) for x in grid):
                continue
            inputs=frozenset(tuple(x) for x,_ in xs)
            for old,parent,other in seen.get(pat,[]):
                if parent!=t and inputs!=other and show(pat) not in skip:
                    return dict(pattern=show(pat),support={n:refs(groups[n]) for n in (old,name)},
                                parents=[show(parent),show(t)],checks=1250)
            seen.setdefault(pat,[]).append((name,t,inputs))


def reply(status,answer,**kw):
    return dict(origin=ORIGIN,status=status,answer=answer,**kw)


def handle(q,rows,stop):
    q=q.removesuffix("?").strip()
    if q.split(" ",1)[0] not in ("discover","predict","distinguish","suggest","patterns","mine","approve","retire","forget"):
        return None
    groups,previews,accepted=state(rows)
    active={i:previews[i] for i in sorted(accepted) if valid(previews[i],groups)}
    if q=="patterns":
        return reply("reference",", ".join(f"#{i} {p['pattern']}" for i,p in active.items()) or "No active patterns.")
    if q=="mine patterns":
        p=mine(groups,stop,{p["pattern"] for p in active.values()})
        if not p:
            return reply("unresolved","No repeated unambiguous three-input integer pattern found.")
        return reply("reference",f"Integer pattern {p['pattern']} in {', '.join(p['support'])}. "
                     "Parameter substitution matched on 625 inputs per parent. Review before approval. "
                     "Only affects suggestion order.",proposal=p,explanation=str(p["parents"]))
    if m:=re.fullmatch(r"(approve|retire) pattern #(\d+)",q):
        i=int(m[2])
        if m[1]=="retire" and i in accepted:
            return reply("reference",f"Retired #{i}.",retired=i)
        if m[1]=="approve" and i in previews and valid(previews[i],groups):
            return reply("reference",f"Approved #{i} for integer suggestions.",approved=i)
        return reply("unresolved","Missing or stale pattern. Try mine patterns.")
    if m:=re.fullmatch(r"forget sample #(\d+)",q):
        i=int(m[1])
        if any(i==j for g in groups.values() for j,_,_ in g):
            return reply("reference",f"Removed sample #{i} from discovery.",forgot=i)
        return reply("unresolved","No such active sample.")
    if m:=re.fullmatch(r"distinguish (int|bit|rel) ([a-z]\w{0,30})",q):
        domain,name=m.groups()
        group=groups.get(name,[])
        if not group or group[0][2]["domain"]!=domain:
            return reply("unresolved","No matching demonstrations.")
        n=len(group[0][2]["x"])
        winners=list(search(ordered(domain,n,set()),examples(group),stop))
        if len(winners)<2:
            return reply("unresolved",f"{len(winners)} fits. Need two alternatives to distinguish.")
        grid={"int":range(-2,3),"rel":(0,1,2,4,8,16,32,64,128,256),"bit":(0,1)}[domain]
        for x in product(grid,repeat=n):
            if stop.is_set():
                raise Cancelled()
            v=run(winners[0],x)
            for t in winners[1:]:
                if run(t,x)!=v:
                    return reply("proposal",f"Try {name}{x}. {show(winners[0])} gives {v} and {show(t)} gives {run(t,x)}.",
                                 inputs=list(x),sources=refs(group))
        return reply("unresolved","No separating input on the test grid.")
    if q.split(" ",1)[0] not in ("discover","predict","distinguish","suggest"):
        return None
    m=re.fullmatch(r"(discover|predict|suggest|suggest with patterns) (int|bit|rel) ([a-z]\w{0,30})\(([^()]*)\)(?:\s*=\s*(-?\d+))?",q)
    if not m or (m[1]=="discover")!=(m[5] is not None):
        return reply("clarify","Try discover int mix(1,2,3) = 9 or predict int mix(3,4,5).")
    action,domain,name,raw,y=m.groups()
    parts=[v.strip() for v in raw.split(",")]
    if not 2<=len(parts)<=4 or not all(re.fullmatch(r"-?\d+",v) for v in parts):
        return reply("clarify","Use two to four integer arguments.")
    x=list(map(int,parts))
    lo,hi=BOUNDS[domain]
    if not all(lo<=v<=hi for v in x) or (y and not (-(999**4)<=int(y)<=999**4 if domain=="int" else lo<=int(y)<=hi)):
        return reply("clarify",f"Use inputs in {lo}..{hi} and a result within the domain bounds.")
    group=groups.get(name,[])
    if any(s["domain"]!=domain or len(s["x"])!=len(x) for _,_,s in group):
        return reply("clarify","Use a fresh name for another type or arity.")
    if y is not None:
        return reply("reference","Recorded a demonstration. Use predict for exhaustive agreement.",
                     sample=dict(name=name,domain=domain,x=x,y=int(y)))
    if not group:
        return reply("unresolved","No demonstrations for this name.")
    skills={p["pattern"] for p in active.values()} if domain=="int" and action=="suggest with patterns" else set()
    pool=ordered(domain,len(x),skills)
    meta=dict(sources=refs(group),total=len(pool))
    if action=="suggest with patterns" and not skills:
        return reply("unresolved","No active pattern for this domain. Use suggest for the baseline.")
    if action.startswith("suggest"):
        t=next(search(pool[:LIMIT],examples(group),stop),None)
        if t is None:
            return reply("unresolved","No fit in the shortlist.",**meta)
        return reply("proposal",f"Conjecture only, {show(t)} gives {run(t,x)}.",
                     expression=show(t),value=run(t,x),used=[i for i,p in active.items()
                     if skills and p["pattern"] in patterns(t)],**meta)
    winners=list(search(pool,examples(group),stop))
    meta.update(fits=len(winners),explanation=f"Each input once, using {OPS[domain]}. Checked {len(pool)} trees against samples {[i for i,_,_ in group]}.")
    if not winners:
        seen={}
        for i,_,sample in group:
            key=tuple(sample["x"])
            if key in seen and seen[key][1]!=sample["y"]:
                j,v=seen[key]
                return reply("unresolved",f"Samples #{j} and #{i} disagree at {key}. "
                             f"Which output should I keep, {v} or {sample['y']}? Use forget sample #N.",
                             conflict=[j,i],**meta)
            seen[key]=(i,sample["y"])
        return reply("unresolved","No expression fits. Are all samples correct and each input used once?",**meta)
    first=winners[0]
    v=run(first,x)
    for t in winners[1:]:
        if run(t,x)!=v:
            return reply("unresolved",f"{show(first)} gives {v} but {show(t)} gives {run(t,x)}.",**meta)
    return reply("conditional",f"Under the read-once assumption all {len(winners)} fits give {v}. One is {show(first)}.",
                 value=v,expression=show(first),**meta)
