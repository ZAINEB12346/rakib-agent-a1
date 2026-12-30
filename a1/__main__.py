"""Ligne de commande de l'agent A1.
  python3 -m a1 servir                                     API HTTP (jetons dans A1_JETONS)
  python3 -m a1 tout       --sortie sorties/               toutes les régions
  python3 -m a1 executer   --region grand_tunis            une région
  python3 -m a1 exporter   --sortie export/                fichiers à embarquer dans l'application (JSON et écrans HTML)
  python3 -m a1 publier    --region grand_tunis --transport http|mqtt    envoi vers A7
  python3 -m a1 rejouer    exemples/messages_fictifs.jsonl --region grand_tunis  vérifie des messages enregistrés
  python3 -m a1 comparer   grand_tunis france              ce qui change d'une région à l'autre
  python3 -m a1 rechercher --region grand_tunis "conservation des vidéos"
  python3 -m a1 mock                                       serveur simulé sans dépendance (anciennes routes)
"""
import argparse, json, pathlib, sys
from . import agent, application, comparaison, publication, rapport, recherche, juridique, profils, verification

def _ecrire(res, sortie):
    d = pathlib.Path(sortie) / res["region"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "legal_constraints.json").write_text(json.dumps(res["legal_constraints"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if res.get("extension_provisoire"):
        (d / "extension_provisoire_a1.json").write_text(json.dumps(res["extension_provisoire"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (d / "resultats.json").write_text(json.dumps({k: v for k, v in res.items() if k not in ("legal_constraints", "extension_provisoire")}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (d / "rapport.md").write_text(rapport.markdown(res), encoding="utf-8")
    print(("OK " if res["valide"] else "ERREURS ") + str(d))

def _dump(chemin, obj):
    chemin.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def exporter(cfg, sortie, horodatage=None):
    """Copie hors ligne pour l'application : le consentement doit s'afficher au premier lancement, même sans réseau."""
    for region in cfg["regions"]:
        res = agent.executer(cfg, region, horodatage)
        msgs = publication.messages(res)
        d = pathlib.Path(sortie) / region
        d.mkdir(parents=True, exist_ok=True)
        _dump(d / "legal_constraints.json", msgs[0])
        for langue in msgs[0]["payload"]["consentement"]["texte"]:
            pq = application.paquet(msgs[0], res.get("extension_provisoire"), cfg["_deploiement"], region, langue)
            _dump(d / f"application_{langue}.json", pq)
            (d / f"ecran_{langue}.html").write_text(application.ecran(pq, cfg["_libelles"]), encoding="utf-8")
        print("OK", d)

def rejouer(cfg, region, fichier):
    res = agent.executer(cfg, region)
    prep = application.preparation(res["legal_constraints"], cfg["_deploiement"], region)
    for n, ligne in enumerate(pathlib.Path(fichier).read_text(encoding="utf-8").splitlines(), 1):
        if ligne.strip():
            v = verification.verifier(json.loads(ligne), res["legal_constraints"], res.get("extension_provisoire"), cfg["_contrat"], prep)
            print(f"{n:>3}  {v['decision']:<24} {', '.join(x['code'] for x in v['motifs'] or v['obligations'])}")

def main(argv=None):
    ap = argparse.ArgumentParser(prog="a1", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("commande", choices=["servir", "tout", "executer", "exporter", "publier", "rejouer", "comparer", "rechercher", "mock"])
    ap.add_argument("arguments", nargs="*")
    ap.add_argument("--config", default="config/regions.yaml")
    ap.add_argument("--region")
    ap.add_argument("--sortie", default="sorties")
    ap.add_argument("--hote", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--transport", choices=["http", "mqtt"], default="http")
    ap.add_argument("--sans-authentification", action="store_true", help="démonstration locale uniquement")
    ap.add_argument("--horodatage", help="horodatage fixe pour des sorties identiques octet par octet")
    a = ap.parse_args(argv)
    cfg = agent.charger_config(a.config)
    if a.commande in ("executer", "publier", "rejouer", "rechercher") and a.region not in cfg["regions"]:
        ap.error(f"--region attendu parmi : {', '.join(cfg['regions'])}")
    if len(a.arguments) < {"rejouer": 1, "rechercher": 1, "comparer": 2}.get(a.commande, 0):
        ap.error("argument manquant, voir --help")
    if a.commande in ("executer", "tout"):
        ok = True
        for reg in [a.region] if a.commande == "executer" else cfg["regions"]:
            res = agent.executer(cfg, reg, a.horodatage); _ecrire(res, a.sortie); ok &= res["valide"]
        return 0 if ok else 1
    if a.commande == "exporter":
        exporter(cfg, a.sortie, a.horodatage)
    elif a.commande == "publier":
        try:
            print(publication.depuis_environnement(agent.executer(cfg, a.region), a.transport), "message(s) publié(s)")
        except publication.PublicationImpossible as e:
            print("ÉCHEC :", e, file=sys.stderr); return 1
    elif a.commande == "rejouer":
        rejouer(cfg, a.region, a.arguments[0])
    elif a.commande == "comparer":
        x, y = (agent.executer(cfg, r)["legal_constraints"] for r in a.arguments[:2])
        print(json.dumps(comparaison.comparer(x, y), ensure_ascii=False, indent=1))
    elif a.commande == "rechercher":
        r = cfg["regions"][a.region]
        base = juridique.charger(cfg["_res"](r["base_juridique"]), cfg["_res"](r["profil"]))[0]["regles"] if r.get("base_juridique") else []
        for x in recherche.Index(recherche.documents_depuis(base, profils.charger(cfg["_res"](r["profil"])))).chercher(" ".join(a.arguments)):
            print(f"{x['score']:.3f}  {x['id']:<12} {x['source']:<28} {x['extrait'][:90]}")
    elif a.commande == "servir":
        from .serveur import servir
        try:
            servir(cfg, a.hote, a.port, a.sans_authentification)
        except ValueError as e:
            print("ÉCHEC :", e, file=sys.stderr); return 1
    elif a.commande == "mock":
        from .mock_serveur import servir
        print(f"mock A1 sur le port {a.port}"); servir(cfg, a.hote, a.port)
    return 0

if __name__ == "__main__":
    sys.exit(main())
