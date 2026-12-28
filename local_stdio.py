"""Bounded JSON lines. No profile, network, arbitrary paths or lesson admission."""
import json
import re
import sys
import threading
import time
from bridge import Cancelled
import linear_exact as exact

MAX=16384


def unique(items):
    d={}
    for k,v in items:
        if k in d:
            raise ValueError("Duplicate field")
        d[k]=v
    return d


class Local:
    def __init__(self):
        self.requests={}
        self.revision=0
        self.last=None

    def call(self,line,stop):
        start=time.monotonic()
        cpu=time.process_time()
        if len(line)>MAX:
            raise ValueError("Oversize request")
        req=json.loads(line.decode("utf-8") if isinstance(line,bytes) else line,object_pairs_hook=unique)
        if type(req)!=dict or type(req.get("id"))!=str or not re.fullmatch("[A-Za-z0-9_-]{1,40}",req["id"]):
            raise ValueError("Invalid request id")
        key=req["id"]
        if type(req.get("revision")) is not int:
            raise ValueError("Invalid revision")
        if key in self.requests:
            prior,res=self.requests[key]
            if prior!=req:
                raise ValueError("Request id reused")
            return dict(res,replayed=True,current_revision=self.revision)
        if len(self.requests)>=128:
            raise ValueError("Session full")
        if type(req.get("revision"))!=int or req["revision"]!=self.revision:
            raise ValueError("Stale revision")
        action=req.get("action")
        fields={"id","action","revision"}
        if action=="target":
            fields.add("rows")
        if set(req)!=fields:
            raise ValueError("Field mismatch")
        response=dict(id=key,version=1,status="ok")
        if action=="capabilities":
            response.update(actions=["target","receipt","capabilities"],domain="Q",max_bytes=MAX)
        elif action=="target":
            raw=req["rows"]
            if type(raw)!=str or not 0<len(raw)<=8192 or not raw.isascii():
                raise ValueError("Invalid rows")
            result=exact.handle("target matrix "+raw,[],stop)
            if not result or result.get("status")!="exact":
                raise ValueError("No certified result")
            response.update({k:result[k] for k in ("answer","kind","problem","certificate","receipt","status")})
            response["receipt"]["revision"]=self.revision+1
        elif action=="receipt" and self.last:
            response.update(receipt=self.last["receipt"],kind=self.last["kind"],source=self.last["id"])
        else:
            raise ValueError("Action unavailable")
        if stop.is_set():
            raise Cancelled()
        response.update(cpu_s=time.process_time()-cpu,wall_s=time.monotonic()-start)
        if response["wall_s"]>3:
            raise ValueError("Deadline")
        if action=="target":
            self.revision+=1
            self.last=response
        response["revision"]=self.revision
        self.requests[key]=(req,response)
        return response


def serve():
    session=Local()
    for _ in range(128):
        line=sys.stdin.buffer.readline(MAX+1)
        if not line:
            break
        try:
            if len(line)>MAX:
                print('{"status":"oversize"}',flush=True)
                break
            r=session.call(line,threading.Event())
        except (ValueError,TypeError,RecursionError,OverflowError,ZeroDivisionError):
            r=dict(status="rejected",revision=session.revision)
        except (KeyboardInterrupt,Cancelled):
            print('{"status":"cancelled"}',flush=True)
            return
        print(json.dumps(r,allow_nan=False),flush=True)
