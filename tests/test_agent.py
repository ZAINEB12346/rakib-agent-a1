"""Tests de l'agent complet (phase 8) : profils, contraintes, extension, recherche, risques,
réexécution sur plusieurs régions, données manquantes, mock HTTP."""
import copy, json, os, pathlib, sys, threading, urllib.request, yaml, pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from a1 import agent, contraintes, profils, recherche, risques, juridique, rapport
from a1.mock_serveur import application
from http.server import ThreadingHTTPServer

CFG = agent.charger_config(pathlib.Path(__file__).resolve().parents[1] / "config" / "regions.yaml")
RES = CFG["_res"]
TS = "2026-12-25T12:00:00Z"

@pytest.fixture(scope="module")
def resultats():
    return {r: agent.executer(CFG, r, TS) for r in CFG["regions"]}

def _schema(nom):
    return json.loads(RES(CFG["schemas"][nom]).read_text(encoding="utf-8"))

def test_profils_valides():
    sch = yaml.safe_load(open(RES(CFG["schemas"]["profil"]), encoding="utf-8"))
    for r in ("grand_tunis", "france"):
        assert profils.valider(sch, profils.charger(RES(CFG["regions"][r]["profil"]))) == []

def test_profil_reference_manquante_detectee():
    sch = yaml.safe_load(open(RES(CFG["schemas"]["profil"]), encoding="utf-8"))
    p = profils.charger(RES(CFG["regions"]["grand_tunis"]["profil"]))
    p["sources"] = [s for s in p["sources"] if s["id"] != "src_loi_2004_63"]
    assert any("src_loi_2004_63" in e for e in profils.valider(sch, p))

def test_toutes_les_regions_sans_erreur(resultats):
    for r, res in resultats.items():
        assert res["valide"], (r, {k: v.get("erreurs") for k, v in res["modules"].items()})

def test_message_publie_conforme_au_contrat(resultats):
    from jsonschema import Draft202012Validator
    v = Draft202012Validator(_schema("legal_constraints"))
    for res in resultats.values():
        assert list(v.iter_errors(res["legal_constraints"])) == []
        assert "extension_provisoire_a1" not in res["legal_constraints"]["payload"]

def test_reproductible(resultats):
    again = agent.executer(CFG, "grand_tunis", TS)
    assert json.dumps(again, sort_keys=True, default=str) == json.dumps(resultats["grand_tunis"], sort_keys=True, default=str)

def test_meme_droit_pour_deux_regions_tunisiennes(resultats):
    a = resultats["grand_tunis"]["legal_constraints"]["payload"]
    b = resultats["sfax"]["legal_constraints"]["payload"]
    assert a == b  # même législation nationale : aucune différence réglementaire artificielle
    assert resultats["grand_tunis"]["modules"]["impact"]["base_reference_par_an"] != resultats["sfax"]["modules"]["impact"]["base_reference_par_an"]

def test_donnees_manquantes_signalees_sans_invention(resultats):
    fr = resultats["france"]
    assert "impact" not in fr["modules"] and "economie" not in fr["modules"]
    assert set(fr["non_executes"]) >= {"impact", "economie", "base_juridique"}
    assert "non exécutés" in rapport.markdown(fr)

def _payload_tn():
    c = yaml.safe_load(open(RES(CFG["regions"]["grand_tunis"]["contraintes"]), encoding="utf-8"))
    p = yaml.safe_load(open(RES(CFG["regions"]["grand_tunis"]["profil"]), encoding="utf-8"))
    return c, {s["id"]: s for s in p["sources"]}

def test_autorisation_sans_preuve_refusee():
    c, src = _payload_tn()
    ext = copy.deepcopy(c["extension_provisoire_a1"])
    ext["donnees_drone"]["vol_reel"] = "AUTORISE_AVEC_PREUVE"  # statut A_VERIFIER conservé
    err, _ = contraintes.controler(ext, src)
    assert any("sans preuve suffisante" in e for e in err)

def test_source_inconnue_et_statut_surestime_refuses():
    c, src = _payload_tn()
    regle = copy.deepcopy(c["floutage"])
    regle["fondements"] = [{"source_id": "src_inexistante", "articles": "1"}]
    assert any("source inconnue" in e for e in contraintes.controler({"x": regle}, src)[0])
    regle = copy.deepcopy(c["floutage"]); regle["statut"] = "VERIFIE_OFFICIEL"
    assert any("supérieur" in e for e in contraintes.controler({"x": regle}, src)[0])

