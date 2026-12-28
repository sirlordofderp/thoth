"""Lossless lexical byte pairs. The grammar and verifier never consume token IDs."""
from collections import Counter,defaultdict
from functools import lru_cache
from pathlib import Path
import json
import re

from provision import digest
from bridge import Cancelled

ROOT=Path(__file__).resolve().parent
MODEL=ROOT/".local"/"vocabulary.json"
PIECES=re.compile(r"[^\W\d_]{1,32}|\d{1,12}|_+|[ \t]{1,32}|\r\n|<->|:=|=>|->|\+\+|&&|\|\||[^\s\w]|.",re.S)


def pieces(text):
    for m in PIECES.finditer(text):
        s=m[0]
        for i in range(0,len(s),32):
            yield s[i:i+32].encode("utf8")


def merge(seq,pair,new):
    result=[]
    j=0
    while j<len(seq):
        if j+1<len(seq) and seq[j]==pair[0] and seq[j+1]==pair[1]:
            result.append(new)
            j+=2
        else:
            result.append(seq[j])
            j+=1
    return tuple(result)


def train(freq,limit=512):
    # Each distinct pre-token contributes its frequency as weight.
    counts=Counter()
    owners=defaultdict(set)
    seqs=[tuple(s) for s in sorted(freq)]
    weights=[freq[s] for s in sorted(freq)]
    def update(i,sign):
        seq=seqs[i]
        for pair in zip(seq,seq[1:]):
            counts[pair]+=sign*weights[i]
            if sign==1:
                owners[pair].add(i)
            else:
                owners[pair].discard(i)
    for i in range(len(seqs)):
        update(i,1)
    pairs=[]
    for new in range(256,256+limit):
        if not counts:
            break
        best=min(counts,key=lambda p:(-counts[p],p))
        if counts[best]<2:
            break
        pairs.append(best)
        for i in list(owners[best]):
            update(i,-1)
            seqs[i]=merge(seqs[i],best,new)
            update(i,1)
        del counts[best]
    return pairs


class Codec:
    def __init__(self,pairs):
        self.table=[bytes([i]) for i in range(256)]
        self.rank={}
        for a,b in pairs:
            if not (0<=a<len(self.table) and 0<=b<len(self.table)) or (a,b) in self.rank:
                raise ValueError("Invalid vocabulary.")
            piece=self.table[a]+self.table[b]
            if len(piece)>128:
                raise ValueError("Oversize token.")
            self.rank[a,b]=len(self.table)
            self.table.append(piece)

    def part(self,data):
        seq=tuple(data)
        while len(seq)>1:
            best=min((self.rank.get(p,9999) for p in zip(seq,seq[1:])))
            if best==9999:
                break
            a=next(p for p in zip(seq,seq[1:]) if self.rank.get(p)==best)
            seq=merge(seq,a,best)
        return seq

    def encode(self,text,stop=None):
        ids=[]
        cache={}
        for i,piece in enumerate(pieces(text)):
            if i%512==0 and stop is not None and stop.is_set():
                raise Cancelled()
            if piece not in cache:
                cache[piece]=self.part(piece)
            ids.extend(cache[piece])
        return ids

    def decode(self,ids):
        if any(type(i)!=int or not 0<=i<len(self.table) for i in ids):
            raise ValueError("Unknown token.")
        return b"".join(self.table[i] for i in ids).decode("utf8")


@lru_cache(maxsize=1)
def load():
    try:
        raw=MODEL.read_bytes()
        model=json.loads(raw)
        if model["schema"]!=1 or len(model["pairs"])>512:
            raise ValueError("Bad version")
        return Codec(model["pairs"]),digest(raw)
    except (OSError,ValueError,KeyError,TypeError):
        return Codec([]),"byte-fallback"
