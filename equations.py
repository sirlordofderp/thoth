"""Small, typed equation language. Emit closed syntax only, never user text."""
from itertools import product
import re
from provision import digest
import propositions as logic

# Domain, operator, neutral element and generated proof primitives.
DOMAINS={
    "nat":("Nat","+","0",(
        "Nat.zero_add a","Nat.add_zero a","Nat.add_assoc a b c")),
    "lists":("List Nat","++","[]",(
        "rfl","List.rec (motive := fun x => x ++ [] = x) rfl (fun h _ ih => congrArg (List.cons h) ih) a",
        "List.rec (motive := fun x => (x ++ b) ++ c = x ++ (b ++ c)) rfl (fun h _ ih => congrArg (List.cons h) ih) a")),
    "bool":("Bool","&&","true",(
        "by cases a <;> rfl","by cases a <;> rfl","Bool.and_assoc a b c")),
}
ACTIONS=("left","right","assoc")
TOKEN=re.compile(r"[a-z][a-z0-9_]*|\+\+|\+|&&|\[\]|[()0=]")
UNIT="@"
ORIGIN="typed equation proof v1"


def parse(text,domain):
    _,op,unit,_=DOMAINS[domain]
    items=[]
    pos=0
    while pos<len(text):
        if text[pos].isspace():
            pos+=1
            continue
        m=TOKEN.match(text,pos)
        if not m or len(items)>=70:
            raise ValueError("Use a short equality with lowercase variables, parentheses and one supported operation.")
        items.append(m[0])
        pos=m.end()
    names=set()
    stream=iter(items)
    current=next(stream,None)

    def take():
        nonlocal current
        v=current
        current=next(stream,None)
        return v

    def atom():
        v=take()
        if v=="(":
            node=expr()
            if take()!=")":
                raise ValueError("Close the parentheses.")
            return node
        if v==unit:
            return UNIT
        if not v or not v[0].isalpha() or v in ("true","false","and","or","not","by","fun","let","in","sorry","admit"):
            raise ValueError(f"Use variables, {op} and {unit} for {domain}.")
        names.add(v)
        return v

    def expr():
        node=atom()
        while current==op:
            take()
            node=(node,atom())
        return node

    lhs=expr()
    if take()!="=":
        raise ValueError(f"Expected an equality using {op} and {unit}.")
    rhs=expr()
    if current or not 1<=len(names)<=6:
        raise ValueError("Use one equality and one to six distinct variables.")
    return lhs,rhs,sorted(names)


def show(tree,domain,env=None):
    _,op,unit,_=DOMAINS[domain]
    if tree==UNIT:
        return unit
    if isinstance(tree,str):
        return env[tree] if env is not None else tree
    return f"({show(tree[0],domain,env)} {op} {show(tree[1],domain,env)})"


def problem(pair,domain):
    return " = ".join(show(t,domain) for t in pair)


def moves(tree,path=""):
    if isinstance(tree,str):
        return
    a,b=tree
    if a==UNIT:
        yield path,"left"
    if b==UNIT:
        yield path,"right"
    if isinstance(a,tuple):
        yield path,"assoc"
    yield from moves(a,path+"0")
    yield from moves(b,path+"1")


def rewrite(tree,path,action,domain,env):
    if isinstance(tree,str):
        raise ValueError("No matching operation at this position.")
    a,b=tree
    if path:
        side=int(path[0])
        new,proof=rewrite(tree[side],path[1:],action,domain,env)
        other=show(tree[1-side],domain,env)
        ty,op,_,_=DOMAINS[domain]
        args=f"z {op} {other}" if not side else f"{other} {op} z"
        return ((a,new) if side else (new,b)),f"(congrArg (fun z : {ty} => {args}) {proof})"
    if action=="swap" and domain!="lists":
        result,args=(b,a),[a,b]
    elif action=="front" and domain!="lists" and isinstance(b,tuple):
        result,args=(b[0],(a,b[1])),[a,b[0],b[1]]
    elif action=="left" and a==UNIT:
        result,args=b,[b]
    elif action=="right" and b==UNIT:
        result,args=a,[a]
    elif action=="assoc" and isinstance(a,tuple):
        result,args=(a[0],(a[1],b)),[a[0],a[1],b]
    else:
        raise ValueError("This learned step does not apply.")
    return result,f"(step_{action} "+" ".join(show(x,domain,env) for x in args)+")"


def plan(tree,domain,env,script=None):
    term=None
    actions=[]
    while True:
        if script is None:
            move=next(moves(tree),None)
            if move is None:
                break
        elif len(actions)<len(script):
            move=script[len(actions)]
        else:
            break
        if len(actions)>=64:
            raise ValueError("Exceeded 64 rewrites per side.")
        path,action=move
        tree,step=rewrite(tree,path,action,domain,env)
        term=f"(Eq.trans {term} {step})" if term else step
        if len(term)>24000:
            raise ValueError("Generated term exceeds the local limit.")
        actions.append([path,action])
    return tree,term,actions


def unify(pattern,target,subst):
    if pattern==UNIT:
        return target==UNIT
    if isinstance(pattern,str):
        return subst.setdefault(pattern,target)==target
    return isinstance(target,tuple) and all(unify(p,t,subst) for p,t in zip(pattern,target))


def transfer(pattern,pair,steps,path=""):
    subst={}
    if all(unify(p,t,subst) for p,t in zip(pattern,pair)):
        return [[[path+loc,a] for loc,a in side] for side in steps]
    if all(isinstance(t,tuple) for t in pair):
        for side in (0,1):
            if pair[0][1-side]==pair[1][1-side]:
                hit=transfer(pattern,[t[side] for t in pair],steps,path+str(side))
                if hit is not None:
                    return hit


