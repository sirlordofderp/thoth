"""Shared equation dialogue, lesson ledger and source-to-goal bridge."""
import re
import equations as eq
import lean_digest as book
import lean_reader as reader

ALIASES={"nat":"nat","naturals":"nat","natural numbers":"nat","lists":"lists","list":"lists",
         "bool":"bool","booleans":"bool","boolean conjunction":"bool"}
CHOICE="Choose natural numbers (+ and 0), lists of naturals (++ and []) or booleans (&& and true)."


def reply(answer,status="reference",**kw):
    return dict(origin=eq.ORIGIN,status=status,answer=answer,**kw)


def active(rows):
    approved={}
    for row in rows:
        r=row["result"]
        if r["origin"]!=eq.ORIGIN:
            continue
        if "approved_proof" in r:
            approved[row["id"]]=row
        if "dropped" in r:
            approved.pop(r["dropped"],None)
    by_id={row["id"]:row for row in rows}
    result=[]
    for i,row in reversed(approved.items()):
        idx,h=row["result"]["approved_proof"]
        proof=by_id.get(idx)
        if not proof or proof["sha256"]!=h:
            continue
        r=proof["result"]
        if r["status"]!="checked" or r["origin"]!=eq.ORIGIN or r.get("lesson"):
            continue
        try:
            validate_file(r,rows)
        except ValueError:
            continue
        result.append((i,row["sha256"],r))
    return result


def validate_file(record,rows):
    if "file_ref" not in record:
        return
    idx,h=record["file_ref"]
    original=next((r for r in rows if r["id"]==idx and r["sha256"]==h),None)
    if not original:
        raise ValueError("Missing source evidence.")
    old=original["result"]
    if any(r["id"]>idx and r["result"]["origin"]==reader.ORIGIN and
           r["result"].get("filename","").casefold()==old["filename"].casefold()
           and r["result"].get("sha256")!=old["sha256"] for r in rows):
        raise ValueError("The same-name file changed. Read its current declaration again.")


def reconstruct(r,rows):
    validate_file(r,rows)
    selected=[]
    if r["lesson"]:
        selected=[e for e in active(rows) if list(e[:2])==r["lesson"]]
        if not selected:
            raise ValueError("The dependent rewrite lesson is no longer active.")
    fresh=eq.draft(r["domain"],r["expression"],selected)
    if fresh.get("source_sha256")!=r["source_sha256"] or fresh["goal"]!=r["goal"]:
        raise ValueError("The equation proof could not be reconstructed.")
    return fresh["source"]


def statement(c):
    """Recognize only explicit, homogeneous binders. Reject extra assumptions."""
    if c["kind"] not in ("theorem","lemma") or c["label"]!="source only":
        raise ValueError("Select an unflagged theorem or lemma.")
    binders,body=c["binders"],c["target"]
    if m:=re.fullmatch(r"∀\s*(\(.+\)),\s*(.+)",body):
        binders+=" "+m[1]
        body=m[2]
    m=re.fullmatch(r"\s*\(([a-z0-9_ ]+)\s*:\s*(Nat|Bool|List Nat|List α)\)",binders)
    if not m:
        raise ValueError("Need one explicit group of Nat, Bool or List variables and no additional hypotheses.")
    domain={"Nat":"nat","Bool":"bool","List Nat":"lists","List α":"lists"}[m[2]]
    a,b,names=eq.parse(body,domain)
    if sorted(m[1].split())!=names:
        raise ValueError("The variables in the equation do not match the declared binders.")
    return domain,eq.problem((a,b),domain),m[2]=="List α"


def from_file(rows,key,stop):
    files=book.snapshots(rows)
    if not files:
        raise ValueError("Open a Lean file first.")
    row=max(files.values(),key=lambda r:r["id"])
    cards=book.read(row,stop)["cards"]
    hits=[c for c in cards if c["name"]==key or c["name"].endswith("."+key) or "@"+str(c["start"])==key]
    if len(hits)!=1:
        raise ValueError("Select one declaration with lean derive @N using its starting line.")
    c=hits[0]
    domain,text,specialized=statement(c)
    r=eq.solve(domain,text,[],stop)
    r["file_ref"]=book.ref(row)
    r["source_line"]=c["start"]
    r["answer"]=f"{c['name']} at L{c['start']}. File unverified. "+(
        "Specialized to List Nat. " if specialized else "")+"Independent equation check.\n"+r["answer"]
    return r


