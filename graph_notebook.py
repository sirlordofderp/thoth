"""Explicit notebook command for graph proofs. No imported statements."""
import re
import proof_graph as pg

ORIGIN="Thoth proof graph"


def handle(text,previous,stop):
    q=text.strip().removesuffix("?").strip()
    prior=previous["result"] if previous else {}
    if prior.get("origin")==ORIGIN:
        if q.lower()=="check in lean":
            q=prior.get("request","")
        elif q.lower() in ("why","explain","show steps") and prior.get("trace"):
            rows=[]
            for step in reversed(prior["trace"]):
                rows.append(f"{step['action']} takes {', '.join(step['needs'])} to establish {step['goal']}.")
            return dict(origin=ORIGIN,status="reference",refers_to=previous["id"],
                        answer=f"Construction for turn #{previous['id']} ({prior['status']})\n"+"\n".join(rows))
    if not q.lower().startswith("graph proof "):
        return None
    try:
        parsed=parse(q)
    except ValueError:
        return dict(origin="logic parser",status="clarify",answer=(
            "Use up to eight single-letter propositions, facts and rules with one or two premises. "
            "Try graph proof A -> B -> (A & B -> C) -> C. Use prove for general propositions."))
    record=pg.solve(parsed,"exact",None,stop)
    record.update(request=q)
    if record["status"]=="draft":
        record=pg.logic.check_generated(record,stop)
        if record["status"]=="checked":
            record["answer"]+=f"\nGraph search used {len(record['trace'])} steps. Ask show steps for the construction."
    return record


def parse(q):
    match=re.fullmatch(r"graph proof (.+)",q,re.I)
    if not match:
        raise ValueError("Missing graph request")
    letters=set(re.findall(r"\b[A-Za-z]\b",q))
    if len({s.lower() for s in letters})!=len(letters):
        raise ValueError("Mixed case")
    return pg.graph(match[1])


def reconstruct(record,stop):
    r=pg.solve(parse(record["request"]),"exact",None,stop)
    if r["goal"]!=record["goal"] or r["status"]!="draft":
        raise ValueError("Cannot reconstruct graph proof")
    return r["source"].encode()
