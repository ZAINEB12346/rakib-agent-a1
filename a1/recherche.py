"""Moteur de recherche documentaire (équivalent RAG sans LLM) : TF-IDF déterministe sur la base
juridique et le registre des sources. Chaque résultat renvoie son identifiant et sa source vérifiable."""
import math, re, unicodedata
from collections import Counter

MOTS_VIDES = set("le la les de des du un une et ou a au aux en pour par sur dans est sont pas ne que qui ce cette ces son sa ses d l".split())

def _norm(t):
    t = unicodedata.normalize("NFKD", str(t).lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return [m for m in re.findall(r"[a-z0-9]+", t) if m not in MOTS_VIDES and len(m) > 1]

class Index:
    def __init__(self, documents):
        """documents : liste de dict {id, texte, source, url?}."""
        self.docs = documents
        self.tf = [Counter(_norm(d["texte"])) for d in documents]
        n = len(documents)
        df = Counter(m for tf in self.tf for m in tf)
        self.idf = {m: math.log((n + 1) / (k + 1)) + 1 for m, k in df.items()}

    def chercher(self, requete, k=5):
        q = _norm(requete)
        scores = []
        for d, tf in zip(self.docs, self.tf):
            s = sum(tf[m] * self.idf.get(m, 0) for m in q) / math.sqrt(sum(tf.values()) or 1)
            if s > 0:
                scores.append((round(s, 6), d["id"], d))
        scores.sort(key=lambda x: (-x[0], x[1]))
        return [{"id": i, "score": s, "source": d["source"], "url": d.get("url", ""), "extrait": d["texte"][:200]} for s, i, d in scores[:k]]

def documents_depuis(base_regles, profil):
    """Construit les documents à partir de la base juridique (phase 5) et des sources du profil."""
    src = {s["id"]: s for s in profil.get("sources", [])}
    docs = []
    for r in base_regles:
        s = src.get(r["source"], {})
        txt = " ".join(str(r.get(k, "")) for k in ("texte", "article", "citation", "interpretation", "action")) + " " + " ".join(r.get("fonctionnalites", []))
        docs.append({"id": r["id"], "texte": txt, "source": r["source"], "url": s.get("url", ""), "statut": r["statut"]})
    for s in profil.get("sources", []):
        docs.append({"id": s["id"], "texte": f"{s.get('titre', '')} {s.get('type', '')}", "source": s["id"], "url": s.get("url", "")})
    return docs
