#!/usr/bin/env python3
"""Construit data/effectifs.json (et data/effectifs.js) à partir des sources.

Aucun chiffre n'est saisi à la main : tout est lu dans les API d'Eurostat et de
la Banque mondiale, et dans le classeur Eurostat sur les pompiers.

    python scripts/build_data.py

Dépendance : openpyxl (lecture du classeur pompiers). Les réponses sont gardées
dans .cache/ ; supprimer ce dossier pour forcer un nouveau téléchargement.
"""
import datetime
import hashlib
import json
import statistics
import sys
import urllib.parse
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
CACHE = RACINE / ".cache"
SORTIE = RACINE / "data"
UA = {"User-Agent": "Mozilla/5.0 (script de collecte statistique)"}

API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
VUE = "https://ec.europa.eu/eurostat/databrowser/view/{}/default/table?lang=fr"

UE = {
    "BE": "Belgique", "BG": "Bulgarie", "CZ": "Tchéquie", "DK": "Danemark",
    "DE": "Allemagne", "EE": "Estonie", "IE": "Irlande", "EL": "Grèce",
    "ES": "Espagne", "FR": "France", "HR": "Croatie", "IT": "Italie",
    "CY": "Chypre", "LV": "Lettonie", "LT": "Lituanie", "LU": "Luxembourg",
    "HU": "Hongrie", "MT": "Malte", "NL": "Pays-Bas", "AT": "Autriche",
    "PL": "Pologne", "PT": "Portugal", "RO": "Roumanie", "SI": "Slovénie",
    "SK": "Slovaquie", "FI": "Finlande", "SE": "Suède",
}
HORS_UE = {"IS": "Islande", "NO": "Norvège", "CH": "Suisse"}
PAYS = {**UE, **HORS_UE}

ISO3 = {
    "BE": "BEL", "BG": "BGR", "CZ": "CZE", "DK": "DNK", "DE": "DEU", "EE": "EST",
    "IE": "IRL", "EL": "GRC", "ES": "ESP", "FR": "FRA", "HR": "HRV", "IT": "ITA",
    "CY": "CYP", "LV": "LVA", "LT": "LTU", "LU": "LUX", "HU": "HUN", "MT": "MLT",
    "NL": "NLD", "AT": "AUT", "PL": "POL", "PT": "PRT", "RO": "ROU", "SI": "SVN",
    "SK": "SVK", "FI": "FIN", "SE": "SWE", "IS": "ISL", "NO": "NOR", "CH": "CHE",
}
NOM_EN = {
    "Belgium": "BE", "Bulgaria": "BG", "Czechia": "CZ", "Denmark": "DK",
    "Germany": "DE", "Estonia": "EE", "Ireland": "IE", "Greece": "EL",
    "Spain": "ES", "France": "FR", "Croatia": "HR", "Italy": "IT", "Cyprus": "CY",
    "Latvia": "LV", "Lithuania": "LT", "Luxembourg": "LU", "Hungary": "HU",
    "Malta": "MT", "Netherlands": "NL", "Austria": "AT", "Poland": "PL",
    "Portugal": "PT", "Romania": "RO", "Slovenia": "SI", "Slovakia": "SK",
    "Finland": "FI", "Sweden": "SE",
}

DEPUIS = 2008          # début des séries
FENETRE = 6            # une valeur « récente » a au plus 6 ans de moins que la plus récente du jeu
MIN_MEDIANE = 15       # pays nécessaires pour publier une médiane annuelle

DRAPEAUX = {
    "b": "rupture de série", "d": "définition différente", "e": "estimation",
    "p": "provisoire", "u": "peu fiable", "s": "estimation Eurostat",
}


def telecharger(url):
    CACHE.mkdir(exist_ok=True)
    f = CACHE / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".bin")
    if not f.exists():
        print("  GET", url[:110], file=sys.stderr)
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=90) as r:
            f.write_bytes(r.read())
    return f.read_bytes()


def eurostat(code, **filtres):
    """Renvoie (cellules, méta). cellules : {tuple des codes hors freq : (valeur, drapeau)}."""
    q = [("format", "JSON"), ("lang", "FR"), ("sinceTimePeriod", str(DEPUIS))]
    for k, v in filtres.items():
        for x in (v if isinstance(v, (list, tuple)) else [v]):
            q.append((k, x))
    for g in PAYS:
        q.append(("geo", g))
    url = API + code + "?" + urllib.parse.urlencode(q)
    d = json.loads(telecharger(url))
    ids, tailles = d["id"], d["size"]
    codes = []
    for k in ids:
        idx = d["dimension"][k]["category"]["index"]
        codes.append(sorted(idx, key=idx.get))
    statut = d.get("status", {})
    cellules = {}
    for pos, val in d["value"].items():
        p, cle = int(pos), []
        for n, c in zip(reversed(tailles), reversed(codes)):
            cle.append(c[p % n])
            p //= n
        cle.reverse()
        cellules[tuple(c for k, c in zip(ids, cle) if k != "freq")] = (val, statut.get(pos, ""))
    dims = [k for k in ids if k != "freq"]
    # Lien « humain » : même sélection, sans la liste des pays.
    court = [(k, v) for k, v in q if k != "geo"]
    meta = {"code": code, "titre": d["label"], "maj": d["updated"][:10],
            "vue": VUE.format(code), "api": API + code + "?" + urllib.parse.urlencode(court)}
    return cellules, dims, meta


def population():
    c, dims, meta = eurostat("demo_pjan", sex="T", age="TOTAL")
    pop = {}
    ig, it = dims.index("geo"), dims.index("time")
    for cle, (v, _) in c.items():
        pop.setdefault(cle[ig], {})[int(cle[it])] = v
    # Population de l'UE à 27, pour le total officiel des pompiers.
    url = API + "demo_pjan?format=JSON&sex=T&age=TOTAL&geo=EU27_2020&sinceTimePeriod=%d" % DEPUIS
    d = json.loads(telecharger(url))
    t = d["dimension"]["time"]["category"]["index"]
    pop["UE"] = {int(a): d["value"][str(i)] for a, i in t.items() if str(i) in d["value"]}
    return pop, meta


POP, META_POP = population()


def pop_de(geo, annee):
    """Population au 1er janvier ; à défaut, l'année connue la plus proche."""
    s = POP.get(geo, {})
    if annee in s:
        return s[annee]
    proches = sorted(s, key=lambda a: abs(a - annee))
    return s[proches[0]] if proches else None


