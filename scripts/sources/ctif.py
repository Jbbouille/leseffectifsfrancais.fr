#!/usr/bin/env python3
"""Pompiers, volontaires compris : CTIF, « World Fire Statistics ».

Écrit data/src/ctif.json. Aucun chiffre n'est saisi à la main : tout est lu dans
le tableau 1.13 des rapports annuels du Center of Fire Statistics du CTIF (PDF).

    python scripts/sources/ctif.py

Dépendance : pdfplumber. Les PDF sont gardés dans .cache/.

Le tableau 1.13 donne, par pays, la « donnée la plus récente » d'une période
(2010-2024 pour le rapport n° 31) SANS préciser l'année de chaque ligne. L'année
est donc reconstituée : on relit le même tableau dans les rapports précédents et
on retient l'année de référence du premier rapport où le chiffre est apparu.
"""
import datetime
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

import pdfplumber

RACINE = Path(__file__).resolve().parent.parent.parent
CACHE = RACINE / ".cache"
SORTIE = RACINE / "data" / "src" / "ctif.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"}

VUE = "https://www.ctif.org/world-fire-statistics"
BASE = "https://www.ctif.org/sites/default/files/"
# Rapports lus, du plus récent au plus ancien (n° du rapport -> fichier).
RAPPORTS = [
    (31, "2026-06/CTIF_Report31_ERG.pdf"),
    (30, "2025-08/CTIF_Report30.pdf"),
    (29, "2024-06/CTIF_Report29_ERG.pdf"),
    (28, "2023-06/CTIF_Report28-ESG.pdf"),
    (27, "2022-08/CTIF_Report27_ESG_0.pdf"),
    (26, "2021-06/CTIF_Report26_0.pdf"),
    (25, "2020-06/CTIF_Report25.pdf"),
    (24, "2019-04/CTIF_Report24_ERG.pdf"),
    (23, "2018-06/CTIF_Report23_World_Fire_Statistics_2018_vs_2_0.pdf"),
    (22, "ctif_report22_world_fire_statistics_2017.pdf"),
    (21, "ctif_report21_world_fire_statistics_2016.pdf"),
]

# Noms du CTIF (en minuscules) -> code Eurostat. Seuls les pays du site.
NOMS = {
    "belgium": "BE", "bulgaria": "BG", "czech republic": "CZ", "czechia": "CZ",
    "denmark": "DK", "germany": "DE", "estonia": "EE", "ireland": "IE",
    "greece": "EL", "spain": "ES", "france": "FR", "croatia": "HR", "italy": "IT",
    "cyprus": "CY", "latvia": "LV", "lithuania": "LT", "luxemburg": "LU",
    "luxembourg": "LU", "hungary": "HU", "malta": "MT", "netherlands": "NL",
    "austria": "AT", "poland": "PL", "portugal": "PT", "romania": "RO",
    "slovenia": "SI", "slovakia": "SK", "finland": "FI", "sweden": "SE",
    "iceland": "IS", "norway": "NO", "switzerland": "CH",
}
COLONNES = ["pro", "partiel", "volontaires", "tous"]   # 4 dernières colonnes du tableau
TITRE = re.compile(r"Statistics of fire services in the countries of the World in "
                   r"(\d{4})-(\d{4}) \(most recent data\)")
NOMBRE = re.compile(r"^\d{1,3}( \d{3})*$|^\d+$")


def telecharger(url):
    CACHE.mkdir(exist_ok=True)
    f = CACHE / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".bin")
    if not f.exists():
        print("  GET", url[:110], file=sys.stderr)
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=180) as r:
            f.write_bytes(r.read())
    octets = f.read_bytes()
    assert octets[:5] == b"%PDF-", "pas un PDF : " + url
    return f


def bords_verticaux(page):
    """Abscisses des filets verticaux du tableau (bords de colonnes)."""
    xs = [r["x0"] for r in page.rects if r["width"] < 2 and r["height"] > 5]
    xs += [l["x0"] for l in page.lines if abs(l["x0"] - l["x1"]) < 1]
    bords = []
    for x in sorted(xs):
        if not bords or x - bords[-1] > 4:
            bords.append(x)
    return bords


def lignes_de(page, bords):
    """Lignes de la page, découpées en cellules d'après les filets verticaux."""
    mots = page.extract_words(x_tolerance=1.5, y_tolerance=2)
    milieu = lambda m: (m["top"] + m["bottom"]) / 2
    lignes = []
    for m in sorted(mots, key=milieu):      # nouvelle ligne si l'ordonnée saute de plus de 3 pt
        if lignes and milieu(m) - milieu(lignes[-1][-1]) <= 3:
            lignes[-1].append(m)
        else:
            lignes.append([m])
    for ligne in lignes:
        cellules = [[] for _ in range(len(bords) - 1)]
        for m in sorted(ligne, key=lambda m: m["x0"]):
            c = (m["x0"] + m["x1"]) / 2
            for i in range(len(bords) - 1):
                if bords[i] - 1 <= c < bords[i + 1] + 1:
                    cellules[i].append(m["text"])
                    break
        yield [" ".join(c) for c in cellules]


