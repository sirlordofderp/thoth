"""Exact univariate polynomials over Q. No Python or user code evaluation."""
from fractions import Fraction as Q
import re


class Limit(ValueError):
    pass


def poly(coeffs):
    terms = list(coeffs)
    while len(terms)>1 and not terms[-1]:
        terms.pop()
    if len(terms)>17 or any(max(v.numerator.bit_length(),v.denominator.bit_length())>1024
                            for v in terms):
        raise Limit("Degree exceeds 16 or coefficients exceed 1024 bits.")
    return tuple(terms)


def add(a,b):
    return poly((a[i] if i<len(a) else 0)+(b[i] if i<len(b) else 0)
                for i in range(max(len(a),len(b))))


def scale(a,s):
    return poly(x*s for x in a)


def mul(a,b):
    vals = [Q(0)]*(len(a)+len(b)-1)
    for i,x in enumerate(a):
        for j,y in enumerate(b):
            vals[i+j] += x*y
    return poly(vals)


def display(a):
    pieces = []
    for i in reversed(range(len(a))):
        c = a[i]
        if not c:
            continue
        sign = (" - " if c<0 else " + ") if pieces else ("-" if c<0 else "")
        x = ("x" if i==1 else f"x^{i}") if i else ""
        coeff = "" if i and abs(c)==1 else str(abs(c))
        pieces.append(sign+coeff+("*" if coeff and x else "")+x)
    return "".join(pieces) or "0"


def parse(text):
    text = text.replace("×","*").replace("÷","/").replace("−","-")
    if re.search(r"[/]\s*\d+(?:\.\d+)?\s*x",text):
        raise ValueError("Group the denominator with parentheses or use * explicitly.")
    text = re.sub(r"(?<=\d)x","*x",text)
    tokens = re.findall(r"[0-9]+(?:\.[0-9]+)?|[^\s]",text)
    if len(tokens)>90 or any(len(t)>30 for t in tokens):
        raise Limit("Use at most 90 tokens and 30 characters per literal.")
    stream = iter(tokens)
    token = next(stream,None)

    def take():
        nonlocal token
        current = token
        token = next(stream,None)
        return current

    def expr(level):
        head = take()
        if head == "(":
            a = expr(1)
            if take() != ")":
                raise ValueError("Missing closing parenthesis.")
        elif head in ("-","+"):
            a = scale(expr(3),-1 if head=="-" else 1)
        elif head=="x":
            a = (Q(0),Q(1))
        elif head and head[0].isdigit():
            a = (Q(head),)
        else:
            raise ValueError("Use numbers, x, parentheses and + - * / ^.")
        prec = {"+":1,"-":1,"*":2,"/":2,"^":4}
        while prec.get(token,0)>=level:
            op = take()
            b = expr(prec[op]+(op!="^"))
            if op=="+":
                a = add(a,b)
            elif op=="-":
                a = add(a,scale(b,-1))
            elif op=="*":
                a = mul(a,b)
            elif op=="/":
                if len(b)>1:
                    raise Limit("Variable denominators need a domain check.")
                a = scale(a,1/b[0])
            else:
                if len(b)>1 or b[0].denominator!=1 or abs(b[0])>32:
                    raise Limit("Use an integer exponent between -32 and 32.")
                k = int(b[0])
                if k==0 and a==(0,):
                    raise Limit("Specify a convention for 0^0.")
                if k<0:
                    if len(a)>1:
                        raise Limit("Negative powers of x need a domain check.")
                    a = poly([a[0]**k])
                else:
                    base,a = a,(Q(1),)
                    for _ in range(k):
                        a = mul(a,base)
        return a

    value = expr(1)
    if token is not None:
        raise ValueError("Unexpected input. Use explicit * for multiplication.")
    return value


def at(a,x):
    value = Q(0)
    for coeff in reversed(a):
        value = value*x+coeff
    return value


def answer(q):
    match = re.fullmatch(r"(calculate|evaluate|what is|simplify|expand|solve|differentiate|compare) (.+)",q)
    if not match:
        return None
    task,text = match.groups()
    result = dict(origin="exact polynomial arithmetic", domain="rational numbers", expression=text)
    try:
        if task=="solve":
            if text.count("=")!=1:
                raise ValueError("Give a single equation in x.")
            lhs,rhs = map(parse,text.split("="))
            diff = add(lhs,scale(rhs,-1))
            if len(diff)>2:
                raise Limit("I can normalize polynomials, but solve only linear equations here.")
            if len(diff)==1:
                value = "none" if diff[0] else "all"
                line = "No rational solution." if diff[0] else "Every rational x works."
                why = f"Subtracting the right side leaves {diff[0]} = 0."
            else:
                x = -diff[0]/diff[1]
                y = at(lhs,x)
                if y!=at(rhs,x):
                    raise RuntimeError("Substitution check failed.")
                value = str(x)
                line = "x = " + value
                why = f"Collect terms: {display(diff)} = 0. Divide {-diff[0]} by {diff[1]}. Both sides evaluate to {y}."
            return dict(result,status="solved",value=value,answer=line+"\n"+why,explanation=why)
        if task=="compare":
            sides = text.split(" with ")
            if len(sides)!=2:
                raise ValueError("Use compare A with B.")
            a,b = map(parse,sides)
            if len(a)!=1 or len(b)!=1:
                raise Limit("Specify numeric quantities.")
            value = "<" if a[0]<b[0] else ">" if a[0]>b[0] else "="
            return dict(result,status="computed",value=value,answer=f"{a[0]} {value} {b[0]}")
        if m := re.fullmatch(r"(-?\d+(?:\.\d+)?)% of (-?\d+(?:\.\d+)?)",text):
            text = f"({m[1]}/100)*({m[2]})"
        a = parse(text)
        if task=="differentiate":
            a = poly([i*c for i,c in enumerate(a) if i] or [Q(0)])
        value = display(a)
        return dict(result,status="computed",value=value,answer=value,
                    explanation=f"{task.capitalize()} {text} over the rationals. Result: {value}.")
    except ZeroDivisionError:
        return dict(result,status="undefined",answer="Division by zero is undefined.")
    except Limit as exc:
        return dict(result,status="unresolved",answer=str(exc))
    except ValueError as exc:
        return dict(result,status="clarify",answer=str(exc))