def counterexample(pair,names,domain):
    def value(t):
        if t==UNIT:
            return {"nat":0,"lists":[],"bool":True}[domain]
        if isinstance(t,str):
            return env[t]
        a,b=map(value,t)
        return a and b if domain=="bool" else a+b
    choices={"nat":[0,1],"lists":[[],[0],[1]],"bool":[True,False]}[domain]
    for vals in product(choices,repeat=len(names)):
        env=dict(zip(names,vals))
        a,b=map(value,pair)
        if a!=b:
            return dict(inputs=env,left=a,right=b)


def reorder(tree,domain,env,term,steps):
    # The normalizer has produced a right-associated chain without units.
    while isinstance(tree,tuple):
        node,path=tree,""
        while isinstance(node,tuple):
            a,b=node
            if a>(b[0] if isinstance(b,tuple) else b):
                key="front" if isinstance(b,tuple) else "swap"
                tree,part=rewrite(tree,path,key,domain,env)
                term=f"(Eq.trans {term} {part})" if term else part
                steps.append([path,key])
                if len(steps)>64 or len(term)>24000:
                    raise ValueError("Reordering exceeds the proof limit.")
                break
            node,path=b,path+"1"
        else:
            break
    return tree,term


def declarations(domain,actions):
    ty,op,u,terms=DOMAINS[domain]
    both=f"((a {op} b) {op} c) = (a {op} (b {op} c))"
    statements=(f"({u} {op} a) = a",f"(a {op} {u}) = a",both)
    if "front" in actions:
        actions.update(("swap","assoc"))
    src="".join(f"theorem step_{key} ({'a b c' if key=='assoc' else 'a'} : {ty}) : {stmt} := {term}\n"
                   for key,stmt,term in zip(ACTIONS,statements,terms) if key in actions)
    if "swap" in actions:
        term="Nat.add_comm a b" if domain=="nat" else "by cases a <;> cases b <;> rfl"
        src+=f"theorem step_swap (a b : {ty}) : (a {op} b) = (b {op} a) := {term}\n"
    if "front" in actions:
        src+=(f"theorem step_front (a b c : {ty}) : (a {op} (b {op} c)) = (b {op} (a {op} c)) := "
              f"Eq.trans (Eq.symm (step_assoc a b c)) (Eq.trans (congrArg (fun z => z {op} c) (step_swap a b)) (step_assoc b a c))\n")
    return src


def draft(domain,text,lessons=()):
    lhs,rhs,names=parse(text,domain)
    pair=(lhs,rhs)
    ty=DOMAINS[domain][0]
    env={v:f"v{i}" for i,v in enumerate(names)}
    goal=" = ".join(show(t,domain,env) for t in pair)
    binders=" ".join(env.values())
    r=dict(origin=ORIGIN,domain=domain,expression=text,statement=problem(pair,domain),
           goal=f"∀ {binders} : {ty}, {goal}",names=env,lesson=None)
    scripts=(None,None)
    for i,h,record in lessons:
        if domain=="lists" and any(op in ("front","swap") for side in record["steps"] for _,op in side):
            continue
        pattern=parse(record["expression"],record["domain"])[:2]
        hit=transfer(pattern,pair,record["steps"])
        if hit is not None:
            scripts=hit
            r["lesson"]=[i,h]
            break
    a,p,left=plan(lhs,domain,env,scripts[0])
    b,q,right=plan(rhs,domain,env,scripts[1])
    if a!=b and domain!="lists" and not r["lesson"]:
        a,p=reorder(a,domain,env,p,left)
        b,q=reorder(b,domain,env,q,right)
    if a!=b:
        witness=counterexample(pair,names,domain)
        if witness:
            return dict(r,status="refuted",counterexample=witness,
                        answer=f"False for {witness['inputs']}. The sides give {witness['left']} and {witness['right']}.")
        return dict(r,status="unresolved",answer="Regrouping and identity removal did not settle this equality. No counterexample found.")
    term=f"(Eq.trans {p} (Eq.symm {q}))" if p and q else p or (f"(Eq.symm {q})" if q else "rfl")
    actions={op for _,op in left+right}
    src=declarations(domain,actions)+f"theorem thoth_goal ({binders} : {ty}) : {goal} := {term}\n#print axioms thoth_goal\n"
    return dict(r,status="draft",source=src,source_sha256=digest(src.encode()),steps=[left,right],
                meeting=show(a,domain),answer="Draft only.")


def explain(r):
    ty,op,u,_=DOMAINS[r["domain"]]
    counts=[len(side) for side in r["steps"]]
    usage=f"Replayed the procedure from approval #{r['lesson'][0]}." if r["lesson"] else "Used the built-in normalizer."
    order=" and use commutativity" if any(op in ("front","swap") for side in r["steps"] for _,op in side) else ""
    return (f"Over {ty}, I regroup {op}, remove {u} as the identity{order}. "
            f"Both sides reach {r['meeting']} in {counts[0]} left and {counts[1]} right steps. {usage}")


def solve(domain,text,lessons,stop):
    r=draft(domain,text,lessons)
    if r["status"]=="draft":
        logic.check_generated(r,stop)
        if r["status"]=="checked":
            r["explanation"]=explain(r)
            r["answer"]=f"{r['statement']}\n"+r["answer"]+"\n"+r["explanation"]
    return r