def entier(cellule, contexte):
    """'1 028 021' -> 1028021 ; '-' ou vide -> None (non renseigné)."""
    if cellule in ("-", "", "–", "—"):
        return None
    assert NOMBRE.match(cellule), "cellule illisible %r (%s)" % (cellule, contexte)
    return int(cellule.replace(" ", ""))


def lire_tableau(numero, chemin, strict):
    """Lit le tableau « Statistics of fire services in the countries ».

    Renvoie (année de référence, {nom en minuscules: {colonne: entier ou None}}, date du PDF).
    strict : contrôles complets (rapport dont les chiffres sont publiés).
    """
    ctx = "rapport %d" % numero
    with pdfplumber.open(chemin) as pdf:
        date = (pdf.metadata.get("CreationDate") or "")[2:10]
        debut = [i for i, p in enumerate(pdf.pages) if TITRE.search(p.extract_text() or "")]
        assert len(debut) == 1, "%s : tableau des effectifs trouvé %d fois" % (ctx, len(debut))
        i = debut[0]
        texte = pdf.pages[i].extract_text()
        annee = int(TITRE.search(texte).group(2))
        assert annee == numero + 1993, "%s : année de référence inattendue %d" % (ctx, annee)
        if strict:
            assert "Table/Cuadro/Tabelle 1.13" in texte, ctx + " : numéro de tableau changé"
            assert re.search(r"career part time volunt\. total", texte), ctx + " : en-têtes changés"
        pays, somme, fin, attendu = {}, None, False, 1
        for page in pdf.pages[i:i + 3]:
            bords = bords_verticaux(page)
            if len(bords) != 11:      # №, pays, population, casernes, engins, échelles, 4 effectifs
                assert page is not pdf.pages[i], "%s : %d filets verticaux au lieu de 11" % (ctx, len(bords))
                break
            for c in lignes_de(page, bords):
                if c[0] == "" and (c[1] in ("∑", "Σ") or c[1].startswith("Total/")):
                    fin = True                      # ligne de total : fin du tableau
                    if c[-1]:
                        somme = [entier(x, ctx + " somme") for x in c[-4:]]
                if fin or not c[0].isdigit():
                    continue
                assert int(c[0]) == attendu, "%s : ligne %s au lieu de %d" % (ctx, c[0], attendu)
                attendu += 1
                nom = c[1].strip().lower()
                assert nom and nom not in pays, "%s : pays vide ou en double %r" % (ctx, nom)
                pays[nom] = {k: entier(x, "%s, %s" % (ctx, nom)) for k, x in zip(COLONNES, c[-4:])}
            if fin:
                break
    assert fin, ctx + " : ligne de total introuvable (fin du tableau)"
    assert len(pays) >= 40, "%s : seulement %d pays lus" % (ctx, len(pays))
    if strict:
        assert somme, ctx + " : ligne de total (∑) introuvable"
        for j, k in enumerate(COLONNES):
            total = sum(v[k] or 0 for v in pays.values())
            assert total == somme[j], "%s : somme de la colonne %s = %d, le PDF indique %d" % (
                ctx, k, total, somme[j])
        for nom, v in pays.items():
            if v["tous"] is not None:
                parties = sum(v[k] or 0 for k in COLONNES[:3])
                assert parties == v["tous"], "%s, %s : %d ≠ total %d" % (ctx, nom, parties, v["tous"])
        assert re.fullmatch(r"\d{8}", date), ctx + " : date du PDF illisible"
    return annee, pays, date


def par_code(pays):
    d = {}
    for nom, v in pays.items():
        if nom in NOMS:
            assert NOMS[nom] not in d, "pays en double : " + nom
            d[NOMS[nom]] = v
    return d


