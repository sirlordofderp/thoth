"""Header-only local premise retrieval. No proof bodies, authority or side effects."""
from functools import lru_cache
import json
import math
import re

import math_tokens
from provision import digest

MODEL=math_tokens.ROOT/"d24"/"premises.json"
LIMIT=128
WORD=re.compile(r"[^\W_]+|:=|->|[^\w\s]")
BASE=12
SIZE=16


def signature(c):
    return (c["binders"]+" : "+c["target"]).strip()


def header(c):
    return f"L{c['start']} {c['kind']} {c['name']} {signature(c)}"


def features(c,codec):
    name=c["name"].split(".")[-1]
    sig=signature(c)
    parts=WORD.findall(sig)
    words=set(parts)
    terms=set(WORD.findall(name))
    lex=words|terms
    return dict(lex=lex,words=words,terms=terms,name=name,
                bigrams=set(zip(parts,parts[1:])),scope=c["name"].rpartition(".")[0],
                kind=c["kind"],ns=set(codec.encode(name)),ss=set(codec.encode(sig)),
                content={s for s in lex if len(s)>1})


def overlap(a,b):
    return len(a&b)/math.sqrt(len(a)*len(b)) if a and b else 0.


def vector(q,p,d):
    return (1./d,1./math.sqrt(d),math.log(d)/5,
            float(p["scope"]==q["scope"]),float(p["kind"] in ("theorem","lemma")),
            overlap(q["lex"],p["lex"]),overlap(q["words"],p["words"]),
            overlap(q["terms"],p["terms"]),overlap(q["bigrams"],p["bigrams"]),
            float(p["name"] in q["words"]),overlap(q["content"],p["content"]),
            overlap(q["words"],p["terms"]),
            overlap(q["ns"],p["ns"]),overlap(q["ss"],p["ss"]),
            overlap(q["ns"],p["ss"]),overlap(q["ss"],p["ns"]))


def scores(v,weights):
    return sum(a*b for a,b in zip(v,weights))


@lru_cache(maxsize=1)
def model():
    try:
        raw=MODEL.read_bytes()
        m=json.loads(raw)
        if m["schema"]!=1 or m["vocab"]!=math_tokens.load()[1]:
            raise ValueError("Incompatible model")
        w=m["weights"]
        if len(w) not in (BASE,SIZE) or not all(math.isfinite(x) for x in w):
            raise ValueError("Invalid weights")
        return w,m["selection"],digest(raw)
    except (OSError,KeyError,TypeError,ValueError):
        return [0.]*5+[1.]+[0.]*(BASE-6),"lexical fallback",None


def candidates(cards,goal):
    return [c for c in cards if c["start"]<goal["start"] and c["label"]=="source only"
            and c["kind"] in ("theorem","lemma","def","abbrev") and c["target"]
            and len(header(c))<=2048][-LIMIT:][::-1]


def ordered(cards,goal,stop):
    codec,_=math_tokens.load()
    q=features(goal,codec)
    weights,_,_=model()
    result=[]
    for i,c in enumerate(candidates(cards,goal),1):
        if stop.is_set():
            raise math_tokens.Cancelled()
        p=features(c,codec)
        common=sorted(q["content"] & p["content"],key=lambda s:(-len(s),s))
        result.append((scores(vector(q,p,i),weights),c,common[:5]))
    return sorted(result,key=lambda item:-item[0])


def pack(texts,codec,budget):
    """Account for every newline and keep records whole."""
    result=[]
    count=0
    for i,s in enumerate(texts):
        cost=len(codec.encode(s))+int(bool(result))
        if count+cost<=budget:
            count+=cost
            result.append(i)
    return result,count


def context(cards,goal,stop,budget=512):
    codec,vocab=math_tokens.load()
    _,selection,model_hash=model()
    ranked=ordered(cards,goal,stop)
    lines=[header(goal)]+[header(c) for _,c,_ in ranked]
    if len(codec.encode(lines[0]))>budget:
        raise ValueError("Goal exceeds the evidence budget. Increase the budget or choose a shorter statement.")
    keep,count=pack(lines,codec,budget)
    block="\n".join(lines[i] for i in keep)
    if len(codec.encode(block))!=count:
        raise ValueError("Inconsistent token accounting.")
    items=[dict(line=ranked[i-1][1]["start"],name=ranked[i-1][1]["name"],common=ranked[i-1][2])
           for i in keep if i]
    return dict(text=block,tokens=count,budget=budget,vocab=vocab,model=model_hash,
                strategy=selection,candidates=len(ranked),omitted=len(ranked)-len(items),items=items)
