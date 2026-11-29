#!/usr/bin/env python3
"""Lit dans l'API SDMX de l'OCDE les effectifs utiles au site et écrit data/src/ocde.json.

Aucun chiffre n'est saisi à la main : chaque valeur vient d'une requête filtrée
sur https://sdmx.oecd.org/public/rest/data/... (réponse CSV), et la date de mise
à jour de chaque jeu vient de l'index de recherche de l'explorateur de données
de l'OCDE (https://dotstat-search.oecd.org/api/search).

    python scripts/sources/ocde.py

Bibliothèque standard uniquement. Les réponses sont gardées dans .cache/ ;
supprimer ce dossier pour forcer un nouveau téléchargement.
"""
import csv
import hashlib
import io
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent.parent
CACHE = RACINE / ".cache"
SORTIE = RACINE / "data" / "src" / "ocde.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"}

API = "https://sdmx.oecd.org/public/rest/data/"
RECHERCHE = "https://dotstat-search.oecd.org/api/search?tenant=oecd"
STRUCTURE = "https://sdmx.oecd.org/public/rest/dataflow/"
VUE = ("https://data-explorer.oecd.org/vis?lc=fr&df[ds]=dsDisseminateFinalDMZ"
       "&df[id]={id}&df[ag]={ag}&df[vs]={vs}&dq={dq}&pd={depuis}%2C&to[TIME_PERIOD]=false&vw=tb")

DEPUIS = 2008
PAUSE = 4  # secondes entre deux appels réseau (limite de débit de l'OCDE)

# Codes Eurostat (Grèce = EL) -> ISO3 utilisé par l'OCDE (Grèce = GRC).
ISO3 = {
    "BE": "BEL", "BG": "BGR", "CZ": "CZE", "DK": "DNK", "DE": "DEU", "EE": "EST",
    "IE": "IRL", "EL": "GRC", "ES": "ESP", "FR": "FRA", "HR": "HRV", "IT": "ITA",
    "CY": "CYP", "LV": "LVA", "LT": "LTU", "LU": "LUX", "HU": "HUN", "MT": "MLT",
    "NL": "NLD", "AT": "AUT", "PL": "POL", "PT": "PRT", "RO": "ROU", "SI": "SVN",
    "SK": "SVK", "FI": "FIN", "SE": "SWE", "IS": "ISL", "NO": "NOR", "CH": "CHE",
}
GEO = {v: k for k, v in ISO3.items()}
TOUS = "+".join(ISO3.values())

# Statuts d'observation OCDE gardés comme drapeaux (mêmes lettres qu'Eurostat).
DRAPEAUX = {"B": "b", "D": "d", "E": "e", "P": "p", "U": "u"}

_dernier_appel = [0.0]


