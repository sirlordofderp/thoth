"""Two legal continuation orders per family. Never insert raw user text in Lean."""
import ast
import itertools
import re
import time
import propositions as prop
import proof_graph
import equations
from bridge import Cancelled
from provision import digest

LIMIT=2500


def parse_expr(s):
    if len(s)>400 or not re.fullmatch(r"[a-h01+*() \t]+",s) or re.search(r"\d\d",s):
        raise ValueError("Use a through h, 0, 1, +, * and parentheses.")
    def convert(t):
        if isinstance(t,ast.Name) and len(t.id)==1:
            return t.id
        if isinstance(t,ast.Constant) and t.value in (0,1):
            return str(t.value)
        if isinstance(t,ast.BinOp) and isinstance(t.op,(ast.Add,ast.Mult)):
            return ("+" if isinstance(t.op,ast.Add) else "*",convert(t.left),convert(t.right))
        raise ValueError("Unsupported natural-number expression.")
    try:
        return convert(ast.parse(s.strip(),mode="eval").body)
    except SyntaxError:
        raise ValueError("Check the parentheses.") from None


def show(x):
    return x if isinstance(x,str) else f"({show(x[1])} {x[0]} {show(x[2])})"


def val(x,env):
    if isinstance(x,str):
        return int(x) if x.isdigit() else env[x]
    l,r=val(x[1],env),val(x[2],env)
    return l+r if x[0]=="+" else l*r


def local(t):
    if isinstance(t,str):
        return
    op,a,b=t
    x,y=show(a),show(b)
    if op=="+":
        if a=="0":
            return b,"Nat.zero_add "+y
        if b=="0":
            return a,"Nat.add_zero "+x
        if isinstance(a,tuple) and a[0]=="+":
            return ("+",a[1],("+",a[2],b)),f"Nat.add_assoc {show(a[1])} {show(a[2])} {y}"
    if op=="*" and isinstance(b,tuple) and b[0]=="+":
        return ("+",("*",a,b[1]),("*",a,b[2])),f"Nat.mul_add {x} {show(b[1])} {show(b[2])}"


def move(t,deep):
    if isinstance(t,str):
        return
    change=local(t)
    if change and not deep:
        return change
    for i in (1,2):
        sub=move(t[i],deep)
        if sub:
            v=list(t)
            v[i]="w"
            proof=f"congrArg (fun w : Nat => {show(v)}) ({sub[1]})"
            v[i]=sub[0]
            return tuple(v),proof
    return change


def algebra(text,order,stop):
    if text.count("=")!=1:
        raise ValueError("Provide one equation.")
    a,b=map(parse_expr,text.split("="))
    names=sorted(set(re.findall("[a-h]",text)))
    if not names:
        raise ValueError("Use at least one variable.")
    body=show(a)+" = "+show(b)
    bind=" ".join(names)
    base=dict(goal=f"∀ {bind} : Nat, {body}",status="unresolved",search_calls=0)
    deadline=time.monotonic()+2
    def watch():
        if stop.is_set():
            raise Cancelled()
        if time.monotonic()>deadline:
            raise TimeoutError()
    # Alternating sides permits an early join. Each rewrite is an explicit equality.
    cur=[a,b]
    proofs=[f"Eq.refl ({show(x)} : Nat)" for x in cur]
    trace=[]
    while cur[0]!=cur[1] and len(trace)<48:
        watch()
        changed=False
        for side in (0,1):
            nxt=move(cur[side],order)
            if nxt:
                changed=True
                cur[side],step=nxt
                if len(step)>8000 or len(show(cur[side]))>640:
                    return base
                proofs[side]=f"Eq.trans ({proofs[side]}) ({step})"
                trace.append((side,step.split("Nat.")[-1].split()[0]))
                if cur[0]==cur[1]:
                    break
        if not changed:
            break
    base["search_calls"]=len(trace)
    if cur[0]!=cur[1]:
        for values in itertools.islice(itertools.product((0,1,2),repeat=len(names)),729):
            watch()
            env=dict(zip(names,values))
            u,v=val(a,env),val(b,env)
            if u!=v:
                return dict(base,status="refuted",counterexample=env,answer=f"At {env}, the sides evaluate to {u} and {v}.")
        return base
    term=f"Eq.trans ({proofs[0]}) (Eq.symm ({proofs[1]}))"
    if len(term)>20000:
        return base
    src=f"theorem thoth_goal ({bind} : Nat) : {body} :=\n  {term}\n#print axioms thoth_goal\n"
    return dict(base,status="draft",source=src,source_sha256=digest(src.encode()),trace=trace)


def logic(text,order,stop):
    return prop.construct(text,stop,policy="structured",limit=LIMIT,reverse_cases=bool(order))


def attempt(family,text,order,stop):
    if family not in ("logic","nat") or order not in (0,1):
        raise ValueError("Invalid strategy.")
    r=(logic if family=="logic" else algebra)(text,order,stop)
    r["order"]=order
    return r


def conventional(family,text,stop):
    if family=="logic":
        try:
            g=proof_graph.graph(text)
            r=proof_graph.solve(g,"exact",None,stop,limit=LIMIT)
            if r["status"]=="draft":
                r["order"]="graph"
                return r
        except ValueError:
            pass
    if family=="nat" and "*" not in text:
        try:
            r=equations.draft("nat",text)
            if r.get("status")=="draft":
                r["order"]="equations"
                return r
        except ValueError:
            pass
    return attempt(family,text,0,stop)


def cost(r):
    return (r["search_calls"]+len(r["source"])/256 if r["status"]=="draft" else 10000)


def features(family,text):
    if family=="logic":
        g,_=prop.parse(text)
        items=[]
        while isinstance(g,tuple) and g[0]=="→":
            items.append(g[1])
            g=g[2]
        cases=[x for x in items if isinstance(x,tuple) and x[0]=="∨"]
        def describe(x):
            atoms=set(re.findall("[A-Z]",prop.render(x)))
            rest=" ".join(prop.render(p) for p in items if p!=x)
            return [len(atoms)/4, sum(rest.count(t) for t in atoms)/8,
                    sum(t in prop.render(g) for t in atoms)/4,len(prop.render(x))/32]
        a=describe(cases[0]) if cases else [0]*4
        b=describe(cases[-1]) if cases else [0]*4
        return [1.,0.,len(items)/12,len(cases)/4]+a+b+[x-y for x,y in zip(a,b)]
    left,right=map(parse_expr,text.split("="))
    def desc(t):
        s=show(t)
        return [s.count("+")/12,s.count("*")/12,s.count("0")/8,len(s)/96]
    a,b=desc(left),desc(right)
    return [0.,1.,float(bool(local(left))),float(bool(local(right)))]+a+b+[x-y for x,y in zip(a,b)]
