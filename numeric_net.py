"""Local supervised approximation. Persist plain data and never evaluate user code."""
import json
import math
import re
from random import Random

from bridge import Cancelled
from provision import digest

ORIGIN="Thoth numeric network v1"
WIDTH=12
EPOCHS=600
NAME=r"[a-z][a-z0-9_]{0,19}"


def fingerprint(obj):
    return digest(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode())


def number(s):
    if not re.fullmatch(r"[+-]?(?:[0-9]{1,7}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})",s.strip()):
        raise ValueError("Use ordinary decimals with at most six fractional digits.")
    n=float(s)
    if abs(n)>1e6:
        raise ValueError("Use magnitudes up to one million.")
    return n


def inputs(s):
    return [number(a) for a in s.split(",")]


def examples(s):
    rows=[]
    seen=set()
    for pair in s.split(";"):
        if pair.count("=")!=1:
            raise ValueError("Separate examples with semicolons and include one equals sign per example.")
        a,b=pair.split("=")
        x=inputs(a)
        if not 1<=len(x)<=4 or rows and len(x)!=len(rows[0][0]):
            raise ValueError("Use a consistent count of one to four inputs.")
        if tuple(x) in seen:
            raise ValueError("Supply each input once. Resolve duplicate or conflicting examples first.")
        seen.add(tuple(x))
        rows.append([x,number(b)])
    if not 4<=len(rows)<=48:
        raise ValueError("Provide 4 to 48 examples.")
    return sorted(rows)


def scale(x,ranges):
    if len(x)!=len(ranges) or any(not a<=v<=b for v,(a,b) in zip(x,ranges)):
        raise ValueError("Check input count and ranges. I won't extrapolate outside the training box.")
    return [2*(v-a)/(b-a)-1 if a!=b else 0. for v,(a,b) in zip(x,ranges)]+[1.]


def dot(a,b):
    return sum(map(float.__mul__,a,b))


def affine(data):
    # Normal equations with a small ridge on normalized slopes.
    n=len(data[0][0])
    a=[[sum(x[i]*x[j] for x,y in data)+(1e-8 if i==j and i<n-1 else 0.) for j in range(n)]
       +[sum(x[i]*y for x,y in data)] for i in range(n)]
    for i in range(n):
        k=max(range(i,n),key=lambda k:abs(a[k][i]))
        a[k],a[i]=a[i],a[k]
        a[i]=[v/a[i][i] for v in a[i]]
        for j in range(n):
            if j!=i:
                a[j]=[v-a[j][i]*u for v,u in zip(a[j],a[i])]
    return [row[-1] for row in a]


def forward(params,x):
    skip,out,*matrix=params
    h=[math.tanh(dot(w,x)) for w in matrix]
    return dot(skip,x)+dot(out,h),h


def fit(rows,stop):
    ranges=[[min(col),max(col)] for col in zip(*(x for x,y in rows))]
    ys=[y for x,y in rows]
    center=(max(ys)+min(ys))/2
    radius=(max(ys)-min(ys))/2 or 1.
    data=[(scale(x,ranges),(y-center)/radius) for x,y in rows]
    n=len(data[0][0])
    rng=Random(2901)
    params=[[0.]*n,[rng.uniform(-.2,.2) for _ in range(WIDTH)]]
    params.extend([[rng.uniform(-1.5,1.5) for _ in range(n)] for _ in range(WIDTH)])
    def zeros():
        return [[0.]*len(p) for p in params]
    first,second=zeros(),zeros()
    skip,out,*matrix=params
    for epoch in range(1,EPOCHS+1):
        if stop.is_set():
            raise Cancelled()
        grads=zeros()
        for x,y in data:
            z,h=forward(params,x)
            error=(z-y)/len(data)
            for j,a in enumerate(x):
                grads[0][j]+=error*a
            for i,v in enumerate(h):
                grads[1][i]+=error*v
                d=error*out[i]*(1.-v*v)
                for j,a in enumerate(x):
                    grads[i+2][j]+=d*a
        rate=.035*math.sqrt(1-.999**epoch)/(1-.9**epoch)/(1+epoch/400)
        for p,g,a,b in zip(params,grads,first,second):
            for j,v in enumerate(g):
                a[j]=.9*a[j]+.1*v
                b[j]=.999*b[j]+.001*v*v
                p[j]-=rate*a[j]/(math.sqrt(b[j])+1e-8)
    mae=radius*sum(abs(forward(params,x)[0]-y) for x,y in data)/len(data)
    return dict(version=1,epochs=EPOCHS,params=params,affine=affine(data),ranges=ranges,
                center=center,radius=radius,mae=mae,examples=fingerprint(rows))


def estimate(m,rows,x):
    u=scale(x,m["ranges"])
    if m["version"]!=1 or m["examples"]!=fingerprint(rows):
        raise ValueError("Model and approved examples disagree.")
    def unscale(z):
        return m["center"]+m["radius"]*z
    distances=[(sum((a-b)**2 for a,b in zip(u,scale(v,m["ranges"]))),y) for v,y in rows]
    nearest=min(distances)
    if nearest[0]==0:
        local=nearest[1]
    elif len(x)==1:
        (a,ya),(b,yb)=next((l,r) for l,r in zip(rows,rows[1:]) if l[0][0]<x[0]<r[0][0])
        local=ya+(yb-ya)*(x[0]-a[0])/(b[0]-a[0])
    else:
        local=sum(y/d for d,y in distances)/sum(1/d for d,y in distances)
    return dict(neural=unscale(forward(m["params"],u)[0]),affine=unscale(dot(m["affine"],u)),
                local=local,seen=nearest[0]==0)
