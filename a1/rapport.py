"""Générateur de rapports : synthèse Markdown déterministe d'une exécution de l'agent."""

def _f(x, n=0):
    return f"{x:,.{n}f}".replace(",", " ").replace(".", ",") if isinstance(x, (int, float)) else str(x)

def markdown(res):
    m = res["modules"]
    l = [f"# RAKIB A1 · Exécution « {res['libelle']} »", "",
         "Aide à la décision, à valider par un juriste avant toute décision de déploiement. Les chiffres d'impact sont des projections.", ""]
    p = m["profil"]["resume"]
    l += ["## Profil", f"- Profil {p['profil_id']} v{p['version']} ({p['pays']}), {p['sources']} sources : {p['statuts_sources']}",
          f"- Erreurs de validation : {len(m['profil']['erreurs'])}", ""]
    if "profil_zone" in m:
        z = m["profil_zone"]["resume"]
        l += ["## Profil de zone", f"- {z['zone_id']} v{z['version']} ({', '.join(z['gouvernorats'])}) : {z['population']} hab., {z['tues_par_an']} tués/an, {z['tues_pour_100k']} pour 100 000",
              f"- Statut des valeurs : {z['statuts_valeurs']}", f"- Erreurs : {len(m['profil_zone']['erreurs'])}", ""]
    if "base_juridique" in m:
        b = m["base_juridique"]["resume"]
        l += ["## Base juridique", f"- {b}", f"- Erreurs : {len(m['base_juridique']['erreurs'])}", ""]
    c = m["contraintes"]["resume"]
    l += ["## Contraintes legal_constraints", f"- {c['regles']} règles, statuts {c['statuts']}, confiance {_f(c['confidence'], 2)}",
          f"- Extension provisoire A1 présente : {'oui' if c['extension_provisoire'] else 'non'}", f"- Erreurs : {len(m['contraintes']['erreurs'])}", ""]
    if "risques" in m:
        l += ["## Registre des risques", f"- Synthèse : {m['risques']['synthese']}"]
        l += [f"- {x['id']} ({x['niveau']}, {x['criticite']}) : {x['description']}" for x in m["risques"]["top5"]]
        l.append("")
    if "impact" in m:
        i = m["impact"]
        l += ["## Impact (projection sur 5 ans)", f"- Base de référence par an : {_f(i['base_reference_par_an']['accidents'])} accidents, {_f(i['base_reference_par_an']['tues'])} tués",
              f"- Tués évités : prudent {_f(i['tues_evites_5ans']['prudent'], 2)}, central {_f(i['tues_evites_5ans']['central'], 2)}, optimiste {_f(i['tues_evites_5ans']['optimiste'], 2)}",
              f"- Monte-Carlo (tués) : P5 {_f(i['monte_carlo_tues_5ans']['p05'], 2)}, P50 {_f(i['monte_carlo_tues_5ans']['p50'], 2)}, P95 {_f(i['monte_carlo_tues_5ans']['p95'], 2)}", ""]
    if "economie" in m:
        e = m["economie"]
        l += ["## Économie (pilote puis exploitation, 5 ans, adoption moyenne)", f"- Coût actualisé : {_f(e['cout_actualise'])} DT",
              f"- Seuil d'efficacité : {_f(e['seuil_efficacite'] * 100, 3)} % des victimes par an",
              f"- VAN : prudent {_f(e['van']['prudent'])} DT, central {_f(e['van']['central'])} DT, optimiste {_f(e['van']['optimiste'])} DT", ""]
    if "acceptabilite" in m:
        a = m["acceptabilite"]
        noms = {"intention_installer": "Installeraient l'application", "intention_signaler": "Signaleraient", "alerte_sans_changement": "Ne changeraient rien après une alerte",
                "accord_stats_municipalites": "Acceptent le partage de statistiques avec les municipalités"}
        l += [f"## Acceptabilité (enquête, n = {a['n']})", f"- Portée : {a['portee']}. {a['avertissement'][:1].upper() + a['avertissement'][1:]}.", f"- Répartition : {a['repartition']}"]
        l += [f"- {nom} : {_f(a['parametres'][k]['part'] * 100)} % (IC 95 % : {_f(a['parametres'][k]['ic95'][0] * 100)} à {_f(a['parametres'][k]['ic95'][1] * 100)} %)"
              for k, nom in noms.items() if a["parametres"].get(k, {}).get("part") is not None]
        l += ["- Intentions déclarées : elles ne modifient aucun paramètre du modèle d'impact.", ""]
    if res["non_executes"]:
        l += ["## Modules non exécutés (données manquantes)"] + [f"- {k} : {v}" for k, v in res["non_executes"].items()] + [""]
    l.append(f"Exécution {'valide' if res['valide'] else 'AVEC ERREURS'}.")
    return "\n".join(l) + "\n"
