"""Compare deux messages legal_constraints : montre ce qui change quand on change de région (scénario de démonstration, point 6)."""
IGNORES = {"sources", "texte", "note", "avertissement", "fondements"}
CLES = ("categorie", "code", "donnee", "exigence", "formalite", "id", "service")

def _plat(o, chemin=""):
    if isinstance(o, dict):
        for k, v in o.items():
            if k not in IGNORES:
                yield from _plat(v, f"{chemin}.{k}".strip("."))
    elif isinstance(o, list) and o and all(isinstance(x, dict) for x in o):
        for i, x in enumerate(o):
            nom = next((x[c] for c in CLES if c in x), i)
            yield from _plat(x, f"{chemin}[{nom}]")
    else:
        yield chemin, o

def comparer(a, b):
    pa, pb = dict(_plat(a["payload"])), dict(_plat(b["payload"]))
    return {"identiques": sum(1 for k in pa if k in pb and pa[k] == pb[k]),
            "modifies": [{"champ": k, "a": pa[k], "b": pb[k]} for k in sorted(pa.keys() & pb.keys()) if pa[k] != pb[k]],
            "seulement_a": sorted(pa.keys() - pb.keys()), "seulement_b": sorted(pb.keys() - pa.keys())}
