"""Conversation-local symbolic lessons. Explicit teach/withdraw commands only."""
from fractions import Fraction
import re
from composition import compose

NAME = r"[a-z][a-z0-9_]{0,23}"
INT = r"-?[0-9]{1,6}"
ORIGIN = "supervised lesson v1"


def response(status, answer, **details):
    return dict(origin=ORIGIN, status=status, answer=answer, **details)


def active(rows):
    events = {}
    for row in rows:
        record = row["result"]
        if record.get("origin") != ORIGIN:
            continue
        if "example" in record:
            events[row["id"]] = record["example"]
        elif "withdrawn" in record:
            events.pop(record["withdrawn"], None)
    return events


def parse_edges(text):
    parts = text.split(",")
    edges = [p.split() for p in parts]
    if not 1 <= len(edges) <= 12 or any(
            len(e) != 3 or any(not re.fullmatch(NAME, token) for token in e) for e in edges):
        return None
    return edges


def paths(edges, start):
    for u, label, v in edges:
        if u == start:
            yield (label,), v
            for x, other, y in edges:
                if x == v:
                    yield (label, other), y


def gates(examples):
    return [mask for mask in range(1,16)
            if all(((int(e["bits"],2) & mask) == mask) == e["truth"] for e in examples)]


def infer(examples, kind):
    if kind == "gate":
        choices = gates(examples)
        if not choices:
            return "conflict", None
        if len(choices) > 1:
            return "incomplete", None
        return "unique", choices[0]
    if kind == "affine":
        points = sorted({(e["x"], e["y"]) for e in examples})
        x, y = points[0]
        if len(points) == 1:
            return "incomplete", None
        u, v = points[1]
        if u != x:
            m = Fraction(v-y, u-x)
            b = y-m*x
            if all(m*i+b == j for i,j in points):
                return "unique", (m,b)
        return "conflict", None
    candidates = set.intersection(*[
        {p for p, end in paths(e["edges"],e["start"]) if end == e["end"]}
        for e in examples])
    if not candidates:
        return "conflict", None
    if len(candidates) > 1:
        return "incomplete", None
    return "unique", next(iter(candidates))


def describe(kind, rule):
    if kind == "gate":
        return " AND ".join("bit "+str(i+1) for i in range(4) if rule & (8 >> i))
    if kind == "affine":
        m,b = rule
        return f"({m}) × x {'−' if b < 0 else '+'} {abs(b)}"
    return " → ".join(rule)


def handle(text, rows):
    q = text.lower().strip().removesuffix("?").strip()
    if q == "lessons":
        events = active(rows)
        lines = [f"#{i}  {e['source']}" for i,e in events.items()]
        return response("inventory", "\n".join(lines) or "No active lessons in this conversation.")
    if m := re.fullmatch(r"withdraw #?([0-9]{1,12})",q):
        i = int(m[1])
        if i not in active(rows):
            return response("unresolved", "That lesson is not active here. Type lessons for IDs.")
        return response("withdrawn", f"Withdrew #{i}. Future answers will use the remaining lessons. "
                        "Earlier replies are historical.", withdrawn=i)
    example = None
    argument = None
    if m := re.fullmatch(rf"teach ({NAME})\(({INT})\) *= *({INT}) using (.+)",q):
        name,x,y,names=m.groups()
        pool=sorted(token.strip() for token in names.split(","))
        if (not 2<=len(pool)<=5 or len(set(pool))!=len(pool) or name in pool
                or any(not re.fullmatch(NAME,n) for n in pool)):
            return response("clarify","List two to five distinct affine names, excluding the new function.")
        kind="composition"
        example=dict(name=name,kind=kind,x=int(x),y=int(y),pool=pool,source=q)
    elif m := re.fullmatch(rf"teach ({NAME})\[([01]{{4}})\] *= *(yes|no)",q):
        name, bits, answer = m.groups()
        kind = "gate"
        example = dict(bits=bits,truth=answer=="yes")
    elif m := re.fullmatch(rf"({NAME})\[([01]{{4}})\]",q):
        name,bits = m.groups()
        kind = "gate"
    elif m := re.fullmatch(rf"teach ({NAME})\(({INT})\) *= *({INT})",q):
        name, x, y = m.groups()
        kind = "affine"
        example = dict(x=int(x),y=int(y))
    elif m := re.fullmatch(rf"teach ({NAME}) ({NAME}) ({NAME}) via (.+)",q):
        name, start, end, raw = m.groups()
        kind = "path"
        edges = parse_edges(raw)
        if not edges or not any(v == end for _,v in paths(edges,start)):
            return response("unresolved","No one- or two-edge example connects those nodes. Nothing stored.")
        example = dict(start=start,end=end,edges=edges)
    elif m := re.fullmatch(rf"({NAME})\(({INT})\)",q):
        kind = "affine"
        name = m[1]
        argument = int(m[2])
    elif m := re.fullmatch(rf"({NAME}) from ({NAME}) via (.+)",q):
        kind = "path"
        name,start,raw = m.groups()
        edges = parse_edges(raw)
        if not edges:
            return response("clarify","Use up to 12 comma-separated triples, such as a red b, b blue c.")
    else:
        return None

    events=active(rows)
    relevant = {i:e for i,e in events.items() if e["name"]==name}
    if kind=="affine" and example is None and any(e["kind"]=="composition" for e in relevant.values()):
        kind="composition"
    if any(e["kind"] != kind for e in relevant.values()):
        return response("clarify","That name is in use for a different lesson type. Use a new name.")
    if kind=="composition":
        return compose(name,events,example,argument,infer,response)
    examples = list(relevant.values())
    info = dict(name=name,kind=kind,support=list(relevant))
    if example is not None:
        example.update(name=name,kind=kind,source=q)
        examples.append(example)
        info["example"] = example
    if not examples:
        return response("unknown",f"No active examples for {name} in this conversation.",**info)
    state,rule = infer(examples,kind)
    info["fit"] = state
    prefix = "Example recorded. " if example else ""
    assumption = "an affine map" if kind=="affine" else "one shared path of one or two edge labels"
    if kind == "gate":
        assumption = "a nonempty conjunction of four input positions"
    if state == "conflict":
        return response("conflict",prefix+f"No single rule fits under {assumption}. "
                        "Use lessons to inspect the evidence and withdraw #ID to correct it.",**info)
    if state == "incomplete":
        return response("recorded" if example else "unknown",
                        prefix+f"Assuming {assumption}, I need another distinguishing example.",**info)
    description = describe(kind,rule)
    info["rule"] = description
    if example:
        return response("recorded",prefix+f"Assuming {assumption}, the examples fit {description}.",**info)
    if kind == "gate":
        value = "yes" if int(bits,2) & rule == rule else "no"
        evidence = f"Read {bits} left to right and test {description}."
    elif kind == "affine":
        slope,intercept = rule
        value = str(slope*argument+intercept)
        evidence = f"Substitute x = {argument} into {description}."
    else:
        ends = sorted({y for p,y in paths(edges,start) if p==rule})
        if len(ends) != 1:
            message = "Multiple destinations: "+", ".join(ends) if ends else "No supported destination"
            return response("unknown",message+f" for {description}.",**info)
        value = ends[0]
        evidence = f"From {start}, follow {description} to reach {value}."
    support = ", ".join("#"+str(i) for i in relevant)
    return response("predicted",f"{value}, assuming {assumption}. {evidence}",
                    prediction=value, explanation=f"{evidence} Fitted from {support}. "
                    "This prediction depends on the chosen rule family.", **info)
