"""Conversation-local propositional assumptions in a small controlled English grammar."""
from itertools import product
import re
import propositions

ORIGIN = "notebook logic v1"
HELP = ("Use one proposition letter or a short statement like “the lamp is on”. "
        "Try “Assume if A then B”, then “Does it follow that B?”")
RESERVED = set("not and or but if then only unless either neither nor iff implies except "
               "all any some no each every never always is are it this that they".split())


# The direction is from the sufficient condition to the necessary one.
CONDITIONS = {
    "necessary and sufficient": "iff",
    "sufficient and necessary": "iff",
    "a necessary and sufficient condition": "iff",
    "a sufficient and necessary condition": "iff",
    "necessary": "reverse",
    "a necessary condition": "reverse",
    "required": "reverse",
    "sufficient": "implies",
    "a sufficient condition": "implies",
}
CONDITION_WORDS = re.compile(r"\b(?:necessary|unnecessary|sufficient|insufficient|required|optional)\b")


def response(status,answer,**more):
    return dict(origin=ORIGIN,status=status,answer=answer,**more)


def atom(text):
    if re.fullmatch("[a-z]",text):
        return text.upper()
    m = re.fullmatch(r"([a-z]+(?: [a-z]+){0,3}) is (not )?([a-z]+(?: [a-z]+){0,3})",text)
    if not m or RESERVED.intersection((m[1]+" "+m[3]).split()):
        raise ValueError(HELP)
    positive = m[1]+" is "+m[3]
    return ("not",positive) if m[2] else positive


def clause(text):
    parts = re.split(r" (and|or) ",text)
    if len(set(parts[1::2]))>1 or len(parts)>7:
        raise ValueError("Please split mixed conjunctions and disjunctions into separate assumptions.")
    items = []
    for raw in parts[::2]:
        if raw.startswith("not "):
            value = atom(raw[4:])
            if isinstance(value,tuple):
                raise ValueError("Please simplify the double negative.")
            items.append(("not",value))
        else:
            items.append(atom(raw))
    result = items.pop()
    while items:
        result = (parts[1],items.pop(),result)
    return result


def parse(text):
    if CONDITION_WORDS.search(text):
        for phrase,op in CONDITIONS.items():
            sep = " is "+phrase+" for "
            if sep in text:
                left,right = text.split(sep,1)
                if CONDITION_WORDS.search(left+" "+right):
                    break
                a,b = clause(left),clause(right)
                return ("implies",b,a) if op=="reverse" else (op,a,b)
        raise ValueError("Specify which condition is necessary or sufficient for the other. Use single letters for complex clauses.")
    if text.startswith("if "):
        parts = text[3:].split(" then ")
        if len(parts)!=2:
            raise ValueError("Complete the conditional with “then”.")
        return ("implies",clause(parts[0].removesuffix(",")),clause(parts[1]))
    for sep,op in ((" if and only if ","iff"),(" only if ","implies"),
                   (" if ","reverse"),(" implies ","implies")):
        if sep in text:
            a,b = map(clause,text.split(sep,1))
            return ("implies",b,a) if op=="reverse" else (op,a,b)
    return clause(text)


def show(node):
    if isinstance(node,str):
        return node
    if node[0]=="not":
        return "not (" + show(node[1]) + ")"
    return f"({show(node[1])} {node[0]} {show(node[2])})"


def atoms(node):
    if isinstance(node,str):
        return {node}
    return set().union(*(atoms(x) for x in node[1:]))


def formal(node,symbols):
    if isinstance(node,str):
        return symbols[node]
    if node[0]=="not":
        return "(¬"+formal(node[1],symbols)+")"
    op = {"and":"∧","or":"∨","implies":"→","iff":"↔"}[node[0]]
    return f"({formal(node[1],symbols)} {op} {formal(node[2],symbols)})"


def active(rows):
    facts = {}
    for row in rows:
        r = row["result"]
        if r["origin"]==ORIGIN:
            if "fact" in r:
                facts[row["id"]] = r["fact"]
            if "retracted" in r:
                facts.pop(r["retracted"],None)
    return facts


def reviewed(rows):
    """Never give a saved assumption a new interpretation on upgrade."""
    facts = active(rows)
    pending = []
    for row in rows:
        i = row["id"]
        if i not in facts:
            continue
        result = row["result"]
        try:
            meaning = show(parse(facts[i]))
        except ValueError:
            meaning = None
        # Legacy notebooks kept the original interpretation in the displayed answer.
        if meaning is None or result.get("meaning", meaning) != meaning or (
                "meaning" not in result and
                result.get("answer") != "Assumed for this conversation: "+meaning+"."):
            pending.append(f"#{i}  {facts[i]}")
    if pending:
        raise ValueError("These saved assumptions need review. Retract each affected ID and restate it explicitly.\n"+"\n".join(pending))
    return facts


def listing(facts):
    return "\n".join(f"#{i}  {show(parse(fact))}" for i,fact in facts.items())


def vocabulary(nodes):
    names = set().union(*(atoms(x) for x in nodes))
    if len(names)>8:
        raise ValueError("Use up to eight distinct propositions. Start a fresh conversation or retract an assumption.")
    symbols = {x:x for x in names if len(x)==1}
    free = (c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in names)
    for part in sorted(names-symbols.keys()):
        symbols[part] = next(free)
    return symbols


def minimal(mask_by_id, blocked):
    """Greedily remove later premises. Inclusion minimal, not necessarily shortest."""
    keys = list(mask_by_id)
    for i in reversed(list(keys)):
        left = blocked
        for j in keys:
            if i!=j:
                left &= mask_by_id[j]
        if not left:
            keys.remove(i)
    return keys


