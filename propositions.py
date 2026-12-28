"""Bounded constructive propositional search. Only emit syntax from this grammar."""
from itertools import product
import os
from pathlib import Path
import re
import tempfile
import time
import json
import proof_rank

from provision import digest, RECEIPT
from bridge import run, LEAN, Cancelled

OPS = {"<->":"↔", "->":"→", "&":"∧", "|":"∨", "~":"¬",
       "implies":"→", "and":"∧", "or":"∨", "not":"¬", "iff":"↔"}
PRECEDENCE = {"↔":1, "→":2, "∨":3, "∧":4}
TOKEN = re.compile(r"<->|->|[()∧∨→↔¬&|~]|[A-Za-z]+")


def parse(text):
    tokens = []
    pos = 0
    while pos < len(text):
        if text[pos].isspace():
            pos += 1
            continue
        match = TOKEN.match(text,pos)
        if not match or len(tokens) >= 75:
            raise ValueError("Unsupported or too long")
        raw = match[0].lower()
        tokens.append(OPS.get(raw,raw.upper()))
        pos = match.end()
    names = set()
    stream = iter(tokens)
    token = next(stream,None)

    def take():
        nonlocal token
        value = token
        token = next(stream,None)
        return value

    def expr(level):
        head = take()
        if head == "(":
            lhs = expr(1)
            if take() != ")":
                raise ValueError("Unclosed group")
        elif head == "¬":
            lhs = ("→",expr(5),"False")
        elif head in ("TRUE","FALSE"):
            lhs = head.title()
        elif head and re.fullmatch("[A-Z]",head):
            names.add(head)
            lhs = head
        else:
            raise ValueError("Expected proposition")
        while PRECEDENCE.get(token,0) >= level:
            op = take()
            rhs = expr(PRECEDENCE[op])
            lhs = (op,lhs,rhs)
        return lhs

    goal = expr(1)
    if token or len(names)>8:
        raise ValueError("Unsupported input")
    return goal, sorted(names)


def render(goal):
    if isinstance(goal,str):
        return goal
    op,a,b = goal
    return f"({render(a)} {op} {render(b)})"


def holds(goal, vals):
    if isinstance(goal,str):
        return goal=="True" or (goal!="False" and vals[goal])
    op,a,b = goal
    x,y = holds(a,vals),holds(b,vals)
    return {"∧":x and y,"∨":x or y,"→":not x or y,"↔":x==y}[op]


class Exhausted(Exception):
    pass


class Search:
    """Proof terms via introductions, decomposition, cases and backward application."""
    def __init__(self,stop,policy="original",limit=2500):
        self.policy = policy
        self.limit = limit
        self.stop = stop
        self.calls = 0
        self.index = 0
        self.closer = None
        self.reverse_cases = False

    def fresh(self):
        self.index += 1
        return ("_" if self.policy in ("learned","structured") else "") + f"h{self.index}"

    def solve(self,goal,context,trail=frozenset()):
        if any(len(s)>12000 for s in context.values()):
            raise Exhausted()
        self.calls += 1
        if self.stop.is_set():
            raise Cancelled()
        if self.calls>self.limit or len(trail)>65:
            raise Exhausted()
        ctx = dict(context)
        pending = list(ctx)
        while pending:
            fact = pending.pop()
            if isinstance(fact,str):
                continue
            op,a,b = fact
            if op=="∧":
                terms = [(a,f"(And.left {ctx[fact]})"),(b,f"(And.right {ctx[fact]})")]
            elif op=="↔":
                terms = [(("→",a,b),f"(Iff.mp {ctx[fact]})"),(("→",b,a),f"(Iff.mpr {ctx[fact]})")]
            else:
                continue
            for k,v in terms:
                if k not in ctx:
                    ctx[k] = v
                    pending.append(k)
        if self.policy=="structured":
            # Close only atomic implications. Each addition consumes one new atom.
            changed = True
            while changed:
                changed = False
                for rule,term in list(ctx.items()):
                    if isinstance(rule,str) or rule[0]!="→":
                        continue
                    _,a,b = rule
                    if isinstance(a,str) and isinstance(b,str) and a in ctx and b not in ctx:
                        proof = f"({term} {ctx[a]})"
                        if len(proof)>12000:
                            raise Exhausted()
                        ctx[b] = proof
                        changed = True
        state = goal,frozenset(ctx)
        if state in trail:
            return None
        trail = trail | {state}
        if goal in ctx:
            return ctx[goal]
        if goal=="True":
            return "True.intro"
        if "False" in ctx:
            return f"(False.elim {ctx['False']})"
        if self.closer:
            closed = self.closer(goal,ctx)
            if closed:
                return closed
        if isinstance(goal,tuple):
            op,a,b = goal
            if op=="→":
                h = self.fresh()
                body = self.solve(b,{**ctx,a:h},trail)
                return f"(fun {h} => {body})" if body else None
            if op in ("∧","↔"):
                left,right = (a,b) if op=="∧" else (("→",a,b),("→",b,a))
                u = self.solve(left,ctx,trail)
                v = u and self.solve(right,ctx,trail)
                ctor = "And.intro" if op=="∧" else "Iff.intro"
                return f"({ctor} {u} {v})" if v else None
            if self.policy=="structured":
                if a in ctx:
                    return f"(Or.inl {ctx[a]})"
                if b in ctx:
                    return f"(Or.inr {ctx[b]})"
                # Each branch may need a different disjunct of the conclusion.
                for fact,term in (reversed(ctx.items()) if self.reverse_cases else ctx.items()):
                    if isinstance(fact,str) or fact[0]!="∨":
                        continue
                    _,u,v = fact
                    if u in ctx or v in ctx:
                        continue
                    h,k = self.fresh(),self.fresh()
                    left = self.solve(goal,{**ctx,u:h},trail)
                    right = left and self.solve(goal,{**ctx,v:k},trail)
                    if right:
                        return f"(Or.elim {term} (fun {h} => {left}) (fun {k} => {right}))"
                    break
            for side,target in [("inl",a),("inr",b)]:
                proof = self.solve(target,ctx,trail)
                if proof:
                    return f"(Or.{side} {proof})"
        if self.policy=="structured":
            # Split a known disjunction before speculative backward chaining.
            ordered = sorted(reversed(ctx.items()) if self.reverse_cases else ctx.items(),key=lambda pair: pair[0][0]!="∨")
        else:
            ordered = proof_rank.ordered(ctx,goal,self.policy)
        for fact,term in ordered:
            if isinstance(fact,str):
                continue
            op,a,b = fact
            if op=="→" and b not in ctx:
                arg = self.solve(a,ctx,trail)
                if arg:
                    result = self.solve(goal,{**ctx,b:f"({term} {arg})"},trail)
                    if result:
                        return result
            if op=="∨" and a not in ctx and b not in ctx:
                h,k = self.fresh(),self.fresh()
                left = self.solve(goal,{**ctx,a:h},trail)
                right = left and self.solve(goal,{**ctx,b:k},trail)
                if right:
                    return f"(Or.elim {term} (fun {h} => {left}) (fun {k} => {right}))"
        return None


