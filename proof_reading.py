"""Line evidence from masked Lean text. No elaboration or proof execution."""
from collections import defaultdict,deque
import re

BINDER=re.compile(r"[\(\{⦃]\s*([\w'₀-₉ ]+?)\s*:\s*([^(){}⦃⦄]+)[\)\}⦄]")
SHADOW=re.compile(r"(?:\b(?:have|let|obtain|suffices|fun|intro|rintro|rename_i)\s+)([\w']+)")


def hide_templates(text,warnings):
    if chr(96)+"(" not in text:
        return text
    chars=list(text)
    depth=0
    line=1
    for i,ch in enumerate(text):
        if ch=="\n":
            line+=1
            continue
        if ch=="(" and (depth or (i and text[i-1]==chr(96))):
            depth+=1
        if depth:
            chars[i]=" "
            if ch==")":
                depth-=1
    if depth:
        warnings.append(f"L{line} unfinished syntax quotation")
    return "".join(chars)


def binders(card):
    result={}
    for group,ty in BINDER.findall(card["binders"]):
        for name in group.split():
            if name!="_":
                result[name]=ty.strip()
    return result


def links(cards,tokenizer,stop):
    from bridge import Cancelled
    names=defaultdict(list)
    suffix=defaultdict(list)
    for c in cards:
        names[c["name"]].append(c["start"])
        suffix[c["name"].split(".")[-1]].append(c["start"])
    for c in cards:
        if stop.is_set():
            raise Cancelled()
        local=set(binders(c))
        evidence=set()
        tentative=set()
        proof_sites=set()
        first=c["body"].partition("\n")[0]
        for n,line in enumerate(c["code"].split("\n"),c["code_line"]):
            if n>=c["body_line"]:
                local.update(SHADOW.findall(line))
            for m in tokenizer.finditer(line):
                token=m[0]
                inside=n>c["body_line"] or (n==c["body_line"] and m.start()>=len(line)-len(first))
                dotted=m.start()>0 and line[m.start()-1]=="."
                if ("." in token and token.split(".")[0][0].islower()) or dotted:
                    for part in token.split(".")[0 if dotted else 1:]:
                        if len(part)>=3 and len(suffix.get(part,()))==1 and suffix[part][0]<c["start"]:
                            tentative.add((suffix[part][0],n))
                            if inside:
                                proof_sites.add((suffix[part][0],n))
                if token in ("by","where","fun","let","in","match","with","then","else","if"):
                    continue
                if token.split(".",1)[0] in local:
                    continue
                scope=c["name"].rpartition(".")[0] or c["scope"]
                if token.startswith("_root_."):
                    token=token[7:]
                    scope=""
                while True:
                    key=scope+"."+token if scope else token
                    if key in names:
                        prior=[s for s in names[key] if s<c["start"]]
                        if len(prior)==1:
                            evidence.add((prior[0],n))
                            if inside:
                                proof_sites.add((prior[0],n))
                        break
                    if not scope:
                        break
                    scope=scope.rpartition(".")[0]
                if len(evidence)>1024:
                    raise ValueError("Too many candidate dependencies.")
        if len(evidence|tentative)>1024:
            raise ValueError("Too many possible references.")
        c["dot_guesses"]=sorted(tentative-evidence)
        evidence.update(tentative)
        c["body_citations"]=sorted(proof_sites,key=lambda pair:(pair[1],pair[0]))
        c["citations"]=sorted(evidence,key=lambda pair:(pair[1],pair[0]))
        c["refs"]=sorted({t for t,n in evidence})


def mentions(card,tokenizer):
    params=binders(card)
    hits=defaultdict(list)
    uncertain=set()
    for n,line in enumerate(card["body"].split("\n"),card["body_line"]):
        uncertain.update(set(SHADOW.findall(line)) & params.keys())
        names={name.split(".")[0] for name in tokenizer.findall(line)}
        for name in params.keys() & names:
            if name not in uncertain:
                hits[name].append(n)
    return [(name,ty,hits[name],name in uncertain) for name,ty in params.items()]


def locations(card,nodes):
    rows=[]
    for dest,line in card["citations"]:
        target=nodes[dest]
        verb="may refer to" if (dest,line) in card["dot_guesses"] else "mentions"
        rows.append(f"L{line} {verb} {target['name']} (declared L{dest}, {target['label']}).")
    return rows


