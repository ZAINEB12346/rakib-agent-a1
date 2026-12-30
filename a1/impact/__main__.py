"""python3 -m a1.impact <table_onsr.csv> <parametres.yaml> <zones.yaml> <sortie.json>"""
import json, sys, yaml
from .modele import executer
table, par, zon, sortie = sys.argv[1:5]
params = yaml.safe_load(open(par, encoding="utf-8"))
zones = yaml.safe_load(open(zon, encoding="utf-8"))["zones"]
res = executer(table, params, zones, params["cout_par_victime_dt"]["valeur"])
json.dump(res, open(sortie, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("ok", sortie)
