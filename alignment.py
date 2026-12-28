"""Controlled English previews and evidence-bound proof recommendations."""
from collections import defaultdict
import re
import propositions as logic

ORIGIN = "goal alignment v1"
RESERVED = set("if then only and or not implies iff given conclude true false".split())


def reply(status, answer, **fields):
    return dict(origin=ORIGIN, status=status, answer=answer, **fields)


def reference(row):
    return [row["id"], row["sha256"]]


def ledger(rows):
    words = defaultdict(dict)
    traces = {}
    decided = set()
    for row in rows:
        r = row["result"]
        if r["origin"] != ORIGIN:
            continue
        if "decision" in r:
            decided.add(r["decision"])
        if "binding" in r:
            word, letter = r["binding"]
            words[word][row["id"]] = (letter, row["sha256"])
        if "withdraw" in r:
            word, idx = r["withdraw"]
            words[word].pop(idx, None)
        if "trace" in r:
            traces[row["id"]] = row
        if "drop" in r:
            traces.pop(r["drop"], None)
    return words, traces, decided


def valid(r, words):
    return all(sorted([[i,h] for i,(_,h) in words[w].items()]) == ids
               for w,ids in r["bindings"].items())


def parse_clause(text, words, refs):
    def atom(token):
        if re.fullmatch("[a-z]", token):
            return token.upper()
        if not re.fullmatch("[a-z]{2,30}", token) or token in RESERVED:
            raise ValueError("Use one word per proposition and one connective per clause.")
        choices = words[token]
        if not choices:
            raise ValueError(f"What does {token} mean? Propose a mapping with word {token} = A.")
        refs[token] = sorted([[i,h] for i,(_,h) in choices.items()])
        if len({v for v,_ in choices.values()}) > 1:
            options = ", ".join(f"#{i} {v}" for i,(v,_) in choices.items())
            raise ValueError(f"Which meaning of {token}? {options}. Withdraw the unwanted binding.")
        return next(iter(choices.values()))[0]

    if m := re.fullmatch(r"if ([a-z]+) then ([a-z]+)", text):
        return ("→", atom(m[1]), atom(m[2]))
    if m := re.fullmatch(r"([a-z]+) (if|only if|implies|and|or|iff) ([a-z]+)", text):
        a,b = atom(m[1]),atom(m[3])
        if m[2] == "if":
            return ("→", b, a)
        return (logic.OPS.get(m[2],"→"), a, b)
    return atom(text)


def role(p, facts, goal):
    return [p[0],p[1] in facts,p[2]==goal] if isinstance(p,tuple) else ["atom",p==goal]


def interpret(q, words, traces):
    m = re.fullmatch(r"interpret given (.+) conclude (.+)", q)
    if not m:
        raise ValueError("Try interpret given rain, if rain then wet conclude wet.")
    refs = {}
    facts = [parse_clause(t.strip(),words,refs) for t in m[1].split(",")]
    goal = parse_clause(m[2],words,refs)
    return preview(facts,goal,words,refs,traces)


def consequences(q,words,traces):
    """English Horn fragment. Never guess an ambiguous connective or reverse an arrow."""
    m=re.fullmatch(r"(given|if) (.+?)[,.]? what follows",q)
    if not m:
        raise ValueError("Try Given A is true and A implies B, what follows?")
    refs={}
    facts=[]
    for clause in re.split(r", (?:and )?| and ",m[2]):
        if atom:=re.fullmatch(r"([a-z]+) (?:is true|holds)",clause):
            clause=atom[1]
        elif rev:=re.fullmatch(r"([a-z]+) follows from ([a-z]+)",clause):
            clause=f"{rev[2]} implies {rev[1]}"
        elif not re.fullmatch(r"[a-z]+ (?:implies|if|only if) [a-z]+|if [a-z]+ then [a-z]+",clause):
            raise ValueError("Use explicit facts like A is true and rules like A implies B.")
        facts.append(parse_clause(clause,words,refs))
    known={f for f in facts if isinstance(f,str)}
    if not known:
        raise ValueError("Which starting proposition holds?")
    derived=[]
    steps=[]
    while True:
        size=len(known)
        for f in facts:
            if isinstance(f,tuple) and f[1] in known and f[2] not in known:
                known.add(f[2])
                derived.append(f[2])
                steps.append(f"{f[1]} implies {f[2]}, so {f[2]} follows.")
        if size==len(known):
            break
    if not derived:
        return reply("unresolved","No new atomic conclusion follows by forward application. Check implication direction and starting facts.")
    goal=derived[-1]
    for g in reversed(derived[:-1]):
        goal=("∧",g,goal)
    r=preview(facts,goal,words,refs,traces)
    r["conclusions"]=derived
    r["answer"]=" ".join(steps)+"\nMy interpretation for review:\n"+r["answer"].lstrip()
    return r