def construct(text,stop,policy="original",limit=2500,*,closer=None,reverse_cases=False):
    goal,names = parse(text)
    statement = ("∀ " + " ".join(names) + " : Prop, " if names else "") + render(goal)
    info = dict(origin="Thoth constructive search",goal=statement, variables=names,
                assumptions="Arbitrary propositions. Constructive core logic.")
    for bits in product((False,True),repeat=len(names)):
        vals = dict(zip(names,bits))
        if not holds(goal,vals):
            witness = ", ".join(f"{k} = {v}" for k,v in vals.items()) or "no variables"
            return dict(info,status="refuted",counterexample=vals,
                        answer=f"False under {witness}.",explanation=f"{render(goal)} evaluates to false under {witness}.")
    if policy=="learned":
        info.update(policy=policy,search_budget=limit,ranker_sha256=proof_rank.model()[1])
    if policy=="structured":
        info.update(policy=policy,search_budget=limit)
    engine = Search(stop,policy,limit)
    engine.closer = closer
    engine.reverse_cases = reverse_cases
    try:
        term = engine.solve(goal,{})
    except Exhausted:
        term = None
    info["search_calls"] = engine.calls
    if not term or len(term)>12000:
        return dict(info,status="unresolved",answer="No Boolean counterexample. Constructive search found no bounded proof.")
    binders = "(" + " ".join(names) + " : Prop)" if names else ""
    src = f"theorem thoth_goal {binders} : {render(goal)} :=\n  {term}\n#print axioms thoth_goal\n"
    return dict(info,status="draft",source=src,source_sha256=digest(src.encode()),
                answer="Draft only. No Lean verdict.")


def prove(text,stop,policy="original",limit=2500):
    try:
        record = construct(text,stop,policy,limit)
    except ValueError:
        return dict(origin="logic parser",status="clarify",
                    answer="Use up to eight single-letter propositions and parentheses with and, or, not, -> or <->.")
    if record["status"]!="draft":
        return record
    return check_generated(record,stop,policy,limit)


def check_generated(record,stop,policy="original",limit=2500):
    """Internal emitter output only. Never supply notebook or file bytes."""
    pins = json.loads(RECEIPT.read_text())
    attempts = record["checks"] = []
    record.update(status="unresolved",answer="I have a draft, but Lean verification is incomplete.")
    try:
        if digest(LEAN.read_bytes()) != pins["compiler_sha256"]:
            record["answer"] = "Lean executable differs from the pinned build. Draft only."
            return record
        record.update(compiler=pins["compiler"],compiler_sha256=pins["compiler_sha256"])
        env = {k:v for k,v in os.environ.items() if not k.upper().startswith("LEAN")}
        deadline = time.monotonic()+55
        for _ in range(2):
            with tempfile.TemporaryDirectory() as tmp:
                (Path(tmp)/"Proof.lean").write_bytes(record["source"].encode())
                rc,out,err = run([LEAN,"-j1","Proof.lean"],tmp,stop,limit=deadline-time.monotonic(),env=env)
            attempts.append(dict(rc=rc,stdout=out.decode(errors="replace")[:2000],
                                 stderr=err.decode(errors="replace")[:2000],
                                 stdout_sha256=digest(out),stderr_sha256=digest(err)))
            if rc or err or out.strip()!=b"'thoth_goal' does not depend on any axioms":
                return record
    except OSError as exc:
        record["diagnostic"] = str(exc)
        return record
    record.update(status="checked",answer=f"Lean checked my proof twice, with no axioms reported.\n{record['goal']}",
                  explanation=record["source"])
    if policy=="learned":
        record["answer"] += f"\nExperimental ranking used {record['search_calls']} of {limit} search calls."
    return record
