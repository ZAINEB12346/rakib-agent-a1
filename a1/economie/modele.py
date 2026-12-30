"""RAKIB - A1 - Moteur économique (phase 6).

Toutes les fonctions sont déterministes. Aucun chiffre de région n'est codé ici :
les montants viennent de parametres_economie.yaml et les bénéfices du modèle d'impact.
Montants en DT constants 2026, hors taxes.
"""
import math

def cout_etp_annuel(p, poste):
    """Coût employeur annuel d'un équivalent temps plein : brut x mois x (1 + charges)."""
    cu = p["couts_unitaires"]
    brut = cu["salaire_brut_mensuel"][poste]["valeur"]
    return brut * cu["mois_payes_par_an"]["valeur"] * (1 + cu["charges_patronales"]["valeur"])

def etp_validation(p, signalements_mois):
    """Validateurs nécessaires (arrondi à la demi-personne supérieure, 0 si aucun signalement)."""
    cu = p["couts_unitaires"]
    heures = signalements_mois * cu["minutes_validation_par_signalement"]["valeur"] / 60
    brut = heures / cu["heures_productives_validateur_mois"]["valeur"]
    return math.ceil(brut * 2) / 2 if brut > 0 else 0.0

def volumes(p, adoption, facteur=1.0):
    """Utilisateurs actifs, signalements reçus et validés par mois, à un niveau de montée en charge."""
    a = p["adoption"][adoption]
    uam = a["uam"] * facteur
    recus = uam * a["signalements_par_uam_mois"]
    return {"uam": uam, "signalements_mois": recus,
            "valides_mois": recus * p["taux_validation_signalements"]["valeur"]}

def investissement(p, niveau):
    """Somme des coûts initiaux d'un niveau, y compris les mois de développement."""
    inv = p["niveaux"][niveau]["investissement"]
    total = 0.0
    for poste, v in inv.items():
        if "mois_dev" in v:
            total += v["mois_dev"] / 12 * cout_etp_annuel(p, "developpeur_confirme")
        else:
            total += v["montant"]
    return total

def recurrent(p, niveau, adoption, facteur=1.0, incitation=None):
    """Coûts récurrents annuels détaillés, dont la part qui varie avec le volume."""
    n = p["niveaux"][niveau]
    r = n["recurrent_annuel"]
    cu = p["couts_unitaires"]
    v = volumes(p, adoption, facteur)
    d = {}
    d["equipe"] = sum(etp * cout_etp_annuel(p, poste) for poste, etp in r.get("equipe_etp", {}).items())
    d["serveurs"] = r["serveurs"]["nb_serveurs"] * cu["serveur_cloud_tunisie_mois"]["valeur"] * 12
    if niveau != "prototype":
        d["validation_humaine"] = etp_validation(p, v["signalements_mois"]) * cout_etp_annuel(p, "validateur")
        d["support"] = math.ceil(v["uam"] / cu["utilisateurs_par_etp_support"]["valeur"] * 2) / 2 * cout_etp_annuel(p, "validateur")
    for poste in ("maintenance_juridique", "audit_securite_annuel", "communication", "mise_a_jour_modeles"):
        if poste in r:
            d[poste] = r[poste]["montant"]
    if incitation == "M1_recompenses":
        inc = p["incitations"]
        par_uam = min(v["valides_mois"] / v["uam"] * inc["recompense_par_signalement_utile_dt"],
                      inc["plafond_recompense_mois_dt"]) if v["uam"] else 0
        d["recompenses"] = par_uam * v["uam"] * 12
    return d

def flux_couts(p, niveau, adoption, horizon=None, incitation=None):
    """Coûts par année (année 1 inclut l'investissement), avec la montée en charge des volumes."""
    n = p["niveaux"][niveau]
    h = horizon or max(1, math.ceil(n["duree_ans"]))
    mc = p["montee_en_charge"]
    flux = []
    for t in range(h):
        f = mc[min(t, len(mc) - 1)]
        c = sum(recurrent(p, niveau, adoption, f, incitation).values())
        if niveau == "prototype":
            c *= n["duree_ans"]
        if t == 0:
            c += investissement(p, niveau)
        flux.append(c)
    return flux

def actualiser(flux, taux):
    """Somme actualisée, flux de l'année t (1..h) divisé par (1+taux)^t."""
    return sum(x / (1 + taux) ** (t + 1) for t, x in enumerate(flux))

def benefices_annuels(impact_zone, scenario, cout_victime, montee, horizon):
    """Coûts de victimes évités par année : victimes évitées en régime x montée x coût par victime.
    Les recettes d'amendes ne sont jamais ajoutées."""
    reg = impact_zone["scenarios"][scenario]["evites_par_an_regime"]
    victimes = reg["tues"] + reg["blesses"]
    return [victimes * montee[min(t, len(montee) - 1)] * cout_victime for t in range(horizon)]

def indicateurs(couts, benefices, taux):
    """VAN socio-économique, ratio bénéfices/coûts et ROI social, sur flux actualisés."""
    vc, vb = actualiser(couts, taux), actualiser(benefices, taux)
    return {"cout_actualise": vc, "benefice_actualise": vb, "van": vb - vc,
            "ratio_bc": vb / vc if vc else None, "roi": (vb - vc) / vc if vc else None}

