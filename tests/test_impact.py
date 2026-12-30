import copy, os, sys, yaml, pytest
ICI = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(ICI, ".."))
from a1.impact import modele as M

from chemins import REFONTE as RACINE
TABLE = os.path.join(RACINE, "donnees", "onsr_2014_2025.csv")
PARAMS = yaml.safe_load(open(os.path.join(RACINE, "phase3", "parametres_impact.yaml"), encoding="utf-8"))
ZONES = yaml.safe_load(open(os.path.join(RACINE, "phase3", "zones.yaml"), encoding="utf-8"))["zones"]

@pytest.fixture(scope="module")
def R():
    return M.charger_table(TABLE)

def test_agregation_sans_double_comptage():
    assert M.agreger([0.1, 0.2]) == pytest.approx(1 - 0.9 * 0.8)
    assert M.agreger([0.1, 0.2]) < 0.3
    assert M.agreger([]) == 0

def test_agregation_refuse_fraction_impossible():
    with pytest.raises(ValueError):
        M.agreger([1.2])

def test_maillon_nul_coupe_la_chaine():
    assert M.reduction_mecanisme({"a": 0.5, "b": 0.0, "c": 0.9}) == 0

def test_base_reference_connue(R):
    b = M.base_reference(R, ["Tunis", "Ariana", "Ben Arous", "Manouba"], [2022, 2023, 2024])
    assert b["tues"] == pytest.approx((175 + 205 + 241) / 3)

def test_zone_inconnue_refusee(R):
    with pytest.raises(ValueError):
        M.base_reference(R, ["Atlantide"], [2024])

def test_cause_inconnue_refusee(R):
    with pytest.raises(ValueError):
        M.parts_causes(R, ["Cause inventée"], [2024])

def test_parts_toutes_valent_un(R):
    assert M.parts_causes(R, "TOUTES", [2024]) == {"accidents": 1.0, "tues": 1.0, "blesses": 1.0}

def test_scenarios_ordonnes_et_reproductibles():
    r1 = M.executer(TABLE, PARAMS, ZONES, 1)
    r2 = M.executer(TABLE, PARAMS, ZONES, 1)
    assert r1 == r2  # graine fixe : reproductible
    for z in r1["zones"].values():
        p, c, o = (z["scenarios"][s]["cumul"][5]["tues"] for s in ("prudent", "central", "optimiste"))
        assert p <= c <= o

def test_cumul_croissant_avec_horizon():
    z = M.executer(TABLE, PARAMS, ZONES)["zones"]["Grand Tunis"]["scenarios"]["central"]["cumul"]
    assert z[1]["accidents"] < z[3]["accidents"] < z[5]["accidents"]

def test_sans_partenaire_ni_vol_effet_quasi_nul():
    p = copy.deepcopy(PARAMS)
    for m in p["mecanismes"].values():
        for k in ("p_action", "p_partenaire", "couverture"):
            if k in m["parametres"] and k != "couverture" or (k == "couverture" and "rappel_detection" in m["parametres"]):
                for s in ("prudent", "central", "optimiste"):
                    m["parametres"][k][s] = 0.0
    z = M.executer(TABLE, p, ZONES)["zones"]["Grand Tunis"]["scenarios"]["central"]
    assert z["fractions_par_mecanisme"]["M1"]["tues"] == 0
    assert z["fractions_par_mecanisme"]["M2"]["tues"] == 0
    assert z["fractions_par_mecanisme"]["M4"]["tues"] == 0

def test_meme_moteur_deux_regions():
    r = M.executer(TABLE, PARAMS, ZONES)
    gt, sf = r["zones"]["Grand Tunis"], r["zones"]["Sfax"]
    # même fraction (mêmes paramètres, mêmes parts nationales), volumes différents
    assert gt["scenarios"]["central"]["fraction_totale"] == sf["scenarios"]["central"]["fraction_totale"]
    assert gt["base_reference_par_an"]["accidents"] != sf["base_reference_par_an"]["accidents"]

def test_part_sur_horizon_distincte_du_regime():
    z = M.executer(TABLE, PARAMS, ZONES)["zones"]["Grand Tunis"]["scenarios"]["optimiste"]
    # 5 ans avec montée en charge 0,3+0,6+1+1+1 = 3,9 ans pleins
    assert z["part_evitee_sur_horizon"][5]["accidents"] == pytest.approx(z["fraction_totale"]["accidents"] * 3.9 / 5)
