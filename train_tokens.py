"""Build a local vocabulary from an explicitly selected UTF-8 text."""
from collections import Counter
from pathlib import Path
from math_tokens import pieces,train,MODEL
import sys,json
if __name__=="__main__":
    if len(sys.argv)!=2:
        raise SystemExit("Choose one authorized UTF-8 training file.")
    src=Path(sys.argv[1])
    if src.stat().st_size>1024*1024:
        raise SystemExit("Maximum size is one MiB.")
    pairs=train(Counter(pieces(src.read_text(encoding="utf8"))))
    MODEL.parent.mkdir(exist_ok=True)
    with MODEL.open("x",encoding="utf8") as f:
        json.dump(dict(schema=1,pairs=pairs),f)
    print(len(pairs)+256,"token IDs")
