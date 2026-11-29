#!/usr/bin/env python3
"""Justice : données CEPEJ (Conseil de l'Europe) -> data/src/cepej.json

    python scripts/sources/cepej.py

Aucun chiffre n'est saisi à la main. Fichier lu : le classeur Excel « données
quantitatives » du tableau de bord de la justice dans l'UE (Commission
européenne), dont les figures « Number of judges » et « Number of lawyers »
reprennent l'étude annuelle que la CEPEJ réalise pour la Commission.

POURQUOI PAS CEPEJ-STAT DIRECTEMENT ? (constat du 2026-11-29)
  - CEPEJ-STAT n'est plus qu'une série de tableaux de bord Tableau Public
    (public.tableau.com/app/profile/cepej) dont l'export de données est
    désactivé par la CEPEJ (allowDataAccess = false) : ni CSV, ni classeur.
  - Aucun fichier Excel « open data » n'est lié depuis coe.int/cepej ; les
    réponses des pays et les rapports sont des PDF sur rm.coe.int, qui répond
    503 aux clients non-navigateur.
  Conséquences, assumées plutôt que contournées :
  - valeurs en TAUX pour 100 000 habitants (le fichier ne donne pas les
    effectifs absolus) -> champ "unite" de chaque indicateur ;
  - UE à 27 seulement (pas IS, NO, CH) ;
  - procureurs et personnels non-juges ABSENTS du fichier : indicateurs
    présents dans le JSON mais avec "series" vide.

Dépendance : openpyxl. Le téléchargement est gardé dans .cache/.
"""
import hashlib
import io
import json
import re
import sys
import urllib.request
import warnings
import zipfile
from pathlib import Path

import openpyxl

RACINE = Path(__file__).resolve().parent.parent.parent
CACHE = RACINE / ".cache"
SORTIE = RACINE / "data" / "src" / "cepej.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"}

VUE = ("https://commission.europa.eu/strategy-and-policy/policies/justice-and-fundamental-rights/"
       "upholding-rule-law/eu-justice-scoreboard_en")
URL = ("https://commission.europa.eu/document/download/926bcd02-9354-4517-889a-557aae16b189_en"
       "?filename=2026_EUJS_quantitative.zip")

# Mêmes codes que PAYS dans scripts/build_data.py (codes Eurostat, Grèce = EL).
PAYS = ["BE", "BG", "CZ", "DK", "DE", "EE", "IE", "EL", "ES", "FR", "HR", "IT", "CY", "LV",
        "LT", "LU", "HU", "MT", "NL", "AT", "PL", "PT", "RO", "SI", "SK", "FI", "SE",
        "IS", "NO", "CH"]

UNITE = "pour 100 000 habitants"
ABSENT = ("Non publié dans un fichier lisible par machine : CEPEJ-STAT (Tableau Public) a l'export "
          "désactivé et le classeur du tableau de bord de la justice dans l'UE ne contient pas cette "
          "figure. Séries laissées vides plutôt que saisies à la main.")

# cle -> (motif du nom de feuille, mot attendu dans le titre, métadonnées)
INDICATEURS = {
    "juges": (r"^Fig\(\d+\)Judges$", "judges", {
        "nom": "Juges professionnels",
        "definition": "Juges professionnels siégeant en juridiction, en équivalent temps plein (ETP), "
                      "postes effectivement pourvus au 31 décembre, toutes instances confondues, "
                      "selon la méthodologie CEPEJ. Valeur publiée pour 100 000 habitants "
                      "(population retenue par la CEPEJ).",
        "notes": [
            "Taux pour 100 000 habitants, pas un effectif : le fichier ne donne pas les nombres absolus.",
            "Hors juges non professionnels (conseillers prud'homaux, juges consulaires, échevins, "
            "magistrates) et hors Rechtspfleger / greffiers à compétences juridictionnelles.",
            "Ruptures visibles dans le fichier : Autriche à partir de 2016 (périmètre élargi), "
            "Grèce (périmètre variable selon les années).",
            "Pas de donnée 2011 ; UE à 27 seulement.",
        ],
        "question": "Q46 de la grille d'évaluation CEPEJ (juges professionnels, ETP)",
    }),
    "avocats": (r"^Fig\(\d+\)Lawyers$", "lawyers", {
        "nom": "Avocats",
        "definition": "Avocats au sens de la recommandation Rec(2000)21 du Conseil de l'Europe : "
                      "personnes qualifiées et habilitées par le droit national à plaider, agir au nom "
                      "de leurs clients et les représenter en justice. Nombre de personnes (pas des ETP), "
                      "publié pour 100 000 habitants.",
        "notes": [
            "Taux pour 100 000 habitants, pas un effectif : le fichier ne donne pas les nombres absolus.",
            "Personnes inscrites, quelle que soit leur activité réelle ; le périmètre national varie "
            "(solicitors et barristers, avocats salariés, stagiaires, conseils juridiques).",
            "Ruptures visibles dans le fichier : Finlande 2015, Hongrie 2022, Lituanie 2018.",
            "Pas de donnée 2011 ; UE à 27 seulement.",
        ],
        "question": "Q146 de la grille d'évaluation CEPEJ (nombre d'avocats)",
    }),
}
VIDES = {
    "procureurs": {
        "nom": "Procureurs",
        "definition": "Magistrats du parquet (procureurs), en équivalent temps plein, selon la CEPEJ.",
        "notes": [ABSENT,
                  "À lire avec prudence quand la donnée existera : les attributions du parquet "
                  "diffèrent fortement d'un pays à l'autre, et certains pays ont en plus des agents "
                  "exerçant des fonctions de poursuite (police, Amtsanwälte...)."],
        "question": "Q55 de la grille d'évaluation CEPEJ (procureurs, ETP)",
    },
    "greffiers": {
        "nom": "Personnels non-juges des tribunaux",
        "definition": "Personnels non-juges travaillant dans les tribunaux, en équivalent temps plein, "
                      "selon la CEPEJ : Rechtspfleger, assistants des juges (greffiers), personnel "
                      "administratif, personnel technique et autres.",
        "notes": [ABSENT,
                  "Catégorie plus large que les seuls greffiers ; inclut les Rechtspfleger (Allemagne, "
                  "Autriche...) qui rendent des décisions ailleurs confiées à des juges."],
        "question": "Q52 de la grille d'évaluation CEPEJ (personnels non-juges, ETP)",
    },
}


