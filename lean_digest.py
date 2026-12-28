"""Snapshot diagnostics and opt-in, independently reconstructed propositional lessons."""
import base64
import json
from pathlib import Path
import re
import threading

import lean_reader as reader
import propositions as logic
from provision import digest, RECEIPT

ORIGIN = "Lean digest v1"
UNAVAILABLE = "File verification unavailable. No isolated file checker. Source remains unverified."


def reply(status,answer,**fields):
    return dict(origin=ORIGIN,status=status,answer=answer,**fields)


def ref(row):
    return [row["id"],row["sha256"]]


def snapshots(rows):
    files={}
    for row in rows:
        r=row["result"]
        if r["origin"]==reader.ORIGIN and "snapshot" in r:
            files[r["filename"].casefold()]=row
    return files


def read(row,stop):
    raw=base64.b64decode(row["result"]["snapshot"],validate=True)
    if digest(raw)!=row["result"]["sha256"]:
        raise ValueError("File evidence has changed.")
    return reader.index(raw,stop)


def audit(idx):
    return dict(file_status="unavailable",isolation=False,executed=False,
                imports=[dict(line=i,module=name,status="unresolved") for i,name in idx["imports"]],
                diagnostics=idx["warnings"],
                flags=[dict(line=c["start"],name=c["name"],reason=c["label"])
                       for c in idx["cards"] if c["label"]!="source only"])


def environment():
    pins=json.loads(RECEIPT.read_bytes())
    if digest(logic.LEAN.read_bytes())!=pins["compiler_sha256"]:
        raise ValueError("Local compiler differs from the pin.")
    return dict(compiler=pins["compiler"],compiler_sha256=pins["compiler_sha256"],
                receipt_sha256=digest(RECEIPT.read_bytes()),mode="generated core propositions only")


def schema(card):
    if card["kind"] not in ("lemma","theorem") or card["label"]!="source only":
        raise ValueError("Choose a complete-looking theorem or lemma without detected placeholders.")
    binders=card["binders"]
    pattern=r"\(\s*([A-Za-z](?:\s+[A-Za-z])*)\s*:\s*Prop\s*\)"
    if not re.fullmatch(r"(?:"+pattern+r"\s*)+",binders):
        raise ValueError("Use explicit single-letter proposition binders such as (A B : Prop).")
    letters=" ".join(re.findall(pattern,binders)).split()
    target=card["target"]
    if (len(set(k.upper() for k in letters))!=len(letters) or
        not re.fullmatch(r"[\sA-Za-z()→↔∧∨¬>-]+",target) or
        any(t not in letters+["True","False"] for t in re.findall(r"[A-Za-z]+",target))):
        raise ValueError("Only simple propositional symbols with unambiguous bindings are supported.")
    tree,names=logic.parse(target)
    if sorted(k.upper() for k in letters)!=names:
        raise ValueError("Use exactly the proposition variables in the target.")
    return logic.render(tree)


def extract(row,selector,stop):
    cards=read(row,stop)["cards"]
    hits=[c for c in cards if selector in (c["name"],"@"+str(c["start"])) or c["name"].endswith("."+selector)]
    if len(hits)!=1:
        raise ValueError("Choose a unique declaration. Use lean preview @N with its starting line.")
    c=hits[0]
    return dict(snapshot=ref(row),filename=row["result"]["filename"],sha256=row["result"]["sha256"],
                name=c["name"],start=c["start"],end=c["end"],statement=c["target"],body=schema(c))


def preview(row,selector,stop):
    e=extract(row,selector,stop)
    env=environment()
    proof=logic.prove(e["body"],stop,policy="structured")
    prefix=f"{e['name']} L{e['start']}-{e['end']} · original file unverified.\nReconstructed goal: {proof['goal']}\n"
    if proof["status"]!="checked":
        return reply("unresolved",prefix+proof["answer"],attempt=proof)
    return reply("proposal",prefix+"Lean checked a new proof twice. The source proof was ignored. "
                 "Use lean approve #N or lean reject #N with this preview number.",
                 candidate=e,environment=env,generated=proof)


def ledger(rows):
    decided=set()
    live={}
    for row in rows:
        r=row["result"]
        if r["origin"]!=ORIGIN:
            continue
        if "decision" in r:
            decided.add(r["decision"][0])
        if "lesson" in r:
            live[row["id"]]=row
        if "withdrawn" in r:
            live.pop(r["withdrawn"],None)
    return live,decided


def current(e,files):
    row=files.get(e["filename"].casefold())
    return row and e["sha256"]==row["result"]["sha256"] and e["snapshot"][0]<=row["id"]