def test_extension_hors_schema_refusee():
    from jsonschema import Draft202012Validator
    c, _ = _payload_tn()
    ext = copy.deepcopy(c["extension_provisoire_a1"])
    ext["validation_humaine"]["sanction_automatique"] = "AUTORISEE"
    assert list(Draft202012Validator(_schema("extension_provisoire")).iter_errors(ext))

def test_consommation_restrictive_par_defaut(resultats):
    msg = resultats["grand_tunis"]["legal_constraints"]
    assert contraintes.autorise(msg, ["floutage", "obligatoire"], True)
    assert not contraintes.autorise(msg, ["cle_inexistante"], True)
    ext = resultats["grand_tunis"]["extension_provisoire"]["extension"]
    assert "CONDUCTEUR" not in ext["conditions_captation"]["contextes_autorises"]
    assert ext["comportement_par_defaut"] == "INTERDIT"

def test_recherche_documentaire():
    base, _ = juridique.charger(RES(CFG["regions"]["grand_tunis"]["base_juridique"]), RES(CFG["regions"]["grand_tunis"]["profil"]))
    idx = recherche.Index(recherche.documents_depuis(base["regles"], profils.charger(RES(CFG["regions"]["grand_tunis"]["profil"]))))
    res = idx.chercher("durée de conservation des clips")
    assert res and any(x["id"].startswith("RET") for x in res)
    assert idx.chercher("zzzzqqq") == []

def test_registre_risques_bornes():
    with pytest.raises(ValueError):
        risques.registre([], [{"id": "X", "description": "x", "probabilite": 5, "gravite": 1}])
    assert risques.registre([], [{"id": "X", "description": "x", "probabilite": 3, "gravite": 4}])[0]["niveau"] == "Critique"

def test_region_inconnue():
    with pytest.raises(KeyError):
        agent.executer(CFG, "atlantide", TS)

def test_mock_http():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), application(CFG))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert json.load(urllib.request.urlopen(base + "/health"))["statut"] == "ok"
        msg = json.load(urllib.request.urlopen(base + "/legal_constraints/sfax"))
        assert msg["type"] == "legal_constraints" and msg["source_agent"] == "A1"
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "/legal_constraints/atlantide")
    finally:
        srv.shutdown()

def test_profils_de_zone():
    sch = yaml.safe_load(open(RES(CFG["schemas"]["profil_zone"]), encoding="utf-8"))
    nat = profils.charger(RES(CFG["regions"]["grand_tunis"]["profil"]))
    gt = profils.charger(RES(CFG["regions"]["grand_tunis"]["profil_zone"]))
    sf = profils.charger(RES(CFG["regions"]["sfax"]["profil_zone"]))
    assert profils.valider_zone(sch, gt, nat) == [] and profils.valider_zone(sch, sf, nat) == []
    assert gt["demographie"]["population"]["valeur"] == 2885040 and sf["demographie"]["population"]["valeur"] == 1047468
    # une donnée manquante ne peut pas porter de valeur
    gt2 = copy.deepcopy(gt); gt2["reseau_routier"]["longueur_reseau"]["valeur"] = 1234
    assert profils.valider_zone(sch, gt2, nat)
    # une valeur calculée doit citer sa source
    gt3 = copy.deepcopy(gt); del gt3["accidentologie"]["tues_par_an"]["source"]
    assert profils.valider_zone(sch, gt3, nat)
    # zone rattachée au mauvais pays
    gt4 = copy.deepcopy(gt); gt4["identite"]["code_iso_3166_1"] = "FR"
    assert any("rattachée" in e for e in profils.valider_zone(sch, gt4, nat))

def test_zone_dans_execution(resultats):
    assert resultats["grand_tunis"]["modules"]["profil_zone"]["resume"]["tues_pour_100k"] == 7.2
    assert resultats["sfax"]["modules"]["profil_zone"]["resume"]["tues_pour_100k"] == 10.7
    assert "profil_zone" in resultats["france"]["non_executes"]
