"""Bounded ordered subsets of supervised affine operations, computed from active turns."""
from fractions import Fraction
from itertools import permutations
from agreement import assess


def apply(order, rules, argument):
    value = Fraction(argument)
    for name in order:
        slope, intercept = rules[name]
        value = slope * value + intercept
    return value


def compose(name, events, example, argument, infer, response):
    targets = {i:e for i,e in events.items() if e["name"]==name}
    pool = (example or next(iter(targets.values())))["pool"]
    if any(e["pool"] != pool for e in targets.values()):
        return response("clarify","Use the same operation pool for this lesson, or choose a new name.")
    sources = {n:{i:e for i,e in events.items() if e["name"]==n} for n in pool}
    info = dict(name=name,kind="composition",pool=pool,version=2,
                target_support=list(targets),primitive_support={n:list(d) for n,d in sources.items()},
                support=sorted([*targets,*(i for d in sources.values() for i in d)]))
    missing,conflict,rules = [],[],{}
    for n,records in sources.items():
        if not records or any(e["kind"]!="affine" for e in records.values()):
            missing.append(n)
            continue
        state,rule = infer(list(records.values()),"affine")
        if state=="unique":
            rules[n]=rule
        elif state=="conflict":
            conflict.append(n)
        else:
            missing.append(n)
    if missing or conflict:
        msg = "No new example recorded. " if example else ""
        if conflict:
            msg += "Conflicting affine examples for "+", ".join(conflict)+". "
        if missing:
            msg += "Teach two distinct affine inputs for "+", ".join(missing)+"."
        return response("conflict" if conflict else "unknown",msg,**info)
    demos=list(targets.values())
    if example:
        info["example"]=example
        demos.append(example)
    matches=[order for depth in (2,3) for order in permutations(pool,depth)
             if all(apply(order,rules,e["x"])==e["y"] for e in demos)]
    info.update(candidate_count=len(matches),affine_rules={n:[str(m),str(b)] for n,(m,b) in rules.items()})
    intro = "Example recorded. " if example else ""
    assumption = "two or three distinct affine operations from the named pool"
    if not matches:
        return response("conflict",intro+"No order fits assuming "+assumption+
                        ". Inspect lessons and withdraw an incorrect example.",**info)
    decision=assess(matches,rules,demos,info,argument,intro,response)
    if decision is not None:
        return decision
    order=matches[0]
    info.update(order=list(order),rule=" → ".join(order))
    if example:
        return response("recorded",intro+"Assuming "+assumption+", only this order fits: "+info["rule"]+".",**info)
    x=Fraction(argument)
    steps=[]
    for n in order:
        y=apply([n],rules,x)
        steps.append(f"{n}({x}) = {y}")
        x=y
    evidence=", ".join(steps)+"."
    ids=", ".join("#"+str(i) for i in info["support"])
    return response("predicted",f"{x}, assuming {assumption}. {evidence}",prediction=str(x),
                    explanation=f"Only {info['rule']} fits that family. {evidence} Compared using {ids}.",**info)
