# leseffectifsfrancais.fr

**Combien pour 1 000 habitants ?** — https://leseffectifsfrancais.fr

Site statique qui compare les effectifs de la France à ceux des autres pays
d'Europe (les 27 de l'Union européenne, l'Islande, la Norvège et la Suisse),
rapportés à la population : policiers, pompiers, juges, militaires,
médecins, infirmiers, enseignants, chercheurs, agents publics… 52 fiches
rangées dans une arborescence que l'on déplie.

## Ce que le site montre

- **Une arborescence explorable.** Chaque ligne de la liste peut se déplier :
  « Enseignants » → maternelle, primaire, collège, lycée (→ général /
  professionnel), supérieur (→ court / licence-master-doctorat), public, privé ;
  « Médecins » → généralistes, spécialistes (→ pédiatres, psychiatres…), à
  l'hôpital ; « Emploi hospitalier » → médecins, infirmiers, aides-soignants,
  autres soignants, administratifs ; « Pompiers » → professionnels, volontaires.
  Une fiche parente affiche le tableau « Le détail » de ses lignes, regroupées par
  axe de découpage (par niveau, par catégorie…), avec leur somme comparée au total.
  Aucune fiche ne se déplie sur un seul élément (le script le vérifie).
- **Deux affichages** : pour 1 000 habitants ou « 1 pour N habitants ».
- **Par fiche** : la phrase de synthèse, le classement des pays (dernière année
  publiée par chacun, moyenne européenne), l'évolution depuis 2008
  (France, pays choisi, médiane européenne), la définition, les réserves de
  comparabilité et les sources avec leurs liens.
- **Un lien vers la source** sous la phrase de synthèse et sous chaque graphique
  (page de référence et données brutes), en plus du bloc « Sources » détaillé.
- **Plusieurs sources pour un même métier**, quand elles existent : un
  sélecteur « Source » bascule de l'une à l'autre (juges : Commission/CEPEJ ou
  Eurostat ; militaires : OTAN ou Banque mondiale ; médecins, infirmiers,
  aides-soignants : Eurostat ou OCDE ; pompiers professionnels : Eurostat ou CTIF).
- **Les chiffres nationaux français** sous la fiche (« En France, selon les
  organismes nationaux ») : police nationale, gendarmerie et police municipale
  séparées ; pompiers professionnels, volontaires et militaires ; militaires
  d'active, réservistes et civils de la défense ; juges et procureurs ;
  professions de santé (DREES) ; enseignants (DEPP, MESR) ; fonction publique (Insee).
- **Deux colonnes facultatives** dans la liste, par cases à cocher : l'écart à la
  moyenne européenne (coché par défaut) et le rang de la France en Europe.
- **Quatre ordres de tri** de la liste : par grande famille (l'arborescence), par nom
  de profession, par écart à la moyenne européenne ou par rang en Europe ; hors
  « grande famille », toutes les fiches sont à plat, détails compris. Cliquer sur
  l'en-tête de la liste (« Du plus au-dessus… ↓ ») inverse le sens.
- **Une poignée** entre la liste et la fiche règle leur largeur (glisser, flèches
  du clavier, double-clic pour revenir à la taille par défaut) ; le réglage est
  gardé dans le navigateur.
- **L'état est dans l'URL** : `#metier=ens_lycee&unite=1000&pays=DE&source=1`.

## Principes

- **Aucun chiffre saisi à la main.** Tout est lu par script dans les fichiers ou
  les API des organismes producteurs. Chaque fiche cite le jeu de données, sa
  date de mise à jour, le filtre appliqué, la page de référence et la requête brute.
- **Chaque fiche dit ce qui limite la comparaison** (périmètres nationaux,
  concept « en exercice » ou « habilité », équivalents temps plein ou personnes…).
- **Une fiche sans valeur française n'est pas publiée.**
- Toutes les valeurs sont stockées pour 100 000 habitants ; l'unité affichée
  n'est qu'une mise en forme.

## Sources

| Fiches | Source | Lu par |
|---|---|---|
| Police, juges (2e source), pénitentiaire | Eurostat `crim_just_job` | `build_data.py` |
| Professions de santé | Eurostat `hlth_rs_prs2` | `build_data.py` |
| Médecins par catégorie | Eurostat `hlth_rs_physcat` | `build_data.py` |
| Emploi hospitalier | Eurostat `hlth_rs_prshp2` | `build_data.py` |
| Enseignants par niveau ; public / privé | Eurostat `educ_uoe_perp01`, `educ_uoe_perp02` | `build_data.py` |
| Chercheurs | Eurostat `rd_p_persocc` | `build_data.py` |
| Branches entières (administration, enseignement, santé, social) | Eurostat `nama_10_a64_e` | `build_data.py` |
| Tous les métiers de la sécurité | Eurostat `lfsa_egai2d` (CITP 54) | `build_data.py` |
| Pompiers professionnels | Eurostat, extraction de l'enquête emploi (communiqué du 10/08/2026) | `build_data.py` |
| Pompiers, volontaires compris | CTIF, World Fire Statistics n° 31, tableau 1.13 (PDF) | `sources/ctif.py` |
| Militaires | OTAN, Defence Expenditure of NATO Countries, tableau 7 ; Banque mondiale `MS.MIL.TOTL.P1` | `sources/otan.py`, `build_data.py` |
| Juges, avocats | Tableau de bord de la justice dans l'UE 2026 (Commission, d'après la CEPEJ) | `sources/cepej.py` |
| Emploi public ; médecins, infirmiers, aides-soignants (2e source) ; soins de longue durée | OCDE, API SDMX | `sources/ocde.py` |
| Chiffres nationaux français | DGAFP, Insee, DREES, DEPP, MESR, ministères de l'Intérieur, de la Justice et des Armées | `sources/france.py` |
| Population (dénominateur) | Eurostat `demo_pjan` | `build_data.py` |

