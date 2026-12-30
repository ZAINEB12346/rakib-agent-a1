"""Volet acceptabilité : reprend les résultats agrégés de l'enquête usagers (jamais les réponses individuelles).
Aucun paramètre du modèle d'impact n'est modifié : une intention déclarée n'est pas une mesure."""
import json

def charger(chemin, portee):
    r = json.loads(open(chemin, encoding="utf-8").read())
    n = r["meta"]["reponses_eligibles"]
    params = {k: {c: v[c] for c in ("k", "n", "part", "ic95", "moyenne") if c in v} for k, v in r["parametres"].items()}
    erreurs = [f"acceptabilité {k} : base {v['n']} supérieure aux {n} réponses éligibles" for k, v in params.items() if v["n"] > n]
    return {"n": n, "portee": portee, "avertissement": r["meta"]["avertissement"], "repartition": r["segments"],
            "parametres": params, "erreurs": erreurs}