def telecharger(url, corps=None, entetes=None):
    """GET (ou POST si corps) avec cache disque, pause entre appels et reprise sur 429."""
    CACHE.mkdir(exist_ok=True)
    cle = url + ("\n" + corps if corps else "")
    if entetes and "Accept-Language" in entetes:
        cle += "\n" + entetes["Accept-Language"]
    f = CACHE / (hashlib.sha1(cle.encode()).hexdigest()[:16] + ".bin")
    if f.exists() and f.stat().st_size:
        return f.read_bytes()
    h = dict(UA)
    h.update(entetes or {})
    for essai in range(5):
        attente = PAUSE - (time.time() - _dernier_appel[0])
        if attente > 0:
            time.sleep(attente)
        print("  GET" if corps is None else "  POST", url[:120], file=sys.stderr)
        req = urllib.request.Request(url, data=corps.encode() if corps else None, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                donnees = r.read()
            _dernier_appel[0] = time.time()
            f.write_bytes(donnees)
            return donnees
        except urllib.error.HTTPError as e:
            _dernier_appel[0] = time.time()
            if e.code == 429 and essai < 4:
                print("  429 : pause de %d s" % (30 * (essai + 1)), file=sys.stderr)
                time.sleep(30 * (essai + 1))
                continue
            raise
    raise RuntimeError("échec : " + url)


def lignes_sdmx(flux, cle):
    """Renvoie (lignes CSV, URL exacte) d'une requête filtrée. flux = 'AGENCE,ID,VERSION'."""
    url = "%s%s/%s?startPeriod=%d&dimensionAtObservation=AllDimensions&format=csvfile" % (
        API, flux, cle, DEPUIS)
    texte = telecharger(url).decode("utf-8-sig")
    lignes = list(csv.DictReader(io.StringIO(texte)))
    if not lignes or "OBS_VALUE" not in lignes[0]:
        raise RuntimeError("réponse inattendue pour %s : %s" % (url, texte[:200]))
    return lignes, url


def fiche(flux, recherche):
    """Titre français (structure SDMX) et date de mise à jour (index de l'explorateur)."""
    agence, ident, version = flux.split(",")
    url = "%s%s/%s/%s" % (STRUCTURE, agence, ident, version)
    d = json.loads(telecharger(url, entetes={
        "Accept": "application/vnd.sdmx.structure+json; version=1.0; charset=utf-8",
        "Accept-Language": "fr"}))
    noms = d["data"]["dataflows"][0].get("names", {})
    titre = noms.get("fr") or noms.get("en") or ident
    corps = json.dumps({"lang": "en", "search": recherche, "facets": {}, "rows": 100, "start": 0})
    d = json.loads(telecharger(RECHERCHE, corps, {"Content-Type": "application/json"}))
    for x in d.get("dataflows", []):
        if x.get("dataflowId") == ident and x.get("agencyId") == agence                 and x.get("version") == version:
            return titre, (x.get("lastUpdated") or "")[:10]
    raise RuntimeError("jeu %s introuvable dans l'index de l'explorateur (%s)" % (flux, str(d)[:120]))


def source(flux, recherche, cle, url, filtre):
    agence, ident, version = flux.split(",")
    titre, maj = fiche(flux, recherche)
    # Lien « humain » : même sélection, tous pays.
    dq = ".".join("" if p == TOUS else p for p in cle.split("."))
    return {"code": ident, "titre": titre, "maj": maj,
            "vue": VUE.format(id=urllib.parse.quote(ident), ag=agence, vs=version,
                              dq=urllib.parse.quote(dq, safe="."), depuis=DEPUIS),
            "api": url, "filtre": filtre}


def drapeaux(ligne):
    f = ""
    for k in ("OBS_STATUS", "OBS_STATUS2", "OBS_STATUS3", "OBS_STATUS4"):
        d = DRAPEAUX.get((ligne.get(k) or "").strip())
        if d and d not in f:
            f += d
    return f


def valeur(ligne):
    """Valeur numérique de la cellule, ou None (vide ou « donnée manquante »)."""
    brut = (ligne.get("OBS_VALUE") or "").strip()
    statuts = {(ligne.get(k) or "").strip() for k in ("OBS_STATUS", "OBS_STATUS2")}
    if not brut or statuts & {"M", "L", "O"}:
        return None
    return float(brut)


def personnes(ligne):
    """Effectif en personnes, multiplicateur d'unité (milliers...) appliqué."""
    v = valeur(ligne)
    if v is None:
        return None
    mult = (ligne.get("UNIT_MULT") or "0").strip() or "0"
    return int(round(v * 10 ** int(mult)))


def trier(series):
    return {g: {a: series[g][a] for a in sorted(series[g])}
            for g in ISO3 if g in series and series[g]}


def manquants(series):
    return [g for g in ISO3 if g not in series]


# --------------------------------------------------------------------------- emploi public

def emploi_public_gov():
    flux = "OECD.GOV.GIP,DSD_GOV@DF_GOV_EMPPS_REP_YU,1.0"
    cle = "A.%s.EMPG.PS+PT_EMP.S13.." % TOUS
    lignes, url = lignes_sdmx(flux, cle)
    s = {}
    for l in lignes:
        g = GEO.get(l["REF_AREA"])
        if not g or l["MEASURE"] != "EMPG" or l["SECTOR"] != "S13":
            continue
        c = s.setdefault(g, {}).setdefault(l["TIME_PERIOD"], {})
        if l["UNIT_MEASURE"] == "PS":
            n = personnes(l)
            if n is not None:
                c["n"] = n
        elif l["UNIT_MEASURE"] == "PT_EMP":
            v = valeur(l)
            if v is not None:
                c["pct"] = v
        c["f"] = "".join(sorted(set(c.get("f", "") + drapeaux(l))))
    s = {g: {a: c for a, c in an.items() if "n" in c or "pct" in c} for g, an in s.items()}
    src = source(flux, "Public employment and representation", cle, url,
                 "FREQ=A ; MEASURE=EMPG (emploi dans les administrations publiques) ; "
                 "SECTOR=S13 ; UNIT_MEASURE=PS (personnes, en milliers) et PT_EMP "
                 "(%% de l'emploi total) ; depuis %d" % DEPUIS)
    return src, trier(s)


def emploi_public_cn():
    flux = "OECD.SDD.NAD,DSD_NASEC10@DF_TABLE12_EMPDC,1.1"
    cle = "A.%s.S13...EMP...PS...." % TOUS
    lignes, url = lignes_sdmx(flux, cle)
    s = {}
    for l in lignes:
        g = GEO.get(l["REF_AREA"])
        if not g or l["SECTOR"] != "S13" or l["TRANSACTION"] != "EMP" or l["UNIT_MEASURE"] != "PS":
            continue
        n = personnes(l)
        if n is not None:
            s.setdefault(g, {})[l["TIME_PERIOD"]] = {"n": n, "f": drapeaux(l)}
    src = source(flux, "employment subsector", cle, url,
                 "FREQ=A ; SECTOR=S13 (ensemble des administrations publiques) ; "
                 "TRANSACTION=EMP (emploi total, concept intérieur) ; UNIT_MEASURE=PS "
                 "(personnes, en milliers) ; depuis %d" % DEPUIS)
    return src, trier(s)


# --------------------------------------------------------------------------- santé

CONCEPTS = ("P", "PA", "LP")  # en exercice auprès des patients, actifs, autorisés à exercer
NOM_CONCEPT = {"P": "en exercice (au contact des patients)", "PA": "professionnellement actifs",
               "LP": "autorisés à exercer"}


def profession(flux, recherche, code):
    """Effectif (PS) et densité (pour 1 000 hab.) d'une profession de santé.

    Un seul concept par pays : « en exercice » (P) s'il existe, sinon « actifs » (PA),
    sinon « autorisés à exercer » (LP). Le concept retenu est noté dans chaque cellule ("c").
    """
    cle = "%s.HSE.PS+10P3HB...%s..%s." % (TOUS, code, "+".join(CONCEPTS))
    lignes, url = lignes_sdmx(flux, cle)
    brut = {}
    for l in lignes:
        g = GEO.get(l["REF_AREA"])
        st = l["HEALTH_PROF_ACTIVITY_STATUS"]
        if not g or l["HEALTH_PROF"] != code or l["MEASURE"] != "HSE" or st not in CONCEPTS:
            continue
        c = brut.setdefault(g, {}).setdefault(st, {}).setdefault(l["TIME_PERIOD"], {})
        v = valeur(l)
        if v is None:
            continue
        if l["UNIT_MEASURE"] == "PS":
            c["n"] = personnes(l)
        elif l["UNIT_MEASURE"] == "10P3HB":
            c["v"] = round(v * 100, 1)  # pour 1 000 -> pour 100 000 habitants
        c["f"] = "".join(sorted(set(c.get("f", "") + drapeaux(l))))
    s, repli = {}, {}
    for g, par_concept in brut.items():
        for st in CONCEPTS:
            an = {a: dict(c, c=st) for a, c in par_concept.get(st, {}).items()
                  if "n" in c or "v" in c}
            if an:
                s[g] = an
                if st != "P":
                    repli[g] = st
                break
    src = source(flux, recherche, cle, url,
                 "MEASURE=HSE ; HEALTH_PROF=%s ; HEALTH_PROF_ACTIVITY_STATUS=P (en exercice), "
                 "à défaut PA puis LP ; UNIT_MEASURE=PS (personnes) et 10P3HB (pour 1 000 "
                 "habitants) ; depuis %d" % (code, DEPUIS))
    return src, trier(s), repli


def note_repli(repli):
    if not repli:
        return []
    return ["Pays sans série « en exercice » dans la source, concept de repli : " +
            ", ".join("%s (%s)" % (g, NOM_CONCEPT[st]) for g, st in sorted(repli.items())) + "."]


def soins_longue_duree():
    flux = "OECD.ELS.HD,DSD_HEALTH_LTCR@DF_HEALTH_LTCR_WORKER,1.0"
    cle = "%s.FLTE.PS._T._T._T._T+INST+HB._T._T._T.A" % TOUS
    lignes, url = lignes_sdmx(flux, cle)
    s = {"_T": {}, "INST": {}, "HB": {}}
    for l in lignes:
        g = GEO.get(l["REF_AREA"])
        mode = l["MODE_PROVISION"]
        if not g or mode not in s or l["MEASURE"] != "FLTE" or l["UNIT_MEASURE"] != "PS":
            continue
        if any(l[k] != "_T" for k in ("AGE", "SEX", "HEALTH_PROF", "WORK_TIME_ARNGMNT",
                                      "WORKER_STATUS", "ATTAINMENT_LEV")):
            continue
        n = personnes(l)
        if n is not None:
            s[mode].setdefault(g, {})[l["TIME_PERIOD"]] = {"n": n, "f": drapeaux(l)}
    src = source(flux, "Long-term care workers", cle, url,
                 "MEASURE=FLTE (emploi formel dans les soins de longue durée, personnes "
                 "physiques) ; UNIT_MEASURE=PS ; HEALTH_PROF=_T (infirmiers + aides-soignants) ; "
                 "MODE_PROVISION=_T, INST (établissements), HB (domicile) ; autres dimensions "
                 "= total ; depuis %d" % DEPUIS)
    return src, {m: trier(x) for m, x in s.items()}


# --------------------------------------------------------------------------- assemblage

def construire():
    sources, ind = {}, {}

    sources["ocde_gov_emploi"], s = emploi_public_gov()
    ind["emploi_public"] = {
        "source": "ocde_gov_emploi",
        "nom": "Emploi public (administrations publiques)",
        "definition": "Personnes employées par les administrations publiques au sens de la "
                      "comptabilité nationale (secteur S13 : État et organismes centraux, "
                      "administrations d'États fédérés, collectivités locales, sécurité sociale, "
                      "y compris hôpitaux publics et établissements non marchands contrôlés par "
                      "elles), quel que soit le statut (fonctionnaires, contractuels). "
                      "« pct » = part dans l'emploi total du pays.",
        "notes": [
            "Nombre de personnes physiques (pas des équivalents temps plein), concept intérieur "
            "des comptes nationaux ; la source l'exprime en milliers.",
            "Le périmètre dépend de l'organisation de chaque pays : un hôpital, une école ou "
            "une université gérés par un organisme privé ou marchand sortent du champ même "
            "s'ils sont financés sur fonds publics (cas fréquent en Allemagne, aux Pays-Bas, "
            "en Belgique). Les entreprises publiques sont exclues.",
            "Jeu « Panorama des administrations publiques – mises à jour annuelles » : c'est "
            "un instantané des comptes nationaux, moins fréquemment révisé que la série "
            "« emploi_public_cn ».",
        ],
        "unite": "personnes",
        "manquants": manquants(s),
        "series": s,
    }

    sources["ocde_cn_emploi_apu"], s = emploi_public_cn()
    ind["emploi_public_cn"] = {
        "source": "ocde_cn_emploi_apu",
        "nom": "Emploi public (comptes nationaux annuels, série courante)",
        "definition": "Emploi total du secteur des administrations publiques (S13), concept "
                      "intérieur, en personnes — tableau 12 des comptes nationaux annuels "
                      "transmis à l'OCDE. Même définition que « emploi_public », série "
                      "source plus récente et révisée.",
        "notes": [
            "Personnes physiques, pas des équivalents temps plein ; la source l'exprime en "
            "milliers.",
            "Les dernières années sont souvent provisoires (drapeau « p »).",
            "Ne couvre que les pays qui transmettent ce tableau facultatif (pas la Norvège, "
            "la Suisse ni l'Islande).",
        ],
        "unite": "personnes",
        "manquants": manquants(s),
        "series": s,
    }

    sources["ocde_medecins"], s, repli = profession(
        "OECD.ELS.HD,DSD_HEALTH_EMP_REAC@DF_PHYS,1.1", "Physicians", "PHYS")
    ind["medecins"] = {
        "source": "ocde_medecins",
        "nom": "Médecins en exercice",
        "definition": "Médecins qui dispensent des soins directement aux patients "
                      "(généralistes et spécialistes, internes compris), secteurs public et "
                      "privé confondus. « n » = personnes ; « v » = densité publiée par l'OCDE, "
                      "convertie de « pour 1 000 » en « pour 100 000 habitants ».",
        "notes": [
            "Ce n'est pas un effectif d'agents publics : les médecins libéraux et du secteur "
            "privé sont comptés.",
            "« c » indique le concept de la cellule : P = en exercice, PA = professionnellement "
            "actifs (inclut administration, recherche, santé publique), LP = autorisés à exercer "
            "(inclut retraités et expatriés) ; PA et LP surestiment par rapport à P.",
            "La densité « v » utilise la population de l'OCDE, qui peut différer de la "
            "population Eurostat au 1er janvier.",
            "Un seul concept par pays : la série « en exercice » est retenue dès qu'elle "
            "existe, même si elle est plus courte que les séries PA ou LP du même pays "
            "(Grèce et Portugal ne publient « en exercice » que pour les années récentes).",
        ] + note_repli(repli),
        "unite": "personnes",
        "manquants": manquants(s),
        "series": s,
    }

    sources["ocde_infirmiers"], s, repli = profession(
        "OECD.ELS.HD,DSD_HEALTH_REAC_EMP@DF_NURSE,1.1", "Nurses", "MINU")
    ind["infirmiers"] = {
        "source": "ocde_infirmiers",
        "nom": "Infirmiers en exercice",
        "definition": "Infirmiers qui dispensent des soins directement aux patients : "
                      "infirmiers diplômés et infirmiers de niveau intermédiaire (« associate "
                      "professional nurses »), hors aides-soignants et hors sages-femmes (sauf "
                      "pays qui ne les distinguent pas). « n » = personnes ; « v » = densité "
                      "OCDE pour 100 000 habitants.",
        "notes": [
            "Secteurs public et privé confondus, libéraux compris.",
            "Le contenu de la catégorie varie : certains pays n'ont pas d'infirmiers de niveau "
            "intermédiaire (France), d'autres en comptent beaucoup ; voir les drapeaux « d ».",
            "« c » indique le concept de la cellule : P = en exercice, PA = professionnellement "
            "actifs, LP = autorisés à exercer.",
        ] + note_repli(repli),
        "unite": "personnes",
        "manquants": manquants(s),
        "series": s,
    }

    sources["ocde_aides_soignants"], s, repli = profession(
        "OECD.ELS.HD,DSD_HEALTH_REAC_EMP@DF_CARE,1.1", "Caring personnel", "CARE")
    ind["aides_soignants"] = {
        "source": "ocde_aides_soignants",
        "nom": "Aides-soignants (personnel soignant auxiliaire)",
        "definition": "Personnel d'aide aux soins (« caring personnel », CITP 5321 et 5322 : "
                      "aides-soignants en établissement et aides à domicile), en exercice. "
                      "« n » = personnes ; « v » = densité OCDE pour 100 000 habitants.",
        "notes": [
            "Série très hétérogène d'un pays à l'autre (prise en compte ou non des aides à "
            "domicile, des auxiliaires de vie) et souvent incomplète ou interrompue (la série "
            "française s'arrête avant les dernières années) : à comparer avec prudence.",
            "« c » indique le concept de la cellule : P = en exercice, PA = professionnellement "
            "actifs.",
        ] + note_repli(repli),
        "unite": "personnes",
        "manquants": manquants(s),
        "series": s,
    }

    sources["ocde_soins_longue_duree"], par_mode = soins_longue_duree()
    notes_sld = [
        "Personnes physiques (infirmiers et aides-soignants) employées dans les soins de "
        "longue durée, secteurs public et privé confondus ; hors aidants familiaux.",
        "Couverture très inégale : beaucoup de pays ne déclarent que les établissements "
        "(c'est le cas de la France) ; comparer de préférence la série « établissements ».",
    ]
    for mode, cle, nom in (("_T", "soins_longue_duree", "Personnels des soins de longue durée "
                                                        "(établissements et domicile)"),
                           ("INST", "soins_longue_duree_etablissements",
                            "Personnels des soins de longue durée en établissement"),
                           ("HB", "soins_longue_duree_domicile",
                            "Personnels des soins de longue durée à domicile")):
        ind[cle] = {
            "source": "ocde_soins_longue_duree",
            "nom": nom,
            "definition": "Emploi formel dans les soins de longue durée (personnes), "
                          "infirmiers et aides-soignants, MODE_PROVISION=%s." % mode,
            "notes": notes_sld,
            "unite": "personnes",
            "manquants": manquants(par_mode[mode]),
            "series": par_mode[mode],
        }
    return {"sources": sources, "indicateurs": ind}


def main():
    d = construire()
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    SORTIE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    print("écrit :", SORTIE, file=sys.stderr)
    for cle, i in d["indicateurs"].items():
        an = sorted({a for s in i["series"].values() for a in s})
        fr = i["series"].get("FR", {})
        dern = max(fr) if fr else None
        print("%-36s %2d pays, %s-%s ; FR %s : %s ; manquants : %s" % (
            cle, len(i["series"]), an[0] if an else "?", an[-1] if an else "?", dern,
            json.dumps(fr.get(dern), ensure_ascii=False) if dern else "—",
            " ".join(i["manquants"]) or "aucun"))


if __name__ == "__main__":
    main()
