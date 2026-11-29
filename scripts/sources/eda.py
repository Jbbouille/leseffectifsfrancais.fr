#!/usr/bin/env python3
"""Effectifs militaires d'après l'Agence européenne de défense -> data/src/eda.json

ATTENTION : série HISTORIQUE. Le dernier classeur de l'AED qui donne les effectifs
PAR PAYS est « EDA Collective and National Defence Data 2005-2017e » (fin 2018).
Les classeurs suivants (2017-2019 … 2025) ne contiennent plus que des dépenses.
Utile pour les pays hors OTAN (Autriche, Chypre, Irlande, Malte) jusqu'en 2017.

    python scripts/sources/eda.py

Dépendance : openpyxl. Cache dans .cache/ (même convention que build_data.py).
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

PAGE = "https://eda.europa.eu/publications-and-data/defence-data"
XLSX = ("https://eda.europa.eu/docs/default-source/documents/defence-data/"
        "eda-collective-and-national-defence-data-2005-2017e-(excel).xlsx")
LIGNE = "Total Military Personnel"
DEPUIS = 2008

# Nom des feuilles -> codes Eurostat. Le Danemark ne participait pas à l'AED.
FEUILLES = {
    "Austria": "AT", "Belgium": "BE", "Bulgaria": "BG", "Croatia": "HR", "Cyprus": "CY",
    "Czech Republic": "CZ", "Estonia": "EE", "Finland": "FI", "France": "FR", "Germany": "DE",
    "Greece": "EL", "Hungary": "HU", "Ireland": "IE", "Italy": "IT", "Latvia": "LV",
    "Lithuania": "LT", "Luxembourg": "LU", "Malta": "MT", "Netherlands": "NL", "Poland": "PL",
    "Portugal": "PT", "Romania": "RO", "Slovakia": "SK", "Slovenia": "SI", "Spain": "ES",
    "Sweden": "SE",
}
HORS_CHAMP = {"EDA-27", "United Kingdom"}
EXPOSANTS = "¹²³⁴⁵⁶⁷⁸⁹"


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
    inconnues = [n for n in wb.sheetnames if n not in FEUILLES and n not in HORS_CHAMP]
    if inconnues:
        sys.exit("Feuilles non reconnues : %s" % inconnues)
    series, notes_pays, annees = {}, {}, set()
    for nom, geo in FEUILLES.items():
        ws = wb[nom]
        colonnes = {}
        for c in ws[1][1:]:
            m = re.fullmatch(r"(20\d\d)\s*(e?)", str(c.value).strip()) if c.value is not None else None
            if m:
                colonnes[c.column] = (int(m.group(1)), m.group(2))
        ligne = renvois = None
        for r in ws.iter_rows(min_row=2):
            lib = r[0].value
            if isinstance(lib, str) and lib.strip().rstrip(EXPOSANTS).strip() == LIGNE:
                ligne, renvois = r, [x for x in lib.strip() if x in EXPOSANTS]
                break
        if ligne is None:
            sys.exit("Ligne « %s » introuvable dans la feuille %s" % (LIGNE, nom))
        s = {}
        for c in ligne[1:]:
            # « : » = non disponible, « c » = confidentiel : ignorés.
            if c.column in colonnes and isinstance(c.value, (int, float)):
                annee, est = colonnes[c.column]
                annees.add(annee)
                if annee >= DEPUIS:
                    s[str(annee)] = {"n": round(c.value), "f": est}
        if s:
            series[geo] = s
        # Notes de bas de feuille appelées par la ligne lue (texte original, en anglais).
        for r in ws.iter_rows(min_col=1, max_col=1):
            v = r[0].value
            if isinstance(v, str) and v.strip()[:1] in renvois:
                notes_pays.setdefault(geo, []).append(v.strip())
    maj = wb.properties.modified.date().isoformat()
    return series, notes_pays, sorted(annees), maj


def main():
    series, notes_pays, annees, maj = lire()
    fin = max(int(a) for s in series.values() for a in s)
    sortie = {
        "source": {
            "code": "AED, Defence Data",
            "titre": "EDA Collective and National Defence Data 2005-2017e (Agence européenne de défense)",
            "maj": maj,
            "vue": PAGE,
            "api": XLSX,
            "filtre": "une feuille par pays, ligne « %s » (nombre de personnes), colonnes %d à %d"
                      % (LIGNE, max(DEPUIS, annees[0]), fin),
        },
        "indicateurs": {
            "militaires": {
                "nom": "Militaires",
                "definition": "Total du personnel militaire déclaré par chaque État membre à l'Agence "
                              "européenne de défense (armée de terre, marine, armée de l'air et autres).",
                "notes": [
                    "Série historique : l'AED n'a plus publié d'effectifs par pays après ce classeur "
                    "(dernière année : %d, estimation). Ses classeurs plus récents ne contiennent que "
                    "des dépenses." % fin,
                    "Les forces de type gendarmerie figurent sur une ligne séparée et ne sont pas "
                    "comptées ici, sauf pour les premières années de certains pays : plusieurs séries "
                    "présentent donc des ruptures (gendarmerie, conscrits), détaillées pays par pays "
                    "dans « notes_pays » (texte original de la source).",
                    "Le Danemark ne participait pas à l'AED ; la Norvège, l'Islande et la Suisse n'en "
                    "sont pas membres. Les cellules « confidentiel » ou « non disponible » sont omises.",
                ],
                "notes_pays": {g: notes_pays[g] for g in sorted(notes_pays)},
                "series": {g: series[g] for g in sorted(series)},
            }
        },
    }
    SORTIE.mkdir(parents=True, exist_ok=True)
    (SORTIE / "eda.json").write_text(
        json.dumps(sortie, ensure_ascii=False, indent=1), encoding="utf-8")
    print("écrit : data/src/eda.json — %d pays, %d-%d, maj %s" % (
        len(series), max(DEPUIS, annees[0]), fin, maj), file=sys.stderr)


if __name__ == "__main__":
    main()
