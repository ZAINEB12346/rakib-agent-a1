"""RAKIB - A1 - Calculs de puissance pour le protocole de pilote (phase 7).

Fonctions déterministes, sans donnée de région. Approximation normale du log du rapport de taux
de Poisson, avec un facteur de surdispersion phi (phi = 1 : Poisson pur).
"""
import math
from statistics import NormalDist

def _z(alpha=0.05, puissance=0.8):
    n = NormalDist()
    return n.inv_cdf(1 - alpha / 2) + n.inv_cdf(puissance)

def effet_minimal_did(y_t0, y_t1, y_c0, y_c1, alpha=0.05, puissance=0.8, phi=1.0):
    """Baisse relative minimale détectable par différence de différences sur des comptes.
    Var(log RR_did) ~ phi x (1/y_t0 + 1/y_t1 + 1/y_c0 + 1/y_c1). Renvoie 1 - exp(-z x sd)."""
    if min(y_t0, y_t1, y_c0, y_c1) <= 0:
        raise ValueError("les quatre comptes attendus doivent être positifs")
    sd = math.sqrt(phi * (1 / y_t0 + 1 / y_t1 + 1 / y_c0 + 1 / y_c1))
    return 1 - math.exp(-_z(alpha, puissance) * sd)

def effet_minimal_zone(accidents_an, part_traitee, part_ciblee, mois_avant, mois_apres, **kw):
    """Effet minimal détectable quand une part de la zone est traitée et le reste sert de témoin.
    Hypothèse de base : même taux avant et après (on cherche l'effet minimal sous H0)."""
    base = accidents_an * part_ciblee / 12
    t = base * part_traitee
    c = base * (1 - part_traitee)
    return effet_minimal_did(t * mois_avant, t * mois_apres, c * mois_avant, c * mois_apres, **kw)

def points_par_bras(lambda0, baisse, seances, alpha=0.05, puissance=0.8, phi=2.0):
    """Nombre de points (carrefours, passages) par bras pour détecter une baisse relative d'un compte
    observé (ex. véhicules garés sur le passage par séance d'une heure).
    n = phi x z^2 x (1/lambda0 + 1/lambda1) / (seances x ln(lambda1/lambda0)^2)."""
    if not 0 < baisse < 1 or lambda0 <= 0 or seances <= 0:
        raise ValueError("paramètres hors domaine")
    l1 = lambda0 * (1 - baisse)
    n = phi * _z(alpha, puissance) ** 2 * (1 / lambda0 + 1 / l1) / (seances * math.log(l1 / lambda0) ** 2)
    return math.ceil(n)
