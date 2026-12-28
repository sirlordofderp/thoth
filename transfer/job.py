"""Windows x64 development harness. Attach before releasing the child's startup gate."""
import ctypes as c
from ctypes import wintypes as w
import json
import os
import subprocess
import sys
import time

K = c.WinDLL("kernel32", use_last_error=True)
size = c.c_size_t


class Limits(c.Structure):
    _fields_ = [("times", c.c_int64 * 2), ("flags", w.DWORD), ("min", size), ("max", size),
                ("active", w.DWORD), ("affinity", size), ("priority", w.DWORD),
                ("scheduling", w.DWORD), ("io", c.c_ulonglong * 6),
                ("process", size), ("job", size), ("peak_process", size), ("peak_job", size)]


class Totals(c.Structure):
    _fields_ = [("user", c.c_int64), ("kernel", c.c_int64), ("period", c.c_int64 * 2),
                ("faults", w.DWORD), ("processes", w.DWORD), ("active", w.DWORD),
                ("terminated", w.DWORD)]


def api(name, ret, *types):
    f = getattr(K, name)
    f.argtypes = types
    f.restype = ret
    def call(*args):
        result = f(*args)
        if not result:
            raise c.WinError(c.get_last_error())
        return result
    return call


def create_job():
    job=api("CreateJobObjectW",w.HANDLE,c.c_void_p,w.LPCWSTR)(None,None)
    limits=Limits()
    mask,system=size(),size()
    api("GetProcessAffinityMask",w.BOOL,w.HANDLE,c.c_void_p,c.c_void_p)(-1,c.byref(mask),c.byref(system))
    limits.affinity=sum([1<<i for i in range(64) if mask.value&(1<<i)][:2])
    limits.flags=0x2000|0x200|0x10
    limits.job=2*1024**3
    api("SetInformationJobObject",w.BOOL,w.HANDLE,c.c_int,c.c_void_p,w.DWORD)(job,9,c.byref(limits),c.sizeof(limits))
    return job


def accounting(job):
    query=api("QueryInformationJobObject",w.BOOL,w.HANDLE,c.c_int,c.c_void_p,w.DWORD,c.c_void_p)
    totals,limits=Totals(),Limits()
    for key,data in [(1,totals),(9,limits)]:
        query(job,key,c.byref(data),c.sizeof(data),None)
    return dict(cpu_s=(totals.user+totals.kernel)/1e7,peak_commit=limits.peak_job,
                processes=totals.processes,active=totals.active,mask=limits.affinity,cap=limits.job)
