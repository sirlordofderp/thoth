"""Induce typed rewrite and application rules from freshly reconstructed proof terms."""
import heapq,itertools,re,threading
from .routes import parse_expr,show,prop,attempt,local
from bridge import Cancelled
from provision import digest

LIMIT=2500


def bind(pattern,value,env):
    if isinstance(pattern,str):
        if pattern in ("0","1","True","False"):
            return pattern==value
        return env.setdefault(pattern,value)==value
    return (isinstance(value,tuple) and value[0]==pattern[0] and
            bind(pattern[1],value[1],env) and bind(pattern[2],value[2],env))


def fill(t,env):
    if isinstance(t,str):
        return env.get(t,t)
    return (t[0],fill(t[1],env),fill(t[2],env))


def primitive(t):
    if isinstance(t,str):
        return
    step=local(t)
    if step:
        yield step
    op,a,b=t
    x,y=show(a),show(b)
    stem="Nat.add" if op=="+" else "Nat.mul"
    if a!=b:
        yield (op,b,a),f"{stem}_comm {x} {y}"
    if op=="*":
        if b in ("0","1"):
            yield ("0" if b=="0" else a),f"Nat.mul_{'zero' if b=='0' else 'one'} {x}"
        if a in ("0","1"):
            yield ("0" if a=="0" else b),f"Nat.{'zero' if a=='0' else 'one'}_mul {y}"
        if isinstance(a,tuple):
            k,l,r=a
            if k=="+":
                yield ("+",("*",l,b),("*",r,b)),(f"Eq.trans (Nat.mul_comm {x} {y}) (Eq.trans (Nat.mul_add {y} {show(l)} {show(r)}) "
                    f"(congr (congrArg Nat.add (Nat.mul_comm {y} {show(l)})) (Nat.mul_comm {y} {show(r)})))")
            else:
                yield ("*",l,("*",r,b)),(f"(fun (u v z : Nat) => Nat.rec (motive := fun k => u*v*k = u*(v*k)) "
                    f"(Eq.refl 0) (fun k ih => Eq.trans (congrArg (fun w : Nat => w+u*v) ih) "
                    f"(Eq.symm (Nat.mul_add u (v*k) v))) z) {show(l)} {show(r)} {y}")


def moves(t,bank,ordinary):
    if isinstance(t,str):
        return
    for n,(pattern,rhs,names,term) in bank:
        env={}
        if bind(pattern,t,env) and all(k in env for k in names):
            yield fill(rhs,env),f"({term} {' '.join(show(env[k]) for k in names)})",n
    if ordinary:
        for nxt,proof in primitive(t):
            yield nxt,proof,None
    else:
        step=local(t)
        if step:
            yield *step,None
    for i in (1,2):
        for sub,proof,n in moves(t[i],bank,ordinary):
            q=list(t)
            q[i]="w"
            term=f"congrArg (fun w : Nat => {show(q)}) ({proof})"
            q[i]=sub
            yield tuple(q),term,n


def distance(x,y):
    if x==y:
        return 0
    if isinstance(x,str) or isinstance(y,str):
        return 2+abs(len(show(x))-len(show(y)))
    return int(x[0]!=y[0])+distance(x[1],y[1])+distance(x[2],y[2])


def rewrite(text,bank,ordinary,stop,base):
    a,b=map(parse_expr,text.split("="))
    names=sorted(set(re.findall("[a-h]",text)))
    serial=itertools.count()
    queue=[(0,next(serial),a,[],[])]
    seen={a}
    cap=min(720,max(len(show(a)),len(show(b)))+100)
    calls=0
    while queue and calls<LIMIT:
        if stop.is_set():
            raise Cancelled()
        _,_,t,path,ids=heapq.heappop(queue)
        calls+=1
        if t==b:
            term=f"Eq.refl ({show(a)} : Nat)"
            for step in path:
                term=f"Eq.trans ({term}) ({step})"
            src=f"theorem thoth_goal ({' '.join(names)} : Nat) : {show(a)} = {show(b)} :=\n  {term}\n#print axioms thoth_goal\n"
            return dict(base,status="draft",source=src,source_sha256=digest(src.encode()),
                        used=ids,expansions=calls,steps=len(path))
        if len(path)>=12:
            continue
        for u,p,n in moves(t,bank,ordinary):
            if u in seen or len(show(u))>cap or len(seen)>=12000 or sum(map(len,path))+len(p)>18000:
                continue
            seen.add(u)
            d=distance(u,b)
            heapq.heappush(queue,((d+len(path)+1 if d else -1),next(serial),u,path+[p],ids+([n] if n else [])))
    return dict(base,status="unresolved",expansions=calls,answer="No path within the rewrite budget.")


