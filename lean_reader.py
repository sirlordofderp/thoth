"""Read Lean as inert text. All locations refer to a saved byte snapshot."""
import base64
import lean_insight
import working_memory
import proof_reading
import premise_test
import re
from pathlib import Path
from provision import digest
from bridge import Cancelled

ORIGIN = "Lean source reader v1"
LIMIT = 1024*1024
KINDS = "def theorem lemma instance structure inductive coinductive class example axiom opaque abbrev constant constants".split()
COMMAND = re.compile(
    r"^\s*(?:@\[[^\]]*\]\s*)*(?:(?:private|protected|noncomputable|local|unsafe|partial|scoped|public|meta)\s+)*"
    r"("+"|".join(KINDS)+r"|namespace|section|end|import|variable|variables|include|omit|open|export|notation|infix[lr]?|prefix|postfix|syntax|macro_rules|macro|elab_rules|elab|attribute|set_option|universe|mutual|initialize|#[a-zA-Z_]+)(?![\w'])")
NAME = re.compile(r"(?:«[^»\n]+»|[^\W\d][\w'?!]*)(?:\.(?:«[^»\n]+»|[^\W\d][\w'?!]*))*")
PROOFS = {"theorem","lemma","example"}


def mask(text,stop):
    """Blank strings and nested comments without moving line/column offsets."""
    out=list(text)
    i=depth=0
    quote=None
    line=start=1
    while i<len(text):
        if i%4096==0 and stop.is_set():
            raise Cancelled()
        if text[i]=="\n":
            line+=1
            i+=1
            continue
        size=1
        closed=False
        if depth:
            if text.startswith("/-",i):
                depth+=1
                size=2
            elif text.startswith("-/",i):
                depth-=1
                size=2
        elif quote:
            if text.startswith(quote,i):
                closed=True
                size=len(quote)
                quote=None
            elif quote=='"' and text[i]=="\\" and text[i+1:i+2] not in ("","\n"):
                size=2
        elif text.startswith("--",i):
            j=text.find("\n",i)
            size=(len(text) if j<0 else j)-i
        elif text.startswith("/-",i):
            start,depth,size=line,1,2
        elif text[i]=='"':
            start,quote=line,'"'
        elif text[i]=="r" and (m:=re.compile(r'r(#+)"').match(text,i)):
            start,quote,size=line,'"'+m[1],len(m[0])
        elif text[i]=="'" and (m:=re.compile(r"'(?:\\.|[^'\n])'").match(text,i)):
            size=len(m[0])
        else:
            i+=1
            continue
        out[i:i+size]=" "*size
        if closed:
            out[i+size-1]="·"
        i+=size
    return "".join(out),([f"L{start} unclosed comment or string"] if depth or quote else [])


def split_header(code):
    stack=[]
    colon=None
    expected={"(":")","[":"]","{":"}","⦃":"⦄"}
    for i,c in enumerate(code):
        if c in expected:
            stack.append(expected[c])
        elif stack and c==stack[-1]:
            stack.pop()
        elif not stack:
            if code.startswith(":=",i) or code.startswith(" where",i) or (c=="|" and not code[code.rfind("\n",0,i)+1:i].strip()):
                return code[:i],colon,code[i:],False
            if c==":" and colon is None:
                colon=i
    return code,colon,"",bool(stack)


def compact(s):
    return " ".join(s.split())


