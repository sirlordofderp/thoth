"""Bounded, read-only evidence views for this conversation and the active snapshot."""
import re
import math_tokens
import premises

ORIGIN="local context v1"
DEFAULT=512
BUDGETS=(128,512,2048)
STOPWORDS=set("the a an can you me my why is on that to we in how of for with and about i what".split())


def notice(text,**fields):
    return dict(origin=ORIGIN,status="reference",answer=text,**fields)


def budget(text):
    m=re.fullmatch(r"(.+?)\s+within\s+([0-9]+)\s+tokens",text,re.I)
    if not m:
        return text,DEFAULT
    if int(m[2]) not in BUDGETS:
        raise ValueError("Choose a context budget of 128, 512 or 2048 tokens.")
    return m[1],int(m[2])


def words(text):
    return {s for s in premises.WORD.findall(text.casefold()) if s not in STOPWORDS and s.isalnum()}


def history(query,rows,stop):
    query,limit=budget(query)
    codec,version=math_tokens.load()
    terms=words(query)
    if not terms:
        return notice("Give a topic, for example recall list concatenation.")
    choices=[]
    for row in reversed(rows):
        if stop.is_set():
            raise math_tokens.Cancelled()
        r=row["result"]
        if r["origin"]==ORIGIN:
            continue
        # Prior questions are evidence of what was asked, never active facts.
        keys=words(row["prompt"])
        if not terms.intersection(keys):
            continue
        choices.append((premises.overlap(terms,keys),row))
    choices.sort(key=lambda x:-x[0])
    if not choices:
        return notice("No earlier question on this topic in this conversation.")
    lines=[f"#{row['id']} [{row['result']['status']} then] {row['prompt']}" for _,row in choices]
    lines=[line.replace("\r","\\r").replace("\n","\\n") for line in lines]
    keep,count=premises.pack(lines,codec,limit)
    block="\n".join(lines[i] for i in keep)
    omitted=len(lines)-len(keep)
    return notice(f"Past questions only. Recheck before relying on old results.\n"
                  f"{count}/{limit} local tokens · {omitted} omitted\n"+block,
                  context=dict(text=block,tokens=count,budget=limit,vocab=version,omitted=omitted,
                               turns=[[choices[i][1]["id"],choices[i][1]["sha256"]] for i in keep]))


def handle(text,rows,stop):
    q=text.strip()
    if q.lower() in ("token usage","token usage?","how much context are we using?"):
        codec,version=math_tokens.load()
        prompts=answers=0
        for row in rows:
            prompts+=len(codec.encode(row["prompt"],stop))
            answers+=len(codec.encode(row["result"]["answer"],stop))
        return notice(f"{len(rows)} earlier turns · {prompts} question tokens · {answers} reply tokens.\n"
                      f"Local vocabulary: {len(codec.table)} IDs. Evidence views default to {DEFAULT} tokens. "
                      "Snapshots and hidden metadata are excluded. This is not cloud usage.",
                      vocabulary=version,prompts=prompts,answers=answers)
    if text.lower().startswith("tokenize "):
        codec,version=math_tokens.load()
        s=text[9:]
        ids=codec.encode(s,stop)
        return notice(f"{len(ids)} local tokens for {len(s)} characters and {len(s.encode())} UTF-8 bytes.\n"
                      +" ".join(map(str,ids)),token_ids=ids,vocabulary=version)
    if m:=re.fullmatch(r"(?:recall|what (?:have we discussed|did we discuss) about) (.+)",q.removesuffix("?"),re.I):
        try:
            return history(m[1],rows,stop)
        except ValueError as exc:
            return notice(str(exc))
    return None


def evidence(cards,c,stop,limit,answer):
    try:
        context=premises.context(cards,c,stop,limit)
    except ValueError as exc:
        return answer(str(exc))
    r=answer("")
    r["context"]=context
    r["answer"]+=(f"Goal first, then candidate premises. Ranked from headers only. "
                  f"These suggestions are not verified dependencies.\n"
                  f"{context['tokens']}/{limit} local tokens · {context['omitted']} omitted from "
                  f"{context['candidates']} candidates · {context['strategy']}\n"+context["text"])
    return r


def compare(cards,c,previous,answer):
    if not previous or "context" not in previous:
        return answer("Ask for a premise shortlist first with lean context NAME.")
    byline={p["start"]:p for p in cards}
    items=previous["context"]["items"]
    lines=["Header predictions compared with possible proof references:"]
    for p in items:
        start=p["line"]
        mentions=[n for dep,n in c["body_citations"] if dep==start]
        shared=", ".join(p["common"]) or "none"
        use="possible use at "+", ".join(f"L{n}" for n in mentions) if mentions else "no explicit body match"
        lines.append(f"L{start} {p['name']} · shared terms: {shared} · {use}")
    included={p["line"] for p in items}
    others=sorted({d for d,n in c["body_citations"] if d not in included})
    if others:
        lines.append("Other possible body references: "+", ".join(f"{byline[d]['name']} L{d}" for d in others[:12]))
    return answer("\n".join(lines))
