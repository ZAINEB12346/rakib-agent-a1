"""Moteur d'étude d'impact A1 (déterministe, sans LLM).

Principe (justification mathématique) :
1. Base de référence B (accidents, tués, blessés par an) = moyenne ONSR des années
   de référence pour la zone : scénario « sans RAKIB » (pas de tendance, voir phase 1).
2. Pour un mécanisme m, la part de la base exposée est s_m,k = part nationale des
   causes ciblées dans l'indicateur k (accidents, tués ou blessés) ; 1 si TOUTES.
   Hypothèse : la répartition nationale des causes s'applique à la zone (ONSR ne
   publie pas les causes par gouvernorat).
3. La chaîne causale est un produit de probabilités/effets : r_m = Π paramètres.
   Un maillon nul annule l'effet (une étape manquante coupe la chaîne).
4. Réduction relative de l'indicateur k : f_m,k = s_m,k * r_m.
5. Agrégation sans double comptage : un accident évité par un mécanisme ne peut
   pas l'être une seconde fois. Sous hypothèse d'indépendance des mécanismes,
   F_k = 1 - Π_m (1 - f_m,k) ≤ Σ_m f_m,k.
6. Évités l'année t = B_k * F_k * montée_en_charge(t) ; cumul sur 1, 3, 5 ans.
Toute sortie est une PROJECTION tant qu'un pilote contrôlé n'a rien mesuré.
"""
import csv, math, random

INDICATEURS = ("accidents", "tues", "blesses")
SCENARIOS = ("prudent", "central", "optimiste")

def charger_table(chemin):
    R = list(csv.DictReader(open(chemin, encoding="utf-8")))
    for r in R:
        for k in ("annee",) + INDICATEURS:
            r[k] = int(r[k])
    return R

def base_reference(R, gouvernorats, annees):
    """Moyenne annuelle par indicateur sur les gouvernorats et années donnés."""
    if not gouvernorats:
        raise ValueError("zone vide")
    tot = {k: 0 for k in INDICATEURS}
    vus = set()
    for r in R:
        if r["dimension"] == "gouvernorat" and r["annee"] in annees and r["libelle_fr"] in gouvernorats:
            vus.add(r["libelle_fr"])
            for k in INDICATEURS:
                tot[k] += r[k]
    manquants = set(gouvernorats) - vus
    if manquants:
        raise ValueError(f"gouvernorats absents de la table : {sorted(manquants)}")
    return {k: tot[k] / len(annees) for k in INDICATEURS}

def parts_causes(R, causes, annees):
    """Part nationale des causes ciblées pour chaque indicateur (1.0 si TOUTES)."""
    if causes == "TOUTES":
        return {k: 1.0 for k in INDICATEURS}
    num = {k: 0 for k in INDICATEURS}; den = {k: 0 for k in INDICATEURS}
    connues = {r["libelle_fr"] for r in R if r["dimension"] == "cause"}
    inconnues = set(causes) - connues
    if inconnues:
        raise ValueError(f"causes inconnues : {sorted(inconnues)}")
    for r in R:
        if r["dimension"] == "cause" and r["annee"] in annees:
            for k in INDICATEURS:
                den[k] += r[k]
                if r["libelle_fr"] in causes:
                    num[k] += r[k]
    return {k: num[k] / den[k] for k in INDICATEURS}

def reduction_mecanisme(valeurs):
    """r_m = produit des maillons de la chaîne causale."""
    return math.prod(valeurs.values())

def agreger(fractions):
    """F = 1 - Π(1 - f) : agrégation sans double comptage (indépendance)."""
    p = 1.0
    for f in fractions:
        if not -1.0 < f < 1.0:
            raise ValueError("fraction hors de ]-1, 1[")
        p *= (1 - f)
    return 1 - p

def montee(params, annee):
    m = params["montee_en_charge"]
    return m["annee_1"] if annee == 1 else m["annee_2"] if annee == 2 else m["annee_3_et_plus"]

def valeurs_scenario(params, scenario):
    return {mid: {p: v[scenario] for p, v in m["parametres"].items()} for mid, m in params["mecanismes"].items()}

