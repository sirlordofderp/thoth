"""Probe a separately reconstructed proposition after dropping a named premise."""
import re
import propositions as logic


def extract(card):
    if card["kind"] not in ("lemma","theorem","example") or card["label"]!="source only":
        raise ValueError("Choose a complete-looking theorem, lemma or example.")
    if card["variables"]:
        raise ValueError("Scoped variables need elaboration. Use an explicitly bound statement.")
    text=card["binders"]
    groups=[]
    while text:
        if text[0] not in "({":
            raise ValueError("Only explicit and implicit named binder groups are supported.")
        close=")" if text[0]=="(" else "}"
        depth=0
        for i,ch in enumerate(text[1:],1):
            if ch==close and not depth:
                groups.append(text[1:i])
                text=text[i+1:].strip()
                break
            depth+=(ch=="(")-(ch==")")
            if depth<0:
                raise ValueError("Unbalanced binder.")
        else:
            raise ValueError("Unclosed binder.")
    props=set()
    names=set()
    facts=[]

    def parse(s):
        if not re.fullmatch(r"[()¬∧∨↔→A-Za-z\s]+",s):
            raise ValueError("Only simple propositional connectives are supported.")
        for atom in re.findall("[A-Za-z]+",s):
            if atom not in props and atom not in ("True","False"):
                raise ValueError("Cannot interpret this expression in the declared proposition scope.")
        return logic.parse(s)[0]

    for group in groups:
        left,sep,ty=group.partition(":")
        if not sep or not left.strip():
            raise ValueError("Expected a named binder with a type.")
        ty=ty.strip()
        for key in left.split():
            if not re.fullmatch(r"[A-Za-z][\w']*",key) or key in names or key in ("True","False","Prop"):
                raise ValueError("Repeated or unsupported binder.")
            names.add(key)
            if ty=="Prop":
                if len(key)!=1 or key.upper() in {s.upper() for s in props}:
                    raise ValueError("Use single-letter propositions distinct after case conversion.")
                props.add(key)
            else:
                facts.append((key,parse(ty)))
    return facts,parse(card["target"])


def test(card,name,stop):
    facts,target=extract(card)
    if name not in dict(facts):
        raise ValueError("Choose a named premise: "+(", ".join(key for key,_ in facts) or "none supported"))
    def statement(skip):
        tree=target
        for key,fact in reversed(facts):
            if key!=skip:
                tree=("→",fact,tree)
        return logic.render(tree)
    claim=statement(None)
    reduced=statement(name)
    original=logic.prove(claim,stop,policy="structured")
    result=dict(premise=name,full=original,original_file_checked=False)
    msg=f"Reconstructed claim: {claim}\nWithout {name}: {reduced}\n"
    if original["status"]!="checked":
        result["verdict"]="inconclusive"
        return msg+"Could not establish the reconstructed starting claim. "+original["answer"],result
    attempt=logic.prove(reduced,stop,policy="structured")
    result["reduced"]=attempt
    if attempt["status"]=="checked":
        result["verdict"]="dispensable"
        msg+=f"The conclusion still follows without {name}. Lean checked both generated proofs twice."
    elif attempt["status"]=="refuted":
        result["verdict"]="necessary"
        msg+=f"The remaining premises do not suffice. {attempt['answer']} This assignment satisfies the remaining premises and falsifies the conclusion."
    else:
        result["verdict"]="inconclusive"
        msg+="Could not decide whether this premise is needed. "+attempt["answer"]
    return msg,result
