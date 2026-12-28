"""Read-only goal views and finite observation recommendations."""
from itertools import combinations
from fractions import Fraction
import relations as rel
import relation_notebook as links


def recommend(family, samples, query, menu, budget):
    """One-step joint-fit score, with an exact reachability guard for ties."""
    r = rel.infer(family, samples, query)
    target = query[0]
    available = sorted(set(menu)-{rel.pair(x)[0] for x in samples})
    state = dict(menu=sorted(set(menu)), budget=budget, next_input=None)
    if r["status"] != "unresolved":
        return dict(state, reason=r["status"])
    if not budget:
        return dict(state, reason="budget exhausted")
    if family == "open":
        if target in available:
            return dict(state, next_input=target, reason="direct observation")
        return dict(state, reason="other shifts are independent")
    pool = rel.AFFINE if family == "affine" else rel.PERM
    pairs = [rel.pair(x) for x in samples]
    worlds = [row for row in pool if all(row[i]==t for i,t in pairs)]

    def resolved(inputs):
        groups = {}
        for row in worlds:
            key = tuple(row[i] for i in inputs)
            groups.setdefault(key, []).append(rel.project(query,row[target]))
        return sum(len(group) for group in groups.values() if len(set(group))==1)

    # A reply branch can settle this goal iff some allowed signature is decisive.
    options = []
    for i in available:
        rest = [j for j in available if j!=i]
        later = max(resolved((i,)+tail) for tail in combinations(rest,min(budget-1,len(rest))))
        if later:
            options.append((resolved((i,)), later, i==target, -i))
    if not options:
        return dict(state, reason="no permitted observations can settle this question within budget")
    now,_,direct,negative = max(options)
    reason = "direct observation" if direct else (
        "this can settle the requested answer" if now else "this starts a useful sequence")
    return dict(state, next_input=-negative, reason=reason,
                immediately_resolved=str(Fraction(now,len(worlds))))


def historical(result, revisions):
    if "episode" in result:
        base=result["episode"]["base"]
        return revisions.get(base["name"])!=base["revision"]
    snap = result.get("snapshot")
    return (result.get("origin")==links.ORIGIN and isinstance(snap,dict)
            and revisions.get(snap["name"]) != snap["revision"])


def card(rows):
    if not rows:
        return "No saved goal yet."
    row = rows[-1]
    r = row["result"]
    proof = r.get("generated") or r.get("attempt") or r
    if not isinstance(proof,dict):
        proof = r
    lines = [f"Turn #{row['id']}   /   {r['status']}", row["prompt"], r["origin"]]
    import episodes
    active_episode=episodes.latest(rows)
    if active_episode and active_episode["id"]!=row["id"]:
        state=active_episode["result"]
        e=state["episode"]
        if state["status"]=="pending":
            if links.ledger(rows)[2].get(e["base"]["name"])!=e["base"]["revision"]:
                lines.append("Previous pending request is stale. Use goal status.")
            else:
                lines.append(f"Pending goal #{active_episode['id']}   /   "+state["answer"])
    if "episode" in r:
        e=r["episode"]
        lines.append(f"Menu {e['menu']}   /   Paid observations {e['observations']}")
        if links.ledger(rows)[2].get(e["base"]["name"])!=e["base"]["revision"]:
            lines.append("Historical. Evidence changed.")
    if "certificate" in r and r["origin"]=="LIFT rational systems v1":
        if r["receipt"]["checker"]=="rational-target-v1":
            lines.append("Target only · "+r["kind"]+" · "+r["receipt"]["method"])
        lines.extend(["Rational equations in column order",r["raw"],
                      "Exact checker   "+r["receipt"]["checker"],
                      "Input SHA-256   "+r["receipt"]["problem_sha256"],
                      "Certificate SHA-256   "+r["receipt"]["certificate_sha256"]])
    if r["origin"]==links.ORIGIN and "query" in r:
        snap = r["snapshot"]
        family = "open" if r["independent"] else snap["family"]
        lines += [f"Modulo 5   /   {links.SCOPE[family]}",
                  f"Evidence revision #{snap['revision']}   /   " +
                  ", ".join(f"#{i}" for i,h in snap["supports"])]
        if historical(r, links.ledger(rows)[2]):
            lines.append("Historical only. Ask again with current evidence.")
        lines.append("Output   "+("Boolean" if len(r["query"])==3 else "residue"))
        lines.append("Conditional Lean route   "+("supported for a unique answer" if family=="affine" else "unavailable"))
        if r.get("decision"):
            d = r["decision"]
            lines.append(f"Allowed sources {d['menu']}   /   remaining units {d['budget']}")
    elif r.get("domain"):
        lines.append(str(r["domain"]))
    if r["origin"] in ("Lean source reader v1","Lean digest v1"):
        lines.append("Imported file unverified. Checks apply only to regenerated statements.")
        source = r.get("sha256") or (r.get("candidate") or {}).get("sha256")
        if source:
            lines.append("Snapshot SHA-256   "+source)
    if r["origin"]=="Typed concepts v1" and "interpretation" in r:
        item=r["interpretation"]
        lines.extend([item["scope"]+" / "+item["operation"],"Typed goal key   "+item["key"]])
        if r.get("method"):
            lines.append("Method "+r["method"]+" · preference records "+str(r["preferences"]))
    if proof.get("goal"):
        lines.append("Formal target\n"+str(proof["goal"]))
    checks = proof.get("checks",[])
    if (proof.get("status")=="checked" and len(checks)==2 and
            all(c.get("rc")==0 for c in checks) and proof.get("compiler_sha256") and proof.get("source_sha256")):
        lines += ["Generated proof checked twice", "Proof SHA-256   "+proof["source_sha256"],
                  "Compiler SHA-256   "+proof["compiler_sha256"]]
    else:
        lines.append("No two-pass Lean receipt shown for this turn.")
    lines += ["",r["answer"]]
    return "\n".join(lines)
