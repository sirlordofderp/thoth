"""Small variable-choice policies. Inputs are finite observations, outputs only scores."""
import math
from random import Random
from copy import deepcopy


def init(dim,width,seed):
    rng=Random(seed)
    return dict(dim=dim,width=width,rows=[[rng.uniform(-.3,.3) for _ in range(dim)] for _ in range(width)],
                out=[rng.uniform(-.3,.3) for _ in range(width)],direct=[0.]*dim)


def dot(x,w):
    return sum(map(float.__mul__,w,x))


def forward(m,x):
    h=[math.tanh(dot(x,row)) for row in m["rows"]]
    return dot(x,m["direct"])+dot(h,m["out"]),h


def scores(m,xs):
    return [forward(m,x)[0] for x in xs]


def fit(training,valid,metric,width,seed=2701,epochs=7):
    """Listwise cross entropy against a uniform distribution over good choices."""
    rng=Random(seed)
    m=init(len(training[0][0][0]),width,seed)
    best=None
    history=[]
    data=training.copy()
    for epoch in range(epochs):
        rng.shuffle(data)
        lr=.055/(1+epoch*.55)
        for xs,good in data:
            states=[forward(m,x) for x in xs]
            peak=max(z for z,h in states)
            probs=[math.exp(z-peak) for z,h in states]
            scale=sum(probs)
            old=m["out"].copy()
            for j,(x,(_,h)) in enumerate(zip(xs,states)):
                delta=lr*((1/len(good) if j in good else 0.)-probs[j]/scale)
                if abs(delta)<1e-8:
                    continue
                for k,v in enumerate(h):
                    d=delta*old[k]*(1.-v*v)
                    row=m["rows"][k]
                    for i,a in enumerate(x):
                        row[i]+=d*a
                    m["out"][k]+=delta*v
                for i,a in enumerate(x):
                    m["direct"][i]+=delta*a
        s=metric(m,valid)
        history.append(s)
        if best is None or s>best["validation"]:
            best=dict(deepcopy(m),validation=s,epoch=epoch+1)
    return best,history
