"""Compact certificates for one linear functional over the rationals."""
from fractions import Fraction as Q
import re
from linear_exact import solve, bounded, dot, digest

CHECKER="rational-target-v1"


def context(a,c):
    return dict(rows=[list(map(str,r)) for r in a],target=list(map(str,c)),domain="Q",
                variables=[f"x{i+1}" for i in range(len(c))],output="functional")


def require(ok):
    if not ok:
        raise ValueError("Target certificate rejected.")


def check(a,c,cert,watch):
    """Recompute exclusively on original equations, independent of proposal path."""
    watch()
    n,m=len(c),len(a)
    require(1<=n<=16 and 1<=m<=16 and all(len(r)==n+1 for r in a))
    require(isinstance(cert,dict) and cert.get("goal")==digest(context(a,c)))
    def read(k,length):
        v=cert.get(k)
        require(type(v)==list and len(v)==length)
        require(all(type(t)==str and re.fullmatch(r"-?[0-9]{1,309}(?:/[1-9][0-9]{0,308})?",t) for t in v))
        return [bounded(Q(t)) for t in v]
    def left(v):
        return [dot(v,col) for col in zip(*a)]
    def apply(x):
        return [dot(r[:-1],x) for r in a]
    kind=cert.get("kind")
    keys={"inconsistent":{"z"},"determined":{"x","lambda"},"variable":{"x","d"}}
    require(kind in keys and set(cert)==keys[kind]|{"kind","goal"})
    b=[r[-1] for r in a]
    fmt=lambda v:"("+", ".join(map(str,v))+")"
    if kind=="inconsistent":
        z=read("z",m)
        v=left(z)
        require(not any(v[:-1]) and v[-1]!=0)
        text=f"Inconsistent. Row weights {fmt(z)} give 0 = {v[-1]}."
    else:
        x=read("x",n)
        require(apply(x)==b)
        value=dot(c,x)
        if kind=="determined":
            lam=read("lambda",m)
            v=left(lam)
            require(v[:-1]==list(c) and v[-1]==value)
            text=f"Invariant target = {value}. Row weights {fmt(lam)} certify it. Feasible point {fmt(x)}."
        else:
            d=read("d",n)
            require(not any(apply(d)) and dot(c,d)!=0)
            y=[bounded(p+q) for p,q in zip(x,d)]
            require(apply(y)==b)
            text=f"Target varies. {fmt(x)} gives {value} and {fmt(y)} gives {dot(c,y)}."
    watch()
    return text+"\nChecked exactly over the rationals against the supplied rows."


def propose(a,c,watch,prior=None):
    m,n=len(a),len(c)
    goal=digest(context(a,c))
    def emit(kind,**values):
        return dict(kind=kind,goal=goal,**{k:list(map(str,v)) for k,v in values.items()})
    zero=[Q(0)]*n
    x=None
    if prior and ("x" in prior or "particular" in prior):
        x=list(map(Q,prior.get("x",prior.get("particular"))))
    if x is None and not (prior and "witness" in prior):
        # Try zero and one-coordinate feasible points before building a full basis.
        pivot=next((r for r in a if r[-1]),None)
        if pivot is None:
            x=zero
        else:
            for j,u in enumerate(pivot[:-1]):
                watch()
                if u:
                    t=pivot[-1]/u
                    if all(r[j]*t==r[-1] for r in a):
                        x=zero[:]
                        x[j]=t
                        break
    if x is not None:
        if not any(c):
            return emit("determined",x=x,**{"lambda":[0]*m}),"zero"
        for i,r in enumerate(a):
            if list(r[:-1])==list(c):
                return emit("determined",x=x,**{"lambda":[int(i==j) for j in range(m)]}),"row"
    cached=prior is not None and "operations" in prior
    result=prior if cached else solve(a,watch)
    route="approved RREF" if cached else "elimination"
    if "witness" in result:
        return emit("inconsistent",z=result["witness"]),route
    x=result["particular"]
    for raw in result["basis"]:
        if dot(c,map(Q,raw)):
            return emit("variable",x=x,d=raw),route
    # Transport the target weights backwards through the elementary operations.
    lam=[Q(0)]*m
    for i,row in enumerate(result["reduced"][:result["rank"]]):
        lam[i]=c[next(j for j,u in enumerate(row[:-1]) if Q(u))]
    for op,i,*args in reversed(result["operations"]):
        watch()
        if op=="swap":
            j=args[0]
            lam[i],lam[j]=lam[j],lam[i]
        elif op=="scale":
            lam[i]=bounded(lam[i]*Q(args[0]))
        else:
            j,t=args
            lam[j]=bounded(lam[j]+bounded(lam[i]*Q(t)))
    return emit("determined",x=x,**{"lambda":lam}),route


def assess(a,c,watch,prior=None):
    if not c:
        raise ValueError("Target only requires one weight per variable.")
    cert,method=propose(a,c,watch,prior)
    text=check(a,c,cert,watch)
    return dict(problem=context(a,c),certificate=cert,kind=cert["kind"],answer=text,
                receipt=dict(checker=CHECKER,method=method,problem_sha256=cert["goal"],
                             certificate_sha256=digest(cert)))
