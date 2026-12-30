# RAKIB · Agent A1 (impact, droit, économie) · version 1.0.1

A1 fournit à l'application et aux autres agents les contraintes juridiques, la vérification des messages,
l'écran de consentement et l'étude d'impact, pour une région décrite par des fichiers.
Tous les calculs sont déterministes et testés. Aucun LLM n'intervient.

> Aide à la décision. L'analyse juridique doit être validée par un juriste avant tout déploiement réel.
> Les chiffres d'impact sont des projections tant qu'un pilote contrôlé ne les a pas mesurés.

**Pour brancher A1 sur l'application ou sur un autre agent : lire [INTEGRATION.md](INTEGRATION.md).**

## Démarrer

```bash
cp .env.exemple .env          # puis mettre un vrai secret dans A1_JETONS
docker compose up --build     # API sur http://127.0.0.1:8080, documentation sur /docs
```

Sans Docker (Python 3.12 ou plus) :

```bash
pip install -r requirements-dev.txt
python3 -m a1 servir --sans-authentification --hote 127.0.0.1    # démonstration locale uniquement
python3 -m pytest -q tests/
```

## Commandes

| Commande `python3 -m a1 …` | Rôle |
|---|---|
| `servir` | API HTTP |
| `tout --sortie sorties/` | étude complète pour toutes les régions |
| `executer --region sfax` | étude pour une région |
| `exporter --sortie export/` | fichiers à embarquer dans l'application |
| `publier --region grand_tunis --transport http` (ou `mqtt`) | envoi des contraintes à A7 |
| `rejouer exemples/messages_fictifs.jsonl --region grand_tunis` | mode rejeu : vérifie des messages enregistrés |
| `comparer grand_tunis france` | ce qui change d'une région à l'autre |
| `rechercher --region grand_tunis "conservation des clips"` | recherche dans la base juridique |
| `mock` | ancien serveur simulé, sans dépendance |

## Configuration

| Fichier | Contenu |
|---|---|
| `config/regions.yaml` | données de chaque région ; `null` = donnée indisponible, le module est sauté et le rapport le dit |
| `config/deploiement.yaml` | mode, responsable de traitement, contact, preuves des formalités : **à remplir par l'équipe** |
| `config/contrat.yaml` | noms des champs du contrat d'interface, à adapter ici si A7 en change un |
| `config/ecran_libelles.yaml` | libellés de l'écran, français et arabe |
| `.env` | jetons et adresses ; jamais dans Git |

Ajouter une région : créer son profil et ses contraintes, puis une entrée dans `regions.yaml` et dans `deploiement.yaml`.
Le code ne contient aucune donnée de région (vérifié par un test).

## Modules

| Module | Fichier |
|---|---|
| Profils régionaux, base juridique, recherche | `profils.py`, `juridique.py`, `recherche.py` |
| Contraintes publiées et contrôle de conformité | `contraintes.py` |
| Vérification des messages A2, A3, A7 | `verification.py` |
| Consentement, prérequis du pilote, écran | `application.py` |
| API, publication, client pour les autres agents | `serveur.py`, `publication.py`, `client.py` |
| Impact, économie, risques, enquête | `impact/`, `economie/`, `risques.py`, `acceptabilite.py` |
| Orchestration, rapport, comparaison | `agent.py`, `rapport.py`, `comparaison.py` |

L'enquête usagers (43 réponses réelles, échantillon de convenance) apparaît dans les résultats et le rapport.
Elle ne modifie aucun paramètre du modèle d'impact.

## Produire ce paquet

Ce dossier est généré depuis l'arborescence d'étude A1 par `outils/assembler_paquet.py` (non inclus ici).
