"""Base de connaissances juridiques A1 : chargement et contrôles déterministes."""
import yaml
CHAMPS = ("id", "texte", "article", "date_publication", "version", "source", "citation", "interpretation",
          "fonctionnalites", "certitude", "autorite", "action", "verifie_le")
STATUTS = {"CONFORME", "CONFORME_SOUS_CONDITIONS", "NON_CONFORME", "NON_APPLICABLE", "A_VERIFIER"}
NATURES = {"OBLIGATION_LEGALE", "RECOMMANDATION_INSTITUTIONNELLE", "PROTECTION_CONCEPTION"}
CERTITUDES = {"ELEVEE", "MOYENNE", "FAIBLE"}

def charger(base_path, profil_path):
    base = yaml.safe_load(open(base_path, encoding="utf-8"))
    profil = yaml.safe_load(open(profil_path, encoding="utf-8"))
    return base, {s["id"]: s for s in profil["sources"]}

def controler(base, sources):
    """Liste d'erreurs (vide = base valide)."""
    err, vus = [], set()
    for r in base["regles"]:
        rid = r.get("id", "?")
        for c in CHAMPS:
            if r.get(c) in (None, "", []):
                err.append(f"{rid}: champ manquant {c}")
        if rid in vus: err.append(f"{rid}: identifiant en double")
        vus.add(rid)
        if r.get("statut") not in STATUTS: err.append(f"{rid}: statut interdit {r.get('statut')}")
        if r.get("nature") not in NATURES: err.append(f"{rid}: nature inconnue")
        if r.get("certitude") not in CERTITUDES: err.append(f"{rid}: certitude inconnue")
        src = sources.get(r.get("source"))
        if src is None:
            err.append(f"{rid}: source absente du profil")
            continue
        # Une règle ne peut pas être confirmée si sa source n'est pas vérifiée.
        if src["statut"] == "A_VERIFIER" and r["statut"] != "A_VERIFIER":
            err.append(f"{rid}: source non vérifiée mais statut {r['statut']}")
        # Une certitude FAIBLE n'autorise pas CONFORME.
        if r["certitude"] == "FAIBLE" and r["statut"] == "CONFORME":
            err.append(f"{rid}: CONFORME avec certitude faible")
        # Une recommandation institutionnelle n'est jamais présentée comme obligation.
        if r["nature"] == "RECOMMANDATION_INSTITUTIONNELLE" and "OBLIG" in r["interpretation"].upper() and "PAS" not in r["interpretation"].upper():
            err.append(f"{rid}: recommandation présentée comme obligation")
    return err

def resume(base):
    from collections import Counter
    return dict(Counter(r["statut"] for r in base["regles"])), dict(Counter(r["nature"] for r in base["regles"]))