def calculer(base, parts, params, valeurs, horizons=(1, 3, 5)):
    """Résultat détaillé pour un jeu de valeurs (un scénario ou un tirage)."""
    f = {mid: {k: parts[mid][k] * reduction_mecanisme(valeurs[mid]) for k in INDICATEURS} for mid in valeurs}
    F = {k: agreger([f[mid][k] for mid in f]) for k in INDICATEURS}
    an = {k: base[k] * F[k] for k in INDICATEURS}
    cumul = {h: {k: sum(an[k] * montee(params, t) for t in range(1, h + 1)) for k in INDICATEURS} for h in horizons}
    part_cumul = {h: {k: (cumul[h][k] / (base[k] * h) if base[k] else 0.0) for k in INDICATEURS} for h in horizons}
    return {"fractions_par_mecanisme": f, "fraction_totale": F, "evites_par_an_regime": an, "cumul": cumul,
            "part_evitee_sur_horizon": part_cumul,  # cumul / base attendue sur l'horizon (montée en charge incluse)
            "somme_naive_fractions": {k: sum(f[mid][k] for mid in f) for k in INDICATEURS}}

def tirage_triangulaire(rng, v):
    a, c, b = v["prudent"], v["central"], v["optimiste"]
    return a if a == b else rng.triangular(a, b, c)

def monte_carlo(base, parts, params, n=None, graine=None, horizon=5):
    rng = random.Random(graine if graine is not None else params["meta"]["graine_monte_carlo"])
    n = n or params["meta"]["tirages"]
    res = {k: [] for k in INDICATEURS}
    for _ in range(n):
        val = {mid: {p: tirage_triangulaire(rng, v) for p, v in m["parametres"].items()} for mid, m in params["mecanismes"].items()}
        c = calculer(base, parts, params, val, horizons=(horizon,))["cumul"][horizon]
        for k in INDICATEURS:
            res[k].append(c[k])
    def q(x, p):
        x = sorted(x); i = (len(x) - 1) * p; lo = math.floor(i); hi = math.ceil(i)
        return x[lo] + (x[hi] - x[lo]) * (i - lo)
    return {k: {"p05": q(v, .05), "p50": q(v, .5), "p95": q(v, .95), "moyenne": sum(v) / len(v),
                "part_nulle_ou_negative": sum(1 for x in v if x <= 0) / len(v)} for k, v in res.items()}

def sensibilite(base, parts, params, indicateur="tues", horizon=5):
    """Un paramètre à la fois de prudent à optimiste, les autres au central."""
    centre = valeurs_scenario(params, "central")
    ref = calculer(base, parts, params, centre, (horizon,))["cumul"][horizon][indicateur]
    out = []
    for mid, m in params["mecanismes"].items():
        for p, v in m["parametres"].items():
            vals = []
            for s in ("prudent", "optimiste"):
                x = {a: dict(b) for a, b in centre.items()}; x[mid][p] = v[s]
                vals.append(calculer(base, parts, params, x, (horizon,))["cumul"][horizon][indicateur])
            out.append({"mecanisme": mid, "parametre": p, "bas": vals[0], "haut": vals[1], "ecart": vals[1] - vals[0], "reference": ref})
    return sorted(out, key=lambda d: -abs(d["ecart"]))

def executer(table_csv, params, zones, cout_victime=None):
    R = charger_table(table_csv)
    annees = params["meta"]["annees_reference"]
    parts = {mid: parts_causes(R, m["causes_cibles"], annees) for mid, m in params["mecanismes"].items()}
    out = {"parts_causes": parts, "zones": {}}
    for nom, gouvs in zones.items():
        base = base_reference(R, gouvs, annees)
        z = {"base_reference_par_an": base, "scenarios": {"reference": {"evites": 0}}}
        for s in SCENARIOS:
            z["scenarios"][s] = calculer(base, parts, params, valeurs_scenario(params, s))
        z["monte_carlo_5ans"] = monte_carlo(base, parts, params)
        z["sensibilite_tues_5ans"] = sensibilite(base, parts, params)
        z["variante_oms_tues_5ans"] = {s: z["scenarios"][s]["cumul"][5]["tues"] * params["ratio_oms_onsr_deces"]["valeur"] for s in SCENARIOS}
        if cout_victime:
            z["cout_evite_5ans_dt"] = {s: (z["scenarios"][s]["cumul"][5]["tues"] + z["scenarios"][s]["cumul"][5]["blesses"]) * cout_victime for s in SCENARIOS}
        out["zones"][nom] = z
    return out
