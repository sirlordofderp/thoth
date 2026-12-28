"""Explicit whole-thread removal and bounded admission. Never evict earlier turns."""
from provision import digest

DEFAULT_LIMIT = 1000
MAX_LIMIT = 10000
BYTE_LIMIT = 16 * 1024 * 1024


def setup(db):
    db.execute("CREATE TABLE IF NOT EXISTS notebook_settings (singleton INTEGER PRIMARY KEY CHECK(singleton=1),"
               " turn_limit INTEGER NOT NULL, last_id INTEGER NOT NULL)")
    db.execute("INSERT OR IGNORE INTO notebook_settings VALUES(1,?,(SELECT coalesce(max(id),0) FROM turns))",
               (DEFAULT_LIMIT,))


def usage(db):
    count,size = db.execute("SELECT count(*),coalesce(sum(length(cast(body AS blob))),0) FROM turns").fetchone()
    limit,last = db.execute("SELECT turn_limit,last_id FROM notebook_settings WHERE singleton=1").fetchone()
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError("Invalid notebook limit. Restore a known backup.")
    return dict(turns=count,turn_limit=limit,body_bytes=size,byte_limit=BYTE_LIMIT,last_id=last)


def admit(db,body,h):
    state=usage(db)
    if state["turns"]>=state["turn_limit"] or state["body_bytes"]+len(body.encode())>BYTE_LIMIT:
        raise ValueError("Notebook limit reached. Nothing saved. Inspect storage, raise the turn limit or export and remove a thread.")
    last=db.execute("SELECT coalesce(max(id),0) FROM turns").fetchone()[0]
    idx=max(last,state["last_id"])+1
    db.execute("INSERT INTO turns(id,body,sha) VALUES (?,?,?)",(idx,body,h))
    db.execute("UPDATE notebook_settings SET last_id=?",(idx,))
    return idx


def token(rows):
    return digest("".join(f"{r['id']}/{r['sha256']}\n" for r in rows).encode())


class Storage:
    def storage(self,thread):
        with self.connect() as db:
            db.execute("BEGIN")
            result=usage(db)
            rows=self._rows(db,thread)
        return dict(result,thread=thread,thread_turns=len(rows),database_bytes=self.path.stat().st_size,
                    removal_token=token(rows) if rows else None)

    def set_limit(self,count):
        if type(count) is not int or not 1<=count<=MAX_LIMIT:
            raise ValueError(f"Choose a turn limit from 1 to {MAX_LIMIT}.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if count<usage(db)["turns"]:
                raise ValueError("Limit below saved turn count. No history changed.")
            db.execute("UPDATE notebook_settings SET turn_limit=?",(count,))
        return dict(turn_limit=count)

    def remove_thread(self,thread,confirmation):
        if not isinstance(thread,str) or not thread.strip():
            raise ValueError("Select a single conversation.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows=self._rows(db,thread)
            if not rows or token(rows)!=confirmation:
                raise ValueError("Conversation empty, changed or incorrect token. Inspect storage again.")
            db.executemany("DELETE FROM turns WHERE id=?",[(r["id"],) for r in rows])
        return dict(removed=len(rows))
