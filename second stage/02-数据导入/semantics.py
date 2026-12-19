"""Conservative source semantics. Evidence for an edge stays with that edge."""
import re
import json
from pathlib import Path
from hashlib import sha256

# Publication kind is office-specific. Reissues need not be first grants.
GRANTS = {"US": {"B1", "B2", "P2", "P3", "S1", "E1"}, "EP": {"B1","B2","B3"}}
APPLICATIONS = {"US":{"A1","A2","A9","P1"}, "EP":{"A1","A2","A3","A4"}}

def grant(office, kind):
    if kind in GRANTS.get(office, set()):
        return "Y"
    if kind in APPLICATIONS.get(office, set()):
        return "N"
    return None

def first_grant(key):
    office, _, kind = key
    if grant(office, kind) == "N" or (office,kind) in {("US","E1"),("EP","B2"),("EP","B3")}:
        return "N"
    return grant(office,kind)

REVIEWED = json.loads(Path(__file__).with_name("independent.json").read_text(encoding="utf-8"))
NOUN = r"(?:claims?|Anspruch|Ansprüche[n]?|revendications?)"
REFERENCE = re.compile(rf"\b{NOUN}\s+(\d+)(?:\s*(to|bis|à|or|oder|ou|–|-)\s*(?:{NOUN}\s+)?(\d+))?",re.I)
PREVIOUS = re.compile(r"preceding claims?|vorangehenden Anspr(?:uch|üchen?)|revendications précédentes",re.I)

def classify(key, language, n, text, known, xml_refs):
    """Return evidence-based type and (parent number, evidence kind, excerpt) tuples."""
    if xml_refs:
        if any(not k or k >= n or k not in known for k,_ in xml_refs):
            return "U", []
        return "D", [(k,"claim-ref",raw) for k,raw in xml_refs]
    refs = {}
    earlier = PREVIOUS.search(text)
    if earlier:
        if n<=1 or sum(1 for k in known if 0<k<n)!=n-1:
            return "U", []
        refs.update({k:earlier[0] for k in known if 0<k<n})
    for m in REFERENCE.finditer(text):
        a, op, b = m.groups()
        a, b = int(a), int(b or a)
        if a<1 or b>=n or b<a or a>=n:
            return "U", []
        if op and op.lower() in {"or","oder","ou"}:
            numbers = (a,b)
        else:
            if b-a >= len(known):
                return "U", []
            numbers = range(a,b+1)
        for k in numbers:
            if k not in known:
                return "U", []
            refs[k]=m[0]
    if refs:
        return "D", [(k,"text-"+language,refs[k]) for k in sorted(refs)]
    # No tag alone never proves independence. Only recognise the reviewed texts.
    ident = "-".join((*key,language,str(n)))
    if REVIEWED.get(ident) == sha256(text.encode()).hexdigest():
        return "I", []
    return "U", []
