"""Moteur de conformité et interface de publication du message legal_constraints.

Générique : aucune donnée de région. Reprend les contrôles de l'étape 5 et ajoute :
  - la validation de l'extension provisoire A1 (schéma séparé, hors contrat commun) ;
  - le refus de toute autorisation sans preuve suffisante (comportement restrictif par défaut).
"""
import datetime, json, pathlib, uuid
from collections import Counter
import yaml
from jsonschema import Draft202012Validator, FormatChecker

RANG = {"A_VERIFIER": 0, "VERIFIE_SECONDAIRE": 1, "VERIFIE_OFFICIEL": 2}
AUTORISATIONS_FORTES = {"AUTORISE", "AUTORISE_AVEC_PREUVE", "LIBRE"}
AVERTISSEMENT = ("Aide à la décision. Ces contraintes doivent être validées par un avocat avant toute décision de "
                 "déploiement. Les valeurs A_VERIFIER ne doivent pas être considérées comme acquises.")

def regles(o, chemin="payload"):
    """(chemin, règle) pour chaque objet qui porte un statut et des fondements."""
    if isinstance(o, dict):
        if "statut" in o and "fondements" in o:
            yield chemin, o
        for k, v in o.items():
            yield from regles(v, f"{chemin}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from regles(v, f"{chemin}[{i}]")

def _valeurs(o):
    if isinstance(o, dict):
        for v in o.values():
            yield from _valeurs(v)
    elif isinstance(o, list):
        for v in o:
            yield from _valeurs(v)
    else:
        yield o

def controler(payload, sources):
    """Renvoie (erreurs, sources citées)."""
    erreurs, cites = [], set()
    for chemin, r in regles(payload):
        meilleur, non_presse = -1, False
        for f in r["fondements"]:
            s = sources.get(f.get("source_id"))
            if s is None:
                erreurs.append(f"{chemin} : source inconnue du profil {f.get('source_id')}")
                continue
            cites.add(f["source_id"])
            meilleur = max(meilleur, RANG[s["statut"]])
            non_presse |= s.get("type") != "PRESSE"
        st = RANG[r["statut"]]
        if st > 0 and not non_presse:
            erreurs.append(f"{chemin} : statut {r['statut']} sans source non-presse")
        if st > max(meilleur, 0):
            erreurs.append(f"{chemin} : statut {r['statut']} supérieur à sa meilleure source")
        d = r.get("duree_max")
        if d and d.get("valeur") is None and d.get("unite") != "duree_projet" and r["statut"] != "A_VERIFIER":
            erreurs.append(f"{chemin} : durée non fixée mais statut {r['statut']}")
        fortes = [v for v in _valeurs({k: v for k, v in r.items() if k not in ("fondements", "note")}) if v in AUTORISATIONS_FORTES]
        if fortes and r["statut"] == "A_VERIFIER":
            erreurs.append(f"{chemin} : autorisation {fortes[0]} sans preuve suffisante (statut A_VERIFIER)")
    for pb in payload.get("points_bloquants", []):
        for f in pb.get("fondements", []):
            if f["source_id"] in sources:
                cites.add(f["source_id"])
            else:
                erreurs.append(f"points_bloquants {pb['id']} : source inconnue {f['source_id']}")
    return erreurs, cites

def construire(entree, schema, schema_extension=None, horodatage=None):
    """Construit le message. entree : chemin du YAML de contraintes de la région.
    Renvoie (message conforme au contrat commun, extension provisoire séparée ou None, erreurs).
    L'extension n'est jamais insérée dans le message : le contrat commun reste inchangé."""
    entree = pathlib.Path(entree).resolve()
    c = yaml.safe_load(entree.read_text(encoding="utf-8"))
    profil = yaml.safe_load((entree.parent / c.pop("profil")).read_text(encoding="utf-8"))
    sources = {s["id"]: s for s in profil["sources"]}
    ident = profil["identite"]
    payload = {"region": {"code": ident["code_iso_3166_1"], "profil_id": profil["meta"]["profil_id"],
                          "profil_version": profil["meta"]["version_profil"],
                          "zone_pilote": ident["zone_pilote"]["nom"], "fuseau_horaire": ident["fuseau_horaire"]},
               "version_contraintes": c.pop("version_contraintes"), "statut_document": c.pop("statut_document"),
               "avertissement": AVERTISSEMENT}
    location = c.pop("location", None)
    ext = c.pop("extension_provisoire_a1", None)
    payload.update(c)
    erreurs, cites = controler(payload, sources)
    if ext is not None:
        e_ext, _ = controler(ext, sources)
        erreurs += [f"extension provisoire : {e}" for e in e_ext]
        if schema_extension is not None:
            for e in Draft202012Validator(schema_extension).iter_errors(ext):
                erreurs.append(f"extension provisoire : {'/'.join(map(str, e.path))} : {e.message[:160]}")
    payload["sources"] = [{k: str(sources[i].get(k, "")) for k in
                           ("id", "titre", "type", "date_texte", "publication_officielle", "version", "url", "date_consultation", "statut")}
                          for i in sorted(cites)]
    toutes = list(regles(payload))
    verifiees = sum(1 for _, r in toutes if r["statut"] != "A_VERIFIER")
    ts = horodatage or datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    code = payload["region"]["code"]
    msg = {"schema_version": "1.0",
           "message_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"rakib/A1/legal_constraints/{code}/{payload['version_contraintes']}")),
           "type": "legal_constraints", "source_agent": "A1", "timestamp_utc": ts, "location": location,
           "payload": payload, "confidence": round(verifiees / len(toutes), 2) if toutes else 0.0,
           "correlation_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"rakib/A1/legal_constraints/{code}")),
           "context": {"statut_document": payload["statut_document"]},
           "region_profile": f"{payload['region']['profil_id']}@{payload['region']['profil_version']}"}
    for e in Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(msg):
        erreurs.append(f"schéma : {'/'.join(map(str, e.path))} : {e.message[:160]}")
    extension = None if ext is None else {
        "type": "legal_constraints_extension_provisoire", "source_agent": "A1", "statut_contrat": "PROVISOIRE_NON_ADOPTE",
        "message_parent": msg["message_id"], "timestamp_utc": ts, "region_profile": msg["region_profile"], "extension": ext}
    return msg, extension, erreurs

def resume(msg, extension=None):
    toutes = list(regles(msg["payload"]))
    return {"regles": len(toutes), "statuts": dict(Counter(r["statut"] for _, r in toutes)),
            "confidence": msg["confidence"], "sources_citees": len(msg["payload"]["sources"]),
            "extension_provisoire": extension is not None}

def autorise(msg, chemin_cles, valeur_attendue):
    """Consommation côté agents : renvoie True seulement si la valeur est explicitement présente.
    Toute clé absente ou inconnue renvoie False (restrictif par défaut)."""
    o = msg["payload"]
    for k in chemin_cles:
        if not isinstance(o, dict) or k not in o:
            return False
        o = o[k]
    return (valeur_attendue in o) if isinstance(o, list) else (o == valeur_attendue)
