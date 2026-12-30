"""Gestionnaire des profils régionaux : validation contre le schéma et contrôle des sources citées."""
import yaml
from jsonschema import Draft202012Validator, FormatChecker

def _refs(o, acc):
    if isinstance(o, dict):
        for k, x in o.items():
            if k == "source_ids":
                acc.update(x)
            elif k == "source_id":
                acc.add(x)
            else:
                _refs(x, acc)
    elif isinstance(o, list):
        for x in o:
            _refs(x, acc)
    return acc

def charger(chemin):
    with open(chemin, encoding="utf-8") as f:
        return yaml.safe_load(f)

def valider(schema, profil):
    """Renvoie la liste des erreurs (vide si le profil est valide). schema et profil : dict."""
    v = Draft202012Validator(schema, format_checker=FormatChecker())
    err = [f"schéma {'/'.join(map(str, e.path))} : {e.message[:160]}" for e in v.iter_errors(profil)]
    ids = {s["id"] for s in profil.get("sources", [])}
    err += [f"source citée mais absente du registre : {r}" for r in sorted(_refs(profil, set()) - ids)]
    return err

def resume(profil):
    statuts = {}
    for s in profil.get("sources", []):
        statuts[s.get("statut")] = statuts.get(s.get("statut"), 0) + 1
    return {"profil_id": profil["meta"]["profil_id"], "version": profil["meta"]["version_profil"],
            "pays": profil["identite"]["code_iso_3166_1"], "sources": len(profil.get("sources", [])), "statuts_sources": statuts}

def _statuts_valeurs(o, acc):
    if isinstance(o, dict):
        if "statut" in o and "valeur" in o:
            acc.append(o["statut"])
        for x in o.values():
            _statuts_valeurs(x, acc)
    elif isinstance(o, list):
        for x in o:
            _statuts_valeurs(x, acc)
    return acc

def valider_zone(schema, zone, profil_national):
    """Profil de zone infra-nationale : schéma, cohérence avec le profil national, aucune valeur sans source."""
    v = Draft202012Validator(schema)
    err = [f"schéma zone {'/'.join(map(str, e.path))} : {e.message[:160]}" for e in v.iter_errors(zone)]
    pays_z, pays_n = zone.get("identite", {}).get("code_iso_3166_1"), profil_national["identite"]["code_iso_3166_1"]
    if pays_z != pays_n:
        err.append(f"zone {pays_z} rattachée à un profil national {pays_n}")
    return err

def resume_zone(zone):
    st = {}
    for s in _statuts_valeurs(zone, []):
        st[s] = st.get(s, 0) + 1
    a = zone["accidentologie"]
    return {"zone_id": zone["meta"]["zone_id"], "version": zone["meta"]["version"], "gouvernorats": zone["identite"]["gouvernorats"],
            "population": zone["demographie"]["population"]["valeur"], "tues_par_an": a["tues_par_an"]["valeur"],
            "tues_pour_100k": a["tues_pour_100k"]["valeur"], "statuts_valeurs": st}
