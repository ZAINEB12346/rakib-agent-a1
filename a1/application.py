"""Sorties d'A1 pour l'application mobile (servies par l'API d'A7) : textes, règles de captation, écran de consentement.
Générique : textes et règles viennent des contraintes de la région, coordonnées et preuves de config/deploiement.yaml."""
import html, json, re

CHAMP = re.compile(r"\[([A-Z][A-Z_]+)\]")
MODES = ("demonstration", "pilote")

class LangueIndisponible(KeyError):
    pass

def deploiement_region(deploiement, region):
    if deploiement.get("mode") not in MODES:
        raise ValueError(f"mode de déploiement inconnu : {deploiement.get('mode')}")
    return (deploiement.get("regions") or {}).get(region) or {}

def _remplir(texte, champs):
    return CHAMP.sub(lambda m: str(champs[m.group(1)]) if champs.get(m.group(1)) else m.group(0), texte)

def preparation(msg, deploiement, region):
    """État des prérequis avant tout pilote réel. Un prérequis sans preuve écrite dans la configuration est manquant."""
    d, p = deploiement_region(deploiement, region), msg["payload"]
    champs = d.get("champs") or {}
    manques = []
    for c in sorted({c for t in p["consentement"]["texte"].values() for c in CHAMP.findall(t)}):
        if not champs.get(c):
            manques.append({"type": "CHAMP_A_COMPLETER", "detail": c})
    for langue in p["consentement"].get("statut_traduction") or {}:
        if langue not in (d.get("traductions_relues") or []):
            manques.append({"type": "TRADUCTION_A_RELIRE", "detail": langue})
    if p["statut_document"] != "VALIDE_AVOCAT":
        manques.append({"type": "VALIDATION_AVOCAT", "detail": f"statut du document : {p['statut_document']}"})
    for pb in p["points_bloquants"]:
        if pb["impact"] == "BLOQUANT_POTENTIEL" and not (d.get("points_leves") or {}).get(pb["id"]):
            manques.append({"type": "POINT_BLOQUANT", "detail": f"{pb['id']} : {pb['description']}"})
    for f in p["formalites"]:
        if not (d.get("formalites_traitees") or {}).get(f["formalite"]):
            manques.append({"type": "FORMALITE", "detail": f["formalite"]})
    mode = deploiement["mode"]
    return {"mode": mode, "pilote_pret": not manques, "collecte_autorisee": mode == "demonstration" or not manques,
            "donnees_admises": "REELLES" if mode == "pilote" and not manques else "FICTIVES_OU_ANONYMES_UNIQUEMENT",
            "manques": manques}

def paquet(msg, extension, deploiement, region, langue, agent_mobile="A2"):
    """Tout ce dont l'application a besoin pour une langue, en un seul objet."""
    p = msg["payload"]
    c = p["consentement"]
    if langue not in c["texte"]:
        raise LangueIndisponible(langue)
    ext = (extension or {}).get("extension", {})
    capt = ext.get("conditions_captation", {})
    return {
        "region": region, "code_pays": p["region"]["code"], "langue": langue, "langues_disponibles": sorted(c["texte"]),
        "version_contraintes": p["version_contraintes"], "preparation": preparation(msg, deploiement, region),
        "consentement": {"requis": c["requis"], "version_texte": c["version_texte"], "moment": c["moment"], "forme": c["forme"],
                         "texte": _remplir(c["texte"][langue], deploiement_region(deploiement, region).get("champs") or {}),
                         "retrait": c["retrait"], "traduction_a_relire": langue in (c.get("statut_traduction") or {})
                         and langue not in (deploiement_region(deploiement, region).get("traductions_relues") or [])},
        # Contextes absents = capture interdite partout (restrictif par défaut).
        "captation": {"contextes_autorises": capt.get("contextes_autorises", []), "contextes_interdits": capt.get("contextes_interdits", []),
                      "vitesse_max_pieton_kmh": capt.get("vitesse_max_pieton_kmh"), "par_defaut": "INTERDIT",
                      "floutage_avant_envoi": p["floutage"]["obligatoire"], "cibles_floutage": p["floutage"]["cibles"],
                      "donnees_interdites": [x["donnee"] for x in p["donnees_interdites"] if agent_mobile in x.get("agents", [])]},
        "infractions_signalables": [{"code": i["code"], "libelle": i["libelle"].get(langue, i["code"]), "conditions": i.get("conditions", [])}
                                    for i in p["infractions_signalables"]["liste"] if i["signalable_mvp"] and agent_mobile in i["agents"]],
        "conservation": [{"categorie": x["categorie"], "duree_max": x["duree_max"]} for x in p["conservation"] if agent_mobile in x["agents"] or "A7" in x["agents"]],
        "alertes": {"niveaux": p["diffusion_alertes"]["niveaux"], "explication_obligatoire": p["diffusion_alertes"]["explication_obligatoire"]},
        "avertissement": p["avertissement"],
    }