def index(raw,stop):
    if not raw or len(raw)>LIMIT or b"\x00" in raw:
        raise ValueError("Choose a nonempty UTF-8 Lean file up to 1 MiB.")
    text=raw.decode("utf-8-sig").replace("\r\n","\n").replace("\r","\n")
    masked,warnings=mask(text,stop)
    masked=proof_reading.hide_templates(masked,warnings)
    lines=masked.split("\n")
    events=[]
    opaque=None
    for line,s in enumerate(lines,1):
        indent=len(s)-len(s.lstrip())
        if opaque is not None:
            if not s.strip() or indent>opaque:
                continue
            opaque=None
        if re.match(r"^\s*(?:import \w*\.\w*\.default\b|begin\s*$|meta def |#check_failure )",s):
            warnings.append(f"L{line} possible older or unsupported syntax")
        if m:=COMMAND.match(s):
            if m[1] in ("macro","macro_rules","elab","elab_rules"):
                opaque=indent
                warnings.append(f"L{line} metaprogram body skipped. Generated declarations unavailable.")
            events.append((line,m[1],m.end(),indent))
    if len(events)>12000:
        raise ValueError("Too many commands for this reader.")
    frames=[]
    scope=[]
    variables=[]
    imports=[]
    directives=[]
    cards=[]
    for j,(start,kind,offset,indent) in enumerate(events):
        if stop.is_set():
            raise Cancelled()
        end=events[j+1][0]-1 if j+1<len(events) else len(lines)
        while end>start and not lines[end-1].strip():
            end-=1
        block="\n".join(lines[start-1:end])
        tail=block[offset:].strip()
        if kind=="import":
            imports.append((start,compact(tail.split("\n")[0])))
            continue
        if kind in ("namespace","section","mutual"):
            name=lines[start-1][offset:].strip().split()[0] if lines[start-1][offset:].strip() else ""
            if kind=="namespace":
                for segment in name.split("."):
                    frames.append((segment,len(scope),len(variables),start))
                    scope.append(segment)
            else:
                frames.append((name,len(scope),len(variables),start))
            if len(frames)>128:
                raise ValueError("Excessive scope nesting.")
            continue
        if kind=="end":
            close=lines[start-1][offset:].strip().split()
            for ending in reversed(close[0].split(".") if close else [""]):
                if not frames:
                    warnings.append(f"L{start} unmatched end")
                    break
                name,n,v,_=frames.pop()
                if ending and ending!=name:
                    warnings.append(f"L{start} mismatched end")
                del scope[n:]
                del variables[v:]
            continue
        if kind in ("variable","variables"):
            variables.append((start,compact(tail)))
            if kind=="variables":
                warnings.append(f"L{start} possible Lean 3 syntax")
            continue
        if kind not in KINDS:
            directives.append((start,kind))
            if kind in ("syntax","macro","notation","elab","include","omit","infix","infixl","infixr","prefix","postfix"):
                warnings.append(f"L{start} {kind} semantics unavailable")
            continue
        name=NAME.match(tail)
        if kind=="example" or not name:
            local=f"{kind}@{start}"
            if kind not in ("example","instance"):
                warnings.append(f"L{start} missing or unsupported name")
        else:
            local=name[0]
            tail=tail[name.end():].strip()
        full=local[7:] if local.startswith("_root_.") else ".".join(scope+[local])
        if len(full)>1024:
            raise ValueError("Qualified name exceeds reader limits.")
        head,colon,body,broken=split_header(tail)
        label="source only"
        if kind in ("axiom","constant","constants"):
            label="assumed"
        elif re.search(r"\b(?:sorry|admit|sorryAx)\b",tail):
            label="placeholder"
        elif broken or (kind in PROOFS and (colon is None or not body or compact(body) in (":=",":= by"))):
            label="incomplete"
        if label in ("placeholder","incomplete"):
            warnings.append(f"L{start} {label}")
        stripped=block.rstrip()
        code_line=start+stripped.count("\n",0,len(stripped)-len(tail))
        body_line=start+stripped.count("\n",0,len(stripped)-len(body))
        cards.append(dict(name=full,kind=kind,start=start,end=end,scope=".".join(scope),
                          code_line=code_line,body_line=body_line,
                          binders=compact(head if colon is None else head[:colon]),
                          target=compact(head[colon+1:]) if colon is not None else "",
                          variables=variables.copy(),code=tail,body=body,label=label))
        if len(cards)>5000 or len(variables)>500:
            raise ValueError("Index exceeds local limits.")
    warnings.extend(f"L{line} unclosed scope" for _,_,_,line in frames)
    proof_reading.links(cards,NAME,stop)
    return dict(cards=cards,imports=imports,directives=directives,warnings=warnings,lines=len(lines))


