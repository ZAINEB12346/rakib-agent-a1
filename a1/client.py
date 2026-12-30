"""Client d'A1 pour les agents A2 à A7. Un seul fichier, bibliothèque standard uniquement : à copier dans l'autre agent.

    from client import ClientA1
    a1 = ClientA1("https://a1:8080", jeton, region="grand_tunis", cache="contraintes.json")
    if a1.infraction_signalable("franchissement_feu_rouge", "A3"): ...
    decision = a1.verifier(message)            # {"decision": "REFUSE" | "ACCEPTE_SOUS_CONDITIONS", ...}

Si A1 est injoignable, le client utilise la dernière copie locale. Sans copie, tout est interdit."""
import json, os, pathlib, ssl, urllib.error, urllib.request

class ClientA1:
    def __init__(self, url, jeton, region, cache=None, delai=5, contexte_ssl=None):
        self.url, self.jeton, self.region, self.delai = url.rstrip("/"), jeton, region, delai
        self.cache = pathlib.Path(cache) if cache else None
        self.ssl = contexte_ssl or ssl.create_default_context()
        self._msg = self._etag = None
        if self.cache and self.cache.exists():
            try:
                c = json.loads(self.cache.read_text(encoding="utf-8"))
                if c.get("region") == region:
                    self._msg, self._etag = c["message"], c["etag"]
            except (ValueError, KeyError):
                pass

    def _appel(self, chemin, corps=None, entetes=None):
        r = urllib.request.Request(f"{self.url}/v1/regions/{self.region}/{chemin}", data=None if corps is None else json.dumps(corps).encode("utf-8"),
                                   headers={"Authorization": f"Bearer {self.jeton}", "Content-Type": "application/json", **(entetes or {})})
        return urllib.request.urlopen(r, timeout=self.delai, context=self.ssl if self.url.startswith("https") else None)

    def actualiser(self):
        """True si les contraintes sont à jour, False si A1 est injoignable ou refuse de publier (copie locale conservée)."""
        try:
            with self._appel("contraintes", entetes={"If-None-Match": self._etag} if self._etag else None) as r:
                self._msg, self._etag = json.load(r), r.headers.get("ETag")
        except urllib.error.HTTPError as e:
            return e.code == 304
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError):
            return False
        if self.cache:
            tmp = self.cache.with_suffix(".tmp")
            tmp.write_text(json.dumps({"region": self.region, "etag": self._etag, "message": self._msg}, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.cache)
        return True

    def contraintes(self):
        if self._msg is None:
            self.actualiser()
        return self._msg["payload"] if self._msg else None

    def infraction_signalable(self, code, agent):
        p = self.contraintes()
        return bool(p) and any(i["code"] == code and i["signalable_mvp"] and agent in i["agents"] for i in p["infractions_signalables"]["liste"])

    def duree_max(self, categorie):
        """{"valeur", "unite", "declencheur"} ou None si la durée est inconnue : ne pas conserver."""
        p = self.contraintes()
        d = next((c["duree_max"] for c in p["conservation"] if c["categorie"] == categorie), None) if p else None
        return d if d and (d["valeur"] is not None or d["unite"] == "duree_projet") else None

    def verifier(self, message):
        try:
            with self._appel("verifier", corps=message) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError) as e:
            return {"decision": "REFUSE", "motifs": [{"code": "A1_INDISPONIBLE", "message": str(e), "regle": "restrictif par défaut"}], "obligations": []}
