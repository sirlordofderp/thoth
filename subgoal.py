"""Optional subgoal closure by reviewed propositional schemas."""
import re
import lean_digest as book
import propositions as logic
from provision import digest

MAX_RULES=32
MAX_MATCHES=20000
ORIGIN="reviewed subgoal search v1"


class Library:
    def __init__(self,rows,stop,required=None):
        self.stop=stop
        self.probes=0
        self.rules={}
        self.skipped=[]
        live,_=book.ledger(rows)
        files=book.snapshots(rows)
        pin=book.environment() if live else None
        for i,row in live.items():
            if required is not None and i not in required:
                continue
            if stop.is_set():
                raise logic.Cancelled()
            if len(self.rules)>=MAX_RULES:
                self.skipped.append(i)
                continue
            r=row["result"]
            lesson=r["lesson"]
            try:
                book.validate(lesson,files,rows,stop)
                if r["environment"]!=pin:
                    raise ValueError("pin changed")
                tree,variables=logic.parse(lesson["body"])
                fresh=logic.construct(lesson["body"],stop,policy="structured")
                if fresh.get("source_sha256")!=r["proof_hash"] or fresh["status"]!="draft":
                    raise ValueError("proof changed")
            except ValueError:
                self.skipped.append(i)
                continue
            name=f"thoth_rule_{i}"
            definition=fresh["source"].split("#print")[0].replace("thoth_goal",name)
            forms=[([],tree)]
            while isinstance(tree,tuple) and tree[0]=="→" and len(forms)<=6:
                premises=forms[-1][0]+[tree[1]]
                tree=tree[2]
                forms.append((premises,tree))
            self.rules[i]=(row,variables,name,definition,forms)
        if required is not None and set(required)!=set(self.rules):
            raise ValueError("A required file lesson is stale or withdrawn.")

    def unify(self,pattern,target,subst):
        if self.probes>=MAX_MATCHES:
            return False
        self.probes+=1
        if self.probes%128==0 and self.stop.is_set():
            raise logic.Cancelled()
        return book.match(pattern,target,subst)

    def supply(self,required,ctx,subst):
        if not required:
            return subst,[]
        for fact,term in ctx.items():
            if self.probes>=MAX_MATCHES:
                return None
            trial=subst.copy()
            if self.unify(required[0],fact,trial):
                found=self.supply(required[1:],ctx,trial)
                if found:
                    final,args=found
                    return final,[term]+args
        return None

    def close(self,goal,ctx):
        for i,(_,variables,name,_,forms) in self.rules.items():
            for premises,conclusion in forms:
                if self.probes>=MAX_MATCHES:
                    return None
                subst={}
                if not self.unify(conclusion,goal,subst):
                    continue
                found=self.supply(premises,ctx,subst)
                if found:
                    subst,args=found
                    params=[logic.render(subst[v]) for v in variables]
                    term="("+" ".join([name]+params+args)+")"
                    if len(term)<=12000:
                        return term
        return None


def draft(body,rows,stop,required=None):
    symbols=re.findall(r"\b[A-Za-z]\b",body)
    if len(set(symbols))!=len({s.upper() for s in symbols}):
        raise ValueError("Use distinct letters for distinct propositions.")
    library=Library(rows,stop,required)
    r=logic.construct(body,stop,policy="structured",closer=library.close)
    r.update(origin=ORIGIN,body=body,match_probes=library.probes,skipped=library.skipped,
             eligible=len(library.rules),match_limit=MAX_MATCHES)
    if r["status"]!="draft":
        return r
    definitions=[]
    supports=[]
    for i,(row,_,name,definition,_) in library.rules.items():
        if name+" " in r["source"]:
            definitions.append(definition)
            supports.append(book.ref(row))
    source="".join(definitions)+r["source"]
    r.update(source=source,source_sha256=digest(source.encode()),supports=supports)
    return r


def reconstruct(record,rows,stop):
    fresh=draft(record["body"],rows,stop,[i for i,_ in record["supports"]])
    if (fresh.get("source_sha256")!=record["source_sha256"] or
        fresh.get("supports")!=record["supports"] or fresh["goal"]!=record["goal"]):
        raise ValueError("Approved proof could not be reconstructed.")
    return fresh["source"]


def handle(text,rows,previous,stop):
    q=text.strip().removesuffix("?").strip()
    try:
        if q.lower().startswith("lean solve "):
            result=draft(q[11:],rows,stop)
            if result["status"]=="draft":
                result=logic.check_generated(result,stop)
                live,_=book.ledger(rows)
                labels=[]
                for i,_ in result["supports"]:
                    e=live[i]["result"]["lesson"]
                    labels.append(f"#{i} {e['name']} (snapshot #{e['snapshot'][0]}, L{e['start']}-{e['end']})")
                note="Used approved rules "+", ".join(labels)+"." if labels else "No approved rule used."
                result["answer"]+="\n"+note+" Source files remain unverified."
            if result["skipped"]:
                result["answer"]+="\nSkipped stale or excess lessons: "+str(result["skipped"])
            return result
        if previous and q.lower() in ("why","explain","show proof","show lean","proof"):
            r=previous["result"]
            if r["origin"]==ORIGIN and "supports" in r:
                return dict(origin=ORIGIN,status="reference",answer="Generated proof only.\n"+reconstruct(r,rows,stop))
    except (ValueError,OSError) as exc:
        return dict(origin=ORIGIN,status="unresolved",answer=str(exc))