def handle(text,rows,previous,stop):
    q=" ".join(text.strip().removesuffix("?").strip().split())
    lower=q.lower()
    prior=previous["result"] if previous and previous["result"]["origin"]==eq.ORIGIN else {}
    try:
        if lower.startswith("lean derive "):
            return from_file(rows,q[12:],stop)
        if lower=="rewrite lessons":
            return reply("\n".join(f"#{i} {r['domain']}: {r['statement']}" for i,_,r in active(rows)) or "No active rewrite lessons.")
        if m:=re.fullmatch(r"withdraw rewrite #(\d+)",lower):
            i=int(m[1])
            if i not in [a[0] for a in active(rows)]:
                raise ValueError("That rewrite is absent or stale.")
            return reply(f"Withdrew rewrite #{i}.",dropped=i)
        m=re.fullmatch(r"remember proof #(\d+)",lower)
        if m or (prior and lower in ("remember that proof","remember this proof","learn that method")):
            idx=int(m[1]) if m else previous["id"]
            row=next((r for r in rows if r["id"]==idx),None)
            if not row or row["result"]["origin"]!=eq.ORIGIN or row["result"]["status"]!="checked":
                raise ValueError("Choose a checked equation turn.")
            r=row["result"]
            if r["lesson"] or not any(r["steps"]):
                raise ValueError("Choose a nontrivial independent proof.")
            reconstruct(r,rows)
            if any(pr==r for _,_,pr in active(rows)):
                raise ValueError("That proof is already active.")
            return reply(f"Approved the rewrite steps from #{idx}. New goals still require fresh Lean checks.",
                         approved_proof=book.ref(row))
        if prior and lower in ("what did you assume","what are the assumptions","what are you assuming","explain that","why","why does that work","why did that work","show proof","show lean","proof"):
            if prior.get("status")!="checked":
                return reply(prior["answer"])
            src=reconstruct(prior,rows)
            if lower in ("proof","show proof","show lean"):
                return reply(src)
            if lower.startswith("what"):
                return reply(f"All variables range over {eq.DOMAINS[prior['domain']][0]}. No additional hypotheses. "
                             f"The generated claim is {prior['goal']}.")
            return reply(prior["explanation"])
        if prior and "pending" in prior and lower in ALIASES:
            return eq.solve(ALIASES[lower],prior["pending"],active(rows),stop)
        if prior.get("expression"):
            domain=prior["domain"]
            if m:=re.fullmatch(r"(?:and|what about|would that work (?:for|on)|try (?:it|that) (?:on|for)|now (?:over|for)) (.+)",lower):
                if m[1] in ALIASES:
                    validate_file(prior,rows)
                    new=ALIASES[m[1]]
                    pair=eq.parse(prior["expression"],domain)[:2]
                    return eq.solve(new,eq.problem(pair,new),active(rows),stop)
            if lower in ("reverse it","reverse the equality","swap the sides"):
                validate_file(prior,rows)
                a,b,_=eq.parse(prior["expression"],domain)
                return eq.solve(domain,eq.problem((b,a),domain),active(rows),stop)
            if m:=re.fullmatch(r"(?:what if|what about|instead try|try) (.+?=.+)",q,re.I):
                return eq.solve(domain,m[1],active(rows),stop)
        if m:=re.fullmatch(r"(?:can you |please )?(?:prove|check|show)(?: that)?(?: over (natural numbers|naturals|lists|booleans|nat|bool))?[: ]+(.+?=.+?)(?: (?:for|over) (natural numbers|naturals|lists|booleans|nat|bool))?",q,re.I):
            if m[1] and m[3]:
                raise ValueError("Specify a single domain.")
            label=m[1] or m[3]
            if label:
                return eq.solve(ALIASES[label.lower()],m[2],active(rows),stop)
            if re.search(r"[a-z]",m[2]) and not re.search(r"[<>↔→]",m[2]):
                return reply(CHOICE,"clarify",pending=m[2])
    except (ValueError,OSError) as exc:
        return reply(str(exc),"unresolved")
    return None