def seuil_efficacite(couts, base_victimes_an, cout_victime, montee, taux):
    """Part des victimes de la zone que RAKIB doit éviter en régime pour que VAN = 0.
    VAN = f x base x coût x somme_t(montee_t / (1+r)^t) - coûts actualisés = 0."""
    facteur = sum(montee[min(t, len(montee) - 1)] / (1 + taux) ** (t + 1) for t in range(len(couts)))
    return actualiser(couts, taux) / (base_victimes_an * cout_victime * facteur)

def score_incitation(p, modele, poids=None):
    """Moyenne pondérée des notes 1-5 (poids égaux par défaut)."""
    crit = p["incitations"]["criteres"]
    notes = p["incitations"]["modeles"][modele]["notes"]
    manquants = [c for c in crit if c not in notes]
    if manquants:
        raise ValueError(f"{modele} : critères sans note {manquants}")
    w = poids or {c: 1 for c in crit}
    return sum(notes[c] * w[c] for c in crit) / sum(w[c] for c in crit)

def executer(p, impact, cas=None):
    """Calcule tous les résultats à partir des paramètres et du modèle d'impact.
    cas : {nom: (niveau, [zones])} ; par défaut, les cas_etude du fichier de paramètres."""
    taux = p["taux_actualisation"]
    h = p["meta"]["horizon_ans"]
    cv = p["benefices"]["cout_par_victime_dt"]
    mc = p["montee_en_charge"]
    out = {"meta": p["meta"], "niveaux": {}, "socio_economique": {}, "incitations": {}}
    for niveau in p["niveaux"]:
        out["niveaux"][niveau] = {}
        for ad in p["adoption"]:
            hz = h if niveau == "extension" else None
            fl = flux_couts(p, niveau, ad, hz)
            v = volumes(p, ad)
            annee_regime = recurrent(p, niveau, ad, 1.0)
            valides_an = v["valides_mois"] * 12
            out["niveaux"][niveau][ad] = {
                "investissement": investissement(p, niveau), "recurrent_regime": annee_regime,
                "flux": fl, "cout_total": sum(fl), "tco_actualise": actualiser(fl, taux["central"]),
                "cout_par_uam_an": sum(annee_regime.values()) / v["uam"],
                "cout_par_signalement_valide": sum(annee_regime.values()) / valides_an}
        if "temps_etudiant" in p["niveaux"][niveau]:
            te = p["niveaux"][niveau]["temps_etudiant"]
            out["niveaux"][niveau]["temps_etudiant_valorise"] = te["heures"] * te["cout_horaire_ombre"]
    cas = cas or {k: (v["niveau"], v["zones"]) for k, v in p["cas_etude"].items()}
    for nom, (niveau, zones) in cas.items():
        res = {}
        base = sum(impact["zones"][z]["base_reference_par_an"]["tues"] + impact["zones"][z]["base_reference_par_an"]["blesses"] for z in zones)
        for ad in p["adoption"]:
            couts = flux_couts(p, niveau, ad, h)
            res[ad] = {"cout_actualise": actualiser(couts, taux["central"]),
                       "seuil_efficacite": seuil_efficacite(couts, base, cv, mc, taux["central"])}
            for sc in ("prudent", "central", "optimiste"):
                ben = [sum(x) for x in zip(*[benefices_annuels(impact["zones"][z], sc, cv, mc, h) for z in zones])]
                res[ad][sc] = indicateurs(couts, ben, taux["central"])
                evites = sum(impact["zones"][z]["scenarios"][sc]["cumul"][str(h)]["accidents"] for z in zones)
                res[ad][sc]["accidents_evites_5ans"] = evites
                res[ad][sc]["cout_par_accident_evite"] = sum(couts) / evites if evites > 0 else None
        # sensibilité (adoption moyenne, scénario central)
        couts = flux_couts(p, niveau, "moyenne", h)
        sens = {}
        for lib, r in (("taux_bas", taux["bas"]), ("taux_haut", taux["haut"])):
            ben = [sum(x) for x in zip(*[benefices_annuels(impact["zones"][z], "central", cv, mc, h) for z in zones])]
            sens[lib] = indicateurs(couts, ben, r)["van"]
        for lib, k in (("cout_victime_moitie", 0.5), ("cout_victime_x1_5", 1.5)):
            ben = [sum(x) for x in zip(*[benefices_annuels(impact["zones"][z], "central", cv * k, mc, h) for z in zones])]
            sens[lib] = indicateurs(couts, ben, taux["central"])["van"]
        res["sensibilite_van_central_moyenne"] = sens
        res["base_victimes_an"] = base
        out["socio_economique"][nom] = res
    crit = p["incitations"]["criteres"]
    poids_juridique = {c: (2 if c in ("faisabilite_juridique", "protection_donnees") else 1) for c in crit}
    for m in p["incitations"]["modeles"]:
        out["incitations"][m] = {"score_egal": score_incitation(p, m), "score_juridique_double": score_incitation(p, m, poids_juridique)}
    out["incitations"]["cout_recompenses_an_pilote"] = {ad: recurrent(p, "pilote", ad, 1.0, "M1_recompenses")["recompenses"] for ad in p["adoption"]}
    return out
