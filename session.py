"""Shared CLI/desktop request path. Only development examples, no training."""
from datetime import datetime, timezone
from fractions import Fraction
import importlib.util
import json
from pathlib import Path
import re
import sqlite3
from contextlib import contextmanager
import threading

import concept_index
from transfer import lemma_book
from transfer import notebook as proof_lessons
import episodes
import linear_exact
import graph_notebook
import numeric_notebook
import relation_notebook
import notebook_limits
import method_book
import discovery
import alignment
import lean_reader
import lean_digest
import subgoal
import math_tutor
import working_memory
import dialogue
import lessons
import exact
import propositions
from bridge import Cancelled
from provision import digest

F = r"-?[0-9]{1,3}/[0-9]{1,3}"


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def search_options(q):
    if q.startswith("structured proof"):
        return dict(policy="structured",limit=64)
    return {}


def evaluate(text, previous, stop):
    q = text.strip().lower().removesuffix("?").strip()
    if q in ("show proof","show lean","proof") and previous:
        r = previous["result"]
        if r.get("source"):
            return dict(status="reference", origin="history", refers_to=previous["id"],
                        answer=r["source"])
    if m := re.fullmatch(r"(?:structured proof|prove|show|verify)(?: in lean)?(?: that)?[ :]+(.+)",q):
        original = text.strip().removesuffix("?")
        letters = re.findall(r"\b[A-Za-z]\b",original)
        if len(set(letters)) != len(set(x.lower() for x in letters)):
            return dict(status="clarify",origin="logic parser",
                        answer="Use a distinct letter for each proposition. Names are case insensitive.")
        return dict(propositions.prove(m[1],stop,**search_options(q)),request=q)
    if q == "check in lean" and previous and previous["result"]["origin"]=="Thoth constructive search":
        r = previous["result"]
        if r.get("request"):
            refreshed = evaluate(r["request"],None,stop)
            for key in ("symbols","support","refers_to"):
                if key in r:
                    refreshed[key] = r[key]
            return refreshed
        return evaluate(previous["prompt"],None,stop)
    if q == "check in lean":
        return dict(status="clarify", origin="scope", answer=(
            "For a new proposition use prove A -> (B -> A). "
            "A previous calculation is not a Lean proof."))
    if not previous and (q in ("why","explain","show proof","show lean","proof") or q.startswith("now ")):
        return dict(status="clarify",origin="history",answer="There is no previous turn here. Please restate the question and any assumptions.")
    if q in ("why", "explain") and previous:
        last = previous["result"]
        return dict(status="reference", origin="history", refers_to=previous["id"],
                    answer=last.get("explanation", last.get("stdout", last["answer"])))
    if previous and q.startswith("now ") and previous["result"].get("value") is not None:
        value = previous["result"]["value"]
        if re.fullmatch(r"-?[0-9]+(?:/[0-9]+)?",value):
            m = re.fullmatch(r"now (add|subtract|multiply by|divide by) (.+)",q)
            if m:
                sign = {"add":"+","subtract":"-","multiply by":"*","divide by":"/"}[m[1]]
                r = exact.answer(f"calculate ({value}) {sign} ({m[2]})")
                if r:
                    return dict(r,refers_to=previous["id"])
    computed = exact.answer(q)
    if computed:
        return computed
    q = q.removeprefix("is ").replace(" equal to ", " = ")
    if q in ("half", "a half", "1/2") and previous and previous["result"].get("pending"):
        q = previous["result"]["pending"] + " = 1/2"
    if re.fullmatch(F, q):
        return dict(status="clarify", origin="parser", pending=q,
                    answer=f"Should I compare {q} with 1/2? Reply “half” or give the full equality.")
    m = re.fullmatch(r"(?:change|replace) (left|right)(?: side)? (?:to|with) (" + F + ")", q)
    parent = None
    if m:
        if not previous or "pair" not in previous["result"]:
            return dict(status="clarify", origin="parser", answer="Please give the whole fraction equality.")
        pair = list(previous["result"]["pair"])
        pair[int(m[1] == "right")] = m[2]
        q = " = ".join(pair)
        parent = previous["id"]
    m = re.fullmatch(f"({F}) *= *({F})", q)
    if m:
        left, right = m.groups()
        a, b, c, d = map(int, (left+"/"+right).split("/"))
        if min(b,d) == 0:
            return dict(status="undefined", origin="arithmetic", answer="A denominator is zero. Please correct it.")
        truth = a*d == b*c
        if truth != (Fraction(a,b) == Fraction(c,d)):
            raise RuntimeError("Exact methods disagree")
        note = f"{left} reduces to {Fraction(a,b)} and {right} to {Fraction(c,d)}. Cross products: {a*d} and {b*c}."
        r = dict(origin="exact arithmetic", status="true" if truth else "false", pair=[left,right],
                 explanation=note, correction_of=parent, answer=("Yes. " if truth else "No. ") + note)
        return r
    return dict(status="unresolved", origin="scope",
                answer="Try calculate (3/4)^2, solve 3x + 1 = 10, prove (A and B) -> A, or lessons.")


