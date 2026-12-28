"""Windows job controller for the development study."""
import ctypes as c
from ctypes import wintypes as w
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
from job import create_job,accounting,api

def execute(module):
    job = create_job()
    try:
        start = time.monotonic()
        with subprocess.Popen([sys.executable,"-IB","-c","import sys,runpy;sys.path.insert(0,sys.argv[1]);runpy.run_module(sys.argv[2],run_name='__main__')",str(HERE.parent),module],
                              stdin=subprocess.PIPE,text=True) as child:
            try:
                api("AssignProcessToJobObject",w.BOOL,w.HANDLE,w.HANDLE)(job,int(child._handle))
                raw,_ = child.communicate("ready\n",timeout=1200)
                if child.returncode:
                    raise RuntimeError("Worker failed")
            finally:
                if child.poll() is None:
                    child.kill()
        deadline=time.monotonic()+3
        while accounting(job)["active"] and time.monotonic()<deadline:
            time.sleep(.025)
        wall = time.monotonic()-start
        stats = accounting(job)
        assert stats["mask"].bit_count()==2 and stats["peak_commit"]<=stats["cap"]==2*1024**3
        assert not stats["active"]
        return dict(job=stats,wall_s=wall)
    finally:
        api("CloseHandle",w.BOOL,w.HANDLE)(job)



if __name__=="__main__":
    module=sys.argv[1]
    if module not in ("evidence","fit","evaluate","score","skill_trial","composition") or not __debug__:
        raise ValueError("Choose a development task")
    result=execute("transfer."+module)
    print(result)
    (HERE/(module+"-job.json")).write_bytes(json.dumps(result).encode())
