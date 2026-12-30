"""Tests du moteur économique (phase 6)."""
import copy, json, os, pathlib, sys, yaml, pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from a1.economie import modele as m

from chemins import REFONTE as RAC
P = yaml.safe_load(open(RAC / "phase6/parametres_economie.yaml", encoding="utf-8"))
IMP = json.load(open(RAC / "phase3/resultats_impact.json", encoding="utf-8"))

def test_cout_etp_formule():
    cu = P["couts_unitaires"]
    attendu = cu["salaire_brut_mensuel"]["developpeur_confirme"]["valeur"] * 12 * (1 + cu["charges_patronales"]["valeur"])
    assert m.cout_etp_annuel(P, "developpeur_confirme") == pytest.approx(attendu)

def test_validation_zero_et_arrondi():
    assert m.etp_validation(P, 0) == 0
    assert m.etp_validation(P, 1) == 0.5
    assert m.etp_validation(P, 10000) == pytest.approx(2.0)  # 250 h / 140 h = 1,79 -> 2

def test_actualisation():
    assert m.actualiser([104.0], 0.04) == pytest.approx(100.0)
    assert m.actualiser([1, 1], 0) == 2

def test_seuil_donne_van_nulle():
    couts = m.flux_couts(P, "pilote", "moyenne", 5)
    base, cv, mc = 2500.0, 169908, P["montee_en_charge"]
    f = m.seuil_efficacite(couts, base, cv, mc, 0.04)
    ben = [f * base * mc[t] * cv for t in range(5)]
    assert m.indicateurs(couts, ben, 0.04)["van"] == pytest.approx(0, abs=1e-6)

def test_couts_croissent_avec_adoption():
    c = [sum(m.flux_couts(P, "pilote", a, 5)) for a in ("faible", "moyenne", "forte")]
    assert c[0] < c[1] < c[2]

def test_investissement_seulement_annee_1():
    fl = m.flux_couts(P, "extension", "moyenne", 5)
    assert fl[0] - fl[1] > m.investissement(P, "extension") * 0.5

def test_note_manquante_refusee():
    p = copy.deepcopy(P)
    del p["incitations"]["modeles"]["M3_non_monetaire"]["notes"]["durabilite"]
    with pytest.raises(ValueError):
        m.score_incitation(p, "M3_non_monetaire")

def test_amendes_jamais_comptees():
    assert P["benefices"]["recettes_amendes"]["compte"] is False
    assert "amende" not in pathlib.Path(m.__file__).read_text(encoding="utf-8").split('"""')[-1].lower().replace("recettes d'amendes ne sont jamais ajoutées", "")

def test_reproductible_et_sans_region_en_dur():
    assert json.dumps(m.executer(P, IMP), sort_keys=True) == json.dumps(m.executer(P, IMP), sort_keys=True)
    code = pathlib.Path(m.__file__).read_text(encoding="utf-8")
    assert "Sfax" not in code and "Tunis" not in code

def test_scenario_prudent_van_negative():
    r = m.executer(P, IMP)["socio_economique"]["grand_tunis_5ans"]["moyenne"]
    assert r["prudent"]["van"] < 0 < r["central"]["van"]
