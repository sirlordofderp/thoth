"""Rank implication attempts. No access to answers or to proof verification."""
from functools import lru_cache
import json
from pathlib import Path
from provision import digest

MODEL = Path(__file__).with_name("d6")/"ranker.json"
FEATURES = ("ready","direct","ready_direct","one_more","ready_one_more",
            "two_more","ready_two_more","live_end","upstream_known")


def features(edges,known,goal):
    """All quantities invariant to atom renaming. Look ahead at most two edges."""
    one = {a for a,b in edges if b==goal}
    two = {a for a,b in edges if b in one}
    starts = {a for a,b in edges}
    reachable = {b for a,b in edges if a in known}
    for a,b in edges:
        ready = a in known
        direct = b==goal
        yield (ready,direct,ready and direct,b in one,ready and b in one,
               b in two,ready and b in two,b in starts,a in reachable)


@lru_cache(maxsize=1)
def model():
    data = MODEL.read_bytes()
    result = json.loads(data)
    weights = result["weights"]
    if tuple(result["features"])!=FEATURES or len(weights)!=len(FEATURES) or not all(
            type(w) is int and abs(w)<10**12 for w in weights):
        raise ValueError("Incompatible ranking model")
    return tuple(weights),digest(data)


def ordered(context,goal,policy):
    if policy=="original":
        return context.items()
    # Only reorder eligible atomic arrows. Preserve the search space and proof terms.
    choices = [(fact[1],fact[2]) for fact in context
               if isinstance(fact,tuple) and fact[0]=="→" and fact[2] not in context
               and isinstance(fact[1],str) and isinstance(fact[2],str)]
    if len(choices)<2:
        return context.items()
    if policy=="ready":
        ranked = sorted(choices,key=lambda edge:(edge[0] in context,edge[1]==goal),reverse=True)
    elif policy=="learned":
        weights,_ = model()
        scored = [sum(w for w,on in zip(weights,x) if on) for x in features(choices,context,goal)]
        ranked = [edge for edge,_ in sorted(zip(choices,scored),key=lambda item:item[1],reverse=True)]
    else:
        raise ValueError("Unknown search policy")
    pending = iter(ranked)
    slots = {("→",a,b) for a,b in choices}
    result = []
    for fact in context:
        if fact in slots:
            fact = ("→",*next(pending))
        result.append((fact,context[fact]))
    return result