def series_eurostat(code, filtres, selection, echelle=1, unite_taux=None):
    """selection(cle_dict) -> True pour les cellules de l'indicateur (hors unité).

    Renvoie {geo: {annee: {"n": effectif, "v": taux pour 100 000, "f": drapeaux, "calc": bool}}}.
    Si unite_taux est donné, le taux publié par Eurostat est repris tel quel ;
    sinon il est calculé avec la population au 1er janvier (demo_pjan).
    """
    c, dims, meta = eurostat(code, **filtres)
    res = {}
    for cle, (val, drap) in c.items():
        k = dict(zip(dims, cle))
        if not selection(k):
            continue
        cellule = res.setdefault(k["geo"], {}).setdefault(int(k["time"]), {"f": ""})
        if unite_taux and k.get("unit") == unite_taux:
            cellule["v"] = val
        else:
            cellule["n"] = cellule.get("n", 0) + val * echelle
            cellule["k"] = cellule.get("k", 0) + 1
        cellule["f"] = "".join(sorted(set(cellule["f"] + drap)))
    return res, meta


def finaliser(brut, composantes=1, calcule=True):
    """Calcule le taux quand il n'est pas publié, écarte les cellules incomplètes."""
    res = {}
    for geo, s in brut.items():
        for an, c in s.items():
            if c.get("k", composantes) != composantes and "v" not in c:
                continue
            n, v = c.get("n"), c.get("v")
            calc = False
            if v is None:
                p = pop_de(geo, an)
                if n is None or not p:
                    continue
                v, calc = n / p * 1e5, True
            cel = {"v": round(v, 2)}
            if n is not None:
                cel["n"] = round(n)
            if c["f"]:
                cel["f"] = c["f"]
            if calc and calcule:
                cel["calc"] = 1
            res.setdefault(geo, {})[an] = cel
    return res


def synthese(series, ue_officiel=None):
    """Dernière valeur par pays, moyenne pondérée et médiane européennes, rang de la France."""
    toutes = [a for s in series.values() for a in s]
    if not toutes:
        return None
    borne = max(toutes) - FENETRE
    dern = {}
    for geo, s in series.items():
        ans = [a for a in s if a >= borne]
        if ans:
            dern[geo] = max(ans)
    # Référence : l'Europe au sens du site, soit les 27 pays de l'UE, l'Islande, la Norvège et la Suisse.
    ue = [g for g in dern if g in PAYS]
    vals = [series[g][dern[g]]["v"] for g in ue]
    tot_n = tot_p = 0
    for g in ue:
        c = series[g][dern[g]]
        p = pop_de(g, dern[g])
        if p:
            # Sans effectif publié, le taux est pondéré par la population : même résultat.
            tot_n += c["n"] if "n" in c else c["v"] * p / 1e5
            tot_p += p
    out = {"dernier": dern, "ue_pays": len(ue),
           "ue_mediane": round(statistics.median(vals), 2) if vals else None,
           "ue_moyenne": round(tot_n / tot_p * 1e5, 2) if tot_p else None}
    if ue_officiel:
        out["ue_moyenne"] = round(ue_officiel["n"] / POP["UE"][ue_officiel["annee"]] * 1e5, 2)
        out["ue_officiel"] = ue_officiel
    if "FR" in dern:
        vfr = series["FR"][dern["FR"]]["v"]
        out["rang_fr"] = 1 + sum(1 for v in vals if v > vfr)
    med = {}
    for an in sorted(set(toutes)):
        v = [series[g][an]["v"] for g in PAYS if an in series.get(g, {})]
        if len(v) >= MIN_MEDIANE:
            med[an] = round(statistics.median(v), 2)
    out["mediane_annuelle"] = med
    return out


# --------------------------------------------------------------------------
# Indicateurs
# --------------------------------------------------------------------------

INDICATEURS = []
PAR_ID = {}
GROUPES = ["Sécurité", "Justice", "Défense", "Santé", "Enseignement", "Recherche", "Administration"]
# Ordre d'affichage des indicateurs de premier niveau dans chaque groupe (les autres suivent).
ORDRE = ["securite_tous", "police", "pompiers_tous", "penitentiaire", "magistrats", "avocats", "militaires",
         "branche_sante", "hopital", "medecins", "infirmiers", "aides_soignants", "soins_longue_duree",
         "branche_enseignement", "ens", "emploi_public", "branche_admin"]


def _variante(ident, etiquette, definition, series, sources, notes, plus):
    s = synthese(series, plus.pop("ue_officiel", None))
    if not s or "FR" not in s["dernier"]:
        print("  !! pas de valeur française récente pour", ident, etiquette, file=sys.stderr)
    fr = series.get("FR", {}).get(s["dernier"].get("FR"))
    print("  %-22s %-16s FR %s : %s /100 000 — Europe %s (%d pays)" % (
        ident, etiquette[:16], s["dernier"].get("FR"), fr and fr["v"], s["ue_moyenne"], s["ue_pays"]), file=sys.stderr)
    return {"etiquette": etiquette, "definition": definition, "notes": list(notes),
            "sources": sources, **plus, **s,
            "series": {g: {str(a): c for a, c in sorted(v.items())} for g, v in sorted(series.items())}}


def ajouter(ident, nom, emoji, groupe, definition, series, sources, notes=(), etiquette="Eurostat",
            parent=None, **plus):
    """Crée un indicateur avec sa première source (celle affichée par défaut)."""
    # aussi : autres fiches sous lesquelles celle-ci apparaît aussi dans l'arborescence.
    ind = {"id": ident, "nom": nom, "emoji": emoji, "groupe": groupe, "parent": parent,
           "aussi": plus.pop("aussi", []), "national": [],
           "variantes": [_variante(ident, etiquette, definition, series, sources, notes, plus)]}
    if "FR" not in ind["variantes"][0]["dernier"]:
        # Le site compare la France aux autres : sans valeur française, la fiche n'est pas publiée.
        print("  -- fiche écartée (pas de valeur française) :", ident, file=sys.stderr)
        return
    INDICATEURS.append(ind)
    PAR_ID[ident] = ind


def variante(ident, etiquette, definition, series, sources, notes=(), defaut=False, **plus):
    """Ajoute une autre source au même indicateur ; defaut=True la place en tête."""
    v = _variante(ident, etiquette, definition, series, sources, notes, plus)
    PAR_ID[ident]["variantes"].insert(0 if defaut else len(PAR_ID[ident]["variantes"]), v)


def externe(fichier):
    """Lit data/src/<fichier>.json, produit par scripts/sources/<fichier>.py."""
    return json.loads((SORTIE / "src" / (fichier + ".json")).read_text(encoding="utf-8"))


def series_externes(brut):
    """{geo: {"2022": {"n":..., "v":..., "f":...}}} -> séries finalisées (taux calculé si absent)."""
    s = {}
    for geo, ans in brut.items():
        if geo not in PAYS:
            continue
        for an, c in ans.items():
            cel = {"f": c.get("f", "") or "", "k": 1}
            if c.get("n") is not None:
                cel["n"] = c["n"]
            if c.get("v") is not None:
                cel["v"] = c["v"]
            if "n" in cel or "v" in cel:
                s.setdefault(geo, {})[int(an)] = cel
    return finaliser(s)


