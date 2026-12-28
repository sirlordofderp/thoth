"""Finite, explicitly scoped relation inference. No notebook, learner or checker state."""
from collections import Counter
from itertools import permutations
from math import prod
import re

D=range(5)
FAMILIES=("affine","permutation","open")
AFFINE={tuple((a*s+b)%5 for s in D):(a,b) for a in range(1,5) for b in D}
PERM=tuple(permutations(D))


def parse_examples(text):
    samples=[]
    for part in text.split(";"):
        part=part.strip()
        if m:=re.fullmatch(r"([0-4])\s*=\s*([0-4])",part):
            samples.append(list(map(int,m.groups())))
        elif m:=re.fullmatch(r"([0-4]) maps ([0-4]) to ([0-4])",part):
            samples.append(list(map(int,m.groups())))
        else:
            raise ValueError("Use 0=1 or 1 maps 4 to 2. Separate observations with semicolons.")
    if len(samples)>12:
        raise ValueError("Use at most twelve observations per preview.")
    return samples


def pair(obs):
    if len(obs) not in (2,3) or any(type(n) is not int or n not in D for n in obs):
        raise ValueError("Expected residues 0 through 4.")
    return obs[0],obs[1] if len(obs)==2 else (obs[2]-obs[1])%5


def describe(obs):
    s,t=pair(obs)
    if len(obs)==2:
        return f"source {s} → shift {t}"
    return f"source {s} maps {obs[1]} to {obs[2]} → shift {t}"


def parse_query(text):
    for pat in [r"shift ([0-4])",r"at ([0-4]) map ([0-4])",r"at ([0-4]) does ([0-4]) map to ([0-4])"]:
        if m:=re.fullmatch(pat,text):
            return list(map(int,m.groups()))
    raise ValueError("Try shift 2, at 2 map 4, or at 2 does 4 map to 4?")


def project(query,t):
    if len(query)==1:
        return t
    y=(query[1]+t)%5
    return y if len(query)==2 else y==query[2]


def infer(family,samples,query):
    if family not in FAMILIES or not 1<=len(query)<=3 or any(type(x) is not int or x not in D for x in query):
        raise ValueError("Unknown family or invalid question.")
    known=[set() for _ in D]
    for obs in samples:
        s,t=pair(obs)
        known[s].add(t)
    if family=="open":
        choices=[sorted(v) if len(v)==1 else list(D) if not v else [] for v in known]
        count=prod(map(len,choices))
        counts=[Counter({t:count//len(v) for t in v}) for v in choices] if count else []
        witness=None
    else:
        pool=AFFINE if family=="affine" else PERM
        constraints=[(i,t) for i in D for t in known[i]]
        remaining=[row for row in pool if all(row[i]==t for i,t in constraints)]
        count=len(remaining)
        counts=[Counter(col) for col in zip(*remaining)]
        witness=AFFINE[remaining[0]] if count and family=="affine" else None
    shifts=sorted(counts[query[0]]) if count else []
    values=sorted({project(query,t) for t in shifts})
    status="conflict" if not values else "conditional" if len(values)==1 else "unresolved"
    # Minimize the largest set of still-compatible maps after one observation.
    best=min(((max(c.values()),i) for i,c in enumerate(counts) if len(c)>1),default=None)
    return dict(family=family,count=count,shifts=shifts,values=values,status=status,
                next_input=best[1] if best else None,worst_remaining=best[0] if best else None,
                witness=list(witness) if witness else None)


def theorem(samples,query):
    """Regenerate a closed finite statement from validated integers only."""
    r=infer("affine",samples,query)
    if r["status"]!="conditional":
        raise ValueError("Only a consistent, determined affine answer can be checked.")
    def shift(s):
        return f"((val a * {s} + val b) % 5)"
    def output(s,x):
        return f"(({x} + {shift(s)}) % 5)"
    # Deduplicate identical observations, retaining original symbolic arithmetic.
    conditions=["val a ≠ 0"]
    for obs in sorted(set(tuple(v) for v in samples)):
        lhs=shift(obs[0]) if len(obs)==2 else output(*obs[:2])
        conditions.append(f"{lhs} = {obs[-1]}")
    if len(conditions)>13:
        raise ValueError("Lean replay supports up to twelve distinct observations.")
    value=r["values"][0]
    if len(query)==3:
        conclusion=f"{output(*query[:2])} {'=' if value else '≠'} {query[2]}"
    elif len(query)==2:
        conclusion=f"{output(*query)} = {value}"
    else:
        conclusion=f"{shift(query[0])} = {value}"
    names=("zero","one","two","three","four")
    a,b=(names[i] for i in r["witness"])
    goal=f"(∃ a b : Digit, fits a b) ∧ (∀ a b : Digit, fits a b → {conclusion})"
    source=("inductive Digit where\n  | "+" | ".join(names)+"\n"
            "def val : Digit → Nat\n"+"".join(f"  | .{n} => {i}\n" for i,n in enumerate(names))+
            "def fits (a b : Digit) : Prop :=\n  "+" ∧ ".join(conditions)+"\n"
            f"theorem thoth_goal : {goal} := by\n"
            f"  constructor\n  · exact ⟨.{a}, .{b}, by unfold fits; decide⟩\n"
            "  · intro a b\n    unfold fits\n    cases a <;> cases b <;> decide\n"
            "#print axioms thoth_goal\n")
    return goal,source
