"""Tests de l'intégration : API, jetons, vérification des messages, écran, publication, client, enquête."""
import copy, datetime, json, pathlib, re, threading, http.server, pytest
from fastapi.testclient import TestClient
from a1 import agent, application, comparaison, publication, verification
from a1.__main__ import main
from a1.client import ClientA1
from a1.serveur import creer_app, lire_jetons

ICI = pathlib.Path(__file__).resolve().parents[1]
JETON = "jeton-de-test-0123456789-abcdef"
ENTETE = {"Authorization": f"Bearer {JETON}"}
EXEMPLES = [json.loads(l) for l in (ICI / "exemples/messages_fictifs.jsonl").read_text(encoding="utf-8").splitlines()]
RECU = datetime.datetime(2026, 12, 30, 9, 0, tzinfo=datetime.timezone.utc)

@pytest.fixture(scope="module")
def cfg():
    return agent.charger_config(ICI / "config/regions.yaml")

@pytest.fixture(scope="module")
def res(cfg):
    return {r: agent.executer(cfg, r, "2026-12-30T10:00:00Z") for r in cfg["regions"]}

@pytest.fixture(scope="module")
def api(cfg):
    return TestClient(creer_app(cfg, {"a7": JETON}))

@pytest.fixture
def verif(cfg, res):
    def f(m, region="grand_tunis", deploiement=None):
        r = res[region]
        prep = application.preparation(r["legal_constraints"], deploiement or cfg["_deploiement"], region)
        return verification.verifier(m, r["legal_constraints"], r["extension_provisoire"], cfg["_contrat"], prep, RECU)
    return f

def codes(v):
    return {x["code"] for x in v["motifs"]}

# --- API et jetons
def test_jeton_obligatoire(api, cfg):
    assert api.get("/health").status_code == 200 and api.get("/ready").json()["pret"]
    for chemin in ("/v1/agent", "/v1/regions/sfax/contraintes", "/regions", "/legal_constraints/sfax", "/v1/comparaison?a=sfax&b=france"):
        assert api.get(chemin).status_code == 401
        assert api.get(chemin, headers={"Authorization": "Bearer faux"}).status_code == 401
        assert api.get(chemin, headers=ENTETE).status_code == 200
    with pytest.raises(ValueError):
        creer_app(cfg)
    with pytest.raises(ValueError):
        lire_jetons("a7:court")

def test_contraintes_et_etag(api):
    r = api.get("/v1/regions/grand_tunis/contraintes", headers=ENTETE)
    assert r.json()["type"] == "legal_constraints" and r.json() == api.get("/legal_constraints/grand_tunis", headers=ENTETE).json()
    assert api.get("/v1/regions/grand_tunis/contraintes", headers={**ENTETE, "If-None-Match": r.headers["etag"]}).status_code == 304
    assert api.get("/v1/regions/atlantide/contraintes", headers=ENTETE).status_code == 404

def test_region_invalide_non_publiee(cfg, res, monkeypatch):
    casse = copy.deepcopy(res); casse["sfax"]["valide"] = False
    monkeypatch.setattr(agent, "executer", lambda c, r, h=None: casse[r])
    c = TestClient(creer_app(cfg, {"a7": JETON}))
    assert c.get("/ready").status_code == 503
    assert c.get("/v1/regions/sfax/contraintes", headers=ENTETE).status_code == 503
    assert c.get("/v1/regions/france/contraintes", headers=ENTETE).status_code == 200
    with pytest.raises(publication.PublicationImpossible):
        publication.messages(casse["sfax"])

def test_verifier_par_api(api):
    u = "/v1/regions/grand_tunis/verifier"
    assert api.post(u, headers=ENTETE, json=EXEMPLES[0]).json()["decision"] == "ACCEPTE_SOUS_CONDITIONS"
    assert api.post(u, headers=ENTETE, content=b"{").status_code == 400
    assert api.post(u, headers=ENTETE, json=[1]).status_code == 400
    assert api.post(u, headers=ENTETE, content=b"x" * 70000).status_code == 413
    assert api.post(u, headers=ENTETE, content=b'{"a":' * 9000 + b"1" + b"}" * 9000).status_code == 400
    assert api.post(u, json=EXEMPLES[0]).status_code == 401

def test_autres_routes(api):
    assert "Acceptabilité" in api.get("/v1/regions/sfax/rapport", headers=ENTETE).text
    assert api.get("/v1/regions/sfax/recherche", params={"q": "conservation des clips"}, headers=ENTETE).json()[0]["source"]
    assert "/v1/regions/{region}/verifier" in api.get("/openapi.json").json()["paths"]