def telecharger(url):
    CACHE.mkdir(exist_ok=True)
    f = CACHE / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".bin")
    if not f.exists():
        print("  GET", url[:110], file=sys.stderr)
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=120) as r:
            f.write_bytes(r.read())
    return f.read_bytes()


def nombre(v):
    """Valeur numérique de la cellule, ou None (vide, '-', 'NA', 'NAP'...)."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip().replace(",", "."))
    except ValueError:
        return None


def lire_figure(classeur, motif, mot):
    feuilles = [n for n in classeur.sheetnames if re.match(motif, n.strip())]
    if len(feuilles) != 1:
        sys.exit("cepej : feuille %r introuvable ou ambiguë : %r" % (motif, feuilles))
    ws = classeur[feuilles[0]]
    lignes = list(ws.iter_rows(values_only=True))
    titre = str(lignes[0][0] or "")
    bas = titre.lower()
    if mot not in bas or "per 100 000 inhabitants" not in bas or "cepej" not in bas:
        sys.exit("cepej : titre inattendu pour %s : %r" % (feuilles[0], titre))
    i_ent = next(i for i, l in enumerate(lignes) if l[:3] == ("CC No", "CC", "CC Name"))
    annees = {j: str(c).strip() for j, c in enumerate(lignes[i_ent])
              if c is not None and re.fullmatch(r"(19|20)\d\d", str(c).strip())}
    series = {}
    for l in lignes[i_ent + 1:]:
        code = str(l[1] or "").strip()
        if code not in PAYS:
            continue
        for j, an in annees.items():
            v = nombre(l[j])
            if v is not None and v > 0:
                series.setdefault(code, {})[an] = {"n": round(v, 2), "f": ""}
    return feuilles[0], titre, series


def main():
    archive = zipfile.ZipFile(io.BytesIO(telecharger(URL)))
    noms = [n for n in archive.namelist() if n.lower().endswith(".xlsx")]
    if len(noms) != 1:
        sys.exit("cepej : classeur attendu dans l'archive, trouvé %r" % noms)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # extensions de mise en forme non gérées par openpyxl
        classeur = openpyxl.load_workbook(io.BytesIO(archive.read(noms[0])), data_only=True)
    maj = classeur.properties.modified

    indicateurs, lues = {}, []
    for cle, (motif, mot, meta) in INDICATEURS.items():
        feuille, titre, series = lire_figure(classeur, motif, mot)
        lues.append(feuille)
        indicateurs[cle] = {**meta, "unite": UNITE, "titre_source": titre, "series": series}
    for cle, meta in VIDES.items():
        indicateurs[cle] = {**meta, "unite": UNITE, "series": {}}
    ordre = ["juges", "procureurs", "greffiers", "avocats"]

    sortie = {
        "source": {
            "code": "CEPEJ-EUJS-2026",
            "titre": "Étude de la CEPEJ pour le tableau de bord 2026 de la justice dans l'UE "
                     "(Commission européenne) - données quantitatives",
            "maj": maj.strftime("%Y-%m-%d") if maj else "",
            "vue": VUE,
            "api": URL,
            "filtre": "classeur %s ; feuilles %s ; colonnes annuelles 2010 à 2024 ; "
                      "lignes des pays de l'UE à 27" % (noms[0], ", ".join(lues)),
        },
        "indicateurs": {k: indicateurs[k] for k in ordre},
    }
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    SORTIE.write_text(json.dumps(sortie, ensure_ascii=False, indent=1), encoding="utf-8")

    for k in ordre:
        s = indicateurs[k]["series"]
        annees = sorted({a for p in s.values() for a in p})
        manquants = [p for p in PAYS if p not in s]
        print("%-10s %2d pays, %s, absents : %s" % (
            k, len(s), (annees[0] + "-" + annees[-1]) if annees else "aucune année",
            " ".join(manquants) or "aucun"))
    print("->", SORTIE)


if __name__ == "__main__":
    main()
