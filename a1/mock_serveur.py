"""Mock opérationnel : sert les messages legal_constraints aux autres agents (HTTP, bibliothèque standard).
GET /health ; GET /regions ; GET /legal_constraints/<region> ; GET /extension_provisoire/<region> ; GET /resultats/<region>."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import agent

def application(cfg):
    cache = {}
    def resultat(region):
        if region not in cache:
            cache[region] = agent.executer(cfg, region)
        return cache[region]
    class H(BaseHTTPRequestHandler):
        def _json(self, code, obj):
            b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        def do_GET(self):
            parties = [p for p in self.path.split("?")[0].split("/") if p]
            if parties == ["health"]:
                return self._json(200, {"statut": "ok", "agent": "A1"})
            if parties == ["regions"]:
                return self._json(200, sorted(cfg["regions"]))
            if len(parties) == 2 and parties[0] in ("legal_constraints", "resultats", "extension_provisoire"):
                if parties[1] not in cfg["regions"]:
                    return self._json(404, {"erreur": "région inconnue"})
                r = resultat(parties[1])
                if parties[0] == "legal_constraints":
                    if r["modules"]["contraintes"]["erreurs"]:
                        return self._json(503, {"erreur": "contraintes invalides, publication refusée", "details": r["modules"]["contraintes"]["erreurs"]})
                    return self._json(200, r["legal_constraints"])
                if parties[0] == "extension_provisoire":
                    return self._json(200 if r.get("extension_provisoire") else 404, r.get("extension_provisoire") or {"erreur": "aucune extension"})
                return self._json(200, {k: v for k, v in r.items() if k not in ("legal_constraints", "extension_provisoire")})
            return self._json(404, {"erreur": "route inconnue"})
        def log_message(self, *a):
            pass
    return H

def servir(cfg, hote="0.0.0.0", port=8080):
    ThreadingHTTPServer((hote, port), application(cfg)).serve_forever()