# --- Vérification
def test_exemples(verif):
    assert [verif(m)["decision"][:6] for m in EXEMPLES] == ["ACCEPT", "REFUSE", "REFUSE", "REFUSE", "ACCEPT", "ACCEPT", "REFUSE", "ACCEPT", "REFUSE"]

def test_echeance_suit_la_region(verif):
    def ech(region, version):
        m = copy.deepcopy(EXEMPLES[0]); m["context"]["version_consentement"] = version
        return next(o["echeance_utc"] for o in verif(m, region)["obligations"] if o["code"] == "SUPPRIMER")
    assert ech("grand_tunis", "1.1-provisoire") == "2027-01-06T09:00:00Z"      # 7 jours
    assert ech("france", "1.1-FR-provisoire") == "2027-01-29T09:00:00Z"        # 30 jours

@pytest.mark.parametrize("modif,code", [
    (lambda m: m.pop("confidence"), "ENVELOPPE_INCOMPLETE"),
    (lambda m: m.update(confidence=1.4), "CONFIANCE_INVALIDE"),
    (lambda m: m.update(timestamp_utc="2026-12-30T08:30:00"), "HORODATAGE_INVALIDE"),
    (lambda m: m.update(schema_version="9"), "VERSION_INCONNUE"),
    (lambda m: m.update(payload="x"), "ENVELOPPE_INCOMPLETE"),
    (lambda m: m.update(type="autre"), "TYPE_NON_VERIFIE"),
    (lambda m: m.update(region_profile="fr@0.1.0"), "REGION_DIFFERENTE"),
    (lambda m: m["payload"].update(infraction="inconnue"), "INFRACTION_INCONNUE"),
    (lambda m: m["payload"].update(infraction=["x"]), "INFRACTION_INCONNUE"),
    (lambda m: m["payload"].update(infraction="franchissement_feu_rouge"), "AGENT_NON_AUTORISE"),
    (lambda m: m["context"].update(mode="incertain"), "CONTEXTE_INTERDIT"),
    (lambda m: m.pop("context"), "CONTEXTE_INTERDIT"),
    (lambda m: m["context"].update(version_consentement="0.1"), "CONSENTEMENT_PERIME"),
    (lambda m: m["payload"].update(details=[{"numeroPlaque": "FICTIF"}]), "DONNEE_INTERDITE"),
    (lambda m: m["payload"].update(audio=True), "DONNEE_INTERDITE"),
    (lambda m: m.update(source_agent="A3", payload={"infraction": "franchissement_feu_rouge"}, context={"mode": "vol"}), "CONTEXTE_INTERDIT"),
])
def test_refus(verif, modif, code):
    m = copy.deepcopy(EXEMPLES[0]); modif(m)
    v = verif(m)
    assert v["decision"] == "REFUSE" and code in codes(v) and v["obligations"] == []

def test_pas_de_faux_refus(verif):
    m = copy.deepcopy(EXEMPLES[0]); m["payload"].update(plaque_floutee=True, audio=False, nom_troncon="fictif")
    assert verif(m)["decision"] == "ACCEPTE_SOUS_CONDITIONS"

@pytest.mark.parametrize("modif,code", [
    ({"niveau": "extreme"}, "NIVEAU_INCONNU"), ({"causes": []}, "EXPLICATION_ABSENTE"), ({"troncon": None}, "ZONE_ABSENTE"),
    ({"origine": None, "validee_par_humain": None}, "VALIDATION_HUMAINE_ABSENTE"), ({"photo_url": "x"}, "CONTENU_INTERDIT"), ({"device_id": "x"}, "CONTENU_INTERDIT")])
def test_alertes_refusees(verif, modif, code):
    m = copy.deepcopy(EXEMPLES[5]); m["payload"].update(modif)
    assert code in codes(verif(m))

