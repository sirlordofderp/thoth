"""Opt-in typed concepts over original internal examples. Only fixed Lean templates."""
import re
import json
import time
import propositions
from provision import RECEIPT,digest

ORIGIN="Typed concepts v1"
SCOPES={
    "nat":("Nat","Nat.add","0","Nat.zero_add","Nat.add_zero"),
    "int":("Int","Int.add","0","Int.zero_add","Int.add_zero"),
    "f2":("Bool","Bool.xor","false",None,None),
    "local-or":("Bool","Bool.or","false",None,None)}
HELP="Choose a scope. Try concept Nat x + 0, prove concept Int 0 + x or prove concept F2 x + x. Local-or interprets + as Boolean OR."


def reply(status,text,**fields):
    return dict(origin=ORIGIN,status=status,answer=text,**fields)


def interpret(text):
    match=re.fullmatch(r"(?i:(nat|int|f2|local-or))\s+(.+)",text.strip())
    if not match:
        raise ValueError(HELP)
    scope=match[1].lower()
    typ,op,zero,_,_=SCOPES[scope]
    expr=match[2]
    parts=re.split(r"\s*(?:\+| plus )\s*",expr)
    if not 2<=len(parts)<=8 or any(not re.fullmatch("[xyz]|0",s) for s in parts):
        raise ValueError("Use a sum of 2 to 8 terms with one variable x, y or z and zeros.")
    names=set(parts)-{"0"}
    if len(names)!=1:
        raise ValueError("Use exactly one variable in this scope.")
    var=next(iter(names))
    name="x"
    def term(t):
        return name if t==var else zero
    tree=term(parts[0])
    body=tree
    for part in parts[1:]:
        tree=[op,tree,term(part)]
        body=f"({op} {body} {term(part)})"
    repetitions=parts.count(var)
    rhs=zero if scope=="f2" and repetitions%2==0 else name
    if typ!="Bool" and repetitions!=1:
        rhs=None
    goal=f"∀ x : {typ}, {body} = {rhs}" if rhs else None
    pin=json.loads(RECEIPT.read_bytes())["compiler_sha256"]
    identity=[1,pin,scope,typ,op,tree,goal]
    key=digest(json.dumps(identity,separators=(",",":")).encode())
    return dict(scope=scope,domain=typ,operation=op,ast=tree,goal=goal,key=key,
                binder=var,terms=parts,compiler_pin=pin,grammar=1,imports=["Init"],
                bridge=dict(direction="surface to Lean",mapping={"+":op,"plus":op,var:"x","0":zero},
                            status="declared interpretation"),expression=expr)


def render_source(item,method):
    typ,op,zero,left,right=SCOPES[item["scope"]]
    if not item["goal"]:
        raise ValueError("No supported identity.")
    if method=="cases" and typ=="Bool":
        tactic="cases x <;> rfl"
    elif method=="identities" and left:
        prefix=""
        if typ=="Int" and item["terms"][0]=="0":
            prefix=("have z : ∀ n : Int, 0 + n = n := by\n"
                    "    intro n\n    cases n with\n"
                    "    | ofNat k => exact congrArg Int.ofNat (Nat.zero_add k)\n"
                    "    | negSucc k => rfl\n  ")
            left="z"
        acc="0" if item["terms"][0]=="0" else "x"
        proof=f"(Eq.refl ({acc} : {typ}))"
        for token in item["terms"][1:]:
            arg="0" if token=="0" else "x"
            law=f"({left} {arg})" if acc=="0" else f"({right} x)"
            proof=f"(Eq.trans (congrArg (fun t : {typ} => t + {arg}) {proof}) {law})"
            if arg=="x":
                acc="x"
        tactic=prefix+"exact "+proof
    elif method=="reduce" and left and item["terms"][0]!="0":
        tactic="rfl"
    else:
        raise ValueError("Inapplicable method.")
    return "theorem thoth_goal : "+item["goal"]+" := by\n  intro x\n  "+tactic+"\n#print axioms thoth_goal\n"


def reconstruct(r):
    item=interpret(r["surface"])
    if item!=r["interpretation"] or item["goal"]!=r["goal"]:
        raise ValueError("Concept or checker version changed.")
    return render_source(item,r["method"]).encode()


def live(rows):
    active={}
    for row in rows:
        r=row["result"]
        if r["origin"]!=ORIGIN:
            continue
        if r.get("event")=="approve":
            active[row["id"]]=r
        if r.get("event")=="withdraw":
            active.pop(r["approval"],None)
    return active


