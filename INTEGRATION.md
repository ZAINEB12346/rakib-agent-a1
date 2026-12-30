# Intégrer A1 dans RAKIB

L'application ne parle qu'à A7 (cahier des charges, section 6). Le chemin est donc :
**application → API d'A7 → A1**. Le jeton d'A1 reste sur le serveur d'A7, jamais dans le téléphone.

## 1. Équipe A7 : serveur

1. Copier le dossier `agent-a1/` dans le dépôt commun et reprendre le service `a1` de `docker-compose.yml`.
2. Créer un jeton par agent dans `A1_JETONS` (`a7:secret1,a2:secret2`, 24 caractères au moins).
3. Relayer trois routes vers l'application :

| Route d'A1 | Usage dans l'application |
|---|---|
| `GET /v1/regions/{region}/application?langue=fr` | texte de consentement, infractions signalables, règles de captation |
| `GET /v1/regions/{region}/ecran?langue=ar` | écran de consentement prêt à afficher |
| `GET /v1/regions/{region}/contraintes` | message `legal_constraints` complet |

4. Appeler la vérification à la réception d'un signalement et avant l'émission d'une alerte :

```bash
curl -H "Authorization: Bearer $JETON" -H "Content-Type: application/json" \
     -d @message.json http://a1:8080/v1/regions/grand_tunis/verifier
```

```json
{"decision": "REFUSE",
 "motifs": [{"code": "INFRACTION_HORS_MVP", "message": "…", "regle": "payload.infractions_signalables"}],
 "obligations": []}
```

`REFUSE` : ne pas traiter, supprimer le clip. `ACCEPTE_SOUS_CONDITIONS` : appliquer chaque élément de `obligations`
(flouter, valider, supprimer avant `echeance_utc`). A1 ne conserve et ne journalise aucun message.
« Accepté » veut dire conforme aux règles publiées par A1, pas « légal ».

5. Registre des agents : `GET /v1/agent` (état, version, régions). Supervision : `/health` et `/ready`, sans jeton.
6. Au choix, recevoir les contraintes par envoi : `python3 -m a1 publier --region … --transport http` ou `mqtt`
   (sujet `rakib/{type}/{region}`, message conservé par le broker pour les agents qui arrivent plus tard).

## 2. Équipe A2 : application mobile

Embarquer le résultat de `python3 -m a1 exporter --sortie export/` : le consentement s'affiche alors au premier
lancement, même sans réseau. Deux façons de l'afficher :

- **Écran fourni** : charger `ecran_fr.html` ou `ecran_ar.html` dans une WebView (JavaScript activé). Aucune ressource externe.
- **Écran natif** : lire `application_fr.json`, afficher `consentement.texte` en entier, avec une case non pré-cochée.

Avec l'écran fourni, l'application reçoit la décision :

```kotlin
class PontA1(private val enregistrer: (String) -> Unit) {
    @JavascriptInterface fun onDecision(json: String) = enregistrer(json)
}
webView.settings.javaScriptEnabled = true
webView.addJavascriptInterface(PontA1(::enregistrerConsentement), "RakibA1")
webView.loadUrl("file:///android_asset/a1/grand_tunis/ecran_fr.html")
```

```json
{"type": "rakib_consentement", "decision": "ACCEPTE", "region": "grand_tunis", "langue": "fr",
 "version_texte": "1.1-provisoire", "horodatage_utc": "2026-12-30T10:00:00.000Z"}
```

`decision` vaut `ACCEPTE`, `REFUSE` ou `RETIRE`. En React Native, le même JSON arrive dans `onMessage`.
(Exemple Kotlin non compilé ici : le code de l'application n'était pas disponible.)

L'application doit ensuite :

- bloquer la capture tant que `decision` n'est pas `ACCEPTE` pour la `version_texte` en vigueur ;
- à `RETIRE`, supprimer les clips en attente **sans les envoyer** (défaut signalé par A2, à corriger) ;
- n'autoriser que les contextes de `captation.contextes_autorises` ; dans le doute, bloquer ;
- envoyer `context.mode` et `context.version_consentement` avec chaque signalement.

## 3. Autres agents (A3 à A6)

Copier `a1/client.py`, un seul fichier sans dépendance. Il garde une copie locale et interdit par défaut.

```python
a1 = ClientA1("http://a1:8080", jeton, region="grand_tunis", cache="contraintes.json")
a1.infraction_signalable("franchissement_feu_rouge", "A3")     # True
a1.duree_max("images_drone_jeux_ouverts")
a1.verifier(message)
```

## 4. À décider avec les équipes

| Point | Qui | Situation actuelle |
|---|---|---|
| Code de l'infraction | A2 | l'exemple du contrat écrit `stationnement_passage_pieton`, A1 publie `stationnement_trottoir_passage_pieton`. A1 refuse le premier : s'aligner sur la liste d'A1 |
| Champs d'une alerte | A7 | le contrat ne les définit pas. A1 propose `niveau`, `causes`, `origine`, `validee_par_humain`, `troncon` ou `maille` ou `zone`. Modifiables dans `config/contrat.yaml` |
| `context.version_consentement` | A2, A7 | proposé par A1. Absent : message accepté, avec une vérification à faire par A7 |
| Mode d'A3 | A3 | A1 n'accepte que `context.mode = "rejeu"` |
| Alertes issues d'A6 | A6, A7 | non dispensées de validation humaine, car A6 utilise aussi des signalements. Seules `ALERTE_METEO_A5` et `CARTE_AGREGEE_A4` sont dispensées |
| Extension A1 | A7 | contextes de captation et validation humaine restent dans un message séparé, `PROVISOIRE_NON_ADOPTE` |

## 5. Démonstration et pilote

`config/deploiement.yaml` démarre en `mode: demonstration` : données fictives, jeux ouverts ou images réellement
anonymes uniquement. L'écran affiche un bandeau.

En `mode: pilote`, A1 **refuse tout signalement** tant qu'il manque un prérequis : responsable de traitement et contact,
relecture de l'arabe, validation par un avocat, point bloquant PB1, formalités. La liste exacte est dans
`preparation.manques` de la route `/application`. Chaque élément se lève en écrivant sa preuve dans le fichier.
La validation par un avocat se note dans `statut_document` des contraintes de la région.

## 6. Limites

- A1 contrôle le contenu des messages, pas les images : il ne peut pas voir si un clip est réellement flouté.
- Le client et la publication sont testés contre de faux serveurs locaux, pas encore contre celui d'A7.
- Le texte arabe et les libellés arabes sont des brouillons à faire relire.