def reason(facts,question):
    nodes = {i:parse(v) for i,v in facts.items()}
    target = parse(question)
    symbols = vocabulary([*nodes.values(),target])
    names = sorted(symbols.values())
    worlds = [dict(zip(names,x)) for x in product((False,True),repeat=len(names))]
    full = (1<<len(worlds))-1

    def mask(node):
        goal,_ = propositions.parse(formal(node,symbols))
        return sum(1<<i for i,w in enumerate(worlds) if propositions.holds(goal,w))

    masks = {i:mask(v) for i,v in nodes.items()}
    possible = full
    for bits in masks.values():
        possible &= bits
    positive = mask(target)
    yes,no = possible & positive, possible & ~positive
    info = dict(question=question,interpretation=show(target),scope=list(facts),
                symbols={v:k for k,v in symbols.items()},world_count=possible.bit_count())
    if not possible:
        core = minimal(masks,full)
        details = listing({i:facts[i] for i in core})
        return response("conflict","These assumptions cannot all hold. I suspended inference.\n"+details,
                        verdict="conflict",support=core,explanation=details,**info)
    if yes and no:
        def witness(bits):
            example = worlds[(bits & -bits).bit_length()-1]
            return {info["symbols"][k]:v for k,v in example.items()}
        examples = [witness(yes),witness(no)]
        detail = "\n".join(tag+": "+", ".join(f"{k} = {v}" for k,v in w.items())
                           for tag,w in zip(("Possible yes","Possible no"),examples))
        return response("unknown","Both answers fit the assumptions.\n"+detail,verdict="unknown",
                        witnesses=examples,explanation=detail,**info)
    support = minimal(masks,(full ^ positive) if yes else positive)
    conclusion = target if yes else ("not",target)
    statement = formal(conclusion,symbols)
    for i in reversed(support):
        statement = f"({formal(nodes[i],symbols)} → {statement})"
    details = listing({i:facts[i] for i in support}) or "No assumptions needed."
    names_used = {s for s in names if s in statement}
    key = ", ".join(f"{k} = {info['symbols'][k]}" for k in names if k in names_used and info['symbols'][k]!=k)
    verdict = "yes" if yes else "no"
    count = possible.bit_count()
    explanation = ("Only one Boolean assignment fits your assumptions." if count == 1 else
                   f"All {count} Boolean assignments consistent with your assumptions give the same answer.")
    explanation += f"\nOne sufficient set:\n{details}"
    return response("entailed",f"{verdict.capitalize()}. The assumptions imply {show(conclusion)}.\n"
                    +details+"\n"+(key+"\n" if key else "")+statement+
                    "\nBoolean reasoning. Type “check in Lean” to check this implication.",
                    verdict=verdict,formal=statement,support=support,explanation=explanation,**info)


def handle(text,rows,previous,stop):
    q = " ".join(text.strip().lower().split()).removesuffix("?").removesuffix(".").strip()
    last = previous["result"] if previous else {}
    if q=="check in lean" and last.get("origin")==ORIGIN:
        try:
            facts = reviewed(rows)
        except ValueError as exc:
            return response("clarify",str(exc))
        if last.get("status")!="entailed":
            return response("clarify","Ask a question with a definite answer before checking a proof.")
        try:
            current = reason(facts,last["question"])
        except ValueError:
            return response("clarify","Please restate the question before checking it.")
        if any(current.get(k)!=last.get(k) for k in
               ("verdict","interpretation","support","scope","symbols","formal")):
            return response("clarify","The interpretation or evidence changed. Ask the question again first.")
        result = propositions.prove(current["formal"],stop)
        result.update(request="prove "+last["formal"],symbols=last["symbols"],
                      support=last["support"],refers_to=previous["id"])
        if result["status"]=="checked":
            result["answer"] += "\nOnly the implication is checked. Its premises remain assumptions."
        return result
    if q in ("assumptions","list assumptions"):
        try:
            return response("inventory",listing(reviewed(rows)) or "No active assumptions in this conversation.")
        except ValueError as exc:
            return response("clarify",str(exc))
    if m:=re.fullmatch(r"(?:retract|withdraw assumption) #?([0-9]{1,12})",q):
        i = int(m[1])
        if i not in active(rows):
            return response("unresolved","No active assumption with that ID here. Type “assumptions”.")
        return response("retracted",f"Retracted #{i}. Ask again to evaluate the remaining evidence.",retracted=i)
    try:
        if q.startswith("assume "):
            facts = reviewed(rows)
            if len(facts)>=24:
                raise ValueError("Limit of 24 assumptions. Retract one first.")
            fact = q[7:]
            node = parse(fact)
            vocabulary([node,*map(parse,facts.values())])
            return response("assumed","Assumed for this conversation: "+show(node)+".",fact=fact,meaning=show(node))
        if m:=re.fullmatch(r"(?:does it follow that|can we conclude that|is it true that|can i infer that|can we infer that) (.+)",q):
            return reason(reviewed(rows),m[1])
        if q.startswith("is ") and CONDITION_WORDS.search(q):
            for phrase in CONDITIONS:
                sep = " "+phrase+" for "
                if sep in q:
                    left,right = q[3:].split(sep,1)
                    return reason(reviewed(rows),left+" is "+phrase+" for "+right)
            raise ValueError("Try “Is A necessary for B?” or “Is A sufficient for B?”")
        if q.startswith("assume") or q.startswith("does it follow"):
            return response("clarify",HELP)
    except ValueError as exc:
        return response("clarify",str(exc)+" Nothing was added.")
    return None