def arrows(t):
    args=[]
    while isinstance(t,tuple) and t[0]=="\u2192":
        args.append(t[1])
        t=t[2]
    return args,t


def reasoning(text,bank,ordinary,stop):
    budget=[LIMIT]
    def tick():
        budget[0]-=1
        if stop.is_set():
            raise Cancelled()
        if budget[0]<0:
            raise prop.Exhausted()
    def focus(g,ctx):
        tick()
        if g in ctx:
            return ctx[g]
        if isinstance(g,tuple):
            op,a,b=g
            if op=="\u2227":
                u=focus(a,ctx)
                v=u and focus(b,ctx)
                if v:
                    return f"(And.intro {u} {v})"
            if op=="\u2228":
                for side,x in [("inl",a),("inr",b)]:
                    v=focus(x,ctx)
                    if v:
                        return f"(Or.{side} {v})"
    def match(args,ctx,env):
        if not args:
            return env,[]
        for h,v in ctx.items():
            tick()
            sub=dict(env)
            if bind(args[0],h,sub):
                result=match(args[1:],ctx,sub)
                if result:
                    return result[0],[v]+result[1]
    def close(g,ctx):
        if isinstance(g,tuple) and g[0]=="\u2192":
            return
        for n,(args,conclusion,names,term) in bank:
            env={}
            if bind(conclusion,g,env):
                seq=sorted(range(len(args)),key=lambda i:isinstance(args[i],str))
                found=match([args[i] for i in seq],ctx,env)
                if found:
                    sub,actual=found
                    if all(k in sub for k in names):
                        args2=[prop.render(sub[k]) for k in names]+[actual[seq.index(j)] for j in range(len(args))]
                        return f"({term} {' '.join(args2)})"
        if ordinary:
            for h,p in ctx.items():
                if isinstance(h,tuple) and h[0]=="\u2192" and h[2]==g:
                    v=focus(h[1],ctx)
                    if v:
                        return f"({p} {v})"
    r=prop.construct(text,stop,policy="structured",closer=close,limit=LIMIT)
    r["used"]=[n for n,(_,_,_,term) in bank if term in r.get("source","")]
    r["expansions"]=r.get("search_calls",0)
    r["match_calls"]=LIMIT-budget[0]
    return r


def solve(f,t,bank,ordinary,stop,base=None):
    if f=="logic":
        return reasoning(t,bank,ordinary,stop)
    if f!="nat":
        raise ValueError("Unknown domain")
    if base is None:
        base=attempt(f,t,1,stop)
    if base["status"]=="refuted":
        return base
    return rewrite(t,bank,ordinary,stop,dict(goal=base["goal"]))


def induce(f,t,n,stop):
    r=solve(f,t,[],True,stop)
    if r["status"]!="draft":
        return r,None
    body=r["source"].split(":=\n",1)[1].split("#print")[0].strip()
    if f=="nat":
        lhs,rhs=map(parse_expr,t.split("="))
        names=sorted(set(re.findall("[a-h]",t)))
        if isinstance(lhs,str) or not set(names)<=set(show(lhs)):
            raise ValueError("Each variable must be bound by a compound left side.")
    else:
        tree,names=prop.parse(t)
        lhs,rhs=arrows(tree)
        if not names or not lhs or len(lhs)>8:
            raise ValueError("Use one to eight premises and at least one variable.")
    ty="Nat" if f=="nat" else "Prop"
    target=r["goal"].split(", ",1)[1]
    term=f"(fun ({' '.join(names)} : {ty}) => (show {target} from {body}))"
    return r,(n,(lhs,rhs,names,term))
