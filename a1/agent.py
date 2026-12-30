"""Orchestrateur de l'agent A1 : exécute tous les modules pour une région décrite dans la configuration.
Chaque module manquant de données est sauté et signalé (« non exécuté »), jamais complété."""
import json, pathlib
import yaml
from . import acceptabilite, profils, contraintes, juridique, risques, recherche
from .impact import modele as impact_modele
from .economie import modele as eco_modele

def _yaml(p):
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f)

def charger_config(chemin):
    chemin = pathlib.Path(chemin).resolve()
    cfg = _yaml(chemin)
    base = chemin.parent
    def res(v):
        return None if v is None else (base / v).resolve()
    cfg["_base"] = base
    cfg["_res"] = res
    for cle, nom in (("_contrat", "contrat"), ("_deploiement", "deploiement"), ("_libelles", "ecran_libelles")):
        cfg[cle] = _yaml(res(cfg["integration"][nom]))
    return cfg

def executer(cfg, region, horodatage=None):
    if region not in cfg["regions"]:
        raise KeyError(f"région inconnue dans la configuration : {region}")
    r, res = cfg["regions"][region], cfg["_res"]
    out = {"region": region, "libelle": r["libelle"], "modules": {}, "non_executes": {}}
    # 1. Profil
    profil = profils.charger(res(r["profil"]))
    err = profils.valider(_yaml(res(cfg["schemas"]["profil"])), profil)
    out["modules"]["profil"] = {"resume": profils.resume(profil), "erreurs": err}
    if r.get("profil_zone"):
        zone = profils.charger(res(r["profil_zone"]))
        out["modules"]["profil_zone"] = {"resume": profils.resume_zone(zone),
                                         "erreurs": profils.valider_zone(_yaml(res(cfg["schemas"]["profil_zone"])), zone, profil)}
    else:
        out["non_executes"]["profil_zone"] = "aucun profil infra-national pour cette région"
    # 2. Base juridique
    if r.get("base_juridique"):
        base, prof_dict = juridique.charger(res(r["base_juridique"]), res(r["profil"]))
        out["modules"]["base_juridique"] = {"resume": juridique.resume(base), "erreurs": juridique.controler(base, prof_dict)}
        docs = recherche.documents_depuis(base["regles"], profil)
    else:
        out["non_executes"]["base_juridique"] = "aucune base de règles à 13 champs pour cette région (seules les contraintes et l'évaluation existent)"
        docs = recherche.documents_depuis([], profil)
    out["modules"]["recherche"] = {"documents_indexes": len(docs)}
    # 3. Contraintes publiées
    schema = json.loads(res(cfg["schemas"]["legal_constraints"]).read_text(encoding="utf-8"))
    ext = json.loads(res(cfg["schemas"]["extension_provisoire"]).read_text(encoding="utf-8"))
    msg, extension, err = contraintes.construire(res(r["contraintes"]), schema, ext, horodatage)
    out["modules"]["contraintes"] = {"resume": contraintes.resume(msg, extension), "erreurs": err}
    out["legal_constraints"] = msg
    out["extension_provisoire"] = extension
    # 4. Registre des risques
    if r.get("evaluation_risques"):
        ev = _yaml(res(r["evaluation_risques"]))["evaluations"]
        reg = risques.registre(ev)
        out["modules"]["risques"] = {"synthese": risques.synthese(reg), "top5": reg[:5]}
    else:
        out["non_executes"]["risques"] = "évaluation absente"
    # 5. Impact puis 6. Économie
    if r.get("accidents") and r.get("zone_impact"):
        p_imp = _yaml(res(cfg["communs"]["parametres_impact"]))
        imp = impact_modele.executer(str(res(r["accidents"])), p_imp, r["zone_impact"], p_imp["cout_par_victime_dt"]["valeur"])
        imp = json.loads(json.dumps(imp))  # clés d'années en texte, comme le fichier publié
        zone = next(iter(r["zone_impact"]))
        z = imp["zones"][zone]
        out["modules"]["impact"] = {"zone": zone, "base_reference_par_an": z["base_reference_par_an"],
            "tues_evites_5ans": {s: z["scenarios"][s]["cumul"]["5"]["tues"] for s in ("prudent", "central", "optimiste")},
            "accidents_evites_5ans": {s: z["scenarios"][s]["cumul"]["5"]["accidents"] for s in ("prudent", "central", "optimiste")},
            "monte_carlo_tues_5ans": z["monte_carlo_5ans"]["tues"], "cout_evite_5ans_dt": z["cout_evite_5ans_dt"]}
        if r.get("niveau_economique"):
            p_eco = _yaml(res(cfg["communs"]["parametres_economie"]))
            eco = eco_modele.executer(p_eco, imp, cas={region: (r["niveau_economique"], [zone])})
            e = eco["socio_economique"][region]["moyenne"]
            out["modules"]["economie"] = {"niveau": r["niveau_economique"], "adoption": "moyenne",
                "cout_actualise": e["cout_actualise"], "seuil_efficacite": e["seuil_efficacite"],
                "van": {s: e[s]["van"] for s in ("prudent", "central", "optimiste")},
                "ratio_bc": {s: e[s]["ratio_bc"] for s in ("prudent", "central", "optimiste")},
                "base_victimes_an": eco["socio_economique"][region]["base_victimes_an"]}
    else:
        out["non_executes"]["impact"] = "aucune table d'accidents au format du moteur (causes x zones x années) pour cette région"
        out["non_executes"]["economie"] = "dépend du module d'impact"
    # 7. Acceptabilité (enquête usagers, résultats agrégés)
    if r.get("enquete"):
        out["modules"]["acceptabilite"] = acceptabilite.charger(res(r["enquete"]["resultats"]), r["enquete"]["portee"])
    else:
        out["non_executes"]["acceptabilite"] = "aucune enquête usagers pour cette région"
    out["valide"] = not any(m.get("erreurs") for m in out["modules"].values())
    return out