def validate(e,files,rows,stop):
    if not current(e,files):
        raise ValueError("Snapshot superseded. Preview the updated file.")
    original=next((r for r in rows if ref(r)==e["snapshot"]),None)
    if not original or e!=extract(original,"@"+str(e["start"]),stop):
        raise ValueError("Lesson evidence no longer matches.")
    for r in rows:
        s=r["result"]
        if (r["id"]>original["id"] and s["origin"]==reader.ORIGIN and "snapshot" in s
                and s["filename"].casefold()==e["filename"].casefold() and s["sha256"]!=e["sha256"]):
            raise ValueError("Snapshot superseded. Preview again.")


def match(tree,target,subst):
    if isinstance(tree,str):
        if tree in ("False","True"):
            return tree==target
        return subst.setdefault(tree,target)==target
    return (isinstance(target,tuple) and tree[0]==target[0] and
            match(tree[1],target[1],subst) and match(tree[2],target[2],subst))


def generate(ids,body,rows,stop):
    live,_=ledger(rows)
    files=snapshots(rows)
    goal,names=logic.parse(body)
    targets=[goal]
    if len(ids)==2:
        if isinstance(goal,str) or goal[0]!="∧":
            raise ValueError("Two lessons require a conjunction of two goals.")
        targets=list(goal[1:])
    env=environment()
    definitions=[]
    terms=[]
    supports=[]
    substitutions=[]
    for i,(idx,target) in enumerate(zip(ids,targets)):
        if idx not in live:
            raise ValueError(f"Lesson #{idx} is missing or withdrawn.")
        row=live[idx]
        r=row["result"]
        e=r["lesson"]
        validate(e,files,rows,stop)
        if r["environment"]!=env:
            raise ValueError("Pinned environment changed. Preview again.")
        tree,variables=logic.parse(e["body"])
        subst={}
        if not match(tree,target,subst):
            raise ValueError(f"The goal does not instantiate lesson #{idx}.")
        fresh=logic.construct(e["body"],stop,policy="structured")
        if fresh.get("source_sha256")!=r["proof_hash"] or fresh["status"]!="draft":
            raise ValueError("Could not reproduce the approved generated proof.")
        name=f"thoth_skill{i}"
        definitions.append(fresh["source"].split("#print")[0].replace("thoth_goal",name))
        args={v:logic.render(subst[v]) for v in variables}
        substitutions.append(args)
        terms.append("("+name+" "+" ".join(args.values())+")")
        supports.append(ref(row))
    term=terms[0] if len(terms)==1 else f"(And.intro {terms[0]} {terms[1]})"
    target=logic.render(goal)
    binders="("+" ".join(names)+" : Prop)" if names else ""
    src="".join(definitions)+f"theorem thoth_goal {binders} : {target} :=\n  {term}\n#print axioms thoth_goal\n"
    return reply("draft","Generated proof pending.",goal=("∀ "+" ".join(names)+" : Prop, " if names else "")+target,
                 source=src,source_sha256=digest(src.encode()),supports=supports,body=target,substitution=substitutions)


def use(ids,body,rows,stop):
    symbols=re.findall(r"\b[A-Za-z]\b",body)
    if len(set(symbols))!=len(set(symbol.upper() for symbol in symbols)):
        raise ValueError("Keep proposition letters consistently cased.")
    record=generate(ids,body,rows,stop)
    proof=logic.check_generated(record,stop)
    proof["answer"]="Generated proof using "+", ".join(f"#{i}" for i in ids)+". Original files unverified.\n"+proof["answer"]
    return proof


