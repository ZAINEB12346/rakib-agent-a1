import copy, os, sys, yaml, pytest
ICI = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(ICI, ".."))
from a1 import juridique as J
from chemins import REFONTE as R
BASE, SRC = J.charger(os.path.join(R, "phase5", "base_juridique_TN.yaml"), os.path.join(R, "..", "etape1", "region_profile_TN.yaml"))
CONTR = yaml.safe_load(open(os.path.join(R, "..", "etape5", "contraintes_TN.yaml"), encoding="utf-8"))

def regle(i): return next(r for r in BASE["regles"] if r["id"] == i)

def test_base_valide():
    assert J.controler(BASE, SRC) == []

def test_statut_hors_liste_refuse():
    b = copy.deepcopy(BASE); b["regles"][0]["statut"] = "VERIFIE_OFFICIEL"
    assert any("statut interdit" in e for e in J.controler(b, SRC))

def test_champ_manquant_refuse():
    b = copy.deepcopy(BASE); b["regles"][0]["citation"] = ""
    assert any("citation" in e for e in J.controler(b, SRC))

def test_source_inconnue_refusee():
    b = copy.deepcopy(BASE); b["regles"][0]["source"] = "src_inventee"
    assert any("source absente" in e for e in J.controler(b, SRC))

def test_pas_de_conforme_sans_preuve():
    b = copy.deepcopy(BASE); r = next(x for x in b["regles"] if x["certitude"] == "FAIBLE"); r["statut"] = "CONFORME"
    assert any("certitude faible" in e for e in J.controler(b, SRC))

def test_autorisations_non_prouvees_restent_a_verifier():
    # aucune autorisation implicite : vidéosurveillance INPDP et importation de drone
    assert regle("DP-08")["statut"] == "A_VERIFIER"
    assert regle("DR-05")["statut"] == "A_VERIFIER"

def test_trente_jours_non_transposes():
    assert regle("DP-06")["statut"] == "NON_APPLICABLE"
    assert regle("DP-06")["nature"] == "RECOMMANDATION_INSTITUTIONNELLE"
    clip = next(c for c in CONTR["conservation"] if c["categorie"] == "clip_floute_et_metadonnees_signalement")
    assert clip["duree_max"]["valeur"] != 30 and clip["nature"] == "CHOIX_A1"

def test_coherence_base_contraintes_retention():
    clip = next(c for c in CONTR["conservation"] if c["categorie"] == "clip_floute_et_metadonnees_signalement")
    assert f'{clip["duree_max"]["valeur"]} jours' in regle("RET-03")["interpretation"]

def test_textes_non_adoptes_non_applicables():
    for i in ("DP-12", "DR-03"):
        assert regle(i)["statut"] == "NON_APPLICABLE"

def test_meme_base_pour_les_deux_regions_tunisiennes():
    assert "Grand Tunis" in BASE["meta"]["portee"] and "Sfax" in BASE["meta"]["portee"]