def main():
    lus, date = [], None
    for n, (numero, fichier) in enumerate(RAPPORTS):
        chemin = telecharger(BASE + fichier)
        # Les anciens rapports ne servent qu'à dater : leur lecture (lente) est gardée en cache.
        memo = chemin.with_suffix(".ctif.json")
        if n and memo.exists():
            annee, pays, d = json.loads(memo.read_text(encoding="utf-8"))
        else:
            annee, pays, d = lire_tableau(numero, chemin, strict=(n == 0))
            if n:
                memo.write_text(json.dumps([annee, pays, d], ensure_ascii=False), encoding="utf-8")
        date = date or d
        lus.append((annee, par_code(pays), numero))
    annee0, courant, numero0 = lus[0]
    assert len(courant) >= 25, "seulement %d pays du site dans le tableau" % len(courant)
    for g in ("FR", "DE", "PL", "AT", "IT", "SE"):
        assert g in courant, "pays attendu absent : " + g

    plus_ancien = lus[-1][0]
    series = {k: {} for k in COLONNES}
    for geo in sorted(courant):
        for k in reversed(COLONNES):        # le total d'abord : il date les zéros
            v = courant[geo][k]
            if v is None:
                continue
            if v == 0 and geo in series["tous"]:
                series[k][geo] = {a: {"n": 0, "f": x["f"]} for a, x in series["tous"][geo].items()}
                continue
            # Année = année de référence du premier rapport où ce chiffre figure.
            annee = annee0
            for a, autres, _ in lus[1:]:
                if geo in autres and autres[geo][k] == v:
                    annee = a
                else:
                    break
            series[k][geo] = {str(annee): {"n": v, "f": "u" if annee == plus_ancien else ""}}

    note_annee = (
        "Année reconstituée : le tableau donne « la donnée la plus récente » de 2010-%d sans "
        "dater chaque pays. On retient l'année de référence du premier rapport CTIF (n° %d à %d "
        "relus) où le chiffre apparaît ; l'année réelle peut être antérieure d'un an ou deux. "
        "Drapeau « u » : chiffre déjà présent dans le plus ancien rapport relu (données de %d "
        "ou avant)." % (annee0, lus[-1][2], numero0, plus_ancien))
    note_def = (
        "Chiffres déclarés par les correspondants nationaux du CTIF, sans définition harmonisée : "
        "selon les pays, les volontaires comptent tous les membres des corps ou associations "
        "(Autriche, Slovénie, Pologne, Allemagne) ou seulement les volontaires opérationnels.")
    note_partiel = (
        "Les pompiers à temps partiel rémunérés (colonne « part time » : Suède, Danemark, Norvège, "
        "Irlande, Finlande, Pays-Bas…) sont comptés dans le total mais ni dans les professionnels "
        "ni dans les volontaires.")
    vide = "Un tiret dans le tableau (non renseigné) n'est pas repris ; un zéro l'est."
    indicateurs = {
        "pompiers_tous": {
            "nom": "Pompiers, volontaires compris",
            "definition": "Ensemble des sapeurs-pompiers déclarés au CTIF : professionnels à temps "
                          "plein, temps partiel et volontaires (colonne « total » du tableau 1.13).",
            "notes": [note_def, note_partiel, note_annee],
            "series": series["tous"]},
        "pompiers_pro": {
            "nom": "Pompiers professionnels",
            "definition": "Sapeurs-pompiers professionnels à temps plein (colonne « career »), "
                          "militaires compris quand le pays les déclare (France).",
            "notes": [note_def, note_annee, vide],
            "series": series["pro"]},
        "pompiers_volontaires": {
            "nom": "Pompiers volontaires",
            "definition": "Sapeurs-pompiers volontaires (colonne « volunt. »).",
            "notes": [note_def, note_partiel, note_annee, vide],
            "series": series["volontaires"]},
        "pompiers_temps_partiel": {
            "nom": "Pompiers à temps partiel",
            "definition": "Sapeurs-pompiers à temps partiel rémunérés (colonne « part time »).",
            "notes": [note_def, note_annee, vide],
            "series": series["partiel"]},
    }
    maj = datetime.date(int(date[:4]), int(date[4:6]), int(date[6:8])).isoformat()
    sortie = {
        "source": {
            "code": "CTIF-WFS-%d" % numero0,
            "titre": "CTIF, Center of Fire Statistics — World Fire Statistics, rapport n° %d "
                     "(données %d)" % (numero0, annee0),
            "maj": maj,
            "vue": VUE,
            "api": BASE + RAPPORTS[0][1],
            "filtre": "PDF, tableau 1.13 « Statistics of fire services in the countries of the "
                      "World in 2010-%d (most recent data) », colonnes career / part time / "
                      "volunt. / total ; même tableau des rapports n° %d à %d pour dater les "
                      "chiffres" % (annee0, lus[-1][2], numero0 - 1),
        },
        "indicateurs": indicateurs,
    }
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    SORTIE.write_text(json.dumps(sortie, ensure_ascii=False, indent=1), encoding="utf-8")

    print("%s : %d pays (%s)" % (SORTIE.relative_to(RACINE), len(courant), " ".join(sorted(courant))),
          file=sys.stderr)
    for geo in sorted(courant):
        print("  " + geo + "  " + "  ".join(
            "%s %s" % (k, "%d (%s%s)" % (x["n"], a, x["f"]) if series[k].get(geo) else "-")
            for k in COLONNES
            for a, x in (list(series[k].get(geo, {"": {"n": 0, "f": ""}}).items())[0],)),
            file=sys.stderr)


if __name__ == "__main__":
    main()