def preview(facts,goal,words,refs,traces):
    tree = goal
    for fact in reversed(facts):
        tree = ("→",fact,tree)
    body = logic.render(tree)
    parsed,names = logic.parse(body)
    if parsed != tree:
        raise ValueError("Cannot round-trip this statement.")
    target = "∀ " + " ".join(names) + " : Prop, " + body
    roles = [role(p,facts,goal) for p in facts]
    votes = [0]*len(facts)
    support = []
    for row in traces.values():
        r = row["result"]
        if valid(r,words) and r["trace"] in roles:
            support.append(reference(row))
            for j,key in enumerate(roles):
                votes[j] += int(key == r["trace"])
    order = sorted(range(len(facts)), key=lambda i:-votes[i])
    advice = ""
    if support:
        advice = "\nApproved traces suggest starting with " + logic.render(facts[order[0]]) + "."
    mapping = ", ".join(f"{w} = {next(iter(words[w].values()))[0]}" for w in refs)
    return reply("proposal",f"{mapping}\n{target}{advice}\nReview, then use check goal #N with this turn number.",
                 goal=target, body=body, bindings=refs, roles=roles, ranking=order,
                 premises=list(map(logic.render,facts)), recommendations=support)


def trace_role(preview, proof):
    # Only attribute a first application when the entire proof is a direct application.
    term = proof["source"].split(":=\n",1)[1].splitlines()[0].strip()
    binders = []
    while m := re.fullmatch(r"\(fun (h\d+) => (.+)\)", term):
        binders.append(m[1])
        term = m[2]
    m = re.fullmatch(r"\((h\d+) (h\d+)\)", term)
    if m and len(binders)==len(preview["roles"]) and m[1] in binders and m[2] in binders:
        key = preview["roles"][binders.index(m[1])]
        if key == ["→",True,True]:
            return key


def reconstruct(r, rows):
    words,_,_ = ledger(rows)
    if not valid(r,words):
        raise ValueError("The word evidence changed. Interpret again.")
    return r["body"]


def handle(q, rows, stop):
    raw=q.strip()
    q = " ".join(raw.removesuffix("?").casefold().split())
    action = re.fullmatch(r"(approve word|reject word|withdraw word|check goal|approve trace|withdraw trace) #(\d+)",q)
    if q.startswith(("given ","if ")) and q.endswith(" what follows"):
        letters=set(re.findall(r"\b[A-Za-z]\b",raw))
        if len(letters)!=len({s.lower() for s in letters}):
            return reply("clarify","Use consistent case for each proposition.")
        words,traces,_=ledger(rows)
        try:
            return consequences(q,words,traces)
        except ValueError as exc:
            return reply("clarify",str(exc))
    if not action and not q.startswith(("word ","interpret ")) and q!="word book":
        return None
    words,traces,decided = ledger(rows)
    if q=="word book":
        items = [f"#{i} {w} = {v}" for w in words for i,(v,_) in words[w].items()]
        return reply("reference", ", ".join(items) or "No approved words.")
    if q.startswith("word "):
        m = re.fullmatch(r"word ([a-z]{2,30})\s*=\s*([a-z])",q)
        if not m or m[1] in RESERVED:
            return reply("clarify","Use word rain = A. Avoid connective names.")
        return reply("proposal",f"{m[1]} means {m[2].upper()}. Approve word #N or reject word #N.",
                     candidate=[m[1],m[2].upper()])
    if q.startswith("interpret "):
        try:
            return interpret(q,words,traces)
        except ValueError as exc:
            return reply("clarify",str(exc))
    verb,idx = action[1],int(action[2])
    row = next((row for row in rows if row["id"]==idx),None)
    r = row["result"] if row else {}
    unavailable = reply("unresolved","Missing, stale or ineligible turn. Review the current word book and interpret again.")
    if r.get("origin") != ORIGIN:
        return unavailable
    if verb in ("approve word","reject word") and "candidate" in r and idx not in decided:
        if verb=="reject word":
            return reply("reference","Rejected. Kept in history only.",decision=idx)
        word,v = r["candidate"]
        if any(value==v for value,_ in words[word].values()):
            return reply("clarify","This binding is already active.")
        return reply("reference",f"Approved {word} = {v}.",decision=idx,binding=[word,v],evidence=reference(row))
    if verb=="withdraw word" and "binding" in r and idx in words[r["binding"][0]]:
        return reply("reference","Binding withdrawn.",withdraw=[r["binding"][0],idx])
    if verb=="withdraw trace" and idx in traces:
        return reply("reference","Recommendation withdrawn.",drop=idx)
    if "bindings" not in r or not valid(r,words):
        return unavailable
    if verb=="approve trace" and r.get("status")=="checked" and r.get("step") and idx not in decided:
        return reply("reference","Approved direct application for recommendations.",decision=idx,
                     trace=r["step"],bindings=r["bindings"],evidence=reference(row))
    if verb=="check goal" and "roles" in r:
        proof = logic.prove(r["body"],stop)
        if proof.get("goal")!=r["goal"]:
            return unavailable
        proof.update(origin=ORIGIN,body=r["body"],bindings=r["bindings"],preview=reference(row))
        if proof["status"]=="checked":
            proof["step"] = trace_role(r,proof)
        elif proof["status"]=="refuted":
            proof["answer"] += "\n" + r["goal"] + "\nShould this assignment be allowed, or is a premise missing?"
        else:
            proof["answer"] += " Would you like to review the target before retrying?"
            proof["answer"] += "\n" + r["goal"]
        return proof
    return unavailable