def upstream(card,nodes):
    queue=deque([card["start"]])
    parent={card["start"]:None}
    warnings=[]
    while queue:
        n=queue.popleft()
        c=nodes[n]
        if c["label"]!="source only":
            path=[]
            k=n
            while k is not None:
                path.append(f"{nodes[k]['name']} L{k}")
                k=parent[k]
            warnings.append(c["label"]+": "+" → ".join(reversed(path)))
        for t in c["refs"]:
            if t not in parent:
                parent[t]=n
                queue.append(t)
    return warnings


def audit(card,cards,tokenizer):
    nodes={c["start"]:c for c in cards}
    lines=["Named binders and visible body mentions:"]
    for name,ty,hits,shadow in mentions(card,tokenizer):
        msg=", ".join(f"L{i}" for i in hits) or "no explicit mention found"
        if shadow:
            msg+=" (possible shadowing, later uses uncertain)"
        lines.append(f"{name} : {ty} — {msg}")
    if len(lines)==1:
        lines.append("No simple named binders detected.")
    lines.append("Implicit and tactic use can be invisible. A mention does not establish necessity.")
    flags=upstream(card,nodes)
    lines.extend(["Potential upstream risks:",*(flags or ["No flagged local dependency detected."])])
    lines.extend(locations(card,nodes)[:24])
    return "\n".join(lines)


ACTIONS={
    "intro":"introduces a local assumption or variable",
    "rintro":"introduces and destructures a premise",
    "intros":"introduces assumptions or variables",
    "have":"states an intermediate claim",
    "suffices":"reduces the goal to a sufficient condition",
    "let":"defines a local expression",
    "obtain":"extracts witnesses or facts",
    "induction":"sets up induction",
    "cases":"splits into cases",
    "rcases":"destructures a value or proof",
    "by_cases":"splits on a proposition and its negation",
    "by_contra":"starts a contradiction argument",
    "constructor":"splits the goal into constructor requirements",
    "apply":"works backward from a rule",
    "refine":"gives a partial term and leaves subgoals",
    "rw":"rewrites using equalities",
    "simp":"simplifies with rewrite rules",
    "simpa":"tries to close the goal after simplification",
    "unfold":"expands a definition",
    "calc":"starts a chain of equalities or relations",
    "rfl":"appeals to reflexivity",
    "assumption":"looks for a matching hypothesis",
    "exact":"supplies a proof term",
    "omega":"invokes arithmetic automation",
    "decide":"tries a decidable computation",
    "sorry":"leaves a placeholder",
    "admit":"leaves a placeholder",
}
KEYS=re.compile(r"(?<![\w.'])("+"|".join(ACTIONS)+r")(?![\w'])")


def walk(card,cards,tokenizer,line_number=None):
    if not card["body"]:
        return "No body found. An assumption or incomplete statement has no proof to walk."
    nodes={c["start"]:c for c in cards}
    local=defaultdict(list)
    for dest,n in card["body_citations"]:
        local[n].append(f"{nodes[dest]['name']} L{dest}")
    for name,_,hits,_ in mentions(card,tokenizer):
        for n in hits:
            local[n].append(name)
    output=[]
    claims={}
    for n,raw in enumerate(card["body"].split("\n"),card["body_line"]):
        s=raw.strip().removeprefix(":=").strip()
        if not s or s=="by":
            continue
        prior=[f"{k} from L{claims[k]}" for k in dict.fromkeys(tokenizer.findall(s)) if k in claims]
        if m:=re.match(r"(?:by\s+)?(?:have|let|suffices)\s+([\w']+)",s):
            claims[m[1]]=n
        if line_number is not None and n!=line_number:
            continue
        local[n].extend(prior)
        actions=[ACTIONS[key] for key in dict.fromkeys(KEYS.findall(s))]
        if not actions:
            if s.startswith(("|","·","case ")):
                actions=["handles a branch"]
            elif n==card["body_line"]:
                actions=["gives a term directly"]
            elif not local[n] and line_number is None:
                continue
            else:
                actions=["continues the expression"]
        output.append(f"L{n} {s[:160]}\n  "+", then ".join(actions[:4])+
                      (" · mentions "+", ".join(local[n][:6]) if local[n] else ""))
        if len(output)>=24:
            output.append("First 24 steps shown. Ask about a specific line to continue.")
            break
    return "\n".join(output) or "No recognized step here. Inspect the original source."
