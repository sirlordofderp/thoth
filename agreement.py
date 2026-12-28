"""Exact version space for supervised affine compositions."""
from fractions import Fraction
from math import lcm


def coefficients(order,rules):
    slope,offset=Fraction(1),Fraction(0)
    for key in order:
        a,b=rules[key]
        slope,offset=a*slope,a*offset+b
    return slope,offset


def suggestion(maps,anchor):
    # Every survivor passes through the same integer example. Jointly integral
    # inputs form a lattice. Bounds on affine outputs cut it to an interval.
    step=lcm(*(m.denominator for m,b in maps))
    for x in sorted((anchor-step,anchor+step),key=lambda v:(abs(v),-v)):
        if abs(x)<=999999 and all(abs(m*x+b)<=999999 for m,b in maps):
            return x
    return None


def assess(matches,rules,demos,info,argument,intro,response):
    groups={}
    for order in matches:
        groups.setdefault(coefficients(order,rules),[]).append(list(order))
    info.update(map_count=len(groups),order_identified=len(matches)==1,
                maps=[dict(slope=str(m),offset=str(b),orders=orders)
                      for (m,b),orders in groups.items()])
    if len(matches)==1:
        return None
    first,second=matches[:2]
    ids=", ".join("#"+str(i) for i in info["support"])
    if len(groups)==1:
        probe=None
        hint="All orders give the same function. An intermediate step or trace could distinguish them."
    else:
        first,second=[orders[0] for orders in list(groups.values())[:2]]
        probe=suggestion(groups,demos[0]["x"])
        if probe is None:
            hint="No other input fits the integer limits for every possible answer. Ask for an intermediate step."
        else:
            hint=f"Try teaching {info['name']}({probe}) with the same pool."
    info["probe"]=probe
    detail=(f"{len(matches)} orders fit under the two- or three-step affine assumption. "
            f"The order is unknown. Both {' → '.join(first)} and {' → '.join(second)} fit. {hint}")
    reason=detail+f" Prior evidence: {ids}."
    if argument is None:
        return response("recorded",intro+detail,explanation=reason,**info)
    values=sorted({m*argument+b for m,b in groups})
    info["possible_values"]=list(map(str,values))
    if len(values)>1:
        return response("unknown",detail,explanation=reason,agreement="none",**info)
    value=str(values[0])
    agreement="function" if len(groups)==1 else "input"
    if agreement=="function":
        m,b=next(iter(groups))
        how=f"Every surviving order gives ({m}) × {argument} + ({b}) = {value}."
    else:
        how=f"The orders agree only at input {argument}."
    return response("predicted",f"{value}. {how} {detail}",prediction=value,
                    agreement=agreement,explanation=how+" "+reason,**info)
