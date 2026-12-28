"""Plain-language readings of familiar syntax and textual paths within one snapshot."""
from collections import Counter,deque
import re


def clause(text):
    for token,phrase in ((" ∣ ","divides"),(" ≤ ","is at most"),(" ≥ ","is at least"),
                         (" < ","is less than"),(" > ","is greater than"),(" ∈ ","belongs to"),
                         (" ≠ ","differs from"),(" ↔ ","is equivalent to")):
        if text.count(token)==1:
            a,b=text.split(token)
            return f"{a} {phrase} {b}"
    if text.count(" = ")==1:
        a,b=text.split(" = ")
        if m:=re.fullmatch(r"(min|max|gcd) (\w+) (\w+)",a):
            op,x,y=m.groups()
            meaning={"min":"minimum","max":"maximum","gcd":"greatest common divisor"}[op]
            if x!=y and b==f"{op} {y} {x}":
                return f"Swapping {x} and {y} leaves their {meaning} unchanged"
            return f"The {meaning} of {x} and {y} is {b}"
        if m:=re.fullmatch(r"(?:Option\.)?getD none (\w+)",a):
            if b==m[1]:
                return f"An absent option returns the supplied default {b}"
        if re.fullmatch(r"@?(?:List\.)?get\? (?:\w+ )?\[\] \w+",a) and b=="none":
            return "Looking up an index in an empty list returns no element"
        for token,label in (("++","list concatenation"),("+","addition"),("*","multiplication"),
                            ("&&","Boolean conjunction"),("||","Boolean disjunction"),("∧","conjunction"),("∨","disjunction")):
            op=re.escape(token)
            m=re.fullmatch(rf"\((\w+) {op} (\w+)\) {op} (\w+)",a)
            if m:
                x,y,z=m.groups()
                if b==f"{x} {token} ({y} {token} {z})":
                    return f"Regrouping {label} preserves the result while keeping {x}, {y}, {z} in order"
            m=re.fullmatch(rf"\(?(\w+) {op} (\w+)\)?",a)
            if m and b in (f"{m[2]} {token} {m[1]}",f"({m[2]} {token} {m[1]})"):
                return f"Swapping the inputs of {label} preserves its value"
        return f"{a} equals {b}"
    return text


def reading(card):
    statement=card["target"]
    binders=card["binders"]
    if m:=re.fullmatch(r"∀\s*(\([^,]+\)),\s*(.*)",statement):
        binders+=" "+m[1]
        statement=m[2]
    assumptions=[]
    domains=[]
    propositions=set()
    for name,ty in re.findall(r"[\(\{]([^:(){}]+?)\s*:\s*([^(){}]+)[\)\}]",binders):
        if ty=="Prop":
            propositions.update(name.split())
        if ty in propositions or re.search(r" (?:∣|≤|≥|<|>|∈|≠|↔|=|→) ",ty):
            assumptions.append(clause(ty))
        else:
            names=name.split()
            domains.append(", ".join(names)+(" range over " if len(names)>1 else " ranges over ")+ty)
    meaning=clause(statement)
    if assumptions:
        meaning="Assuming "+" and ".join(assumptions)+", the claim is that "+meaning
    if domains:
        meaning+=". Here "+", ".join(domains)
    return meaning


def summary(idx,tag):
    cards=idx["cards"]
    counts=Counter(c["kind"] for c in cards)
    parts=["Found "+(", ".join(f"{v} {k}" for k,v in counts.items()) or "no ordinary declarations")+"."]
    if idx["imports"]:
        parts.append("Imports, unresolved: "+", ".join(m for _,m in idx["imports"][:10]))
    uses=Counter(line for c in cards for line in c["refs"])
    claims=[c for c in cards if c["kind"] in ("theorem","lemma","example")]
    # Include both reused lemmas and final results. Never infer the author's intent.
    picks=sorted(claims,key=lambda c:-uses[c["start"]])[:3]+claims[-2:]
    parts.append("Selected claims by local references and file order:")
    seen=set()
    for c in picks:
        if c["start"] not in seen:
            parts.append(f"{tag(c)} · {uses[c['start']]} possible uses\n{reading(c)}")
            seen.add(c["start"])
    if not picks:
        parts.extend(tag(c) for c in cards[:6])
    parts.append(f"{len(idx['warnings'])} reader warnings. Ask 'what needs review?' for flagged lines.")
    return "\n".join(parts)


def path(cards,start,end,tag):
    nodes={c["start"]:c for c in cards}
    def find(name):
        hits=[c["start"] for c in cards if name==c["name"] or c["name"].endswith("."+name) or name=="@"+str(c["start"])]
        return hits
    xs,ys=find(start),find(end)
    if len(xs)!=1 or len(ys)!=1:
        return "Need two unique names. Use @N to identify a declaration by its starting line."
    queue=deque(xs)
    parent={xs[0]:None}
    while queue:
        x=queue.popleft()
        if x==ys[0]:
            result=[]
            while x is not None:
                result.append(tag(nodes[x]))
                x=parent[x]
            return "Possible dependency path, from claim to prerequisite:\n"+"\n  → ".join(reversed(result))
        for y in nodes[x]["refs"]:
            if y not in parent:
                parent[y]=x
                queue.append(y)
    return "No textual path found. Imports, notation or implicit arguments may hide a dependency."
