"""Racine des données : dossier donnees/ dans le paquet livré, dossiers voisins dans l'arborescence d'étude."""
import pathlib
AGENT = pathlib.Path(__file__).resolve().parents[1]
RACINE = AGENT / "donnees" if (AGENT / "donnees").is_dir() else AGENT.parents[1]
REFONTE = RACINE / "refonte"
