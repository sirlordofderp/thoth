"""Windows and Linux controller for the development study."""
import ctypes as c
from ctypes import wintypes as w
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
if sys.platform == "win32":
    from job import create_job,accounting,api


def linux_execute(module):
    import os
    import resource
    import signal
    start = time.monotonic()
    cpus = sorted(os.sched_getaffinity(0))[:2]
    bootstrap = ("import os,sys,runpy;os.sched_setaffinity(0,set(map(int,sys.argv[3:])));"
                 "sys.path.insert(0,sys.argv[1]);runpy.run_module(sys.argv[2],run_name='__main__')")
    with subprocess.Popen([sys.executable, "-IB", "-c", bootstrap, str(HERE.parent),
                           module, *map(str,cpus)], stdin=subprocess.PIPE,
                          start_new_session=True, text=True) as child:
        try:
            child.communicate("ready\n",timeout=1200)
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
        if child.returncode:
            raise RuntimeError("Worker failed")
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return dict(wall_s=time.monotonic()-start, cpus=cpus, memory_cap=None,
                child_max_rss_kib=usage.ru_maxrss, cpu_s=usage.ru_utime+usage.ru_stime)

def execute(module):
    if sys.platform == "linux":
        return linux_execute(module)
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
