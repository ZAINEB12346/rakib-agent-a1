"""Lecture des fichiers statistiques publics de l'ONSR (dataXml/<dimension><annee>.xml).

Chaque fichier contient des totaux annuels (accidents, tués, blessés) pour une dimension :
gouvernorat, cause, heure, mois, route, implique. Aucune donnée individuelle.
Les libellés arabes sont conservés et traduits en français (traduction A1, à relire).
"""
import csv, re, pathlib

DIMENSIONS = ["gouvernorat", "cause", "heure", "mois", "route", "implique"]

TRADUCTION = {
    # gouvernorats
    "اريانة": "Ariana", "القصرين": "Kasserine", "القيروان": "Kairouan", "الكاف": "Le Kef", "المنستير": "Monastir",
    "المهدية": "Mahdia", "باجة": "Béja", "بنزرت": "Bizerte", "بنعروس": "Ben Arous", "تطاوين": "Tataouine",
    "توزر": "Tozeur", "تونس": "Tunis", "جندوبة": "Jendouba", "زغوان": "Zaghouan", "سليانة": "Siliana",
    "سوسة": "Sousse", "سيدي بوزيد": "Sidi Bouzid", "صفاقس": "Sfax", "قابس": "Gabès", "قبلي": "Kébili",
    "قفصة": "Gafsa", "مدنين": "Médenine", "منوبة": "Manouba", "نابل": "Nabeul",
    # causes
    "اختراق الضوء الاحمر": "Franchissement du feu rouge", "السرعة": "Vitesse",
    "السهو وعدم الانتباه": "Inattention", "السياقة بدون رخصة": "Conduite sans permis",
    "السياقة في حالة تعب": "Conduite en état de fatigue", "السياقة في حالة سكر": "Conduite en état d'ivresse",
    "السير الى الوراء": "Marche arrière", "السير في اتجاه محجر": "Circulation en sens interdit",
    "السير ليلا بدون انارة": "Circulation de nuit sans éclairage", "اللعب بالطريق العام": "Jeu sur la voie publique",
    "المجاوزة الممنوعة": "Dépassement interdit", "المداهمة": "Collision par l'arrière (talonnage)",
    "انفلاق عجلة": "Éclatement de pneu", "اهمال حدث": "Négligence envers un enfant",
    "تغيير اتجاه": "Changement de direction", "خلل فني": "Défaillance technique",
    "شق الطريق": "Traversée de la chaussée (piéton)", "طريق به انزلاق": "Chaussée glissante",
    "عبور السكة": "Franchissement de voie ferrée", "عدم احترام الاولوية": "Non-respect de la priorité",
    "عدم احترام علامة قف": "Non-respect du stop", "عدم ملازمة اليمين": "Non-maintien à droite",
    "فتح باب": "Ouverture de portière", "محاولة صعود او نزول": "Montée ou descente d'un véhicule",
    # routes
    "جهوية": "Route régionale", "حزامية": "Rocade", "داخل تجمع سكني": "En agglomération (autre)",
    "سريعة": "Voie express", "سيارة": "Autoroute", "شارع": "Avenue", "محلية": "Route locale",
    "مفترق": "Intersection", "نهج": "Rue", "وطنية": "Route nationale",
    # usagers impliqués
    "آلة الأشغال": "Engin de travaux", "إصطدام بحاجز": "Choc contre obstacle", "إنقلاب وسيلة": "Renversement de véhicule",
    "الجرار": "Tracteur", "الدراجة العادية": "Bicyclette", "الدراجة النارية": "Motocyclette",
    "السيارة الخفيفة": "Voiture légère", "الشاحنة الثقيلة": "Poids lourd", "الشاحنة الخفيفة": "Camionnette",
    "القطار": "Train", "المترجل": "Piéton", "المترو": "Métro", "حافلة النقل": "Bus", "سقوط راكب": "Chute de passager",
    "سيارة أجرة": "Taxi", "صدم حيوان": "Collision avec un animal",
    # mois
    "جانفي": "01-janvier", "فيفري": "02-février", "مارس": "03-mars", "افريل": "04-avril", "ماي": "05-mai",
    "جوان": "06-juin", "جويلية": "07-juillet", "اوت": "08-août", "سبتمبر": "09-septembre",
    "اكتوبر": "10-octobre", "نوفمبر": "11-novembre", "ديسمبر": "12-décembre",
}

_ITEM = re.compile(r"<labelle>(.*?)</labelle>\s*<accidents>(\d+)</accidents>\s*<tues>(\d+)</tues>\s*<blesses>(\d+)</blesses>", re.S)


def lire_fichier(chemin):
    texte = pathlib.Path(chemin).read_text(encoding="utf-8-sig", errors="strict")
    lignes = []
    for lib, acc, tues, bl in _ITEM.findall(texte):
        lib = lib.strip()
        if lib.count("-") == 1 and lib.replace("-", "").isdigit():  # tranche horaire "08-06" = 06h-08h
            fin, debut = lib.split("-")
            fr = f"{int(debut):02d}h-{int(fin):02d}h"
        else:
            fr = TRADUCTION.get(lib)
        lignes.append({"libelle_ar": lib, "libelle_fr": fr, "accidents": int(acc), "tues": int(tues), "blesses": int(bl)})
    return lignes


def construire_table(dossier, annees, sortie_csv):
    """Assemble tous les fichiers en une table longue ; signale les libellés non traduits."""
    lignes, non_traduits = [], set()
    for a in annees:
        for d in DIMENSIONS:
            f = pathlib.Path(dossier) / f"{d}{a}.xml"
            if not f.exists() or f.stat().st_size == 0:
                continue
            for l in lire_fichier(f):
                if l["libelle_fr"] is None:
                    non_traduits.add(l["libelle_ar"])
                lignes.append({"annee": a, "dimension": d, **l})
    with open(sortie_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["annee", "dimension", "libelle_ar", "libelle_fr", "accidents", "tues", "blesses"])
        w.writeheader(); w.writerows(lignes)
    return lignes, non_traduits