def handle(text,rows,stop):
    q=text.strip()
    if not re.match(r"(?i)(?:(?:prove|approve|withdraw|find) )?concepts?\b",q):
        return None
    try:
        active=live(rows)
        if q.lower()=="concepts":
            lines=[f"#{i} {r['scope']} · {r['method']} from #{r['support']}" for i,r in active.items()]
            return reply("reference",HELP+"\n"+("\n".join(lines) or "No approved methods."))
        if m:=re.fullmatch(r"(?i)(approve|withdraw) concept #(\d+)",q):
            i=int(m[2])
            if m[1].lower()=="withdraw":
                if i not in active:
                    raise ValueError("Select a current approval number.")
                return reply("withdrawn",f"Removed preference #{i}. Checked proofs remain historical evidence.",
                             event="withdraw",approval=i)
            source=next((row for row in rows if row["id"]==i),None)
            if not source or source["result"]["origin"]!=ORIGIN or source["result"]["status"]!="checked":
                raise ValueError("Choose a checked internal concept proof.")
            if any(r["support"]==i for r in active.values()):
                raise ValueError("That record is already active.")
            proof=source["result"]
            if (digest(reconstruct(proof))!=proof["source_sha256"] or len(proof["checks"])!=2 or
                    proof["compiler_sha256"]!=digest(propositions.LEAN.read_bytes()) or
                    proof["compiler_sha256"]!=proof["interpretation"]["compiler_pin"] or
                    any(ch["rc"] or ch["stderr"] or ch["stdout"].strip()!="'thoth_goal' does not depend on any axioms"
                        for ch in proof["checks"])):
                raise ValueError("Cannot match receipt.")
            scope=proof["interpretation"]["scope"]
            return reply("approved",f"Prefer {proof['method']} in {scope} when applicable. Every new goal still requires Lean.",
                         event="approve",support=i,source_hash=source["sha256"],scope=scope,
                         method=proof["method"],pin=proof["compiler_sha256"],goal_key=proof["interpretation"]["key"],
                         lesson=dict(version=1,goal=proof["goal"],receipt=proof["source_sha256"],
                                     authority="regenerated Lean proof",axioms=[],domain=scope,
                                     training_allowed=False,preference_only=True))
        m=re.fullmatch(r"(?i)(?:(prove|find) )?concept (.+)",q)
        if not m:
            raise ValueError(HELP)
        item=interpret(m[2])
        scope=item["scope"]
        key=item["key"]
        hits=[i for i,r in active.items() if r["goal_key"]==key]
        explanation=f"{scope} · {item['operation']} on {item['domain']}. "
        fields=dict(interpretation=item,domain=item["domain"],goal=item["goal"],surface=m[2],
                    source_snapshot=dict(sha256=digest(text.encode()),utf8_bytes=len(text.encode()),
                    span=[len(text[:text.index(m[2])].encode()),len(text.rstrip().encode())],
                    source="conversation prompt",rights="local only",training=False),matches=hits)
        if not item["goal"]:
            return reply("unresolved",explanation+"Repeated variables have no supported simplification in this scope.",**fields)
        if (m[1] or "").lower()!="prove":
            return reply("reference",explanation+item["goal"]+"\nTyped interpretation only. Exact approved matches "+str(hits),**fields)
        method="cases" if item["domain"]=="Bool" else "identities"
        choices={}
        for i,r in active.items():
            if r["scope"]!=scope or r["pin"]!=item["compiler_pin"]:
                continue
            if r["method"]=="reduce" and item["terms"][0]=="0":
                continue
            choices.setdefault(r["method"],[]).append(i)
        if choices:
            method=max(choices,key=lambda k:len(choices[k]))
        elif item["domain"]=="Nat" and item["terms"][0]!="0":
            method="reduce"
        source=render_source(item,method)
        r=reply("proposal",explanation,source=source,source_sha256=digest(source.encode()),
                method=method,preferences=choices.get(method,[]),**fields)
        start=time.monotonic()
        propositions.check_generated(r,stop)
        r["elapsed_s"]=time.monotonic()-start
        r["law"]=dict(statement=item["goal"],scope=scope,assumptions=["x : "+item["domain"]],
                      status=r["status"],dependencies="Init",route=method)
        if r["status"]=="checked":
            r["answer"]=explanation+r["answer"]+f"\nMethod {method}. Use approve concept #N to prefer this method locally."
        return r
    except ValueError as exc:
        return reply("clarify",str(exc))