# --- Sécurité et justice (Eurostat, crim_just_job) -------------------------
JUSTICE = [
    ("police", "OC5412", "Policiers et gendarmes", "👮",
     "Agents de police (CITP 5412) : personnels des forces de police publiques dont la mission "
     "principale est la prévention, la détection et l'investigation des infractions et l'arrestation "
     "de leurs auteurs. Le personnel administratif et de soutien est exclu.",
     ["Le chiffre français couvre les forces nationales, gendarmerie comprise. Il passe de 215 948 "
      "à 239 838 entre 2018 et 2019 sans qu'Eurostat signale de rupture de série : l'évolution "
      "est à lire avec prudence.",
      "Les polices municipales ou locales sont comptées de façon inégale selon les pays : "
      "la comparaison reste indicative."]),
    ("magistrats", "OC2612A", "Juges professionnels", "⚖️",
     "Juges ou magistrats professionnels (CITP 2612) : personnes habilitées à juger des affaires "
     "civiles, pénales ou autres, à temps plein ou partiel, rémunérées comme telles.",
     ["Les magistrats du parquet (procureurs) ne sont pas comptés, ni les juges non professionnels "
      "(conseillers prud'homaux, juges consulaires, jurés), nombreux en France.",
      "Les systèmes judiciaires diffèrent fortement : certains pays confient à des juges des tâches "
      "assurées ailleurs par des greffiers ou des « Rechtspfleger ».",
      "Ce jeu de données porte sur la justice pénale : plusieurs pays semblent n'y déclarer qu'une partie "
      "de leurs juges (Autriche, Tchéquie, Pologne, Espagne, Italie y sont deux à sept fois plus bas que "
      "dans les données de la CEPEJ). La source « Commission / CEPEJ » est donc affichée par défaut."]),
    ("penitentiaire", "PRISA", "Personnels pénitentiaires", "🔒",
     "Personnel des établissements pénitentiaires pour adultes : surveillance, direction, soins, "
     "enseignement, administration, employés directement par l'administration pénitentiaire.",
     ["Le nombre de surveillants dépend d'abord du nombre de détenus, très variable d'un pays à l'autre.",
      "Le personnel des établissements pour mineurs est compté à part par Eurostat et n'est pas inclus ; "
      "peu de pays l'isolent."]),
]
for ident, isco, nom, emoji, definition, notes in JUSTICE:
    brut, meta = series_eurostat(
        "crim_just_job", {"sex": "T", "isco08": isco},
        lambda k: True, unite_taux="P_HTHAB")
    ajouter(ident, nom, emoji, "Justice" if ident == "magistrats" else "Sécurité", definition, finaliser(brut),
            [{**meta, "filtre": "profession %s, sexe : total ; unités « nombre » et « pour 100 000 habitants »" % isco}],
            notes)

# --- Pompiers (Eurostat, extraction ad hoc de l'enquête sur les forces de travail)
POMPIERS_PAGE = "https://ec.europa.eu/eurostat/web/products-eurostat-news/w/ddn-20260810-1"
POMPIERS_XLSX = "https://ec.europa.eu/eurostat/documents/d/products-eurostat-news/lfs-extraction-employment-firefighters-2025"


def pompiers():
    import io
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(telecharger(POMPIERS_XLSX)), data_only=True)
    ws = wb["Figure 2"]
    annee = int(str(ws["A1"].value).strip()[-4:])
    series, ue, cellules = {}, None, {}
    for ligne in ws.iter_rows(min_row=4):
        nom, n, drap = ligne[0].value, ligne[1].value, ligne[4].value
        if not nom or n is None:
            continue
        nom = nom.split("(")[0].strip()
        if nom == "EU":
            ue = {"n": round(n * 1000), "annee": annee, "cellule": ligne[1].coordinate}
            continue
        geo = NOM_EN[nom]
        series[geo] = {annee: {"n": n * 1000, "f": (drap or "").strip(), "k": 1}}
        cellules[geo] = ligne[1].coordinate
    return finaliser(series), ue, cellules


s_pomp, ue_pomp, cel_pomp = pompiers()
ajouter("pompiers", "Pompiers professionnels", "🚒", "Sécurité",
        "Pompiers (CITP 5411), y compris pompiers forestiers, dont c'est l'emploi principal. "
        "Moyenne annuelle de l'enquête sur les forces de travail.",
        s_pomp,
        [{"code": "EFT, extraction ad hoc", "titre": "EU had 372 400 professional firefighters in 2025",
          "maj": "2026-08-10", "vue": POMPIERS_PAGE, "api": POMPIERS_XLSX,
          "filtre": "classeur joint au communiqué, feuille « Figure 2 », colonne B (milliers de personnes)"},
         {**META_POP, "filtre": "population au 1er janvier, dénominateur du taux"}],
        ["Les sapeurs-pompiers volontaires ne sont pas comptés. Or ils forment la grande majorité des "
         "effectifs en France, en Allemagne ou en Autriche : ce chiffre ne mesure pas la capacité de secours.",
         "Enquête par sondage : les valeurs marquées « peu fiable » reposent sur un petit échantillon. "
         "Danemark, Irlande, Luxembourg, Malte et Slovénie ne sont pas publiés ; l'Islande, la Norvège "
         "et la Suisse ne figurent pas dans cette extraction."],
        cellules=cel_pomp)

# --- Défense (Banque mondiale, d'après l'IISS) -----------------------------
def militaires():
    url = ("https://api.worldbank.org/v2/country/%s/indicator/MS.MIL.TOTL.P1"
           "?format=json&per_page=2000&date=%d:2030" % (";".join(ISO3.values()), DEPUIS))
    entete, lignes = json.loads(telecharger(url))
    inv = {v: k for k, v in ISO3.items()}
    series = {}
    for l in lignes:
        if l["value"] is not None:
            series.setdefault(inv[l["countryiso3code"]], {})[int(l["date"])] = {"n": l["value"], "f": "", "k": 1}
    return finaliser(series), entete["lastupdated"], url