def tag(c):
    return f"L{c['start']}-{c['end']} {c['kind']} {c['name']} [{c['label']}]"


def overview(idx):
    cards=idx["cards"]
    issues=idx["warnings"]
    imports=", ".join(f"{s} (L{i})" for i,s in idx["imports"][:12]) or "none detected"
    result=[f"{len(cards)} declaration candidates. Imports: {imports[:600]}."]
    if idx["directives"]:
        result.append("Other commands: "+", ".join(f"{k} L{i}" for i,k in idx["directives"][:10]))
    if not cards:
        result.append("No ordinary declarations found. Imports and syntax commands are listed without expansion.")
    if issues:
        result.append(f"{len(issues)} warnings. "+" / ".join(issues[:8]))
    result.extend(tag(c)[:200] for c in cards[:10])
    if len(cards)>10:
        result.append("Use lean list 11 for the next page.")
    result.append("Try lean show NAME, lean uses NAME, lean depends NAME or lean line 10. Try lean context NAME for suggested premises, lean walk NAME for steps and lean evidence NAME for premises. Use lean audit or lean preview NAME for a separate proof attempt.")
    return "\n".join(result)


def snapshot(path,stop):
    path=Path(path)
    if path.suffix.lower()!=".lean" or not path.is_file():
        raise ValueError("Select one regular .lean file.")
    with path.open("rb") as stream:
        raw=stream.read(LIMIT+1)
    idx=index(raw,stop)
    sha=digest(raw)
    return dict(origin=ORIGIN,status="reference",filename=path.name,sha256=sha,
                snapshot=base64.b64encode(raw).decode("ascii"),count=len(idx["cards"]),
                answer=f"{path.name} · {sha[:12]}\nSource only. No execution or verification.\n"+overview(idx))


def describe(c,cards):
    parts=[tag(c)]
    if c["variables"]:
        parts.append("In scope (use uncertain): "+", ".join(f"L{i} {v}" for i,v in c["variables"]))
    if c["binders"]:
        parts.append("Local binders: "+c["binders"])
    if c["target"] and c["kind"] in PROOFS:
        parts.append("Possible reading: "+lean_insight.reading(c))
    if c["target"]:
        parts.append(("Claim: " if c["kind"] in PROOFS else "Type: ")+c["target"])
        if c["kind"] in PROOFS:
            goal=c["target"]
            if "→" in goal and not any(t in goal for t in ("(","∀","∃","↔")):
                lhs,rhs=goal.split("→",1)
                parts.append(f"If {lhs.strip()} holds, the stated conclusion is {rhs.strip()}.")
            elif goal.count(" = ")==1 and not any(t in goal for t in ("∀","∃","→","↔",">","<")):
                lhs,rhs=goal.split(" = ")
                parts.append(f"The statement equates {lhs} with {rhs}.")
    if c["label"]=="assumed":
        parts.append("This is an assumption supplied without proof.")
    elif c["label"] in ("placeholder","incomplete"):
        parts.append("Treat this declaration as unfinished.")
    hints={"simp":"simplification","simp_all":"simplification","induction":"induction",
           "cases":"case analysis","rfl":"reflexivity","exact":"a direct term","apply":"rule application",
           "rw":"rewriting","constructor":"constructor introduction","intro":"introducing assumptions",
           "contradiction":"contradiction"}
    steps=list(dict.fromkeys(hints[t] for t in NAME.findall(c["body"]) if t in hints))
    if steps:
        parts.append("Possible steps from tokens: "+", ".join(steps))
    if c["body"]:
        parts.append("Body excerpt: "+compact(c["body"])[:350])
    links=[tag(d) for d in cards if d["start"] in c["refs"]]
    parts.append("Possible local dependencies: "+(", ".join(links) or "none detected"))
    return "\n".join(parts)