_PAGE = """<!DOCTYPE html>
<html lang="{langue}" dir="{sens}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RAKIB</title><style>
:root{{--fond:#fff;--texte:#1c2430;--doux:#eef2f6;--accent:#0b5cad;--sur:#fff;--alerte:#fff3d6;--alerte-t:#5c4000}}
@media(prefers-color-scheme:dark){{:root{{--fond:#12171d;--texte:#e8edf2;--doux:#202832;--accent:#7db8f5;--sur:#0c1520;--alerte:#46360f;--alerte-t:#ffe7ad}}}}
*{{box-sizing:border-box}}body{{margin:0 auto;max-width:40rem;padding:1rem;background:var(--fond);color:var(--texte);font:1rem/1.6 system-ui,sans-serif}}
h1{{font-size:1.35rem;margin:.5rem 0}}h2{{font-size:1.05rem;margin:1.25rem 0 .25rem}}ul{{margin:0;padding-inline-start:1.25rem}}
.bandeau{{background:var(--alerte);color:var(--alerte-t);padding:.75rem;border-radius:.5rem}}.texte p{{margin:.6rem 0;overflow-wrap:anywhere}}
label{{display:flex;gap:.75rem;align-items:flex-start;background:var(--doux);padding:.75rem;border-radius:.5rem;margin:1rem 0}}
input{{width:1.5rem;height:1.5rem;flex:none}}.actions{{display:flex;gap:.75rem;flex-wrap:wrap}}
button{{flex:1;min-height:3rem;padding:.5rem 1rem;font:inherit;border-radius:.5rem;border:2px solid var(--accent);background:transparent;color:var(--accent);cursor:pointer}}
button.p{{background:var(--accent);color:var(--sur)}}button:disabled{{opacity:.45;cursor:default}}[hidden]{{display:none!important}}
</style></head><body><main><h1>{titre}</h1>{bandeau}<div class="texte">{texte}</div>
<h2>{signalables}</h2><ul>{liste}</ul>
<div id="choix"{cache}><label><input type="checkbox" id="ok"><span>{case}</span></label>
<div class="actions"><button id="non">{refuser}</button><button id="oui" class="p" disabled>{accepter}</button></div></div>
<div id="apres" hidden><button id="retrait">{retirer}</button></div><p id="etat" role="status"></p></main>
<script>
const D={donnees};const $=i=>document.getElementById(i);
function envoyer(decision){{const m=JSON.stringify({{type:"rakib_consentement",decision,region:D.region,langue:D.langue,version_texte:D.version_texte,horodatage_utc:new Date().toISOString()}});
 if(window.RakibA1&&window.RakibA1.onDecision)window.RakibA1.onDecision(m);
 else if(window.ReactNativeWebView)window.ReactNativeWebView.postMessage(m);
 else if(window.parent!==window)window.parent.postMessage(m,"*");}}
$("ok").onchange=e=>{{$("oui").disabled=!e.target.checked}};
$("oui").onclick=()=>{{if(!$("ok").checked)return;envoyer("ACCEPTE");$("choix").hidden=true;$("apres").hidden=false;$("etat").textContent=D.accepte}};
$("non").onclick=()=>{{envoyer("REFUSE");$("etat").textContent=D.refuse}};
$("retrait").onclick=()=>{{envoyer("RETIRE");$("ok").checked=false;$("oui").disabled=true;$("choix").hidden=false;$("apres").hidden=true;$("etat").textContent=D.refuse}};
</script></body></html>
"""

def ecran(pq, libelles):
    """Écran de consentement autonome (aucune ressource externe), affichable dans une WebView, même hors ligne."""
    if pq["langue"] not in libelles:
        raise LangueIndisponible(pq["langue"])
    l, e = libelles[pq["langue"]], html.escape
    prep = pq["preparation"]
    lignes = [x.strip() for x in pq["consentement"]["texte"].splitlines() if x.strip()]
    lignes = [x for x in lignes if not x.startswith("☐")]     # la case est un vrai champ, non pré-coché
    bandeau = ""
    if not prep["collecte_autorisee"]:
        bandeau = l["bandeau_bloque"]
    elif prep["mode"] == "demonstration":
        bandeau = l["bandeau_demo"]
    donnees = {"region": pq["region"], "langue": pq["langue"], "version_texte": pq["consentement"]["version_texte"], "accepte": l["accepte"], "refuse": l["refuse"]}
    return _PAGE.format(langue=e(pq["langue"]), sens=e(l["sens"]), titre=e(l["titre"]),
        bandeau=f'<p class="bandeau">{e(bandeau)}</p>' if bandeau else "", texte="".join(f"<p>{e(x)}</p>" for x in lignes),
        signalables=e(l["signalables"]), liste="".join(f"<li>{e(i['libelle'])}</li>" for i in pq["infractions_signalables"]),
        cache="" if prep["collecte_autorisee"] else " hidden", case=e(l["case"]), refuser=e(l["refuser"]), accepter=e(l["accepter"]), retirer=e(l["retirer"]),
        donnees=json.dumps(donnees, ensure_ascii=False).replace("<", "\\u003c"))
