"""Bounded rational systems. Certificates are data, never executable code."""
from fractions import Fraction as Q
from hashlib import sha256
from time import monotonic
import re
import json
from bridge import Cancelled

ORIGIN="LIFT rational systems v1"
LIMIT=1024


def digest(obj):
    return sha256(json.dumps(obj,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def bounded(q):
    if max(q.numerator.bit_length(),q.denominator.bit_length())>LIMIT:
        raise ValueError("Working fraction exceeds 1024 bits.")
    return q


def vector(text):
    fields=text.replace(","," ").split()
    if not all(re.fullmatch(r"[+-]?[0-9]{1,9}(?:/[1-9][0-9]{0,8})?",v) for v in fields):
        raise ValueError("Use integers or fractions with positive denominators, up to nine digits.")
    return [Q(v) for v in fields]


def parse(text):
    main,sep,target=text.partition(" target ")
    lines=[line.strip() for line in main.replace("\n",";").split(";") if line.strip()]
    if not 1<=len(lines)<=16:
        raise ValueError("Use 1 to 16 rows.")
    rows=[]
    for line in lines:
        left,bar,right=line.partition("|")
        a,b=vector(left),vector(right)
        if not bar or len(b)!=1 or not 1<=len(a)<=16 or (rows and len(a)+1!=len(rows[0])):
            raise ValueError("Use equal width rows of 1 to 16 coefficients and one | right side.")
        rows.append(a+b)
    f=vector(target) if sep else None
    if f is not None and len(f)!=len(rows[0])-1:
        raise ValueError("Give one target weight per variable.")
    return rows,f


def solve(rows,watch):
    m,n=len(rows),len(rows[0])-1
    a=[r[:]+[Q(i==j) for j in range(m)] for i,r in enumerate(rows)]
    pivots,ops=[],[]
    for j in range(n):
        watch()
        k=len(pivots)
        p=next((i for i in range(k,m) if a[i][j]),None)
        if p is None:
            continue
        if p!=k:
            a[p],a[k]=a[k],a[p]
            ops.append(["swap",k,p])
        scale=bounded(1/a[k][j])
        if scale!=1:
            a[k]=[bounded(scale*x) for x in a[k]]
            ops.append(["scale",k,str(scale)])
        for i in range(m):
            if i!=k and a[i][j]:
                t=-a[i][j]
                a[i]=[bounded(x+bounded(t*y)) for x,y in zip(a[i],a[k])]
                ops.append(["add",i,k,str(t)])
        pivots.append(j)
    cert=dict(rank=len(pivots),operations=ops,reduced=[list(map(str,r[:n+1])) for r in a])
    for row in a[len(pivots):]:
        if row[n]:
            return dict(cert,witness=list(map(str,row[n+1:])))
    x=[Q(0)]*n
    for i,j in enumerate(pivots):
        x[j]=a[i][n]
    basis=[]
    for j in range(n):
        if j not in pivots:
            v=[Q(0)]*n
            v[j]=Q(1)
            for i,p in enumerate(pivots):
                v[p]=-a[i][j]
            basis.append(list(map(str,v)))
    return dict(cert,particular=list(map(str,x)),basis=basis)


def dot(a,b):
    total=Q(0)
    for x,y in zip(a,b,strict=True):
        total=bounded(total+bounded(x*y))
    return total


def verify(original,c,watch):
    """Replay invertible operations on the original augmented matrix, then check original equations."""
    def require(ok):
        if not ok:
            raise ValueError("Certificate mismatch.")
    a=[r[:] for r in original]
    n=len(a[0])-1
    for op,i,*args in c["operations"]:
        watch()
        require(0<=i<len(a))
        if op=="swap":
            j,=args
            require(0<=j<len(a))
            a[i],a[j]=a[j],a[i]
        elif op=="scale":
            u,=args
            require(Q(u)!=0)
            a[i]=[bounded(v*Q(u)) for v in a[i]]
        else:
            require(op=="add")
            j,u=args
            require(0<=j<len(a) and i!=j)
            for col in range(n+1):
                a[i][col]=bounded(a[i][col]+bounded(Q(u)*a[j][col]))
    require(c["reduced"]==[list(map(str,row)) for row in a])
    piv=[]
    for i,row in enumerate(a):
        j=next((k for k in range(n) if row[k]),None)
        if j is not None:
            require(i==len(piv) and (not piv or j>piv[-1]))
            require(all(r[j]==int(k==i) for k,r in enumerate(a)))
            piv.append(j)
    require(c["rank"]==len(piv))
    if any(r[-1] for r in a[len(piv):]):
        require("witness" in c and "particular" not in c)
        z=list(map(Q,c["witness"]))
        product=[dot(z,col) for col in zip(*original)]
        require(not any(product[:-1]) and product[-1]!=0)
        return
    require("witness" not in c)
    x=list(map(Q,c["particular"]))
    require(all(dot(row[:-1],x)==row[-1] for row in original))
    free=[j for j in range(n) if j not in piv]
    require(len(c["basis"])==len(free))
    for j,raw in zip(free,c["basis"]):
        watch()
        v=list(map(Q,raw))
        require(all(not dot(r[:-1],v) for r in original))
        require(all(v[k]==int(j==k) for k in free))


def render(rows,f,c):
    n=len(rows[0])-1
    lines=[f"Exact rational system · {len(rows)} rows · variables x1 through x{n} · rank {c['rank']}"]
    fmt=lambda v:"("+", ".join(v)+")"
    if "witness" in c:
        lines.append("Inconsistent. Row weights "+fmt(c["witness"])+" cancel the left sides but not the right sides.")
        kind="inconsistent"
    else:
        kind="unique" if not c["basis"] else "underdetermined"
        lines.append(kind.capitalize()+". x = "+fmt(c["particular"]))
        for i,v in enumerate(c["basis"],1):
            lines.append(f"   + t{i} "+fmt(v))
        if c["basis"]:
            lines.append("Each t is an arbitrary rational number.")
        if f is not None:
            if any(dot(f,map(Q,v)) for v in c["basis"]):
                lines.append("Target varies across solutions.")
            else:
                lines.append("Invariant target = "+str(dot(f,map(Q,c["particular"]))))
    count=len(c["operations"])
    lines.append(f"Verified by exact arithmetic against the original rows. Row operations performed: {count}. Ask explain matrix #N.")
    return kind,"\n".join(lines)


def superseded(rows):
    """A revised system retires its old projections, never unrelated systems."""
    expired=set()
    children={}
    for row in rows:
        r=row["result"]
        if r["origin"]!=ORIGIN:
            continue
        if r.get("action")=="reuse":
            children.setdefault(r["parent"],[]).append(row["id"])
        if r.get("action")=="revise":
            expired.add(r["parent"])
    stack=list(expired)
    while stack:
        for child in children.get(stack.pop(),[]):
            if child not in expired:
                expired.add(child)
                stack.append(child)
    return expired


def handle(q,rows,stop):
    if not re.match(r"(?:(?:target|solve|explain|approve|reuse|revise|withdraw) )?matrix\b",q):
        return None
    def reply(status,answer,**data):
        return dict(origin=ORIGIN,status=status,answer=answer,**data)
    start=monotonic()
    def watch():
        if stop.is_set():
            raise Cancelled()
        if monotonic()-start>3:
            raise ValueError("Three-second arithmetic limit reached.")
    try:
        compact=q.startswith("target matrix")
        if compact:
            q=q.removeprefix("target ")
        m=re.fullmatch(r"(?:solve )?matrix:?\s+(.+)",q,re.S)
        parent=None
        cert=None
        if m:
            raw=m[1]
        else:
            m=re.fullmatch(r"(explain|approve|reuse|revise|withdraw) matrix #(\d+)(?:\s+(.+))?",q,re.S)
            if not m:
                return reply("clarify","Try solve matrix 1 2 | 5; 3 4 | 11")
            action,num,arg=m.groups()
            parent=int(num)
            old=next((r["result"] for r in rows if r["id"]==parent),{})
            if old.get("origin")!=ORIGIN or "certificate" not in old:
                return reply("clarify","Select an exact matrix result in this conversation.")
            if bool(arg)!=(action in ("revise","reuse")):
                return reply("clarify","Supply replacement rows for revise, or target weights for reuse only.")
            if parent in superseded(rows):
                return reply("historical","This result depends on a revised system. Select the new result.")
            active=None
            for r in rows:
                event=r["result"]
                if event.get("origin")==ORIGIN and event.get("parent")==parent:
                    if event.get("action")=="revise":
                        return reply("historical","This version was revised. Select its replacement.")
                    if event.get("action") in ("approve","withdraw"):
                        active=event["action"]
            compact=old["receipt"]["checker"]=="rational-target-v1"
            if action=="explain" and compact:
                return reply("reference",old["answer"]+"\nThe row weights combine original equations. Two feasible points with different outputs disprove invariance.")
            if action=="explain":
                lines=["In order, starting from the original rows"]
                for op,i,*rest in old["certificate"]["operations"]:
                    if op=="swap":
                        lines.append(f"Swap rows {i+1} and {rest[0]+1}.")
                    elif op=="scale":
                        lines.append(f"Multiply row {i+1} by {rest[0]}.")
                    else:
                        lines.append(f"Add {rest[1]} times row {rest[0]+1} to row {i+1}.")
                return reply("reference","\n".join(lines) if len(lines)>1 else "Already reduced.")
            if action in ("approve","withdraw"):
                return reply("approved" if action=="approve" else "withdrawn",
                             f"Matrix #{parent} reuse "+("enabled." if action=="approve" else "disabled."),
                             action=action,parent=parent)
            if action=="reuse":
                if active!="approve" or not arg.startswith("target "):
                    return reply("clarify","Approve that matrix first, then use reuse matrix #N target WEIGHTS.")
                if arg.startswith("target only "):
                    compact=True
                    arg="target "+arg[12:]
                # Use the approved canonical rows, even when the initial target used extra spaces.
                raw="; ".join(" ".join(r[:-1])+" | "+r[-1] for r in old["problem"]["rows"])+" "+arg
                cert=old["certificate"]
            else:
                raw=arg
        a,f=parse(raw)
        watch()
        if compact:
            from target_exact import assess
            result=assess(a,f,watch,cert)
            result["receipt"].update(parent=parent,revision=digest([(r["id"],r["sha256"]) for r in rows]))
            return reply("exact",domain="Q",raw=raw,parent=parent,
                         action=action if parent is not None else "solve",**result)
        c=cert if cert is not None else solve(a,watch)
        verify(a,c,watch)
        kind,text=render(a,f,c)
        watch()
        problem=dict(rows=[list(map(str,r)) for r in a],target=None if f is None else list(map(str,f)))
        receipt=dict(problem_sha256=digest(problem),certificate_sha256=digest(c),
                     checker="rational-replay-v1",method="pivoted elimination",parent=parent)
        return reply("exact",text,domain="Q",raw=raw,problem=problem,certificate=c,receipt=receipt,
                     kind=kind,parent=parent,action=action if parent is not None else "solve")
    except (ValueError,ZeroDivisionError,OverflowError) as exc:
        return reply("unresolved",str(exc))