def handle(text,rows,stop):
    q=text.strip().removesuffix("?").strip()
    if q.lower()=="can we reuse that idea":
        last=next((row["result"] for row in reversed(rows) if row["result"]["origin"]==reader.ORIGIN),{})
        if not last.get("selected"):
            return reply("unresolved","Choose a source declaration first with lean show NAME.")
        q="lean preview @"+str(last["selected"])
    if not q.lower().startswith("lean "):
        return None
    try:
        live,decided=ledger(rows)
        files=snapshots(rows)
        if q.lower().startswith("lean suggest for "):
            goal,_=logic.parse(q[17:])
            environment_pin=environment()
            items=[]
            for i,row in live.items():
                r=row["result"]
                e=r["lesson"]
                if r["environment"]!=environment_pin or not match(logic.parse(e["body"])[0],goal,{}):
                    continue
                try:
                    validate(e,files,rows,stop)
                except ValueError:
                    continue
                items.append((i,e["name"]))
            return reply("reference","Possible matches only. Use lean reuse #N for GOAL.\n"+
                         ("\n".join(f"#{i} {name}" for i,name in items) or "No matching active lessons."),
                         matches=[i for i,_ in items])
        if q.lower()=="lean lessons":
            items=[]
            for i,row in live.items():
                r=row["result"]
                e=r["lesson"]
                try:
                    validate(e,files,rows,stop)
                    state="active" if r["environment"]==environment() else "environment changed"
                except (ValueError,OSError):
                    state="stale"
                items.append(f"#{i} {e['name']} · {state} · {e['body']}")
            return reply("reference","\n".join(items) or "No approved file lessons.")
        if m:=re.fullmatch(r"lean reuse #(\d+)(?:,\s*#(\d+))? for (.+)",q,re.I):
            return use([int(x) for x in (m[1],m[2]) if x],m[3],rows,stop)
        if m:=re.fullmatch(r"lean (approve|reject|withdraw) #(\d+)",q,re.I):
            verb,i=m[1].lower(),int(m[2])
            if verb=="withdraw":
                if i not in live:
                    raise ValueError("No such approved lesson.")
                return reply("reference",f"Withdrew lesson #{i}.",withdrawn=i)
            row=next((r for r in rows if r["id"]==i),None)
            if not row or i in decided or row["result"]["origin"]!=ORIGIN or "candidate" not in row["result"]:
                raise ValueError("Choose an undecided preview in this conversation.")
            if verb=="reject":
                return reply("reference","Rejected. Kept as history only.",decision=ref(row))
            r=row["result"]
            e=r["candidate"]
            validate(e,files,rows,stop)
            if r["environment"]!=environment():
                raise ValueError("Environment changed. Preview again.")
            return reply("reference",f"Approved generated rule for {e['name']}. Use lean lessons for IDs.",
                         decision=ref(row),lesson=e,environment=r["environment"],proof_hash=r["generated"]["source_sha256"])
        if q.lower() not in ("lean audit","lean verify") and not q.lower().startswith("lean preview "):
            return None
        if not files:
            raise ValueError("Open a Lean file first.")
        row=max(files.values(),key=lambda r:r["id"])
        if q.lower().startswith("lean preview "):
            return preview(row,q[13:].strip(),stop)
        info=audit(read(row,stop))
        return reply("unavailable",UNAVAILABLE+f"\n{len(info['imports'])} unresolved imports. "
                     f"{len(info['flags'])} flagged declarations.\n"+"\n".join(info["diagnostics"][:20]),
                     audit=info,snapshot_ref=ref(row))
    except (ValueError,OSError) as exc:
        return reply("unresolved",str(exc))



def followup(record,rows,stop):
    try:
        fresh=generate([i for i,_ in record["supports"]],record["body"],rows,stop)
        if fresh["supports"]!=record["supports"] or fresh["source_sha256"]!=record["source_sha256"]:
            raise ValueError("Proof evidence changed.")
        return reply("reference","Generated proof only. File unverified.\n"+fresh["source"])
    except (ValueError,OSError) as exc:
        return reply("unresolved",str(exc))


def export(rows,path):
    path=Path(path)
    if path.suffix.lower() not in (".md",".json"):
        raise ValueError("Choose a new .md or .json file.")
    files=snapshots(rows)
    if not files:
        raise ValueError("Open a Lean file first.")
    row=max(files.values(),key=lambda r:r["id"])
    saved=row["result"]
    idx=read(row,threading.Event())
    info=audit(idx)
    cards=[{k:v for k,v in c.items() if k not in ("code","body")} for c in idx["cards"]]
    data=dict(schema=1,snapshot=ref(row),filename=saved["filename"],sha256=saved["sha256"],
              status=UNAVAILABLE,lines=idx["lines"],audit=info,directives=idx["directives"],
              reference_kind="possible textual references to earlier lines",cards=cards)
    if path.suffix.lower()==".json":
        text=json.dumps(data,ensure_ascii=False,indent=2)
    else:
        parts=["# Lean source digest",UNAVAILABLE,"All links are textual guesses. Binder use is uncertain."]
        def literal(value):
            return "\n".join("    "+line for line in str(value).splitlines())
        parts.extend([literal(data["filename"]),literal(data["sha256"]),"## Overview",literal(reader.overview(idx)),
                      "## Diagnostics",literal("\n".join(idx["warnings"]) or "No reader warnings.")])
        for c in cards:
            parts.append(f"## Lines {c['start']} to {c['end']}")
            parts.append(literal(reader.tag(c)))
            if c["citations"]:
                parts.append(literal("Possible uses (use line -> declaration line): "+
                                     ", ".join(f"L{n} -> L{dest}" for dest,n in c["citations"])))
            parts.append(literal("Scope: "+str(c["variables"])+"\nBinders: "+c["binders"]+
                         "\nStated target: "+c["target"]+"\nPossible upstream lines: "+str(c["refs"])))
        text="\n\n".join(parts)
    with path.open("xb") as f:
        f.write((text+"\n").encode())
    return dict(turn=row["id"],sha256=saved["sha256"],declarations=len(cards))
