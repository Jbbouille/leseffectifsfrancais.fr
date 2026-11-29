#!/usr/bin/env python3
"""Effectifs militaires d'après l'OTAN -> data/src/otan.json

Lit le tableau 7 (« Military personnel », milliers) du classeur Excel qui
accompagne le rapport annuel « Defence Expenditure of NATO Countries ».
Aucun chiffre n'est saisi à la main.

    python scripts/sources/otan.py

Dépendance : openpyxl. Le classeur est gardé dans .cache/ (même convention que
scripts/build_data.py) ; supprimer le fichier pour forcer un nouveau téléchargement.
"""
import hashlib
import io
import json
import re
import sys
import urllib.request
from pathlib import Path

import openpyxl

RACINE = Path(__file__).resolve().parent.parent.parent
CACHE = RACINE / ".cache"
SORTIE = RACINE / "data" / "src"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"}

# Édition 2026 (publiée en juillet 2026). Pour l'édition suivante, changer l'année dans l'URL.
XLSX = "https://www.nato.int/content/dam/nato/webready/documents/finance/def-exp-2026-en.xlsx"
PDF = "https://www.nato.int/content/dam/nato/webready/documents/finance/def-exp-2026-en.pdf"
FEUILLE = "Table 7"
DEPUIS = 2008

# Libellés du classeur -> codes Eurostat (pays du dictionnaire PAYS de build_data.py).
# L'Islande (sans forces armées), l'Autriche, Chypre, l'Irlande, Malte et la Suisse
# (non membres de l'OTAN) ne figurent pas dans le tableau.
NOM_OTAN = {
    "Belgium": "BE", "Bulgaria": "BG", "Czechia": "CZ", "Czech Republic": "CZ",
    "Denmark": "DK", "Germany": "DE", "Estonia": "EE", "Greece": "EL", "Spain": "ES",
    "France": "FR", "Croatia": "HR", "Italy": "IT", "Latvia": "LV", "Lithuania": "LT",
    "Luxembourg": "LU", "Hungary": "HU", "Netherlands": "NL", "Poland": "PL",
    "Portugal": "PT", "Romania": "RO", "Slovenia": "SI", "Slovak Republic": "SK",
    "Slovakia": "SK", "Finland": "FI", "Sweden": "SE", "Norway": "NO", "Iceland": "IS",
}
HORS_CHAMP = {"Albania", "Canada", "Montenegro", "North Macedonia", "Türkiye", "Turkey",
              "United Kingdom", "United States", "NATO Europe and Canada", "NATO Total"}


def telecharger(url):
    CACHE.mkdir(exist_ok=True)
    f = CACHE / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".bin")
    if not f.exists():
        print("  GET", url[:110], file=sys.stderr)
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=90) as r:
            f.write_bytes(r.read())
    return f.read_bytes()


def lire():
    wb = openpyxl.load_workbook(io.BytesIO(telecharger(XLSX)), data_only=True)
    ws = wb[FEUILLE]
    titre = str(ws["A1"].value).strip()
    unite = str(ws["A2"].value).strip()
    if "Military personnel" not in titre or unite != "Thousands":
        sys.exit("Feuille inattendue : %r / %r" % (titre, unite))

    # Ligne d'en-tête : celle qui contient les années (entiers, ou « 2025e » pour une estimation).
    colonnes, ligne_entete = {}, None
    for ligne in ws.iter_rows(min_row=1, max_row=10):
        trouve = {}
        for c in ligne[1:]:
            m = re.fullmatch(r"(20\d\d)\s*(e?)", str(c.value).strip()) if c.value is not None else None
            if m:
                trouve[c.column] = (int(m.group(1)), m.group(2))
        if len(trouve) >= 5:
            colonnes, ligne_entete = trouve, ligne[0].row
            break
    if not colonnes:
        sys.exit("En-tête des années introuvable")

    series, inconnus, note = {}, [], ""
    for ligne in ws.iter_rows(min_row=ligne_entete + 1):
        nom = ligne[0].value
        if not isinstance(nom, str) or not nom.strip():
            continue
        nom = nom.strip()
        if nom.startswith("Note"):
            note = nom
            continue
        nom = nom.rstrip("*").strip()
        if nom in HORS_CHAMP:
            continue
        if nom not in NOM_OTAN:
            inconnus.append(nom)
            continue
        s = {}
        for c in ligne[1:]:
            if c.column in colonnes and isinstance(c.value, (int, float)):
                annee, est = colonnes[c.column]
                if annee >= DEPUIS:
                    s[str(annee)] = {"n": round(c.value * 1000), "f": est}
        if s:
            series[NOM_OTAN[nom]] = s
    if inconnus:
        sys.exit("Libellés non reconnus dans le classeur : %s" % inconnus)

    annees = sorted(a for a, _ in colonnes.values())
    estimees = sorted(a for a, e in colonnes.values() if e)
    maj = wb.properties.modified.date().isoformat()
    return series, titre, unite, annees, estimees, maj, note


def main():
    series, titre, unite, annees, estimees, maj, note = lire()
    notes = [
        "Effectif en temps de paix déclaré par chaque pays à l'OTAN ; les réserves entraînées, "
        "même tenues à haut niveau de disponibilité, ne sont pas comptées.",
        "Les forces de type gendarmerie ne sont comptées que pour la part entraînée, équipée et "
        "déployable comme une force militaire (définition OTAN des « autres forces »). Le chiffre "
        "français est du même ordre que celui des seules armées : la gendarmerie nationale n'y est "
        "donc pas, à la différence de la série de la Banque mondiale utilisée auparavant.",
        "La place des conscrits et des forces territoriales de volontaires varie selon les pays : "
        "la comparaison reste indicative.",
        "Le classeur publie les effectifs en milliers avec une décimale : les valeurs sont "
        "arrondies à la centaine.",
        "Pays absents du tableau : Autriche, Chypre, Irlande, Malte et Suisse (non membres de "
        "l'OTAN) ; Islande (pas de forces armées).",
    ]
    if estimees:
        notes.insert(0, "Les valeurs %s sont des estimations (marquées « e »)."
                     % " et ".join(str(a) for a in estimees))
    sortie = {
        "source": {
            "code": "OTAN, tableau 7",
            "titre": "Defence Expenditure of NATO Countries (%d-%d) — %s" % (annees[0], annees[-1], titre),
            "maj": maj,
            "vue": PDF,
            "api": XLSX,
            "filtre": "classeur joint au rapport, feuille « %s », lignes par pays, colonnes %d à %d "
                      "(unité : %s = milliers de personnes)" % (FEUILLE, annees[0], annees[-1], unite),
            "note_source": note,
        },
        "indicateurs": {
            "militaires": {
                "nom": "Militaires",
                "definition": "Personnel militaire : effectif des forces armées en temps de paix, tel que "
                              "déclaré à l'OTAN par chaque pays membre, hors réserves entraînées.",
                "notes": notes,
                "series": {g: series[g] for g in sorted(series)},
            }
        },
    }
    SORTIE.mkdir(parents=True, exist_ok=True)
    (SORTIE / "otan.json").write_text(
        json.dumps(sortie, ensure_ascii=False, indent=1), encoding="utf-8")
    fr = series.get("FR", {})
    der = max(fr) if fr else None
    print("écrit : data/src/otan.json — %d pays, %d-%d, maj %s ; FR %s : %s%s" % (
        len(series), annees[0], annees[-1], maj, der, fr[der]["n"] if der else None,
        " (e)" if der and fr[der]["f"] else ""), file=sys.stderr)


if __name__ == "__main__":
    main()
