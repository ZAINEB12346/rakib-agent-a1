"""Registre des risques : criticité = probabilité x gravité (1 à 16), mêmes seuils que l'étape 6."""

def niveau(c):
    return "Critique" if c >= 12 else "Élevé" if c >= 8 else "Moyen" if c >= 4 else "Faible"

def registre(evaluations, extra=()):
    """evaluations : entrées d'une évaluation (étape 6) portant un champ risque ; extra : risques {id, description, probabilite, gravite}."""
    lignes = []
    for e in evaluations:
        r = e.get("risque")
        if r:
            lignes.append({"id": e["critere_id"], "description": r["description"], "probabilite": r["probabilite"], "gravite": r["gravite"]})
    lignes += [dict(x) for x in extra]
    for l in lignes:
        if not (1 <= l["probabilite"] <= 4 and 1 <= l["gravite"] <= 4):
            raise ValueError(f"{l['id']} : probabilité et gravité doivent être entre 1 et 4")
        l["criticite"] = l["probabilite"] * l["gravite"]
        l["niveau"] = niveau(l["criticite"])
    return sorted(lignes, key=lambda l: (-l["criticite"], l["id"]))

def synthese(lignes):
    s = {"Critique": 0, "Élevé": 0, "Moyen": 0, "Faible": 0}
    for l in lignes:
        s[l["niveau"]] += 1
    return s
