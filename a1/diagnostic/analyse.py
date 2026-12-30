"""Indicateurs du diagnostic A1 (déterministes, sans LLM).

Entrées : table longue ONSR (onsr.py) + population par gouvernorat (CSV).
Sortie : dictionnaire JSON d'indicateurs. Les zones (ex. Grand Tunis) viennent
du profil région, rien n'est codé en dur ici.
"""
import csv, json, sys

def charger(table_csv, pop_csv):
    R = list(csv.DictReader(open(table_csv, encoding="utf-8")))
    for r in R:
        for k in ("annee", "accidents", "tues", "blesses"):
            r[k] = int(r[k])
    P = {r["gouvernorat"]: int(r["population_2024"]) for r in csv.DictReader(open(pop_csv, encoding="utf-8"))}
    return R, P

def _somme(R, annee, dim, libelles=None):
    a = t = b = 0
    for r in R:
        if r["annee"] == annee and r["dimension"] == dim and (libelles is None or r["libelle_fr"] in libelles):
            a += r["accidents"]; t += r["tues"]; b += r["blesses"]
    return {"accidents": a, "tues": t, "blesses": b}

def tcam(v0, v1, n):
    return (v1 / v0) ** (1 / n) - 1

def indicateurs(R, P, zones, annees_ref=(2022, 2023, 2024), causes_cibles=()):
    ans = sorted({r["annee"] for r in R})
    out = {"annuel": {}, "zones": {}, "causes_cibles": {}}
    for y in ans:
        s = _somme(R, y, "gouvernorat")
        s["letalite_pour_100_acc"] = round(100 * s["tues"] / s["accidents"], 1)
        out["annuel"][y] = s
    y0, y1 = 2014, 2024
    out["evolution_2014_2024"] = {k: round(100 * (out["annuel"][y1][k] / out["annuel"][y0][k] - 1), 1) for k in ("accidents", "tues", "blesses")}
    out["tcam_tues_2014_2024"] = round(100 * tcam(out["annuel"][y0]["tues"], out["annuel"][y1]["tues"], y1 - y0), 2)
    for nom, gouvs in zones.items():
        pop = sum(P[g] for g in gouvs)
        m = {k: sum(_somme(R, y, "gouvernorat", gouvs)[k] for y in annees_ref) / len(annees_ref) for k in ("accidents", "tues", "blesses")}
        out["zones"][nom] = {"population_2024": pop, "moyenne_annuelle": {k: round(v, 1) for k, v in m.items()},
                             "tues_pour_100k": round(1e5 * m["tues"] / pop, 1),
                             "accidents_pour_100k": round(1e5 * m["accidents"] / pop, 1),
                             "letalite_pour_100_acc": round(100 * m["tues"] / m["accidents"], 1),
                             "serie_tues": {y: _somme(R, y, "gouvernorat", gouvs)["tues"] for y in ans}}
    tot = {k: sum(out["annuel"][y][k] for y in annees_ref) for k in ("accidents", "tues")}
    for c in causes_cibles:
        s = {k: sum(_somme(R, y, "cause", [c])[k] for y in annees_ref) for k in ("accidents", "tues")}
        out["causes_cibles"][c] = {"accidents": s["accidents"], "tues": s["tues"],
                                   "part_accidents_pct": round(100 * s["accidents"] / tot["accidents"], 2),
                                   "part_tues_pct": round(100 * s["tues"] / tot["tues"], 2)}
    return out

if __name__ == "__main__":
    table, pop, sortie = sys.argv[1:4]
    R, P = charger(table, pop)
    zones = {"Grand Tunis": ["Tunis", "Ariana", "Ben Arous", "Manouba"], "Sfax": ["Sfax"], "Tunisie": list(P)}
    cibles = ["Franchissement du feu rouge", "Non-respect de la priorité", "Traversée de la chaussée (piéton)", "Non-respect du stop", "Circulation en sens interdit"]
    res = indicateurs(R, P, zones, causes_cibles=cibles)
    json.dump(res, open(sortie, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({k: res[k] for k in ("evolution_2014_2024", "tcam_tues_2014_2024", "causes_cibles")}, ensure_ascii=False, indent=1))
    for z, v in res["zones"].items(): print(z, v["population_2024"], v["tues_pour_100k"], v["accidents_pour_100k"], v["letalite_pour_100_acc"])