s_mil, maj_mil, url_mil = militaires()
ajouter("militaires", "Militaires", "🪖", "Défense",
        "Personnel des forces armées : militaires d'active, plus les forces paramilitaires lorsqu'elles "
        "peuvent appuyer ou remplacer les forces régulières.",
        s_mil,
        [{"code": "MS.MIL.TOTL.P1", "titre": "Armed forces personnel, total (Banque mondiale, d'après l'IISS, The Military Balance)",
          "maj": maj_mil, "vue": "https://data.worldbank.org/indicator/MS.MIL.TOTL.P1", "api": url_mil,
          "filtre": "effectif total par pays"},
         {**META_POP, "filtre": "population au 1er janvier, dénominateur du taux"}],
        ["La Banque mondiale n'a pas publié cet indicateur au-delà de 2020 : les chiffres sont antérieurs "
         "à la guerre en Ukraine et aux hausses d'effectifs qui ont suivi.",
         "Les forces paramilitaires sont incluses : pour la France, les gendarmes sont donc comptés ici "
         "et aussi parmi les policiers. Ne pas additionner les deux lignes."],
        etiquette="Banque mondiale")

# --- Santé (Eurostat, hlth_rs_prs2) ----------------------------------------
STATUTS = ["PRACT", "PACT", "LIC"]
NOM_STATUT = {"PRACT": "en exercice auprès des patients", "PACT": "professionnellement actifs",
              "LIC": "habilités à exercer"}
SANTE = [
    ("medecins", "PHYS", "Médecins", "🩺",
     "Médecins généralistes et spécialistes, salariés ou libéraux, internes compris."),
    ("infirmiers", "NRS", "Infirmiers", "💉",
     "Infirmiers dont le diplôme répond aux exigences de la directive européenne 2005/36/CE "
     "(infirmiers de soins généraux)."),
    ("sages_femmes", "MWS", "Sages-femmes", "🤱",
     "Sages-femmes dont le diplôme répond aux exigences de la directive européenne 2005/36/CE."),
    ("dentistes", "DENT", "Chirurgiens-dentistes", "🦷", "Chirurgiens-dentistes, salariés ou libéraux."),
    ("pharmaciens", "PHARM", "Pharmaciens", "💊",
     "Pharmaciens d'officine, hospitaliers ou d'industrie selon le concept retenu par le pays."),
    ("kines", "PHYSIO", "Kinésithérapeutes", "🦵", "Masseurs-kinésithérapeutes (physiothérapeutes)."),
    ("aides_soignants", "PER_CARE", "Aides-soignants", "🤲",
     "Aides-soignants en établissement et aides à domicile (CITP 5321 et 5322)."),
]
for ident, spec, nom, emoji, definition in SANTE:
    par_statut = {}
    for st in STATUTS:
        brut, meta = series_eurostat(
            "hlth_rs_prs2", {"med_spec": spec, "wstatus": st, "unit": ["NR", "P_HTHAB"]},
            lambda k: True, unite_taux="P_HTHAB")
        par_statut[st] = finaliser(brut)
    # Un seul concept par pays : le plus proche de « en exercice » qui soit récent.
    borne = max(a for s in par_statut.values() for g in s.values() for a in g) - FENETRE
    series, concept = {}, {}
    for geo in PAYS:
        for st in STATUTS:
            s = par_statut[st].get(geo, {})
            if any(a >= borne for a in s):
                series[geo], concept[geo] = s, st
                break
    autres = sorted(PAYS[g] for g, st in concept.items() if st != "PRACT")
    notes = ["Concept privilégié : professionnels « en exercice » (au contact des patients). "
             "À défaut, « professionnellement actifs » (y compris enseignement, recherche, administration) "
             "ou « habilités à exercer » (inscrits à l'ordre, même inactifs), ce qui gonfle le chiffre."]
    if autres:
        notes.append("Pays pour lesquels un concept plus large est utilisé : "
                     + ", ".join("%s (%s)" % (PAYS[g], NOM_STATUT[concept[g]])
                                 for g in sorted(concept, key=PAYS.get) if concept[g] != "PRACT") + ".")
    ajouter(ident, nom, emoji, "Santé", definition, series,
            [{**meta, "filtre": "spécialité %s ; unités « nombre » et « pour 100 000 habitants » ; "
              "statut PRACT, à défaut PACT puis LIC" % spec}],
            notes, concept=concept)

# --- Médecins par catégorie (Eurostat, hlth_rs_physcat) --------------------
CATEGORIES = [
    ("med_generalistes", "GEN", "medecins", "Médecins généralistes", "🩺",
     "Praticiens en médecine générale : médecins généralistes et autres praticiens non spécialisés."),
    ("med_specialistes", "SPEC", "medecins", "Médecins spécialistes", "🔬",
     "Praticiens en médecine spécialisée, toutes spécialités médicales et chirurgicales."),
    ("med_pediatres", "PAED", "med_specialistes", "Pédiatres", "🧒", "Pédiatres généralistes."),
    ("med_gyneco", "GYN", "med_specialistes", "Gynécologues-obstétriciens", "🤰", "Gynécologues et obstétriciens."),
    ("med_psychiatres", "PSY", "med_specialistes", "Psychiatres", "🧠", "Psychiatres."),
    ("med_spe_medicales", "MED", "med_specialistes", "Spécialités médicales", "💓",
     "Groupe des spécialités médicales : cardiologie, médecine interne, radiologie, neurologie, dermatologie, etc."),
    ("med_spe_chirurgicales", "SURG", "med_specialistes", "Spécialités chirurgicales", "🔪",
     "Groupe des spécialités chirurgicales : chirurgie, anesthésie-réanimation, ophtalmologie, urologie, médecine d'urgence, etc."),
]
for ident, spec, parent, nom, emoji, definition in CATEGORIES:
    brut, meta = series_eurostat("hlth_rs_physcat", {"med_spec": spec, "unit": ["NR", "P_HTHAB"]},
                                 lambda k: True, unite_taux="P_HTHAB")
    ajouter(ident, nom, emoji, "Santé", definition, finaliser(brut),
            [{**meta, "filtre": "catégorie %s ; unités « nombre » et « pour 100 000 habitants »" % spec}],
            ["Chaque pays retient son propre concept (en exercice, professionnellement actifs ou habilités à "
             "exercer) : le total des catégories ne coïncide pas toujours avec le nombre de médecins de la fiche parente.",
             "La frontière entre généralistes et spécialistes varie : internes, médecins sans spécialité "
             "reconnue et « autres praticiens » sont classés différemment selon les pays."],
            parent=parent)

