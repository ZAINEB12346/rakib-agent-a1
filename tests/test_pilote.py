"""Tests des calculs de puissance du pilote (phase 7)."""
import os, sys, pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from a1 import pilote as P

def test_plus_de_donnees_effet_plus_petit():
    a = P.effet_minimal_did(100, 100, 100, 100)
    b = P.effet_minimal_did(1000, 1000, 1000, 1000)
    assert 0 < b < a < 1

def test_valeur_connue():
    # sd = sqrt(4/400) = 0,1 ; z = 1,96 + 0,8416 = 2,8016 ; 1 - exp(-0,28016) = 0,2443
    assert P.effet_minimal_did(400, 400, 400, 400) == pytest.approx(0.2443, abs=1e-3)

def test_surdispersion_augmente_effet():
    assert P.effet_minimal_did(400, 400, 400, 400, phi=2) > P.effet_minimal_did(400, 400, 400, 400)

def test_compte_nul_refuse():
    with pytest.raises(ValueError):
        P.effet_minimal_did(0, 1, 1, 1)

def test_points_par_bras_monotone():
    assert P.points_par_bras(3, 0.5, 8) < P.points_par_bras(3, 0.3, 8) < P.points_par_bras(3, 0.2, 8)
    with pytest.raises(ValueError):
        P.points_par_bras(3, 1.2, 8)
