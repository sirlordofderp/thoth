"""Small CPU classifiers for ordering two fixed, bounded proof strategies."""
import math
import random
from bridge import Cancelled


def score(model,f,x):
    if not model or f not in model["heads"]:
        return .5
    layer=model["layer"]
    h=[math.tanh(sum(a*b for a,b in zip(w,x))) for w in layer]
    z=sum(a*b for a,b in zip(model["heads"][f],x+h))
    return 1/(1+math.exp(-max(-40,min(40,z))))


def choice(model,f,x):
    return int(score(model,f,x)>.5)


def samples(rows):
    return [(r["family"],r["x"],int(r["costs"][1]<r["costs"][0]))
            for r in rows if not r["negative"] and r["costs"][0]!=r["costs"][1]
            and any(r["sources"])]


def fit(data,seed,width,stop,epochs=8):
    rng=random.Random(seed)
    data=list(data)
    if not data:
        raise ValueError("Need a checked comparison with different costs.")
    layer=[[rng.uniform(-.3,.3) for _ in range(16)] for _ in range(width)]
    heads={f:[0.]*16+[rng.uniform(-.1,.1) for _ in layer] for f in sorted({r[0] for r in data})}
    model=dict(layer=layer,heads=heads,seed=seed,width=width)
    for epoch in range(epochs):
        rng.shuffle(data)
        for j,(f,x,y) in enumerate(data):
            if j%32==0 and stop.is_set():
                raise Cancelled()
            h=[math.tanh(sum(a*b for a,b in zip(w,x))) for w in layer]
            head=heads[f]
            scale=.12*(y-score(model,f,x))/(1+epoch*.25)
            for i,w in enumerate(layer):
                grad=scale*head[16+i]*(1-h[i]**2)
                for k,u in enumerate(x):
                    w[k]+=grad*u
            for k,u in enumerate(x+h):
                head[k]+=scale*u
    return model


def regret(model,rows):
    return sum(r["costs"][choice(model,r["family"],r["x"])]-min(r["costs"]) for r in rows if not r["negative"])