# --- Enseignement (Eurostat, educ_uoe_perp01) ------------------------------
ENSEIGNANTS = [
    ("ens", ["ED02", "ED1", "ED2-4", "ED5-8"], None, "Enseignants", "🧑‍🏫",
     "Enseignants et personnel académique, de la maternelle à l'université (CITE 02 à 8) : somme du "
     "préprimaire, du primaire, du secondaire (post-secondaire non supérieur compris) et du supérieur."),
    ("ens_maternelle", ["ED02"], "ens", "Maternelle", "🧸",
     "Enseignants du préprimaire (CITE 02), l'école maternelle en France."),
    ("ens_primaire", ["ED1"], "ens", "Primaire", "✏️",
     "Enseignants de l'enseignement primaire (CITE 1), l'école élémentaire en France : "
     "les « instituteurs », aujourd'hui professeurs des écoles."),
    ("ens_college", ["ED2"], "ens", "Collège", "📐",
     "Enseignants du premier cycle du secondaire (CITE 2), le collège en France."),
    ("ens_lycee", ["ED3"], "ens", "Lycée", "📚",
     "Enseignants du second cycle du secondaire (CITE 3), le lycée en France, voies générale, "
     "technologique et professionnelle."),
    ("ens_lycee_general", ["ED34"], "ens_lycee", "Lycée général et technologique", "📖",
     "Enseignants du second cycle du secondaire, programmes généraux (CITE 34)."),
    ("ens_lycee_pro", ["ED35"], "ens_lycee", "Lycée professionnel", "🛠️",
     "Enseignants du second cycle du secondaire, programmes professionnels (CITE 35), apprentissage compris "
     "selon les pays."),
    ("ens_superieur", ["ED5-8"], "ens", "Supérieur", "🎓",
     "Personnel enseignant de l'enseignement supérieur (CITE 5 à 8)."),
    ("ens_sup_court", ["ED5"], "ens_superieur", "Supérieur court (BTS, BUT)", "🧪",
     "Personnel enseignant du supérieur de cycle court (CITE 5) : en France, sections de technicien "
     "supérieur et formations de niveau bac + 2."),
    ("ens_sup_long", ["ED6-8"], "ens_superieur", "Licence, master, doctorat", "🏛️",
     "Personnel enseignant du supérieur hors cycle court (CITE 6 à 8) : universités et grandes écoles."),
]
for ident, niveaux, parent, nom, emoji, definition in ENSEIGNANTS:
    brut, meta = series_eurostat(
        "educ_uoe_perp01", {"sex": "T", "age": "TOTAL", "isced11": niveaux}, lambda k: True)
    ajouter(ident, nom, emoji, "Enseignement", definition, finaliser(brut, len(niveaux)),
            [{**meta, "filtre": "niveau(x) CITE %s ; sexe et âge : total ; nombre de personnes" % " + ".join(niveaux)},
             {**META_POP, "filtre": "population au 1er janvier, dénominateur du taux"}],
            ["Personnes physiques (et non équivalents temps plein), secteurs public et privé confondus.",
             "Seuls les enseignants « devant élèves » sont comptés : chefs d'établissement, conseillers "
             "d'éducation, surveillants, accompagnants d'élèves handicapés, personnels administratifs et "
             "techniques n'y figurent pas, et Eurostat ne publie pas leur effectif. L'écart avec la branche "
             "« tous les emplois de l'enseignement » en donne l'ordre de grandeur.",
             "Rapporté à la population totale, le chiffre dépend de la part des jeunes dans chaque pays "
             "et de la durée de chaque cycle (le primaire dure 4 ans en Allemagne, 5 en France, 6 en Espagne). "
             "Le taux d'encadrement des élèves se lit dans le tableau Eurostat educ_uoe_perp04."],
            parent=parent, quoi=None if parent is None else "enseignants (%s)" % nom.lower())

# --- Branches entières (Eurostat, comptes nationaux) -----------------------
BRANCHES = [
    ("branche_admin", "O", "Administration", "Branche « administration publique et défense »", "🏛️",
     "Emploi de la branche O (NACE Rév. 2) : administration générale, justice, police, défense, "
     "sécurité sociale obligatoire. Enseignement et santé n'en font pas partie."),
    ("branche_enseignement", "P", "Enseignement", "Tous les emplois de l'enseignement", "🏫",
     "Emploi de la branche P : tous les métiers de l'enseignement (enseignants et non-enseignants), "
     "public et privé, formation continue et auto-écoles comprises."),
    ("branche_sante", "Q", "Santé", "Tous les emplois de la santé et du social", "🏥",
     "Emploi de la branche Q : hôpitaux, médecine de ville, hébergement médico-social, action sociale, "
     "public et privé."),
]
for ident, nace, groupe, nom, emoji, definition in BRANCHES:
    brut, meta = series_eurostat(
        "nama_10_a64_e", {"unit": "THS_PER", "na_item": "EMP_DC", "nace_r2": nace},
        lambda k: True, echelle=1000)
    ajouter(ident, nom, emoji, groupe, definition, finaliser(brut),
            [{**meta, "filtre": "branche %s ; emploi total, concept intérieur, milliers de personnes" % nace},
             {**META_POP, "filtre": "population au 1er janvier, dénominateur du taux"}],
            ["Il s'agit d'une branche d'activité entière, tous statuts confondus (fonctionnaires, "
             "contractuels, salariés du privé, indépendants) : ce n'est pas le nombre de fonctionnaires.",
             "Un pays qui sous-traite au privé (nettoyage, restauration, informatique) voit ces emplois "
             "sortir de la branche.",
             "Emploi « intérieur » : les travailleurs frontaliers sont comptés là où ils travaillent, "
             "ce qui gonfle le chiffre du Luxembourg."],
            quoi="emplois dans cette branche")

# --------------------------------------------------------------------------
# Sources complémentaires : fichiers data/src/*.json produits par scripts/sources/*.py
# --------------------------------------------------------------------------
SRC_POP = {**META_POP, "filtre": "population au 1er janvier, dénominateur du taux"}

# --- Militaires : OTAN (source par défaut, plus récente que la Banque mondiale)
_otan = externe("otan")
_m = _otan["indicateurs"]["militaires"]
variante("militaires", "OTAN", _m["definition"], series_externes(_m["series"]),
         [_otan["source"], SRC_POP],
         _m["notes"] + ["Les réservistes ne sont pas comptés, et aucune source ouverte ne permet de les comparer "
                        "entre pays : ni la Banque mondiale, ni l'OTAN, ni l'Agence européenne de défense n'en "
                        "publient. Les définitions nationales vont du volontaire sous contrat à l'ensemble des "
                        "anciens conscrits."],
         defaut=True)

# --- Justice : tableau de bord de la justice dans l'UE (Commission, d'après la CEPEJ)
# Le classeur ne publie que des taux pour 100 000 habitants, sans effectifs.
_eujs = externe("cepej")


def _taux(nom):
    return series_externes({g: {a: {"v": c["n"]} for a, c in s.items()}
                            for g, s in _eujs["indicateurs"][nom]["series"].items()})


def _src_eujs(feuille):
    return [{**{k: _eujs["source"][k] for k in ("code", "titre", "maj", "vue", "api")},
             "filtre": "classeur 2026_EUJS_quantitative.xlsx, feuille « %s », valeurs pour 100 000 habitants" % feuille}]