# --- Préparation du pilote
def test_mode_pilote_bloque_puis_debloque(cfg, res, verif):
    d = copy.deepcopy(cfg["_deploiement"]); d["mode"] = "pilote"
    msg = res["grand_tunis"]["legal_constraints"]
    v = verif(EXEMPLES[0], deploiement=d)
    assert "PILOTE_NON_PRET" in codes(v)
    types = {m["type"] for m in application.preparation(msg, d, "grand_tunis")["manques"]}
    assert types == {"CHAMP_A_COMPLETER", "TRADUCTION_A_RELIRE", "VALIDATION_AVOCAT", "POINT_BLOQUANT", "FORMALITE"}
    # Tout fournir débloque : le blocage dépend bien des preuves, pas d'un drapeau.
    msg2 = copy.deepcopy(msg); msg2["payload"]["statut_document"] = "VALIDE_AVOCAT"
    d["regions"]["grand_tunis"] = {"champs": {c: "essai" for c in ("RESPONSABLE", "ADRESSE_RESPONSABLE", "CONTACT", "NUMERO_INPDP")}, "traductions_relues": ["ar"],
                                   "points_leves": {"PB1": "essai"}, "formalites_traitees": {f["formalite"]: "essai" for f in msg["payload"]["formalites"]}}
    p = application.preparation(msg2, d, "grand_tunis")
    assert p["pilote_pret"] and p["donnees_admises"] == "REELLES"
    d["mode"] = "production"
    with pytest.raises(ValueError):
        application.preparation(msg, d, "grand_tunis")

# --- Application mobile
def test_ecran_fr_ar(api, cfg, res):
    ar = api.get("/v1/regions/grand_tunis/ecran", params={"langue": "ar"}, headers=ENTETE)
    assert 'dir="rtl"' in ar.text and "default-src 'none'" in ar.headers["content-security-policy"]
    fr = api.get("/v1/regions/grand_tunis/ecran", params={"langue": "fr"}, headers=ENTETE).text
    assert 'dir="ltr"' in fr and " checked" not in fr and "☐" not in fr
    assert not re.search(r"(src|href)=|https?://", fr)          # aucune ressource externe
    assert api.get("/v1/regions/france/ecran", params={"langue": "ar"}, headers=ENTETE).status_code == 404
    d = copy.deepcopy(cfg["_deploiement"]); d["regions"]["grand_tunis"]["champs"]["CONTACT"] = "<script>x</script>"
    r = res["grand_tunis"]
    page = application.ecran(application.paquet(r["legal_constraints"], r["extension_provisoire"], d, "grand_tunis", "fr"), cfg["_libelles"])
    assert "<script>x" not in page and "&lt;script&gt;x" in page
    d["mode"] = "pilote"
    page = application.ecran(application.paquet(r["legal_constraints"], r["extension_provisoire"], d, "grand_tunis", "fr"), cfg["_libelles"])
    assert '<div id="choix" hidden>' in page

def test_paquet_application(api):
    p = api.get("/v1/regions/grand_tunis/application", params={"langue": "fr"}, headers=ENTETE).json()
    assert [i["code"] for i in p["infractions_signalables"]] == ["stationnement_trottoir_passage_pieton"]
    assert p["captation"]["contextes_autorises"] == ["PIETON", "PASSAGER_CONFIRME"] and p["preparation"]["pilote_pret"] is False

def test_export_hors_ligne(tmp_path):
    assert main(["exporter", "--config", str(ICI / "config/regions.yaml"), "--sortie", str(tmp_path)]) == 0
    assert {f.name for f in (tmp_path / "grand_tunis").iterdir()} == {"legal_constraints.json", "application_ar.json", "application_fr.json", "ecran_ar.html", "ecran_fr.html"}

# --- Publication et client, sur de vrais sockets
class _A7(http.server.BaseHTTPRequestHandler):
    recus, reponses = [], []
    def do_POST(self):
        self.recus.append((dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.send_response(self.reponses.pop(0) if self.reponses else 202); self.end_headers()
    def log_message(self, *a):
        pass

@pytest.fixture
def a7():
    _A7.recus.clear(); _A7.reponses.clear()
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _A7)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_address[1]}/messages"
    s.shutdown()

def test_publication_http(res, a7, monkeypatch):
    msgs = publication.messages(res["grand_tunis"])
    with pytest.raises(publication.PublicationImpossible, match="non chiffré"):
        publication.par_http(msgs, a7, JETON)
    monkeypatch.setenv("A1_AUTORISER_NON_CHIFFRE", "1")
    _A7.reponses[:] = [503]                                      # une panne passagère est réessayée
    assert publication.par_http(msgs, a7, JETON, attente=0) == 2
    assert [m["type"] for _, m in _A7.recus] == ["legal_constraints"] * 2 + ["legal_constraints_extension_provisoire"]
    assert _A7.recus[0][0]["Authorization"] == f"Bearer {JETON}"
    _A7.recus.clear(); _A7.reponses[:] = [401]
    with pytest.raises(publication.PublicationImpossible, match="401"):
        publication.par_http(msgs, a7, JETON, attente=0)
    assert len(_A7.recus) == 1                                   # un refus n'est pas réessayé

