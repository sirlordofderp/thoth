"""Conversation-scoped theorem compilation. No imported proof text is executed."""
import re,threading
from .skills import solve,induce,attempt,prop
from .score import falsifies
from provision import digest

ORIGIN="Thoth reusable lemmas"
HELP="""Teach lemma nat a*b=b*a
Teach lemma logic A -> B -> ((A & B) -> C) -> C
Approve lemmas #1,#2 confirms permission for local use. Use actual turn IDs.
Use lemmas nat f*((a+b)*c)=f*(c*(a+b))
Extend proof nat (a+b)*c=c*a+c*b
Withdraw lemma #1 disables future reuse. Checked proofs retain their own evidence."""


def reply(text,status="reference",**kw):
    return dict(origin=ORIGIN,status=status,answer=text,**kw)


def state(rows):
    lessons={}
    live=set()
    for row in rows:
        r=row["result"]
        if r["origin"]!=ORIGIN:
            continue
        if r.get("example"):
            lessons[row["id"]]=r
        live.update(r.get("admitted",[]))
        live.discard(r.get("withdrawn"))
    return lessons,live


def compile_bank(f,items,stop):
    bank=[]
    for x in items:
        r,rule=induce(f,x["statement"],x["id"],stop)
        if not rule or r.get("source_sha256")!=x["hash"]:
            raise ValueError("The original proof cannot be reproduced. Teach it again.")
        bank.append(rule)
    return bank


def reconstruct(r):
    f,t=r["family"],r["statement"]
    stop=threading.Event()
    if r.get("example"):
        p,_=induce(f,t,0,stop)
    else:
        p=solve(f,t,compile_bank(f,r["inputs"],stop),r["ordinary"],stop)
    if p["goal"]!=r["goal"] or p["status"]!="draft":
        raise ValueError("The proof could not be reconstructed.")
    return p["source"].encode()


def dispatch(text,rows,stop):
    s=text.strip()
    m=re.fullmatch(r"(teach lemma|use lemmas|extend proof) (nat|logic) (.+)",s,re.I)
    if not m and not s.lower().startswith(("lemma book","approve lemmas","withdraw lemma","teach lemma","use lemmas","extend proof")):
        return None
    lessons,live=state(rows)
    if s.lower()=="lemma book":
        lines=[f"#{i} {'active' if i in live else 'inactive'}  {r['goal']}" for i,r in lessons.items()]
        return reply("\n".join(lines+[HELP]))
    if a:=re.fullmatch(r"approve lemmas (#\d+(?:, *#\d+)*)",s,re.I):
        ids=sorted(set(map(int,re.findall(r"\d+",a[1]))))
        if not all(i in lessons for i in ids):
            raise ValueError("Choose checked examples in this conversation.")
        if len(live.union(ids))>16:
            raise ValueError("Withdraw a lemma first. Limit 16 active examples.")
        return reply(f"Approved for local use {ids}. Only explicit lemma requests use these rules.",admitted=ids)
    if a:=re.fullmatch(r"withdraw lemma #(\d+)",s,re.I):
        i=int(a[1])
        if i not in live:
            raise ValueError("Choose an active lemma.")
        affected=[row["id"] for row in rows if row["result"]["origin"]==ORIGIN and i in row["result"].get("used",[])]
        return reply(f"Disabled #{i}. Past proofs using it {affected} retain their checked terms.",withdrawn=i)
    if not m:
        return reply(HELP,"clarify")
    cmd,f,t=m[1].lower(),m[2].lower(),m[3]
    example=cmd=="teach lemma"
    ordinary=cmd=="extend proof"
    inputs=[]
    if example:
        p,_=induce(f,t,0,stop)
        note="Pending local rule. Review the universal statement and approve only if authorized."
    else:
        inputs=[dict(id=i,statement=lessons[i]["statement"],hash=lessons[i]["source_sha256"])
                for i in sorted(live) if lessons[i]["family"]==f]
        bank=compile_bank(f,inputs,stop)
        p=solve(f,t,bank,ordinary,stop)
        note=("Extended search" if ordinary else "Lesson search")+f" used lessons {p.get('used',[])}."
    if p["status"]=="refuted":
        if not falsifies(f,t,p["counterexample"]):
            raise ValueError("Counterexample mismatch.")
        return dict(p,origin=ORIGIN,answer=p["goal"]+"\n"+p["answer"]+" No rule saved.")
    if p["status"]!="draft":
        return reply(p["goal"]+"\n"+p["answer"]+" Try extend proof or review the lemma book.",
                     "unresolved",goal=p["goal"])
    if digest(p["source"].encode())!=p["source_sha256"]:
        raise ValueError("Proof identity mismatch.")
    r=prop.check_generated(p,stop)
    r.update(origin=ORIGIN,family=f,statement=t,ordinary=ordinary,inputs=inputs)
    if r["status"]=="checked":
        r["example"]=example
        r["answer"]+="\n"+note+f" {p['expansions']} search expansions."
    return r


def handle(text,rows,stop):
    try:
        return dispatch(text,rows,stop)
    except (ValueError,RecursionError) as e:
        return reply(str(e)+" Try lemma book.","clarify")