variante("magistrats", "Commission / CEPEJ",
         "Juges professionnels en équivalent temps plein, postes pourvus au 31 décembre, d'après les "
         "réponses des États à la CEPEJ (Conseil de l'Europe), repris dans le tableau de bord de la justice de l'UE.",
         _taux("juges"), _src_eujs("Fig(36)Judges"),
         ["Équivalents temps plein, alors qu'Eurostat compte des personnes : l'écart est sensible là où "
          "le temps partiel est fréquent (Allemagne).",
          "Le classeur ne donne que le taux pour 100 000 habitants, calculé avec la population retenue "
          "par la CEPEJ ; les effectifs ne sont pas publiés.",
          "Hors procureurs et hors juges non professionnels. Les effectifs de procureurs et de greffiers "
          "existent dans la base CEPEJ-STAT, mais elle n'est pas téléchargeable : ils ne figurent pas sur ce site."],
         defaut=True)
ajouter("avocats", "Avocats", "💼", "Justice",
        "Avocats inscrits à un barreau et habilités à exercer, d'après les réponses des États à la CEPEJ "
        "(Conseil de l'Europe), repris dans le tableau de bord de la justice de l'UE.",
        _taux("avocats"), _src_eujs("Fig(38)Lawyers"),
        ["Profession libérale, et non effectif public : elle est donnée ici pour situer la taille du "
         "monde judiciaire.",
         "Personnes inscrites (et non équivalents temps plein) ; le périmètre de la profession varie "
         "(juristes d'entreprise, « solicitors », notaires inclus ou non selon les pays).",
         "Le classeur ne donne que le taux pour 100 000 habitants ; les effectifs ne sont pas publiés."],
        etiquette="Commission / CEPEJ")

# --- OCDE : emploi public, et recoupement des médecins et infirmiers
_ocde = externe("ocde")


def _ocde_series(cle):
    """Effectifs seuls : le taux est recalculé avec la population Eurostat, comme ailleurs."""
    return series_externes({g: {a: {"n": c.get("n"), "f": c.get("f", "")} for a, c in s.items()}
                            for g, s in _ocde["indicateurs"][cle]["series"].items()})


def _ocde_src(cle):
    return [_ocde["sources"][_ocde["indicateurs"][cle]["source"]], SRC_POP]


_e = _ocde["indicateurs"]["emploi_public"]
ajouter("emploi_public", "Emploi public, toutes administrations", "🧾", "Administration",
        _e["definition"], _ocde_series("emploi_public"), _ocde_src("emploi_public"),
        _e["notes"] + ["Chypre et Malte ne sont pas couverts par l'OCDE."],
        etiquette="OCDE", quoi="agents des administrations publiques")
for _cle in ("medecins", "infirmiers"):
    _i = _ocde["indicateurs"][_cle]
    variante(_cle, "OCDE", _i["definition"].split(" « n »")[0], _ocde_series(_cle), _ocde_src(_cle),
             ["Eurostat et l'OCDE collectent ces chiffres par un questionnaire commun : les deux sources "
              "se recoupent presque partout, et un écart signale une révision ou un concept différent.",
              "Concept « en exercice » quand il existe, sinon « professionnellement actifs » ou « habilités à exercer »."])

# --- Hôpital (Eurostat, hlth_rs_prshp2) ------------------------------------
HOPITAL = [
    ("hopital", "TOTAL", None, "Emploi hospitalier", "🏨",
     "Ensemble des personnes employées par les hôpitaux, publics et privés : soignants, médico-techniques, "
     "administratifs et techniques."),
    ("aides_hopital", "ASSI_HC", "hopital", "Aides-soignants à l'hôpital", "🤲",
     "Aides-soignants employés par les hôpitaux, publics et privés."),
    ("autres_soignants_hopital", "HSP_OTH", "hopital", "Autres soignants et médico-techniques à l'hôpital", "🧪",
     "Autres professionnels de santé employés par les hôpitaux : manipulateurs radio, techniciens de "
     "laboratoire, pharmaciens, rééducateurs, psychologues, etc."),
    ("admin_hopital", "STAF_OTH", "hopital", "Personnels administratifs et techniques des hôpitaux", "🗂️",
     "Personnels non soignants employés par les hôpitaux : administration, logistique, entretien, restauration."),
    ("med_hopital", "PHYS", "medecins", "Médecins à l'hôpital", "🏨",
     "Médecins employés par les hôpitaux, publics et privés, internes compris."),
    ("inf_hopital", "NRS_MWS", "hopital", "Infirmiers et sages-femmes à l'hôpital", "🏨",
     "Infirmiers et sages-femmes employés par les hôpitaux, publics et privés."),
]
for ident, spec, parent, nom, emoji, definition in HOPITAL:
    brut, meta = series_eurostat("hlth_rs_prshp2", {"med_spec": spec, "unit": ["HC", "HC_HTHAB"]},
                                 lambda k: True, unite_taux="HC_HTHAB")
    ajouter(ident, nom, emoji, "Santé", definition, finaliser(brut),
            [{**meta, "filtre": "catégorie %s ; personnes physiques (HC) et pour 100 000 habitants (HC_HTHAB)" % spec}],
            ["Personnes physiques, et non équivalents temps plein : un praticien partagé entre deux hôpitaux "
             "ou entre l'hôpital et la ville peut être compté plusieurs fois.",
             "La part « hors hôpital » ne se déduit pas par soustraction : la fiche parente et celle-ci ne "
             "reposent pas sur le même recensement ni, selon les pays, sur le même concept.",
             "Les libéraux qui exercent en clinique sans en être salariés sont comptés ou non selon les pays."],
            parent=parent, aussi=["hopital"] if ident == "med_hopital" else [],
            quoi="personnes employées par les hôpitaux" if ident == "hopital" else None)

# --- Détail de la branche santé-social (Eurostat, comptes nationaux) --------
for ident, nace, nom, emoji, definition in [
    ("branche_sante_soins", "Q86", "Activités de santé (hôpitaux, médecine de ville)", "⚕️",
     "Emploi de la division 86 : activités hospitalières, médecins et dentistes de ville, laboratoires, "
     "ambulances, paramédicaux, public et privé."),
    ("branche_social", "Q87_Q88", "Hébergement médico-social et action sociale", "🧓",
     "Emploi des divisions 87 et 88 : EHPAD et hébergement médico-social, aide à domicile, crèches, "
     "accueil de personnes handicapées, action sociale, public et privé."),
]:
    brut, meta = series_eurostat("nama_10_a64_e", {"unit": "THS_PER", "na_item": "EMP_DC", "nace_r2": nace},
                                 lambda k: True, echelle=1000)
    ajouter(ident, nom, emoji, "Santé", definition, finaliser(brut),
            [{**meta, "filtre": "division %s ; emploi total, concept intérieur, milliers de personnes" % nace}, SRC_POP],
            ["Branche d'activité entière, tous statuts et tous métiers confondus, soignants ou non.",
             "La frontière entre santé et médico-social varie selon les pays (soins de longue durée, crèches)."],
            parent="branche_sante", quoi="emplois dans cette branche")

