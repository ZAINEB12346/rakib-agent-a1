"""Vérification d'un message d'un autre agent contre les contraintes publiées, avant traitement (A7) ou diffusion.
Décision REFUSE ou ACCEPTE_SOUS_CONDITIONS, avec la règle appliquée. Restrictif : ce qui n'est pas prévu est refusé.
C'est une aide technique : « accepté » ne veut pas dire « légal »."""
import datetime, re, unicodedata

def _norm(t):
    t = unicodedata.normalize("NFKD", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(t)))
    return re.sub(r"[^a-z0-9]+", "_", "".join(c for c in t if not unicodedata.combining(c)).lower()).strip("_")

def _champs(o, chemin=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield f"{chemin}.{k}".strip("."), k, v
            yield from _champs(v, f"{chemin}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from _champs(v, f"{chemin}[{i}]")

def champs_interdits(message, *listes):
    neutres = {m for l in listes for m in l.get("mots_neutres", [])}
    mots, cles = {m for l in listes for m in l["mots"]}, {c for l in listes for c in l["cles"]}
    trouves = []
    for chemin, cle, valeur in _champs(message):
        if valeur is None or valeur is False or valeur == "" or valeur == [] or valeur == {}:
            continue
        n = _norm(cle)
        m = set(n.split("_"))
        if n in cles or (m & mots and not m & neutres):
            trouves.append(chemin)
    return trouves

def _date(t):
    if not isinstance(t, str) or not t.endswith("Z"):
        return None
    try:
        return datetime.datetime.fromisoformat(t.replace("Z", "+00:00"))
    except ValueError:
        return None

def _echeance(duree, depuis):
    v = duree.get("valeur")
    jours = {"heures": 1 / 24, "jours": 1, "mois": 28}.get(duree.get("unite"))   # mois = 28 jours : jamais plus long que le mois réel
    if v is None or jours is None:
        return None
    return (depuis + datetime.timedelta(days=v * jours)).replace(microsecond=0).isoformat().replace("+00:00", "Z")

def _enveloppe(m, contrat, refus):
    for c in contrat["enveloppe_obligatoire"]:
        if c not in m:
            refus("ENVELOPPE_INCOMPLETE", f"champ obligatoire absent : {c}", "contrat §7")
    if m.get("schema_version") not in contrat["schema_versions_acceptees"]:
        refus("VERSION_INCONNUE", f"schema_version {m.get('schema_version')!r} non acceptée", "contrat §7")
    if _date(m.get("timestamp_utc")) is None:
        refus("HORODATAGE_INVALIDE", "timestamp_utc doit être une date ISO 8601 en UTC, terminée par Z", "contrat §7")
    c = m.get("confidence")
    if isinstance(c, bool) or not isinstance(c, (int, float)) or not 0 <= c <= 1:
        refus("CONFIANCE_INVALIDE", "confidence doit être un nombre entre 0 et 1", "contrat §7")

def _infraction(m, p, ext, contrat, prep, recu, refus, obligation):
    k, agent = contrat["infraction_detected"], m.get("source_agent")
    contexte = m.get("context") if isinstance(m.get("context"), dict) else {}
    liste = {i["code"]: i for i in p["infractions_signalables"]["liste"]}
    code = m["payload"].get(k["champ_infraction"])
    i = liste.get(code) if isinstance(code, str) else None
    regle = "payload.infractions_signalables"
    if i is None:
        permis = sorted(c for c, x in liste.items() if x["signalable_mvp"] and agent in x["agents"])
        refus("INFRACTION_INCONNUE", f"code {code!r} absent de la liste ; codes permis pour {agent} : {permis}", regle)
    elif not i["signalable_mvp"]:
        refus("INFRACTION_HORS_MVP", f"{code} n'est pas signalable dans le MVP", regle)
    elif agent not in i["agents"]:
        refus("AGENT_NON_AUTORISE", f"{agent} ne peut pas signaler {code} ; agents permis : {i['agents']}", regle)
    mode = _norm(contexte.get(k["champ_mode"], ""))
    if agent in k["agents_sur_telephone"]:
        canonique = k["alias_modes"].get(mode)
        if canonique not in ext.get("conditions_captation", {}).get("contextes_autorises", []):
            refus("CONTEXTE_INTERDIT", f"contexte de captation {contexte.get(k['champ_mode'])!r} non autorisé", "extension.conditions_captation")
        if p["consentement"]["requis"]:
            v, attendu = contexte.get(k["champ_version_consentement"]), p["consentement"]["version_texte"]
            if v is None:
                obligation("CONSENTEMENT_A_CONFIRMER", f"le message ne dit pas quel texte a été accepté : vérifier que l'usager a accepté la version {attendu}", "payload.consentement", ["A2", "A7"])
            elif v != attendu:
                refus("CONSENTEMENT_PERIME", f"version acceptée {v!r}, version en vigueur {attendu!r} : redemander le consentement", "payload.consentement")
    elif mode not in k["modes_sans_captation"]:
        refus("CONTEXTE_INTERDIT", f"mode {contexte.get(k['champ_mode'])!r} : hors téléphone, seul le rejeu d'enregistrements est admis", "extension.donnees_drone")
    else:
        obligation("LICENCE_A_VERIFIER", "rejeu admis seulement si la licence du jeu de données est vérifiée", "extension.donnees_drone", [agent])
    if p["floutage"]["obligatoire"]:
        obligation("FLOUTER", f"flouter {' et '.join(p['floutage']['cibles'])} à la réception, avant tout stockage ou affichage", "payload.floutage", ["A7"])
    obligation("VALIDER", "validation humaine avant toute alerte", "payload.diffusion_alertes.validation_humaine", ["A7"])
    cons = {c["categorie"]: c for c in p["conservation"]}
    c = cons.get(k["categories_conservation"]["clip"])
    if c is None or _echeance(c["duree_max"], recu) is None:
        refus("CONSERVATION_NON_FIXEE", "aucune durée de conservation fixée pour les clips", "payload.conservation")
    else:
        obligation("SUPPRIMER", "supprimer le clip et ses métadonnées dès l'alerte émise ou le rejet, et au plus tard à l'échéance", f"payload.conservation.{c['categorie']}", ["A7"], _echeance(c["duree_max"], recu))

def _alerte(m, p, ext, contrat, prep, recu, refus, obligation):
    k, a, d = contrat["alert_issued"], m["payload"], p["diffusion_alertes"]
    if _norm(a.get(k["champ_niveau"], "")) not in d["niveaux"]:
        refus("NIVEAU_INCONNU", f"niveau {a.get(k['champ_niveau'])!r} ; niveaux permis : {d['niveaux']}", "payload.diffusion_alertes.niveaux")
    if d["explication_obligatoire"] and not a.get(k["champ_causes"]):
        refus("EXPLICATION_ABSENTE", f"une alerte indique ses causes principales (champ {k['champ_causes']})", "payload.diffusion_alertes.explication_obligatoire")
    if not any(a.get(z) for z in k["champs_zone"]):
        refus("ZONE_ABSENTE", f"l'alerte vise un tronçon ou une maille (un des champs {k['champs_zone']}), jamais une position exacte", "payload.diffusion_alertes.precision_localisation")
    origine = a.get(k["champ_origine"])
    exemptes = ext.get("validation_humaine", {}).get("non_requise_pour", [])
    if origine not in exemptes and a.get(k["champ_validation"]) is not True:
        refus("VALIDATION_HUMAINE_ABSENTE", f"origine {origine!r} : validation humaine requise (origines dispensées : {exemptes})", "extension.validation_humaine")
    for t in champs_interdits(m, contrat["champs_interdits_alerte"]):
        refus("CONTENU_INTERDIT", f"champ interdit dans une alerte : {t}", "payload.diffusion_alertes.contenu_interdit")
    obligation("LOCALISATION", "location doit être le centre du tronçon ou de la maille, pas la position de l'auteur", "payload.diffusion_alertes.precision_localisation", ["A7"])
    obligation("DESTINATAIRES", "destinataires permis : " + " ; ".join(d["destinataires_autorises"]), "payload.diffusion_alertes.destinataires_autorises", ["A7"])

def verifier(message, contraintes, extension, contrat, preparation, recu_le=None):
    recu = recu_le or datetime.datetime.now(datetime.timezone.utc)
    p, ext = contraintes["payload"], (extension or {}).get("extension", {})
    motifs, obligations = [], []
    def refus(code, message, regle):
        motifs.append({"code": code, "message": message, "regle": regle})
    def obligation(code, action, regle, agents, echeance=None):
        obligations.append({"code": code, "action": action, "regle": regle, "agents": agents, "echeance_utc": echeance})
    if not isinstance(message, dict):
        message = {}
    _enveloppe(message, contrat, refus)
    if not preparation["collecte_autorisee"]:
        refus("PILOTE_NON_PRET", f"{len(preparation['manques'])} prérequis manquants avant toute donnée réelle", "deploiement")
    elif preparation["donnees_admises"] != "REELLES":
        obligation("DONNEES_FICTIVES", "démonstration : données fictives, jeux ouverts ou images réellement anonymes uniquement", "payload.points_bloquants", ["A2", "A3", "A7"])
    profil = str(message.get("region_profile") or "")
    if "@" in profil and profil.split("@")[0] != p["region"]["profil_id"]:
        refus("REGION_DIFFERENTE", f"message émis pour le profil {profil}, vérifié avec {p['region']['profil_id']}", "contrat §7")
    for t in champs_interdits(message, contrat["champs_interdits"]):
        refus("DONNEE_INTERDITE", f"champ interdit : {t}", "payload.donnees_interdites")
    typ = message.get("type")
    if typ not in contrat["types_verifies"]:
        refus("TYPE_NON_VERIFIE", f"type {typ!r} ; types vérifiés par A1 : {contrat['types_verifies']}", "contrat §7")
    elif not isinstance(message.get("payload"), dict):
        refus("ENVELOPPE_INCOMPLETE", "payload doit être un objet", "contrat §7")
    else:
        {"infraction_detected": _infraction, "alert_issued": _alerte}[typ](message, p, ext, contrat, preparation, recu, refus, obligation)
    return {"decision": "REFUSE" if motifs else "ACCEPTE_SOUS_CONDITIONS", "message_id": message.get("message_id"), "type": typ,
            "motifs": motifs, "obligations": [] if motifs else obligations, "version_contraintes": p["version_contraintes"],
            "avertissement": p["avertissement"]}