`sources/eda.py` lit aussi les effectifs militaires de l'Agence européenne de
défense (2008-2017) ; ils ne sont pas affichés, la série s'arrêtant en 2017.

## Ce qui manque, et pourquoi

- **Procureurs et greffiers par pays** : la base CEPEJ-STAT n'est pas
  téléchargeable. Les procureurs français figurent dans les chiffres nationaux.
- **Réservistes par pays** : aucune source ouverte (ni OTAN, ni Banque mondiale,
  ni Agence européenne de défense). Seul le chiffre français est affiché.
- **Militaires par armée (terre, marine, air)** : rien par pays depuis 2017, et
  le jeu de données du ministère des Armées ne contient que des métadonnées.
- **Personnels non enseignants de l'éducation** : Eurostat ne les publie pas.
- **Médecins « hors hôpital »** : ne se déduit pas par soustraction.
- **Police et gendarmerie séparées par pays** : Eurostat ne publie qu'un total.

## Méthode

- Chaque pays est pris à sa dernière année publiée, à condition qu'elle ait au
  plus six ans de moins que la plus récente du jeu de données.
- « Europe » désigne 30 pays : les 27 de l'Union européenne, l'Islande, la Norvège
  et la Suisse. Moyenne, médiane et rang portent sur ceux qui publient la donnée.
- « Moyenne Europe » : somme des effectifs de ces pays, divisée par leur
  population. Quand la source ne publie qu'un taux, il est pondéré par la population.
- Le taux est celui de la source quand elle le publie ; sinon il est calculé
  avec la population au 1er janvier (`demo_pjan`).

## Structure

```
index.html                 la page
assets/app.js, style.css   affichage, sans dépendance externe
data/effectifs.json        données du site (et effectifs.js, chargé par la page)
data/src/*.json            sorties des scripts de sources complémentaires
scripts/build_data.py      Eurostat + Banque mondiale, puis assemblage de tout
scripts/sources/*.py       OTAN, CTIF, CEPEJ, OCDE, sources françaises, AED
```

## Mettre à jour

    pip install openpyxl pdfplumber
    python scripts/sources/otan.py
    python scripts/sources/cepej.py
    python scripts/sources/ocde.py
    python scripts/sources/ctif.py
    python scripts/sources/france.py
    python scripts/build_data.py

Les téléchargements sont gardés dans `.cache/` ; supprimer ce dossier force une
nouvelle collecte. Plusieurs adresses sont propres à une édition annuelle
(rapport OTAN, classeur du tableau de bord de la justice, rapport CTIF, fichiers
Insee, DGAFP, DEPP et Justice) et doivent être changées à la main chaque année.
`france.py` utilise `curl` pour le site du ministère de l'Intérieur.

## Voir le site

    python -m http.server 8765

ou ouvrir `index.html` directement.