# --- Tous les métiers de la sécurité (Eurostat, enquête sur les forces de travail)
brut, meta = series_eurostat("lfsa_egai2d", {"isco08": "OC54", "age": "Y15-74", "sex": "T", "unit": "THS_PER"},
                             lambda k: True, echelle=1000)
ajouter("securite_tous", "Tous les métiers de la sécurité, privé compris", "🛡️", "Sécurité",
        "Personnel des services de protection et de sécurité (CITP 54) : policiers, pompiers, surveillants "
        "de prison, mais aussi agents de sécurité privée, d'après ce que les personnes déclarent comme "
        "emploi principal à l'enquête sur les forces de travail.",
        finaliser(brut),
        [{**meta, "filtre": "profession OC54 ; 15-74 ans ; sexe : total ; milliers de personnes"}, SRC_POP],
        ["Enquête par sondage auprès des ménages : les personnes vivant en caserne ou en collectivité "
         "sont mal couvertes, et le chiffre ne coïncide pas avec les effectifs administratifs.",
         "La sécurité privée (vigiles, agents de surveillance) est comprise : ce n'est pas un effectif public."],
        quoi="personnes exerçant un métier de la sécurité")

# --- Enseignants du public et du privé (Eurostat, educ_uoe_perp02) ----------
for ident, secteur, nom, emoji in [("ens_public", "PUB", "Écoles, collèges et lycées publics", "🏫"),
                                   ("ens_prive", "PRV", "Écoles, collèges et lycées privés", "🏠")]:
    _niv = ["ED02", "ED1", "ED2", "ED3"]
    brut, meta = series_eurostat(
        "educ_uoe_perp02", {"sex": "T", "worktime": "TOTAL", "sector": secteur, "isced11": _niv}, lambda k: True)
    ajouter(ident, nom, emoji, "Enseignement",
            "Enseignants des établissements %s, de la maternelle au lycée (CITE 02, 1, 2 et 3)."
            % ("publics" if secteur == "PUB" else "privés, sous contrat ou non"),
            finaliser(brut, len(_niv)),
            [{**meta, "filtre": "secteur %s ; niveaux CITE %s ; sexe : total ; temps de travail : total ; "
              "nombre de personnes" % (secteur, " + ".join(_niv))}, SRC_POP],
            ["Personnes physiques. Le supérieur et le post-secondaire non supérieur ne sont pas compris, à la "
             "différence de la fiche « Enseignants » : la répartition public / privé du supérieur n'est pas "
             "publiée pour la France.",
             "Un établissement privé financé majoritairement sur fonds publics (privé sous contrat en France, "
             "écoles libres en Belgique et aux Pays-Bas) reste classé « privé »."],
            parent="ens", quoi="enseignants (%s)" % nom.lower())

# --- Recherche (Eurostat, rd_p_persocc) -------------------------------------
for ident, secteur, parent, nom, emoji, definition in [
    ("chercheurs", "TOTAL", None, "Chercheurs", "🔭",
     "Chercheurs, tous secteurs : personnes qui conçoivent ou créent des connaissances nouvelles, "
     "doctorants rémunérés compris (manuel de Frascati)."),
    ("chercheurs_etat", "GOV", "chercheurs", "Organismes publics de recherche", "🏛️",
     "Chercheurs du secteur de l'État : organismes publics de recherche (en France CNRS, Inserm, CEA, INRAE…)."),
    ("chercheurs_sup", "HES", "chercheurs", "Universités et enseignement supérieur", "🎓",
     "Chercheurs du secteur de l'enseignement supérieur : enseignants-chercheurs, doctorants, "
     "personnels hospitalo-universitaires."),
    ("chercheurs_entreprises", "BES", "chercheurs", "Entreprises", "🏭",
     "Chercheurs du secteur des entreprises, publiques ou privées."),
]:
    brut, meta = series_eurostat(
        "rd_p_persocc", {"sectperf": secteur, "prof_pos": "RSE", "sex": "T", "unit": "HC"}, lambda k: True)
    ajouter(ident, nom, emoji, "Recherche", definition, finaliser(brut),
            [{**meta, "filtre": "secteur %s ; chercheurs (RSE) ; sexe : total ; personnes physiques (HC)" % secteur},
             SRC_POP],
            ["Personnes physiques : un enseignant-chercheur compte pour une personne même s'il ne consacre "
             "qu'une partie de son temps à la recherche. En équivalent temps plein, le chiffre est plus bas.",
             "Les enseignants-chercheurs figurent aussi parmi les enseignants du supérieur : ne pas additionner."],
            parent=parent, quoi=None if parent is None else "chercheurs (%s)" % nom.lower())

# --- OCDE : séries complémentaires ------------------------------------------
_i = _ocde["indicateurs"]["emploi_public_cn"]
variante("emploi_public", "OCDE, comptes annuels", _i["definition"], _ocde_series("emploi_public_cn"),
         _ocde_src("emploi_public_cn"), _i["notes"], quoi="agents des administrations publiques")
_i = _ocde["indicateurs"]["aides_soignants"]
variante("aides_soignants", "OCDE", _i["definition"].split(" « n »")[0], _ocde_series("aides_soignants"),
         _ocde_src("aides_soignants"), [n for n in _i["notes"] if "« c »" not in n])
_i = _ocde["indicateurs"]["soins_longue_duree_etablissements"]
ajouter("soins_longue_duree", "Soignants des EHPAD et établissements de long séjour", "🛏️", "Santé",
        "Infirmiers et aides-soignants employés dans les établissements de soins de longue durée "
        "(EHPAD, unités de long séjour), secteurs public et privé.",
        _ocde_series("soins_longue_duree_etablissements"), _ocde_src("soins_longue_duree_etablissements"),
        _i["notes"], etiquette="OCDE")

# --- Pompiers, volontaires compris (CTIF) -----------------------------------
_ctif = externe("ctif")
_NOTES_CTIF = [
    "Chiffres déclarés par les correspondants nationaux du CTIF, sans définition harmonisée : dans certains "
    "pays (Slovénie, Autriche, Pologne, Allemagne) « volontaires » semble désigner tous les membres des "
    "corps et associations, ailleurs les seuls pompiers opérationnels. Le classement est donc fragile.",
    "Le tableau du CTIF ne date pas ses lignes (« données les plus récentes, 2010-2024 ») : l'année affichée "
    "est celle du premier rapport annuel où le chiffre apparaît, et peut être surestimée d'un an ou deux.",
    "Espagne, Malte et Islande sont absentes ; Italie et Norvège, inchangées depuis plus de dix ans, sont écartées.",
    "Tableau lu dans un PDF : le script vérifie que chaque colonne retombe sur le total imprimé.",
]
_SRC_CTIF = [_ctif["source"], SRC_POP]


