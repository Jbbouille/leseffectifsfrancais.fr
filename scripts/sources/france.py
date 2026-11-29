#!/usr/bin/env python3
"""Chiffres nationaux français, à afficher en regard des valeurs européennes.

Écrit data/src/france.json : pour chaque métier du site, le ou les effectifs
publiés par l'organisme producteur français (DREES, Insee, DGAFP, DEPP, MESR,
ministères de la Justice, des Armées et de l'Intérieur).

Aucun chiffre n'est saisi à la main : chaque valeur est lue dans un fichier
officiel téléchargé (xlsx, ods, xls, API Opendatasoft ; une page HTML pour les
pompiers, faute de mieux). Chaque lecture vérifie les libellés de ligne et de
colonne : si un fichier change de forme, la source échoue au lieu de lire la
mauvaise cellule.

    python scripts/sources/france.py

Dépendance : openpyxl. Les .ods et .xls sont lus avec la bibliothèque standard.
Le site interieur.gouv.fr refuse Python (403) : pour lui seul, repli sur la commande curl.
Les réponses sont gardées dans .cache/ (même convention que build_data.py).
"""
import hashlib
import html
import io
import json
import re
import shutil
import struct
import subprocess
import sys
import traceback
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import openpyxl

RACINE = Path(__file__).resolve().parent.parent.parent
CACHE = RACINE / ".cache"
SORTIE = RACINE / "data" / "src"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
      "Accept-Language": "fr-FR,fr;q=0.9"}

NATIONAL = {}
ECHECS = []


# --------------------------------------------------------------------------
# Outils
# --------------------------------------------------------------------------

def telecharger(url):
    CACHE.mkdir(exist_ok=True)
    f = CACHE / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".bin")
    if not f.exists():
        print("  GET", url[:110], file=sys.stderr)
        req = urllib.request.Request(url, headers=UA)
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                f.write_bytes(r.read())
        except urllib.error.HTTPError as e:
            # interieur.gouv.fr refuse la connexion TLS de Python (403) mais accepte celle de curl en TLS 1.2.
            if e.code != 403 or not shutil.which("curl"):
                raise
            print("  403 avec urllib, nouvel essai avec curl", file=sys.stderr)
            r = subprocess.run(["curl", "-sS", "-L", "--fail", "--compressed", "--tls-max", "1.2", "--max-time", "180",
                                "-A", UA["User-Agent"], url], capture_output=True, check=True)
            f.write_bytes(r.stdout)
    return f.read_bytes()


def classeur(octets, **options):
    return openpyxl.load_workbook(io.BytesIO(octets), data_only=True, **options)


