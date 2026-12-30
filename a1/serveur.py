"""API HTTP d'A1. Appelée par A7 et les autres agents ; l'application mobile passe toujours par A7 (cahier des charges, section 6).
Les régions sont calculées au démarrage. Une région en erreur répond 503 : rien d'invalide n'est publié."""
import hashlib, hmac, json, logging, os, time
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from . import agent, application, comparaison, juridique, profils, rapport, recherche, verification
from .version import VERSION

journal = logging.getLogger("a1.serveur")
TAILLE_MAX = 64 * 1024
LONGUEUR_JETON = 24
CSP = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"

def lire_jetons(texte):
    """« a7:secret,a2:secret » -> {nom: secret}. Un jeton par agent, pour pouvoir en révoquer un seul."""
    jetons = {}
    for x in filter(None, (t.strip() for t in (texte or "").split(","))):
        nom, _, secret = x.partition(":")
        if not nom or len(secret) < LONGUEUR_JETON:
            raise ValueError(f"A1_JETONS : écrire nom:secret, avec un secret d'au moins {LONGUEUR_JETON} caractères")
        jetons[nom] = secret
    return jetons

def creer_app(cfg, jetons=None, sans_authentification=False):
    if not jetons and not sans_authentification:
        raise ValueError("aucun jeton : définir A1_JETONS, ou --sans-authentification pour une démonstration locale")
    demarrage = time.time()
    res = {r: agent.executer(cfg, r) for r in cfg["regions"]}
    index = {}
    for r, c in cfg["regions"].items():
        p = profils.charger(cfg["_res"](c["profil"]))
        base = juridique.charger(cfg["_res"](c["base_juridique"]), cfg["_res"](c["profil"]))[0]["regles"] if c.get("base_juridique") else []
        index[r] = recherche.Index(recherche.documents_depuis(base, p))
    app = FastAPI(title="RAKIB - Agent A1", version=VERSION, description="Contraintes juridiques, vérification des messages, écran de consentement et étude d'impact. "
                  "Aide à la décision, à faire valider par un juriste avant tout déploiement.")
    porteur = HTTPBearer(auto_error=False)

    def acces(requete: Request, cred: HTTPAuthorizationCredentials | None = Depends(porteur)):
        if sans_authentification:
            requete.state.appelant = "anonyme"
            return
        recu = (cred.credentials if cred else "").encode("utf-8")
        nom = None
        for n, s in jetons.items():
            if hmac.compare_digest(recu, s.encode("utf-8")):
                nom = n
        if nom is None:
            raise HTTPException(401, "jeton absent ou invalide", {"WWW-Authenticate": "Bearer"})
        requete.state.appelant = nom

    @app.middleware("http")
    async def journaliser(requete: Request, suite):
        t = time.perf_counter()
        rep = await suite(requete)
        # Ni corps, ni paramètres, ni adresse IP : le journal ne contient aucune donnée personnelle.
        journal.info(json.dumps({"methode": requete.method, "chemin": requete.url.path, "code": rep.status_code,
                                 "ms": round((time.perf_counter() - t) * 1000, 1), "appelant": getattr(requete.state, "appelant", None)}, ensure_ascii=False))
        return rep

    def _region(region, publiable=True):
        if region not in res:
            raise HTTPException(404, "région inconnue")
        if publiable and not res[region]["valide"]:
            raise HTTPException(503, {"erreur": "résultats invalides, publication refusée",
                                      "details": [e for m in res[region]["modules"].values() for e in m.get("erreurs", [])]})
        return res[region]

    def _avec_etag(requete, obj):
        stable = {k: v for k, v in obj.items() if k != "timestamp_utc"}     # un redémarrage sans changement garde le même ETag
        etag = '"' + hashlib.sha256(json.dumps(stable, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32] + '"'
        entetes = {"ETag": etag, "Cache-Control": "private, no-cache"}
        if requete.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=entetes)
        return JSONResponse(obj, headers=entetes)

    def _paquet(region, langue):
        r = _region(region)
        try:
            return application.paquet(r["legal_constraints"], r.get("extension_provisoire"), cfg["_deploiement"], region, langue)
        except application.LangueIndisponible:
            raise HTTPException(404, f"langue indisponible ; disponibles : {sorted(r['legal_constraints']['payload']['consentement']['texte'])}")

    @app.get("/health", tags=["supervision"])
    def sante():
        return {"statut": "ok", "agent": "A1", "version": VERSION}

    @app.get("/ready", tags=["supervision"])
    def pret():
        invalides = sorted(r for r, x in res.items() if not x["valide"])
        return JSONResponse({"pret": not invalides, "regions_invalides": invalides}, 503 if invalides else 200)

    v1 = APIRouter(prefix="/v1", dependencies=[Depends(acces)])

    @v1.get("/agent", tags=["supervision"])
    def fiche():
        """Fiche pour le registre des agents tenu par A7."""
        return {"agent": "A1", "version": VERSION, "etat": "actif" if all(x["valide"] for x in res.values()) else "degrade",
                "actif_depuis_s": round(time.time() - demarrage), "messages_produits": ["legal_constraints"],
                "messages_verifies": cfg["_contrat"]["types_verifies"], "mode": cfg["_deploiement"]["mode"], "regions": sorted(res)}

    @v1.get("/regions", tags=["contraintes"])
    def regions():
        return [{"region": r, "libelle": x["libelle"], "valide": x["valide"], "langues": sorted(x["legal_constraints"]["payload"]["consentement"]["texte"]),
                 "version_contraintes": x["legal_constraints"]["payload"]["version_contraintes"]} for r, x in sorted(res.items())]

    @v1.get("/regions/{region}/contraintes", tags=["contraintes"])
    def contraintes(region: str, requete: Request):
        """Message legal_constraints du contrat commun. Accepte If-None-Match."""
        return _avec_etag(requete, _region(region)["legal_constraints"])

    @v1.get("/regions/{region}/extension", tags=["contraintes"])
    def extension(region: str, requete: Request):
        e = _region(region).get("extension_provisoire")
        if not e:
            raise HTTPException(404, "aucune extension pour cette région")
        return _avec_etag(requete, e)

    @v1.post("/regions/{region}/verifier", tags=["contraintes"], openapi_extra={"requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object"}}}}})
    async def verifier(region: str, requete: Request):
        """Vérifie un message infraction_detected ou alert_issued. Le message n'est ni conservé ni journalisé."""
        r = _region(region)
        corps = b""
        async for bloc in requete.stream():
            corps += bloc
            if len(corps) > TAILLE_MAX:
                raise HTTPException(413, f"message de plus de {TAILLE_MAX} octets")
        try:
            message = json.loads(corps)
        except (ValueError, RecursionError):
            raise HTTPException(400, "JSON invalide")
        if not isinstance(message, dict):
            raise HTTPException(400, "le message doit être un objet JSON")
        prep = application.preparation(r["legal_constraints"], cfg["_deploiement"], region)
        try:
            return verification.verifier(message, r["legal_constraints"], r.get("extension_provisoire"), cfg["_contrat"], prep)
        except RecursionError:
            raise HTTPException(400, "message trop imbriqué")

    @v1.get("/regions/{region}/application", tags=["application mobile"])
    def pour_application(region: str, langue: str, requete: Request):
        """Texte de consentement, règles de captation, infractions signalables et prérequis, dans une langue."""
        return _avec_etag(requete, _paquet(region, langue))

    @v1.get("/regions/{region}/ecran", tags=["application mobile"], response_class=HTMLResponse)
    def ecran(region: str, langue: str):
        """Écran de consentement prêt pour une WebView."""
        try:
            page = application.ecran(_paquet(region, langue), cfg["_libelles"])
        except application.LangueIndisponible:
            raise HTTPException(404, "libellés de l'écran absents pour cette langue")
        return HTMLResponse(page, headers={"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff"})

    @v1.get("/regions/{region}/resultats", tags=["étude"])
    def resultats(region: str):
        return {k: v for k, v in _region(region, publiable=False).items() if k not in ("legal_constraints", "extension_provisoire")}

    @v1.get("/regions/{region}/rapport", tags=["étude"], response_class=PlainTextResponse)
    def rapport_md(region: str):
        return PlainTextResponse(rapport.markdown(_region(region, publiable=False)), media_type="text/markdown; charset=utf-8")

    @v1.get("/regions/{region}/recherche", tags=["étude"])
    def rechercher(region: str, q: str, k: int = 5):
        """Recherche dans la base juridique ; chaque résultat renvoie sa source."""
        _region(region, publiable=False)
        return index[region].chercher(q[:300], max(1, min(k, 20)))

    @v1.get("/comparaison", tags=["étude"])
    def comparer(a: str, b: str):
        return comparaison.comparer(_region(a)["legal_constraints"], _region(b)["legal_constraints"])

    app.include_router(v1)

    # Anciennes routes du serveur simulé (0.8.0), gardées pour ne casser aucun agent déjà branché.
    ancien = APIRouter(dependencies=[Depends(acces)], deprecated=True, tags=["anciennes routes"])
    ancien.add_api_route("/regions", lambda: sorted(res), methods=["GET"])
    ancien.add_api_route("/legal_constraints/{region}", contraintes, methods=["GET"], name="ancien_contraintes")
    ancien.add_api_route("/extension_provisoire/{region}", extension, methods=["GET"], name="ancien_extension")
    ancien.add_api_route("/resultats/{region}", resultats, methods=["GET"], name="ancien_resultats")
    app.include_router(ancien)
    return app

def servir(cfg, hote="0.0.0.0", port=8080, sans_authentification=False):
    import uvicorn
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    app = creer_app(cfg, lire_jetons(os.environ.get("A1_JETONS")), sans_authentification)
    cert, cle = os.environ.get("A1_TLS_CERTIFICAT"), os.environ.get("A1_TLS_CLE")
    uvicorn.run(app, host=hote, port=port, access_log=False, server_header=False, ssl_certfile=cert, ssl_keyfile=cle)