def test_publication_mqtt(res, monkeypatch):
    import asyncio, socket
    import paho.mqtt.client as mqtt
    from amqtt.broker import Broker
    monkeypatch.setenv("A1_AUTORISER_NON_CHIFFRE", "1")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    boucle = asyncio.new_event_loop()
    threading.Thread(target=boucle.run_forever, daemon=True).start()
    async def demarrer():
        b = Broker({"listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}"}}, "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}}})
        await b.start(); return b
    broker = asyncio.run_coroutine_threadsafe(demarrer(), boucle).result(10)
    try:
        assert publication.par_mqtt(publication.messages(res["sfax"]), "sfax", "127.0.0.1", port, tls=False) == 2
        recus, fini = {}, threading.Event()                      # abonné arrivé APRÈS la publication
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        c.on_connect = lambda cl, *a: cl.subscribe("rakib/#", 1)
        def on_message(cl, u, m):
            recus[m.topic] = json.loads(m.payload)
            if len(recus) == 2: fini.set()
        c.on_message = on_message
        c.connect("127.0.0.1", port); c.loop_start()
        assert fini.wait(10); c.disconnect(); c.loop_stop()
        assert recus["rakib/legal_constraints/sfax"] == res["sfax"]["legal_constraints"]
    finally:
        asyncio.run_coroutine_threadsafe(broker.shutdown(), boucle).result(10); boucle.call_soon_threadsafe(boucle.stop)

def test_client(cfg, tmp_path):
    import socket, time, uvicorn
    s = socket.socket(); s.bind(("127.0.0.1", 0)); url = f"http://127.0.0.1:{s.getsockname()[1]}"
    srv = uvicorn.Server(uvicorn.Config(creer_app(cfg, {"a2": JETON}), log_level="error"))
    t = threading.Thread(target=srv.run, kwargs={"sockets": [s]}, daemon=True); t.start()
    while not srv.started: time.sleep(0.05)
    cache = tmp_path / "c.json"
    c = ClientA1(url, JETON, "grand_tunis", cache)
    assert c.actualiser() and c.actualiser()                     # le second appel reçoit 304
    assert c.infraction_signalable("franchissement_feu_rouge", "A3") and not c.infraction_signalable("franchissement_feu_rouge", "A2")
    assert c.verifier(EXEMPLES[0])["decision"] == "ACCEPTE_SOUS_CONDITIONS"
    srv.should_exit = True; t.join(10)
    hors_ligne = ClientA1(url, JETON, "grand_tunis", cache)      # A1 arrêté : copie locale
    assert not hors_ligne.actualiser() and hors_ligne.duree_max("clip_floute_et_metadonnees_signalement")["valeur"] == 7
    assert hors_ligne.verifier(EXEMPLES[0])["motifs"][0]["code"] == "A1_INDISPONIBLE"
    vide = ClientA1(url, JETON, "grand_tunis")                   # ni A1 ni copie : tout est interdit
    assert vide.contraintes() is None and not vide.infraction_signalable("franchissement_feu_rouge", "A3") and vide.duree_max("cache_meteo") is None

# --- Étude
def test_enquete_reelle_sans_effet_sur_le_modele(res):
    a = res["sfax"]["modules"]["acceptabilite"]
    assert a["n"] == 43 and a["parametres"]["intention_installer"]["k"] == 34 and a == res["grand_tunis"]["modules"]["acceptabilite"]
    assert "acceptabilite" in res["france"]["non_executes"]

def test_comparaison(res):
    m = {k: v["legal_constraints"] for k, v in res.items()}
    assert comparaison.comparer(m["grand_tunis"], m["sfax"])["modifies"] == []
    champs = {x["champ"] for x in comparaison.comparer(m["grand_tunis"], m["france"])["modifies"]}
    assert "conservation[clip_floute_et_metadonnees_signalement].duree_max.valeur" in champs

def test_aucune_region_dans_le_code():
    noms = re.compile(r"tunis|sfax|france|inpdp|cnil", re.I)
    for f in (ICI / "a1").glob("*.py"):
        code = re.sub(r'"""[\s\S]*?"""', "", f.read_text(encoding="utf-8"))
        assert not noms.search(code), f.name