def handle(text,rows,stop):
    q=text.strip().removesuffix("?").strip()
    drop=None
    limit=working_memory.DEFAULT
    if q.lower() in ("which lemmas might help","what could help here","suggest premises"):
        q="lean shortlist"
    elif q.lower() in ("did the proof use them","compare with the proof","check the suggestions"):
        q="lean compare"
    elif q.lower().startswith("lean context ") or q.lower().startswith("which lemmas might help with "):
        try:
            q,limit=working_memory.budget(q)
        except ValueError as exc:
            return working_memory.notice(str(exc))
        q=re.sub(r"^which lemmas might help with ","lean context ",q,flags=re.I)
    requested_line=None
    if m:=re.fullmatch(r"(?:walk me through|how (?:is|was)) (.+?)(?: proved)?",q,re.I):
        if q.lower().startswith("walk me through") or q.lower().endswith(" proved"):
            q="lean walk "+m[1]
    if q.lower() in ("lean walk this proof","lean walk that proof","lean walk it","how does this proof work","explain the proof"):
        q="lean walkthrough"
    elif q.lower() in ("which assumptions are actually used","which premises are used","what does it rely on","is this proof complete"):
        q="lean evidence"
    elif m:=re.fullmatch(r"what happens (?:on|at) line (\d+)",q,re.I):
        requested_line=int(m[1])
        q="lean line "+m[1]
    elif m:=re.fullmatch(r"(?:what if (?:we|i) (?:drop|remove)|do we need|lean omit) ([\w']+)(?: from (.+))?",q,re.I):
        drop=m[1]
        q="lean walk "+m[2] if m[2] else "lean walkthrough"
    if q.lower() in ("what is this file about","summarize this file","summarize the file","explain this file"):
        q="lean summary"
    elif q.lower() in ("what needs review","what is unfinished","what is incomplete"):
        q="lean issues"
    elif q.lower() in ("explain that theorem","what does that mean","explain that declaration"):
        q="lean selected"
    elif m:=re.fullmatch(r"(?:explain|what is) ([\w.?!']+)(?: in this file)?",q,re.I):
        if "in this file" in q.lower() or "." in m[1]:
            q="lean show "+m[1]
    elif m:=re.fullmatch(r"(?:how does|does) (.+?) (?:depend on|use) (.+)",q,re.I):
        q=f"lean trace {m[1]} to {m[2]}"
    if q.lower() not in ("what does this prove","where is that used") and (m:=re.fullmatch(r"(where is|what does|which assumptions does) (.+?) (used|prove|need)",q,re.I)):
        action={"used":"uses","prove":"show","need":"assumptions"}[m[3].lower()]
        q=f"lean {action} {m[2]}"
    if q.lower() not in ("what does this prove","lean overview","where is that used","which assumptions matter","what does that depend on","show its source") and not q.lower().startswith("lean "):
        return None
    row=next((r for r in reversed(rows) if r["result"]["origin"]==ORIGIN and "snapshot" in r["result"]),None)
    if not row:
        return None
    saved=row["result"]
    raw=base64.b64decode(saved["snapshot"],validate=True)
    if digest(raw)!=saved["sha256"]:
        raise ValueError("Snapshot checksum mismatch.")
    idx=index(raw,stop)
    cards=idx["cards"]
    previous=None
    follow={"lean shortlist":"context","lean compare":"compare","lean walkthrough":"walk","lean evidence":"evidence","lean selected":"show","where is that used":"uses","which assumptions matter":"assumptions",
            "what does that depend on":"depends","show its source":"source"}
    selected=None
    def answer(msg):
        return dict(origin=ORIGIN,status="reference",refers_to=row["id"],sha256=saved["sha256"],selected=selected,
                    answer=f"Snapshot #{row['id']} · source only · textual matches unverified\n"+msg[:7000])
    if q.lower() in follow:
        previous=next((r["result"] for r in reversed(rows) if r["result"]["origin"]==ORIGIN),{})
        if previous.get("refers_to")!=row["id"] or not previous.get("selected"):
            return answer("Select a declaration first with lean show NAME or lean line N.")
        q="lean "+follow[q.lower()]+" @"+str(previous["selected"])
    if q.lower()=="lean summary":
        return answer(lean_insight.summary(idx,tag))
    if q.lower()=="lean issues":
        flags=[tag(c) for c in cards if c["label"]!="source only"]
        return answer("\n".join(idx["warnings"]+flags) or "No flagged lines. The file is still unverified.")
    if m:=re.fullmatch(r"lean trace (.+?) to (.+)",q,re.I):
        return answer(lean_insight.path(cards,m[1],m[2],tag))
    if q.lower()=="lean overview":
        return answer(overview(idx))
    if q.lower()=="what does this prove":
        claims=[c for c in cards if c["kind"] in PROOFS]
        return answer("\n".join(tag(c)+" claims "+c["target"] for c in claims[:12]) or "No theorem, lemma or example detected.")
    if m:=re.fullmatch(r"lean list(?: (\d+))?",q,re.I):
        i=max(0,int(m[1] or 1)-1)
        return answer("\n".join(tag(c) for c in cards[i:i+10]) or "No matches.")
    m=re.fullmatch(r"lean (show|uses|depends|line|find|assumptions|source|walk|evidence|context|compare) (.+)",q,re.I)
    if not m:
        return None
    action,key=m[1].lower(),m[2].strip()
    if action=="find":
        return answer("\n".join(tag(c) for c in cards if key.casefold() in c["name"].casefold()) or "No matches.")
    if key.startswith("@") and key[1:].isdecimal():
        hits=[c for c in cards if c["start"]==int(key[1:])]
    elif action=="line":
        hits=[c for c in cards if key.isdecimal() and c["start"]<=int(key)<=c["end"]]
    else:
        hits=[c for c in cards if c["name"]==key or c["name"].endswith("."+key)]
    if not hits:
        return answer("No match. Try lean find with part of the name.")
    if len(hits)>1:
        return answer("Which declaration? Use lean line N.\n"+"\n".join(map(tag,hits)))
    c=hits[0]
    selected=c["start"]
    if action=="context":
        return working_memory.evidence(cards,c,stop,limit,answer)
    if action=="compare":
        return working_memory.compare(cards,c,previous,answer)
    if drop:
        try:
            msg,evidence=premise_test.test(c,drop,stop)
            return dict(answer(tag(c)+"\n"+msg),premise_test=evidence)
        except (ValueError,OSError) as exc:
            return answer(f"Premise test unavailable. {exc}")
    if action=="walk" or requested_line is not None:
        result=proof_reading.walk(c,cards,NAME,requested_line)
        return answer(tag(c)+"\n"+lean_insight.reading(c)+"\n"+result)
    if action=="evidence":
        return answer(tag(c)+"\n"+proof_reading.audit(c,cards,NAME))
    if action=="source":
        lines=raw.decode("utf-8-sig").replace("\r\n","\n").replace("\r","\n").split("\n")
        return answer("\n".join(f"L{i} {lines[i-1]}" for i in range(c["start"],c["end"]+1)))
    if action in ("uses","depends","assumptions"):
        reached={c["start"]}
        for d in (cards if action=="uses" else reversed(cards)):
            if action=="uses" and reached.intersection(d["refs"]):
                reached.add(d["start"])
            elif action!="uses" and d["start"] in reached:
                reached.update(d["refs"])
        related=[tag(d) for d in cards if d!=c and d["start"] in reached]
        if action=="assumptions":
            return answer(describe(c,cards)+"\nInspect upstream declarations for additional assumptions:\n"+"\n".join(related))
        return answer(tag(c)+"\nPossible "+("downstream uses" if action=="uses" else "upstream dependencies")+
                      " including indirect links:\n"+("\n".join(related) or "None detected."))
    return answer(describe(c,cards))