def core_answer(text,previous,stop):
    q=text.lower().strip().removesuffix("?").strip()
    prior=previous if previous and previous.get("mode")=="core" else None
    if q=="check in lean" and prior:
        request=prior["result"].get("request","")
        if re.match(r"(prove|show|verify)[ :]",request):
            return evaluate(request,None,stop)
    if (re.match(r"(prove|show|verify)[ :]",q) or
            q in ("why","explain","proof","show proof","show lean","check in lean")):
        return evaluate(text,prior,stop)
    return exact.answer(q) or dict(origin="core",status="unresolved",
        answer="Core mode supports explicit exact math and ordinary proofs. Try calculate 2+3 or prove A -> A.")


class History(notebook_limits.Storage):
    def __init__(self, path, core=False):
        self.core=core
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            if db.execute("PRAGMA user_version").fetchone()[0] not in (0,1):
                raise ValueError("Unsupported history version")
            db.execute("CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY, body TEXT, sha TEXT)")
            notebook_limits.setup(db)
            db.execute("PRAGMA user_version=1")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=3)
        try:
            with db:
                yield db
        finally:
            db.close()

    def read(self, thread=None):
        with self.connect() as db:
            return self._rows(db,thread)

    def _rows(self,db,thread):
        rows = []
        for idx, body, h in db.execute("SELECT id,body,sha FROM turns ORDER BY id"):
            if digest(body.encode()) != h:
                raise ValueError(f"Damaged history entry {idx}. Preserve the database and restore a backup.")
            data = json.loads(body)
            if thread is None or data["thread"] == thread:
                rows.append(dict(data, id=idx, sha256=h))
        return rows

    def ask(self, thread, text, stop=None):
        stop = stop or threading.Event()
        limit=8192 if not self.core and re.match(r"(?:(?:target|solve|revise|reuse) )?matrix\b",text.strip().casefold()) else 512
        if not 0 < len(text.strip()) <= limit or not 0 < len(thread.strip()) <= 80:
            raise ValueError(f"Use 1–{limit} characters and a conversation name up to 80 characters.")
        rows = self.read(thread)
        previous = next((r for r in reversed(rows) if r["result"]["status"] != "reference"), None)
        try:
            command = text.strip().casefold()
            if self.core:
                result=core_answer(text,previous,stop)
            elif (lemma:=lemma_book.handle(text,rows,stop)) is not None:
                result=lemma
            elif (lesson:=proof_lessons.handle(text,rows,stop)) is not None:
                result=lesson
            elif (concept:=concept_index.handle(text,rows,stop)) is not None:
                result=concept
            elif (matrix:=linear_exact.handle(command,rows,stop)) is not None:
                result=matrix
            elif (episode:=episodes.handle(command,rows)) is not None:
                result=episode
            elif (linked:=relation_notebook.handle(command,rows,previous,stop)) is not None:
                result=linked
            elif (numeric:=numeric_notebook.handle(command,rows,stop)) is not None:
                result=numeric
            elif (graph:=graph_notebook.handle(text,previous,stop)) is not None:
                result=graph
            elif (memory:=working_memory.handle(text,rows,stop)) is not None:
                result=memory
            elif (tutored:=math_tutor.handle(text,rows,previous,stop)) is not None:
                result=tutored
            elif (solved:=subgoal.handle(text,rows,previous,stop)) is not None:
                result=solved
            elif (digest_result:=lean_digest.handle(text,rows,stop)) is not None:
                result=digest_result
            elif (previous and previous["result"]["origin"]==lean_digest.ORIGIN
                  and "supports" in previous["result"] and command.removesuffix("?") in
                  ("why","explain","show proof","show lean","proof")):
                result=lean_digest.followup(previous["result"],rows,stop)
            elif (reading:=lean_reader.handle(text,rows,stop)) is not None:
                result=reading
            elif (aligned:=alignment.handle(text,rows,stop)) is not None:
                result=aligned
            elif (previous and previous["result"]["origin"]==alignment.ORIGIN
                  and "bindings" in previous["result"] and command.removesuffix("?") in
                  ("why","explain","show proof","show lean","proof","check in lean")
                  and not alignment.valid(previous["result"],alignment.ledger(rows)[0])):
                result=dict(status="unresolved",origin=alignment.ORIGIN,answer="Word evidence changed. Interpret again.")
            elif (found:=discovery.handle(command,rows,stop)) is not None:
                result=found
            elif (method:=method_book.handle(command,rows)) is not None:
                result=method
            elif command.removesuffix("?") in ("which order","what order","which operation came first"):
                last=previous["result"] if previous else {}
                if last.get("kind")=="composition" and last.get("candidate_count"):
                    if command.removesuffix("?")=="which operation came first" and last.get("maps"):
                        first=sorted({o[0] for m in last["maps"] for o in m["orders"]})
                        answer=(first[0]+" comes first in every surviving order." if len(first)==1 else
                                "Any of these operations can be first: "+", ".join(first)+".")
                    elif last.get("order"):
                        answer="Only "+last["rule"]+" fits the supplied affine operation pool."
                    else:
                        answer=last.get("explanation",last["answer"])
                    result=dict(status="reference",origin="history",refers_to=previous["id"],answer=answer)
                else:
                    result=dict(status="clarify",origin="history",answer="Which composition? Ask about the function with its input first.")
            else:
                result = None
            if result is None:
                result = dialogue.handle(text, rows, previous, stop)
            if result is None:
                result = lessons.handle(text, rows)
            if result is None:
                result = evaluate(text, previous, stop)
        except (OSError, RuntimeError) as e:
            result = dict(origin="worker", status="unresolved", answer=f"Cannot complete the check: {e}")
        return self._record(thread,text,result,rows,stop)

    def open_lean(self,thread,path,stop=None):
        if self.core or not 0 < len(thread.strip()) <= 80:
            raise ValueError("Use a named development conversation to open Lean files.")
        stop = stop or threading.Event()
        rows = self.read(thread)
        result = lean_reader.snapshot(path,stop)
        prior = next((r for r in reversed(rows) if r["result"]["origin"]==lean_reader.ORIGIN
                      and r["result"].get("filename")==result["filename"]),None)
        if prior:
            result["previous"]=prior["id"]
            result["changed"]=prior["result"]["sha256"]!=result["sha256"]
            prefix="Different bytes from" if result["changed"] else "Same bytes as"
            result["answer"]=f"{prefix} same-name snapshot #{prior['id']}.\n"+result["answer"]
        return self._record(thread,"Open Lean file "+result["filename"],result,rows,stop)

    def _record(self,thread,text,result,rows,stop):
        if stop.is_set():
            raise Cancelled()
        data = dict(schema=1, time=datetime.now(timezone.utc).isoformat(), thread=thread,
                    prompt=text, result=result)
        if self.core:
            data["mode"]="core"
        body = canonical(data)
        h = digest(body.encode())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if notebook_limits.token(self._rows(db,thread)) != notebook_limits.token(rows):
                raise ValueError("Conversation changed during the check. Please retry.")
            if stop.is_set():
                raise Cancelled()
            idx = notebook_limits.admit(db,body,h)
        return dict(data, id=idx, sha256=h)

    def export_digest(self,thread,path):
        if self.core:
            raise ValueError("Open a development conversation.")
        return lean_digest.export(self.read(thread),path)

    def export_proof(self, thread, path):
        """Only regenerate a proof for the latest non-reference turn. Never run stored text."""
        target = Path(path)
        if target.suffix.lower() != ".lean":
            raise ValueError("Choose a new .lean file.")
        row = next((row for row in reversed(self.read(thread))
                    if row["result"]["status"] != "reference"), None)
        if not row or row["result"]["status"] != "checked":
            raise ValueError("The current turn has no verified proof. Ask for a proof first.")
        if self.core and row.get("mode")!="core":
            raise ValueError("Use a core proof turn first.")
        r = row["result"]
        q = row["prompt"].lower().strip().removesuffix("?").strip()
        if q == "check in lean":
            # Replay links back to the previous matched prompt.
            q = r.get("request","")
        m = re.fullmatch(r"(?:structured proof|prove|show|verify)(?: in lean)?(?: that)?[ :]+(.+)",q)
        if r["origin"]==lemma_book.ORIGIN:
            data=lemma_book.reconstruct(r)
        elif r["origin"]==proof_lessons.ORIGIN:
            data=proof_lessons.reconstruct(r)
        elif r["origin"]==concept_index.ORIGIN:
            data=concept_index.reconstruct(r)
        elif r["origin"] == relation_notebook.ORIGIN:
            data=relation_notebook.reconstruct(r,self.read(thread))
        elif r["origin"] == graph_notebook.ORIGIN:
            data=graph_notebook.reconstruct(r,threading.Event())
        elif r["origin"] == math_tutor.eq.ORIGIN:
            data=math_tutor.reconstruct(r,self.read(thread)).encode()
        elif r["origin"] == subgoal.ORIGIN:
            data=subgoal.reconstruct(r,self.read(thread),threading.Event()).encode()
        elif r["origin"] == lean_digest.ORIGIN:
            fresh=lean_digest.generate([i for i,_ in r["supports"]],r["body"],self.read(thread),threading.Event())
            if fresh["goal"]!=r["goal"] or fresh["supports"]!=r["supports"]:
                raise ValueError("The original approval evidence no longer matches.")
            data=fresh["source"].encode()
        elif r["origin"] == alignment.ORIGIN:
            body = alignment.reconstruct(r,self.read(thread))
            fresh = propositions.construct(body,threading.Event())
            if fresh.get("goal") != r["goal"] or "source" not in fresh:
                raise ValueError("Could not reconstruct this aligned proof.")
            data = fresh["source"].encode()
        elif m and r["origin"] == "Thoth constructive search":
            fresh = propositions.construct(m[1],threading.Event(),**search_options(q))
            if fresh.get("goal") != r["goal"] or "source" not in fresh:
                raise ValueError("The stored goal could not be reconstructed.")
            data = fresh["source"].encode()
        else:
            raise ValueError("I could not establish the source of this proof.")
        if digest(data) != r["source_sha256"] or data != r["source"].encode():
            raise ValueError("Stored and reconstructed proof sources disagree.")
        with target.open("xb") as out:
            out.write(data)
        return {"turn":row["id"], "goal":r["goal"], "source_sha256":digest(data)}

    def export(self, thread, path):
        rows = self.read(thread)
        with Path(path).open("x", encoding="utf8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
        return len(rows)