def _ctif_series(cle):
    return series_externes(_ctif["indicateurs"][cle]["series"])


ajouter("pompiers_tous", "Pompiers, volontaires compris", "🚒", "Sécurité",
        "Ensemble des sapeurs-pompiers déclarés au CTIF (Comité technique international de prévention et "
        "d'extinction du feu) : professionnels, pompiers à temps partiel et volontaires.",
        _ctif_series("pompiers_tous"), _SRC_CTIF, _NOTES_CTIF, etiquette="CTIF",
        quoi="pompiers, volontaires compris")
PAR_ID["pompiers"]["parent"] = "pompiers_tous"
variante("pompiers", "CTIF", "Sapeurs-pompiers professionnels (« career ») déclarés au CTIF.",
         _ctif_series("pompiers_pro"), _SRC_CTIF,
         _NOTES_CTIF + ["Le chiffre français (54 503) dépasse celui des seuls professionnels civils : il "
                        "comprend vraisemblablement les pompiers militaires de Paris et de Marseille."],
         defaut=True)
ajouter("pompiers_volontaires", "Pompiers volontaires", "🧯", "Sécurité",
        "Sapeurs-pompiers volontaires déclarés au CTIF.",
        _ctif_series("pompiers_volontaires"), _SRC_CTIF,
        _NOTES_CTIF + ["Danemark, Norvège et Suède ne déclarent pas de volontaires mais des pompiers "
                       "« à temps partiel », rémunérés, comptés sur la ligne suivante."],
        etiquette="CTIF", parent="pompiers_tous")
ajouter("pompiers_temps_partiel", "Pompiers à temps partiel", "⏱️", "Sécurité",
        "Pompiers rémunérés à temps partiel (« part time ») déclarés au CTIF : catégorie propre aux pays "
        "nordiques, à l'Irlande ou aux Pays-Bas, proche dans les faits du volontariat français.",
        _ctif_series("pompiers_temps_partiel"), _SRC_CTIF, _NOTES_CTIF,
        etiquette="CTIF", parent="pompiers_tous")

# --- Chiffres nationaux français (data/src/france.json) --------------------
# La DEPP ne sépare pas maternelle et élémentaire : le premier et le second degré
# sont rattachés à la fiche « Enseignants ».
RATTACHEMENT = {"ens_maternelle": "ens", "ens_primaire": None, "ens_secondaire": "ens", "pompiers": "pompiers_tous",
                "mil_reserve": None, "mil_civils": "militaires"}  # réserve : déjà sous « militaires »
for _id, _liste in externe("france")["national"].items():
    _cible = RATTACHEMENT.get(_id, _id)
    if _cible is None:
        continue
    if _cible not in PAR_ID:
        print("  !! chiffre national sans fiche :", _id, file=sys.stderr)
        continue
    PAR_ID[_cible]["national"].extend(_liste)

# --------------------------------------------------------------------------
# --- Axes du détail : selon quel découpage une fiche se déplie ---------------
# (identifiant de la fiche, identifiant du parent) -> intitulé affiché au-dessus des lignes.
AXES = {
    "Par statut": [("pompiers", "pompiers_tous"), ("pompiers_volontaires", "pompiers_tous")],
    "Par activité": [("branche_sante_soins", "branche_sante"), ("branche_social", "branche_sante")],
    "Par métier": [(i, "hopital") for i in ("med_hopital", "inf_hopital", "aides_hopital",
                                              "autres_soignants_hopital", "admin_hopital")],
    "Par catégorie": [("med_generalistes", "medecins"), ("med_specialistes", "medecins")],
    "Dont": [("med_hopital", "medecins")],
    "Par spécialité": [(i, "med_specialistes") for i in ("med_pediatres", "med_gyneco", "med_psychiatres",
                                                           "med_spe_medicales", "med_spe_chirurgicales")],
    "Par niveau": [(i, "ens") for i in ("ens_maternelle", "ens_primaire", "ens_college", "ens_lycee", "ens_superieur")],
    "Par type d'établissement, de la maternelle au lycée": [("ens_public", "ens"), ("ens_prive", "ens")],
    "Par voie": [("ens_lycee_general", "ens_lycee"), ("ens_lycee_pro", "ens_lycee")],
    "Par cycle": [("ens_sup_court", "ens_superieur"), ("ens_sup_long", "ens_superieur")],
    "Par secteur": [(i, "chercheurs") for i in ("chercheurs_etat", "chercheurs_sup", "chercheurs_entreprises")],
}
for _i in INDICATEURS:
    _i["axes"] = {}
for _axe, _couples in AXES.items():
    for _id, _parent in _couples:
        assert _parent in [PAR_ID[_id]["parent"]] + PAR_ID[_id]["aussi"], (_id, _parent)
        PAR_ID[_id]["axes"][_parent] = _axe
for _i in INDICATEURS:
    for _p in ([_i["parent"]] if _i["parent"] else []) + _i["aussi"]:
        assert _p in _i["axes"], "axe manquant : %s sous %s" % (_i["id"], _p)

_nb = {}
for _i in INDICATEURS:
    for _p in ([_i["parent"]] if _i["parent"] else []) + _i["aussi"]:
        _nb[_p] = _nb.get(_p, 0) + 1
_seuls = [p for p, n in _nb.items() if n == 1]
assert not _seuls, "fiches dépliables sur un seul élément : %s" % _seuls

sortie = {
    "maj": datetime.date.today().isoformat(),
    "pays": PAYS, "ue": sorted(UE), "drapeaux": DRAPEAUX,
    "population": {g: {str(a): v for a, v in sorted(s.items())} for g, s in sorted(POP.items())},
    "source_population": META_POP,
    "groupes": GROUPES,
    "indicateurs": sorted(INDICATEURS, key=lambda i: (
        GROUPES.index(i["groupe"]), ORDRE.index(i["id"]) if i["id"] in ORDRE else len(ORDRE))),
}
SORTIE.mkdir(exist_ok=True)
txt = json.dumps(sortie, ensure_ascii=False, separators=(",", ":"))
(SORTIE / "effectifs.json").write_text(txt, encoding="utf-8")
# Copie chargée par <script> : le site s'ouvre aussi en double-cliquant sur index.html.
(SORTIE / "effectifs.js").write_text("window.EFFECTIFS=" + txt + ";\n", encoding="utf-8")
print("écrit : data/effectifs.json (%d Ko), %d indicateurs" % (len(txt) // 1024, len(INDICATEURS)), file=sys.stderr)
