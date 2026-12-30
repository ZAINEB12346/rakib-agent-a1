"""python3 -m a1.economie <parametres_economie.yaml> <resultats_impact.json> <sortie.json>"""
import json, sys, yaml
from .modele import executer
par, imp, sortie = sys.argv[1:4]
res = executer(yaml.safe_load(open(par, encoding="utf-8")), json.load(open(imp, encoding="utf-8")))
json.dump(res, open(sortie, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("ok", sortie)