def nombre(v):
    """Convertit une cellule en nombre (« 1 815,2 » compris). None si ce n'en est pas un."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[\s  ]", "", str(v)).replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def texte(v):
    return re.sub(r"\s+", " ", str(v if v is not None else "").replace(" ", " ")).strip()


def exiger(condition, message):
    if not condition:
        raise ValueError(message)


def annee_dans(v):
    m = re.search(r"(?:19|20)\d\d", texte(v))
    exiger(m, "pas d'année dans « %s »" % texte(v)[:60])
    return int(m.group())


def ajouter(metier, organisme, libelle, annee, n, titre, vue, api, filtre):
    exiger(isinstance(n, (int, float)) and n > 0, "valeur absente pour " + libelle)
    NATIONAL.setdefault(metier, []).append({
        "organisme": organisme, "libelle": libelle, "annee": int(annee), "n": int(round(n)),
        "titre": titre, "vue": vue, "api": api, "filtre": filtre})
    print("  %-15s %-9s %4d %10s  %s" % (metier, organisme, annee, format(int(round(n)), ","), libelle[:70]),
          file=sys.stderr)


def lire_ods(octets):
    """Lecteur OpenDocument minimal : {feuille: [lignes]}, une ligne = liste de valeurs."""
    T = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
    O = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
    X = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
    racine = ET.fromstring(zipfile.ZipFile(io.BytesIO(octets)).read("content.xml"))
    res = {}
    for t in racine.iter(T + "table"):
        lignes = res[t.get(T + "name")] = []
        for tr in t.iter(T + "table-row"):
            ligne = []
            for c in tr:
                if c.tag not in (T + "table-cell", T + "covered-table-cell"):
                    continue
                typ = c.get(O + "value-type")
                if typ in ("float", "currency", "percentage"):
                    v = float(c.get(O + "value"))
                elif typ:
                    v = "\n".join("".join(p.itertext()) for p in c.iter(X + "p"))
                else:
                    v = None
                rep = int(c.get(T + "number-columns-repeated", 1))
                ligne += [v] * (rep if v is not None or rep < 50 else 1)
            while ligne and ligne[-1] is None:
                ligne.pop()
            rep = int(tr.get(T + "number-rows-repeated", 1))
            lignes += [ligne] * (rep if ligne else 1)
    return res


def _flux_ole(b):
    """Extrait le flux « Workbook » d'un fichier composé OLE2 (ancien format .xls)."""
    exiger(b[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "pas un fichier .xls (OLE2)")
    ts = 1 << struct.unpack_from("<H", b, 30)[0]
    tm = 1 << struct.unpack_from("<H", b, 32)[0]
    n_fat, dir0, _, seuil, mini0, _, difat0, _ = struct.unpack_from("<IIIIIIII", b, 44)

    def sect(i):
        return b[512 + i * ts: 512 + (i + 1) * ts]

    difat = list(struct.unpack_from("<109I", b, 76))
    while difat0 < 0xFFFFFFFC:
        s = sect(difat0)
        difat += struct.unpack("<%dI" % (ts // 4 - 1), s[:-4])
        difat0 = struct.unpack("<I", s[-4:])[0]
    fat = []
    for i in difat[:n_fat]:
        fat += struct.unpack("<%dI" % (ts // 4), sect(i))

    def chaine(i, table=fat, lire=sect):
        out = []
        while i < 0xFFFFFFFC:
            out.append(lire(i))
            i = table[i]
        return b"".join(out)

    rep = chaine(dir0)
    entrees = []
    for k in range(0, len(rep), 128):
        e = rep[k:k + 128]
        ln = struct.unpack_from("<H", e, 64)[0]
        entrees.append((e[:max(ln - 2, 0)].decode("utf-16-le"), e[66],
                        struct.unpack_from("<I", e, 116)[0], struct.unpack_from("<I", e, 120)[0]))
    for nom, typ, debut, taille in entrees:
        if typ == 2 and nom in ("Workbook", "Book"):
            if taille >= seuil:
                return chaine(debut)[:taille]
            mini = chaine(entrees[0][2])
            brut = chaine(mini0)
            minifat = struct.unpack("<%dI" % (len(brut) // 4), brut)
            return chaine(debut, minifat, lambda i: mini[i * tm:(i + 1) * tm])[:taille]
    raise ValueError("flux Workbook introuvable")


def _rk(v):
    if v & 2:
        x = struct.unpack("<i", struct.pack("<I", v))[0] >> 2
    else:
        x = struct.unpack("<d", b"\0\0\0\0" + struct.pack("<I", v & 0xFFFFFFFC))[0]
    return x / 100 if v & 1 else x


def lire_xls(octets):
    """Lecteur BIFF8 minimal : {feuille: {(ligne, colonne): valeur}}, indices à partir de 1."""
    w = _flux_ole(octets)
    recs, p = [], 0
    while p + 4 <= len(w):
        rid, ln = struct.unpack_from("<HH", w, p)
        recs.append((rid, p + 4, ln))
        p += 4 + ln
    sst = []
    for i, (rid, pos, ln) in enumerate(recs):
        if rid != 0x00FC:            # SST : table des chaînes partagées (+ CONTINUE)
            continue
        blocs, j = [w[pos:pos + ln]], i + 1
        while j < len(recs) and recs[j][0] == 0x003C:
            blocs.append(w[recs[j][1]:recs[j][1] + recs[j][2]])
            j += 1
        etat = {"b": 0, "o": 8}

        def octets_(n):
            out = b""
            while n:
                if etat["o"] >= len(blocs[etat["b"]]):
                    etat["b"] += 1
                    etat["o"] = 0
                pris = blocs[etat["b"]][etat["o"]:etat["o"] + n]
                out += pris
                etat["o"] += len(pris)
                n -= len(pris)
            return out

        for _ in range(struct.unpack_from("<I", blocs[0], 4)[0]):
            if etat["o"] >= len(blocs[etat["b"]]):
                etat["b"] += 1
                etat["o"] = 0
            cch, fl = struct.unpack("<HB", octets_(3))
            nrt = struct.unpack("<H", octets_(2))[0] if fl & 8 else 0
            ext = struct.unpack("<I", octets_(4))[0] if fl & 4 else 0
            s, large = "", fl & 1
            while cch:
                if etat["o"] >= len(blocs[etat["b"]]):   # suite dans un CONTINUE : nouvel octet d'option
                    etat["b"] += 1
                    large = blocs[etat["b"]][0] & 1
                    etat["o"] = 1
                pas = 2 if large else 1
                n = min(cch, (len(blocs[etat["b"]]) - etat["o"]) // pas)
                brut = blocs[etat["b"]][etat["o"]:etat["o"] + n * pas]
                s += brut.decode("utf-16-le" if large else "latin-1")
                etat["o"] += len(brut)
                cch -= n
            octets_(4 * nrt + ext)
            sst.append(s)
        break
    feuilles = []
    for rid, pos, ln in recs:
        if rid == 0x0085:            # BOUNDSHEET
            n, fl = w[pos + 6], w[pos + 7]
            nom = w[pos + 8:pos + 8 + n * (2 if fl & 1 else 1)].decode("utf-16-le" if fl & 1 else "latin-1")
            feuilles.append((struct.unpack_from("<I", w, pos)[0], nom))
    res = {}
    for k, (debut, nom) in enumerate(feuilles):
        fin = feuilles[k + 1][0] if k + 1 < len(feuilles) else len(w)
        c = res[nom] = {}
        for rid, pos, ln in recs:
            if not debut <= pos < fin:
                continue
            d = w[pos:pos + ln]
            if rid == 0x00FD:        # LABELSST
                r, col, _, i = struct.unpack("<HHHI", d[:10])
                c[r + 1, col + 1] = sst[i]
            elif rid == 0x0203:      # NUMBER
                r, col, _, v = struct.unpack("<HHHd", d[:14])
                c[r + 1, col + 1] = v
            elif rid == 0x027E:      # RK
                r, col, _, v = struct.unpack("<HHHI", d[:10])
                c[r + 1, col + 1] = _rk(v)
            elif rid == 0x00BD:      # MULRK
                r, col = struct.unpack("<HH", d[:4])
                for q in range(4, ln - 2, 6):
                    c[r + 1, col + 1] = _rk(struct.unpack_from("<I", d, q + 2)[0])
                    col += 1
            elif rid == 0x0006 and d[12:14] != b"\xff\xff":   # FORMULA à résultat numérique
                r, col = struct.unpack("<HH", d[:4])
                c[r + 1, col + 1] = struct.unpack("<d", d[6:14])[0]
    return res


def lettre(col):
    return openpyxl.utils.get_column_letter(col)


def ods_api(domaine, jeu, **params):
    url = "https://%s/api/explore/v2.1/catalog/datasets/%s/records?%s" % (
        domaine, jeu, urllib.parse.urlencode(params))
    return json.loads(telecharger(url))["results"], url


def datagouv(ident):
    return json.loads(telecharger("https://www.data.gouv.fr/api/1/datasets/%s/" % ident))


def source(f):
    """Une source en panne n'empêche pas les autres ; l'échec est signalé à la fin."""
    print(f.__name__, file=sys.stderr)
    try:
        f()
    except Exception as e:      # noqa: BLE001 — on veut le compte rendu de tout échec
        ECHECS.append("%s : %s: %s" % (f.__name__, type(e).__name__, e))
        traceback.print_exc(file=sys.stderr)
    return f


# --------------------------------------------------------------------------
# Santé — DREES, « La démographie des professionnels de santé depuis 2012 »
# --------------------------------------------------------------------------
DREES = "la-demographie-des-professionnels-de-sante-depuis-2012"
DREES_VUE = "https://data.drees.solidarites-sante.gouv.fr/explore/dataset/%s/information/" % DREES
DREES_TITRE = "La démographie des professionnels de santé depuis 2012"


def drees_piece(prefixe):
    """URL de la pièce jointe la plus récente dont l'identifiant commence par le préfixe."""
    url = "https://data.drees.solidarites-sante.gouv.fr/api/explore/v2.1/catalog/datasets/%s/attachments" % DREES
    pieces = [a["metas"] for a in json.loads(telecharger(url))["attachments"]]
    choix = sorted((m for m in pieces if m["id"].startswith(prefixe) and m["id"].endswith("xlsx")),
                   key=lambda m: m["id"])
    exiger(choix, "pièce jointe DREES introuvable : " + prefixe)
    return choix[-1]["url"], choix[-1]["title"]


def drees_total(prefixe):
    """Ligne « France entière, tout Ensemble » de la feuille Effectifs ; dernière année renseignée."""
    url, nom = drees_piece(prefixe)
    wb = classeur(telecharger(url), read_only=True)
    lignes = wb["Effectifs"].iter_rows(values_only=True)
    entete = [texte(c) for c in next(lignes)]
    annees = [(i, int(c[9:])) for i, c in enumerate(entete) if re.fullmatch(r"effectif_\d{4}", c)]
    exiger(annees, "colonnes effectif_AAAA absentes de " + nom)
    dims = range(annees[0][0])
    for no, ligne in enumerate(lignes, start=2):
        if no > 20:
            break
        cles = [texte(ligne[i]) for i in dims]
        if all(re.search(r"Ensemble$|^0+ ?- ?France entière", c) for c in cles):
            for i, an in reversed(annees):
                v = nombre(ligne[i])
                if v is not None:
                    wb.close()
                    return v, an, url, "classeur « %s », feuille « Effectifs », ligne %d (%s), colonne %s (%s)" % (
                        nom, no, " ; ".join(cles), lettre(i + 1), entete[i])
    raise ValueError("ligne « Ensemble » introuvable dans " + nom)


@source
def sante_rpps():
    for metier, prefixe, quoi in [
            ("medecins", "medecins_rpps_", "Médecins inscrits"),
            ("dentistes", "chirurgiens_dentistes_rpps_", "Chirurgiens-dentistes inscrits"),
            ("pharmaciens", "pharmaciens_rpps_", "Pharmaciens inscrits"),
            ("sages_femmes", "sages_femmes_rpps_", "Sages-femmes inscrites"),
            ("kines", "kinesitherapeutes_rpps_", "Masseurs-kinésithérapeutes inscrits")]:
        n, an, url, filtre = drees_total(prefixe)
        suite = " ; salariés recalés sur l'enquête SAE" if metier == "kines" else ""
        ajouter(metier, "DREES",
                "%s à l'ordre et en activité au 1er janvier, tous modes d'exercice "
                "(répertoire RPPS), France entière%s" % (quoi, suite),
                an, n, DREES_TITRE, DREES_VUE, url, filtre)


@source
def sante_infirmiers():
    n, an, url, filtre = drees_total("infirmieres_salariees_bts_")
    ajouter("infirmiers", "DREES",
            "Infirmiers salariés (cadres de santé et infirmiers spécialisés compris) en poste principal "
            "au 31 décembre, personnes physiques, France hors Mayotte",
            an, n, DREES_TITRE, DREES_VUE, url, filtre)
    n, an, url, filtre = drees_total("infirmieres_liberales_snds_")
    ajouter("infirmiers", "DREES",
            "Infirmiers libéraux (ou mixtes) ayant facturé au moins un soin dans l'année, "
            "France hors Mayotte",
            an, n, DREES_TITRE, DREES_VUE, url, filtre)


# --------------------------------------------------------------------------
# Emploi public — Insee Première, « L'emploi dans la fonction publique »
# --------------------------------------------------------------------------
INSEE_VUE = "https://www.insee.fr/fr/statistiques/8732435"
INSEE_XLSX = "https://www.insee.fr/fr/statistiques/fichier/8732435/IP2094.xlsx"


@source
def emploi_public_insee():
    wb = classeur(telecharger(INSEE_XLSX))
    titre = "L'emploi dans la fonction publique (Insee Première n° 2094)"
    ws = wb["Figure 1"]
    exiger("y compris contrats aidés" in texte(ws["D3"].value).lower(), "Insee Figure 1 : colonne D inattendue")
    exiger("millier" in texte(ws["B4"].value), "Insee Figure 1 : unité inattendue")
    an = annee_dans(ws["D2"].value)
    for ligne in ws.iter_rows(min_row=5):
        lib = texte(ligne[0].value)
        if lib.startswith("Volume de travail"):
            break
        if lib.startswith("Ensemble de la fonction publique"):
            ajouter("emploi_public", "Insee",
                    "Agents des trois versants de la fonction publique (État, territoriale, hospitalière), "
                    "postes principaux au 31 décembre, contrats aidés compris, France hors Mayotte",
                    an, nombre(ligne[3].value) * 1000, titre, INSEE_VUE, INSEE_XLSX,
                    "feuille « Figure 1 », cellule %s (milliers), ligne « %s », colonne « %s, y compris contrats aidés »"
                    % (ligne[3].coordinate, lib, an))
            break
    else:
        raise ValueError("Insee Figure 1 : ligne Ensemble introuvable")
    ws = wb["Tableau complémentaire 2"]
    an = annee_dans(ws["C3"].value)
    for ligne in ws.iter_rows(min_row=4):
        lib = texte(ligne[0].value)
        if lib.startswith("Armées (militaires)"):
            ajouter("militaires", "Insee",
                    "Militaires employés par le ministère des Armées (hors gendarmes), postes principaux "
                    "au 31 décembre, France hors Mayotte",
                    an, nombre(ligne[2].value) * 1000, titre, INSEE_VUE, INSEE_XLSX,
                    "feuille « Tableau complémentaire 2 », cellule %s (milliers), ligne « %s »"
                    % (ligne[2].coordinate, lib))
            return
    raise ValueError("Insee Tableau complémentaire 2 : ligne Armées (militaires) introuvable")


# --------------------------------------------------------------------------
# DGAFP — données du Rapport annuel sur l'état de la fonction publique (source Siasp, Insee)
# --------------------------------------------------------------------------
DGAFP_VUE = ("https://www.fonction-publique.gouv.fr/toutes-les-publications/"
             "caracteristiques-et-localisation-des-postes-de-la-fonction-publique-en-2024-0")
DGAFP_ZIP = "https://www.fonction-publique.gouv.fr/files/files/publications/vue-rapport-annuel/2026/ra_2026_postes.zip"
DGAFP_TITRE = ("Les caractéristiques et la localisation des postes de la fonction publique "
               "(Rapport annuel sur l'état de la fonction publique, édition 2026, données complémentaires)")


def dgafp(suffixe):
    z = zipfile.ZipFile(io.BytesIO(telecharger(DGAFP_ZIP)))
    noms = [n for n in z.namelist() if n.endswith(suffixe)]
    exiger(len(noms) == 1, "DGAFP : fichier *%s introuvable dans l'archive" % suffixe)
    return classeur(z.read(noms[0])), noms[0]


@source
def dgafp_etat():
    wb, fichier = dgafp("donnees_comp_FPE.xlsx")
    # Fonctionnaires de l'État par catégorie socioprofessionnelle
    ws = wb["Figure 2 catégorie"]
    exiger("millier" in texte(ws["A2"].value), "DGAFP FPE : unité inattendue")
    exiger("Effectifs physiques" in texte(ws["B4"].value), "DGAFP FPE : colonne B inattendue")
    an = annee_dans(ws["B3"].value)
    lignes = [(texte(l[0].value), l[1]) for l in ws.iter_rows(min_row=5) if l[0].value]

    def somme(debuts):
        pris = [(lib, c) for lib, c in lignes if any(lib.startswith(d) for d in debuts)]
        exiger({d for d in debuts} == {d for d in debuts if any(lib.startswith(d) for lib, _ in pris)},
               "DGAFP FPE : lignes absentes parmi %s" % (debuts,))
        return (sum(nombre(c.value) for _, c in pris) * 1000,
                " + ".join("%s « %s »" % (c.coordinate, lib[:45]) for lib, c in pris))

    n, cellules = somme(["Police (commandants)", "Police (capitaine et lieutenant)",
                         "Brigadiers", "Gardiens de la paix"])
    ajouter("police", "DGAFP",
            "Police nationale : policiers fonctionnaires des corps actifs (gardiens de la paix, brigadiers, "
            "officiers), hors commissaires, adjoints de sécurité et personnels administratifs, au 31 décembre",
            an, n, DGAFP_TITRE, DGAFP_VUE, DGAFP_ZIP,
            "fichier « %s », feuille « Figure 2 catégorie », somme (milliers) : %s" % (fichier, cellules))
    n, cellules = somme(["Personnel surveillant de l'administration pénitentiaire"])
    ajouter("penitentiaire", "DGAFP",
            "Personnel de surveillance de l'administration pénitentiaire (fonctionnaires, hors corps de "
            "commandement et de direction), au 31 décembre",
            an, n, DGAFP_TITRE, DGAFP_VUE, DGAFP_ZIP,
            "fichier « %s », feuille « Figure 2 catégorie », somme (milliers) : %s" % (fichier, cellules))
    # Militaires par ministère : ceux de l'Intérieur sont, pour l'essentiel, les gendarmes
    ws = wb["Figure 4 statut"]
    exiger("millier" in texte(ws["A2"].value), "DGAFP FPE statut : unité inattendue")
    exiger(texte(ws["D4"].value).startswith("Militaires"), "DGAFP FPE statut : colonne D inattendue")
    an = annee_dans(ws["B3"].value)
    for l in ws.iter_rows(min_row=5):
        lib = texte(l[0].value)
        if lib.startswith("Intérieur"):
            ajouter("police", "DGAFP",
                    "Gendarmerie nationale : militaires et militaires volontaires employés par le ministère de "
                    "l'Intérieur (gendarmes pour l'essentiel ; militaires de la sécurité civile compris), "
                    "au 31 décembre",
                    an, nombre(l[3].value) * 1000, DGAFP_TITRE, DGAFP_VUE, DGAFP_ZIP,
                    "fichier « %s », feuille « Figure 4 statut », cellule %s (milliers), ligne « %s », "
                    "colonne « %s »" % (fichier, l[3].coordinate, lib, texte(ws["D4"].value)))
            return
    raise ValueError("DGAFP FPE statut : ligne Intérieur introuvable")


@source
def dgafp_territoriale():
    wb, fichier = dgafp("donnees_comp_FPT.xlsx")
    ws = wb["Figure 1 filiere"]
    exiger("millier" in texte(ws["A2"].value), "DGAFP FPT : unité inattendue")
    col = max(c.column for c in ws[3] if c.value is not None and re.search(r"20\d\d", str(c.value)))
    an = annee_dans(ws.cell(3, col).value)
    dans_total = False
    for l in ws.iter_rows(min_row=4):
        if l[0].value:
            dans_total = texte(l[0].value) == "Total FPT"
        if dans_total and texte(l[1].value) == "Incendie-secours":
            c = l[col - 1]
            ajouter("pompiers", "DGAFP",
                    "Agents territoriaux de la filière incendie-secours (sapeurs-pompiers professionnels), "
                    "tous statuts, emplois principaux au 31 décembre",
                    an, nombre(c.value) * 1000, DGAFP_TITRE, DGAFP_VUE, DGAFP_ZIP,
                    "fichier « %s », feuille « Figure 1 filiere », cellule %s (milliers), bloc « Total FPT », "
                    "ligne « Incendie-secours », colonne « %s »" % (fichier, c.coordinate, ws.cell(3, col).value))
            return
    raise ValueError("DGAFP FPT : ligne Incendie-secours introuvable")


# --------------------------------------------------------------------------
# Police municipale — ministère de l'Intérieur, enquête annuelle par commune
# --------------------------------------------------------------------------
@source
def police_municipale():
    d = datagouv("5369986ba3a729239d204f55")
    res = max((r for r in d["resources"] if re.search(r"20\d\d", r["title"])
               and r["format"] in ("ods", "xlsx")), key=lambda r: annee_dans(r["title"]))
    an = annee_dans(res["title"])
    octets = telecharger(res["url"])
    if res["format"] == "ods":
        lignes = next(iter(lire_ods(octets).values()))
    else:
        lignes = [list(l) for l in classeur(octets).worksheets[0].iter_rows(values_only=True)]
    col = entete = None
    for i, l in enumerate(lignes[:15]):
        for j, v in enumerate(l):
            if texte(v).lower().startswith("nombre d’agents de police municipale") or \
                    texte(v).lower().startswith("nombre d'agents de police municipale"):
                col, entete = j, texte(v)
    exiger(col is not None, "police municipale : colonne des agents introuvable")
    for i, l in enumerate(lignes):
        if l and texte(l[0]).upper() == "TOTAL NATIONAL":
            ajouter("police", "Intérieur",
                    "Police municipale : agents de police municipale recensés par l'enquête annuelle auprès des "
                    "communes et intercommunalités (hors ASVP et gardes champêtres)",
                    an, nombre(l[col]), d["title"], d["page"], res["url"],
                    "fichier « %s », 1re feuille, ligne %d « TOTAL NATIONAL », colonne %s « %s »"
                    % (res["title"], i + 1, lettre(col + 1), entete[:60]))
            return
    raise ValueError("police municipale : ligne TOTAL NATIONAL introuvable")


# --------------------------------------------------------------------------
# Justice — Références statistiques justice (ministère de la Justice, SSER)
# --------------------------------------------------------------------------
RSJ_VUE = "https://www.justice.gouv.fr/documentation/etudes-et-statistiques/references-statistiques-justice-continu"
RSJ_12 = "https://www.justice.gouv.fr/sites/default/files/2026-11/Stat_RSJ_Autres%201_2%202025_0.ods"
RSJ25_VUE = "https://www.justice.gouv.fr/documentation/etudes-et-statistiques/references-statistiques-justice-2025"
RSJ_11 = "https://www.justice.gouv.fr/sites/default/files/2026-01/Stat_RSJ_Autres_1_1%202024.ods"


def feuille_ods(classeur_ods, debut_titre):
    for nom, lignes in classeur_ods.items():
        if lignes and lignes[0] and texte(lignes[0][0]).startswith(debut_titre):
            return nom, lignes
    raise ValueError("feuille « %s… » introuvable" % debut_titre)


def derniere_annee(lignes):
    """(indice de colonne, année) de la dernière colonne de la ligne d'en-tête des années."""
    for l in lignes[:8]:
        ans = [(j, int(nombre(v))) for j, v in enumerate(l)
               if nombre(re.sub(r"[a-z]$", "", texte(v))) and 2000 < nombre(re.sub(r"[a-z]$", "", texte(v))) < 2100]
        if len(ans) >= 3:
            return ans[-1]
    raise ValueError("ligne des années introuvable")


@source
def justice_magistrats():
    c = lire_ods(telecharger(RSJ_12))
    titre = "Références statistiques justice 2026, fiche 1.2 « Les juges, procureurs et personnels des juridictions »"
    nom, lignes = feuille_ods(c, "1. Juges professionnels")
    exiger("effectif au 31 décembre" in " ".join(texte(l[0]) for l in lignes[:5] if l), "RSJ 1.2 : unité inattendue")
    col, an = derniere_annee(lignes)
    for i, l in enumerate(lignes):
        if l and texte(l[0]) == "Juges professionnels":
            ajouter("magistrats", "Justice",
                    "Juges professionnels (magistrats du siège) en fonction dans les juridictions judiciaires au "
                    "31 décembre : première instance, cours d'appel, Cour de cassation ; parquet non compris",
                    an, nombre(l[col]), titre, RSJ_VUE, RSJ_12,
                    "feuille « %s », cellule %s%d, ligne « Juges professionnels », colonne %d"
                    % (nom, lettre(col + 1), i + 1, an))
            break
    else:
        raise ValueError("RSJ 1.2 : ligne Juges professionnels introuvable")
    nom, lignes = feuille_ods(c, "3. Procureurs")
    exiger("équivalent temps plein" in " ".join(texte(l[0]) for l in lignes[:5] if l), "RSJ 1.2 fig3 : unité")
    col, an = derniere_annee(lignes)
    for i, l in enumerate(lignes):
        if l and texte(l[0]) == "Total":
            ajouter("magistrats", "Justice",
                    "Procureurs (magistrats du parquet) de l'ordre judiciaire, en équivalent temps plein au "
                    "31 décembre — non comptés par Eurostat parmi les juges",
                    an, nombre(l[col]), titre, RSJ_VUE, RSJ_12,
                    "feuille « %s », cellule %s%d, ligne « Total », colonne %d" % (nom, lettre(col + 1), i + 1, an))
            return
    raise ValueError("RSJ 1.2 : total des procureurs introuvable")


@source
def justice_effectifs():
    c = lire_ods(telecharger(RSJ_11))
    titre = "Références statistiques justice 2025, fiche 1.1 « Le budget et les effectifs de la justice »"
    nom, lignes = feuille_ods(c, "3. Effectifs de la justice en")
    an = annee_dans(lignes[0][0])
    exiger("équivalent temps plein" in " ".join(texte(l[0]) for l in lignes[:5] if l), "RSJ 1.1 : unité inattendue")
    vus = {}
    for i, l in enumerate(lignes):
        if len(l) >= 2 and nombre(l[1]) is not None:
            vus.setdefault(texte(l[0]), (nombre(l[1]), i + 1))   # première occurrence
    for metier, cle, libelle in [
            ("magistrats", "Magistrat de l'ordre judiciaire",
             "Magistrats de l'ordre judiciaire (siège et parquet) du programme « Justice judiciaire », "
             "en équivalent temps plein"),
            ("penitentiaire", "Administration pénitentiaire",
             "Ensemble des personnels de l'administration pénitentiaire (surveillance, insertion et probation, "
             "direction, administratifs et techniques), en équivalent temps plein"),
            ("penitentiaire", "dont personnel de surveillance (C)",
             "Personnel de surveillance de l'administration pénitentiaire, en équivalent temps plein")]:
        exiger(cle in vus, "RSJ 1.1 : ligne « %s » introuvable" % cle)
        n, no = vus[cle]
        ajouter(metier, "Justice", libelle, an, n, titre, RSJ25_VUE, RSJ_11,
                "feuille « %s », cellule B%d, ligne « %s »" % (nom, no, cle))


# --------------------------------------------------------------------------
# Militaires — ministère des Armées (Rapport social unique), via data.gouv.fr
# --------------------------------------------------------------------------
@source
def armees_active():
    d = datagouv("53699eeca3a729239d205fdc")
    res = d["resources"][0]
    f = lire_xls(telecharger(res["url"]))
    nom, c = next(iter(f.items()))
    an = annee_dans(c[1, 1])
    exiger("MILITAIRES" in texte(c.get((3, 2))) and texte(c.get((4, 4))) == "TOTAL",
           "Armées : en-têtes inattendus")
    for (lig, col), v in sorted(c.items()):
        if col == 1 and texte(v) == "TOTAL":
            ajouter("militaires", "Armées",
                    "Militaires d'active sous plafond d'emplois du ministère des Armées, effectifs physiques "
                    "au 31 décembre, hors gendarmerie",
                    an, c[lig, 4], d["title"], d["page"], res["url"],
                    "feuille « %s », cellule D%d, ligne « TOTAL », colonne « Ensemble des MILITAIRES – TOTAL »"
                    % (nom, lig))
            break
    else:
        raise ValueError("Armées : ligne TOTAL introuvable")
    # Personnels civils : second tableau de la même feuille (colonnes F à I)
    exiger("CIVILS" in texte(c.get((3, 7))) and texte(c.get((4, 9))) == "TOTAL", "Armées : en-têtes civils inattendus")
    for (lig, col), v in sorted(c.items()):
        if col == 6 and texte(v) == "TOTAL":
            ajouter("mil_civils", "Armées",
                    "Personnels civils sous plafond d'emplois du ministère des Armées, effectifs physiques "
                    "au 31 décembre, hors DGSE, vacataires et aumôniers",
                    an, c[lig, 9], d["title"], d["page"], res["url"],
                    "feuille « %s », cellule I%d, ligne « TOTAL », colonne « Ensemble des CIVILS – TOTAL »"
                    % (nom, lig))
            return
    raise ValueError("Armées : ligne TOTAL des civils introuvable")


@source
def armees_reserve():
    d = datagouv("53699536a3a729239d204667")
    res = d["resources"][0]
    f = lire_xls(telecharger(res["url"]))
    nom, c = next(iter(f.items()))
    exiger("TOTAL" in texte(c.get((4, 8))) and texte(c.get((5, 8))) == "effectif"
           and "hors gendarmerie" in texte(c.get((2, 1))).lower(), "réserve : en-têtes inattendus")
    annees = [(lig, int(v)) for (lig, col), v in c.items()
              if col == 1 and isinstance(v, float) and 2000 < v < 2100 and isinstance(c.get((lig, 8)), float)]
    lig, an = max(annees, key=lambda x: x[1])
    for metier in ("militaires", "mil_reserve"):
      ajouter(metier, "Armées",
            "Réserve opérationnelle de 1er niveau : réservistes sous engagement à servir dans la réserve (ESR) "
            "du ministère des Armées, effectifs physiques, hors gendarmerie",
            an, c[lig, 8], d["title"], d["page"], res["url"],
            "feuille « %s », cellule H%d, ligne %d, colonne « TOTAL (hors gendarmerie) – effectif »" % (nom, lig, an))


# --------------------------------------------------------------------------
# Enseignants — DEPP, Panorama statistique des personnels de l'enseignement scolaire
# --------------------------------------------------------------------------
DEPP_VUE = ("https://www.education.gouv.fr/depp/"
            "panorama-statistique-des-personnels-de-l-enseignement-scolaire-2025-2026-504389")
DEPP_XLSX = "https://www.education.gouv.fr/sites/default/files/document/chapitre-2-les-enseignants-520474.xlsx"


@source
def enseignants_scolaire():
    ws = classeur(telecharger(DEPP_XLSX))["2.1"]
    titre = ("Panorama statistique des personnels de l'enseignement scolaire 2025-2026, chapitre 2, "
             "tableau 2.1 « Répartition des enseignants des secteurs public et privé sous contrat, par degré »")
    exiger(texte(ws["D3"].value) == "Effectifs", "DEPP 2.1 : colonne D inattendue")
    bas = " ".join(texte(l[0].value) for l in ws.iter_rows(min_row=40) if l[0].value)
    m = re.search(r"à la rentrée (20\d\d)", bas)
    exiger(m, "DEPP 2.1 : année de rentrée introuvable")
    an = int(m.group(1))
    totaux, bloc = {}, ""
    for l in ws.iter_rows(min_row=4):
        if l[0].value:
            bloc = texte(l[0].value)
        if texte(l[2].value) == "Ensemble" and bloc.startswith("Ensemble") and not l[1].value:
            totaux[bloc] = l[3]
    fin = ("personnes physiques des corps enseignants en activité au 30 novembre, public et privé sous contrat")
    for metiers, cle, quoi in [
            (("ens_maternelle", "ens_primaire"), "Ensemble premier degré public et privé",
             "Enseignants du premier degré, maternelle et élémentaire confondues (non ventilé) : "),
            (("ens_secondaire",), "Ensemble second degré public et privé",
             "Enseignants du second degré (collèges et lycées) : ")]:
        exiger(cle in totaux, "DEPP 2.1 : bloc « %s » introuvable" % cle)
        for metier in metiers:
            ajouter(metier, "DEPP", quoi + fin, an, nombre(totaux[cle].value), titre, DEPP_VUE, DEPP_XLSX,
                    "feuille « 2.1 », cellule %s, bloc « %s », ligne « Ensemble », colonne « Effectifs »"
                    % (totaux[cle].coordinate, cle))


# --------------------------------------------------------------------------
# Enseignement supérieur — MESR (data.enseignementsup-recherche.gouv.fr)
# --------------------------------------------------------------------------
@source
def enseignants_superieur():
    domaine = "data.enseignementsup-recherche.gouv.fr"
    for jeu, titre, libelle in [
            ("fr-esr-enseignants-titulaires-esr-public-national",
             "Les enseignants titulaires de l'enseignement supérieur public (national)",
             "Enseignants titulaires de l'enseignement supérieur public : professeurs des universités, maîtres de "
             "conférences et assimilés, enseignants du second degré affectés dans le supérieur "
             "(établissements sous tutelle du ministère)"),
            ("fr-esr-enseignants-nonpermanents-esr-public",
             "Les enseignants non permanents des établissements publics de l'enseignement supérieur",
             "Enseignants non permanents de l'enseignement supérieur public, hors santé : "
             "doctorants contractuels (avec ou sans service d'enseignement), ATER, associés, invités, lecteurs, "
             "contractuels")]:
        res, url = ods_api(domaine, jeu, select="sum(effectif) as n", group_by="rentree,annee_universitaire",
                           order_by="rentree desc", limit=1)
        exiger(res and res[0]["n"], "MESR : pas de résultat pour " + jeu)
        ajouter("ens_superieur", "MESR", libelle + ", année universitaire " + res[0]["annee_universitaire"],
                int(res[0]["rentree"]), res[0]["n"], titre,
                "https://%s/explore/dataset/%s/information/" % (domaine, jeu), url,
                "somme du champ « effectif » pour la rentrée la plus récente (%s)" % res[0]["rentree"])


# --------------------------------------------------------------------------
# Pompiers — DGSCGC, « Les statistiques des services d'incendie et de secours »
# (publication en PDF seulement : les chiffres, arrondis à la centaine, sont lus sur la page du ministère)
# --------------------------------------------------------------------------
SDIS_VUE = "https://www.interieur.gouv.fr/documentation/etudes-et-statistiques/statistiques-2024-dgscgc.html"


@source
def pompiers_dgscgc():
    page = telecharger(SDIS_VUE).decode("utf-8", "replace")
    t = texte(html.unescape(re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", page, flags=re.S)))
    nb = r"(\d{1,3}(?: \d{3})+)"
    m = re.search(r"Au 31 décembre (20\d\d), on dénombrait " + nb + r" sapeurs-pompiers en France, dont : "
                  + nb + r" sapeurs-pompiers professionnels \(\d+ ?%\) "
                  + nb + r" sapeurs-pompiers volontaires \(\d+ ?%\) "
                  + nb + r" militaires", t)
    exiger(m, "DGSCGC : phrase des effectifs introuvable sur la page")
    an = int(m.group(1))
    total, pro, vol, mil = (int(g.replace(" ", "")) for g in m.groups()[1:])
    exiger(abs(pro + vol + mil - total) <= 300, "DGSCGC : les composantes ne font pas le total")
    titre = "Statistiques %d - DGSCGC (bilan statistique des services d'incendie et de secours)" % an
    for n, quoi, motif in [
            (pro, "Sapeurs-pompiers professionnels (civils, agents des SDIS)", "sapeurs-pompiers professionnels"),
            (vol, "Sapeurs-pompiers volontaires (non comptés par Eurostat)", "sapeurs-pompiers volontaires"),
            (mil, "Sapeurs-pompiers militaires (brigade de Paris, marins-pompiers de Marseille, "
                  "formations militaires de la sécurité civile)", "militaires")]:
        ajouter("pompiers", "DGSCGC", quoi + " au 31 décembre, chiffre arrondi à la centaine", an, n,
                titre, SDIS_VUE, SDIS_VUE,
                "texte de la page : « Au 31 décembre %d, on dénombrait … dont : … %s »" % (an, motif))


# --------------------------------------------------------------------------
ORDRE = ["police", "magistrats", "penitentiaire", "pompiers", "militaires", "medecins", "infirmiers",
         "sages_femmes", "dentistes", "pharmaciens", "kines", "ens_maternelle", "ens_primaire",
         "ens_secondaire", "ens_superieur", "emploi_public", "mil_reserve", "mil_civils"]

# Ventilation des militaires par armée (mil_terre, mil_marine, mil_air, mil_autres) : non disponible.
# Le jeu « Répartition des effectifs militaires par catégorie et armée » du ministère des Armées
# (data.gouv.fr, 53699ef2a3a729239d205feb) ne contient qu'une feuille de métadonnées, sans données.

# Ordre d'affichage au sein d'un métier : le périmètre le plus proche d'Eurostat d'abord.
PRIORITE = {"police": ["Police nationale", "Gendarmerie", "Police municipale"],
            "militaires": ["Militaires d'active", "Militaires employés", "Réserve"],
            "pompiers": ["Sapeurs-pompiers professionnels", "Agents territoriaux", "Sapeurs-pompiers volontaires",
                         "Sapeurs-pompiers militaires"],
            "magistrats": ["Juges professionnels", "Procureurs", "Magistrats de l'ordre"],
            "penitentiaire": ["Ensemble des personnels", "Personnel de surveillance"]}


def rang(metier, e):
    for i, debut in enumerate(PRIORITE.get(metier, [])):
        if e["libelle"].startswith(debut):
            return i
    return 99


sortie = {"national": {m: sorted(NATIONAL[m], key=lambda e: rang(m, e)) for m in ORDRE if m in NATIONAL}}
SORTIE.mkdir(parents=True, exist_ok=True)
(SORTIE / "france.json").write_text(json.dumps(sortie, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
manquants = [m for m in ORDRE if m not in NATIONAL]
print("écrit : data/src/france.json — %d métiers, %d chiffres%s" % (
    len(sortie["national"]), sum(len(v) for v in sortie["national"].values()),
    " ; sans chiffre : " + ", ".join(manquants) if manquants else ""), file=sys.stderr)
if ECHECS:
    print("SOURCES EN ÉCHEC :\n  " + "\n  ".join(ECHECS), file=sys.stderr)
    sys.exit(1)
