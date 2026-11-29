/* Effectifs par habitant : France face à l'Europe.
   Toutes les valeurs de data/effectifs.js sont exprimées pour 100 000 habitants ;
   l'unité affichée n'est qu'une mise en forme. L'état (métier, unité, pays
   comparé) vit dans le hash de l'URL. */
(function () {
  "use strict";
  var D = window.EFFECTIFS;
  var $ = function (id) { return document.getElementById(id); };
  var IND = {};
  D.indicateurs.forEach(function (i) { IND[i.id] = i; });
  /* Arborescence : chaque indicateur peut avoir un parent ; ENFANTS[id] liste ses détails. */
  var ENFANTS = {};
  D.indicateurs.forEach(function (i) {
    (i.parent ? [i.parent] : []).concat(i.aussi || []).forEach(function (p) {
      (ENFANTS[p] = ENFANTS[p] || []).push(i.id);
    });
  });
  function ancetres(id) {
    var l = [];
    for (var x = IND[id]; x && x.parent; x = IND[x.parent]) l.unshift(x.parent);
    return l;
  }
  var EST_UE = {};
  D.ue.forEach(function (g) { EST_UE[g] = true; });

  var UNITES = [
    { id: "1000", div: 100, court: "pour 1 000", lib: "pour 1 000 habitants" },
    { id: "inv", div: 100, court: "1 pour N", lib: "pour 1 000 habitants", bouton: "1 pour N habitants" }
  ];
  var etat = { metier: D.indicateurs[0].id, unite: "1000", pays: "", source: 0, ecart: true, rang: false, tri: "famille", inverse: false };
  var TRIS = [["famille", "par grande famille"], ["nom", "par nom de profession"],
              ["ecart", "par écart à la moyenne européenne"], ["rang", "par rang en Europe"]];
  /* Un indicateur peut avoir plusieurs sources (« variantes ») ; la première est celle par défaut. */
  function fusion(base, i) { return Object.assign({}, base, base.variantes[i] || base.variantes[0]); }
  function courant() { return fusion(IND[etat.metier], etat.source); }

  // ---------- mise en forme ----------
  function nombre(x, dec) {
    return x.toLocaleString("fr-FR", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }
  function auto(x) { return nombre(x, x >= 100 ? 0 : x >= 10 ? 1 : x >= 1 ? 2 : 3); }
  function unite() { return UNITES.filter(function (u) { return u.id === etat.unite; })[0]; }
  /* v : taux pour 100 000 habitants. */
  function val(v) {
    if (etat.unite === "inv") return v > 0 ? "1 pour " + nombre(Math.round(1e5 / v), 0) : "aucun";
    return auto(v / unite().div);
  }
  function valLongue(v) {
    if (etat.unite === "inv") return v > 0 ? "1 pour " + nombre(Math.round(1e5 / v), 0) + " habitants" : "aucun";
    return auto(v / unite().div) + " " + unite().lib;
  }
  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function ecart(v, ref) {
    var e = (v / ref - 1) * 100, a = Math.abs(e);
    return (e >= 0 ? "+" : "−") + nombre(a, a < 10 ? 1 : 0) + " %";
  }
  function dernier(ind, geo) {
    var an = ind.dernier[geo];
    return an ? Object.assign({ an: an }, ind.series[geo][an]) : null;
  }
  function estBranche(ind) { return ind.id.indexOf("branche_") === 0; }
  function drapeaux(f) {
    return (f || "").split("").map(function (c) { return D.drapeaux[c]; }).filter(Boolean);
  }

  // ---------- hash ----------
  function lireHash() {
    var p = new URLSearchParams(location.hash.slice(1));
    if (IND[p.get("metier")]) etat.metier = p.get("metier");
    var n = parseInt(p.get("source"), 10);
    etat.source = n > 0 && n < IND[etat.metier].variantes.length ? n : 0;
    if (UNITES.some(function (u) { return u.id === p.get("unite"); })) etat.unite = p.get("unite");
    if (D.pays[p.get("pays")] && p.get("pays") !== "FR") etat.pays = p.get("pays");
    else if (p.get("pays") === "") etat.pays = "";   // aucun pays comparé
    var tri = p.get("tri") || "";
    etat.inverse = tri.charAt(0) === "-";
    if (etat.inverse) tri = tri.slice(1);
    if (TRIS.some(function (t) { return t[0] === tri; })) etat.tri = tri;
    if (etat.tri === "famille") etat.inverse = false;
    if (p.has("voir")) {
      var v = p.get("voir").split(",");
      etat.ecart = v.indexOf("ecart") >= 0;
      etat.rang = v.indexOf("rang") >= 0;
    }
  }
  function ecrireHash() {
    history.replaceState(null, "", "#metier=" + etat.metier + "&unite=" + etat.unite + "&pays=" + etat.pays +
      (etat.source ? "&source=" + etat.source : "") +
      (etat.tri === "famille" ? "" : "&tri=" + (etat.inverse ? "-" : "") + etat.tri) +
      (etat.ecart && !etat.rang ? "" : "&voir=" + [etat.ecart ? "ecart" : "", etat.rang ? "rang" : ""].filter(Boolean).join(",")));
  }

  // ---------- sélecteur d'unité ----------
  function dessinerUnites() {
    var f = $("unites");
    UNITES.forEach(function (u) {
      var l = document.createElement("label");
      l.innerHTML = '<input type="radio" name="unite" value="' + u.id + '"><span>' +
        (u.bouton || u.lib) + "</span>";
      l.firstChild.checked = u.id === etat.unite;
      l.firstChild.addEventListener("change", function () { etat.unite = u.id; rendre(); });
      f.appendChild(l);
    });
  }

  // ---------- colonnes facultatives de la liste ----------
  function dessinerColonnes() {
    var f = $("colonnes");
    [["ecart", "écart à la moyenne européenne"], ["rang", "rang en Europe"]].forEach(function (c) {
      var l = document.createElement("label");
      l.innerHTML = '<input type="checkbox" value="' + c[0] + '"><span>' + c[1] + "</span>";
      l.firstChild.checked = etat[c[0]];
      l.firstChild.addEventListener("change", function () { etat[c[0]] = this.checked; rendre(); });
      f.appendChild(l);
    });
  }

  // ---------- ordre de la liste ----------
  function dessinerTri() {
    var sel = $("tri");
    sel.innerHTML = TRIS.map(function (t) { return '<option value="' + t[0] + '">' + t[1] + "</option>"; }).join("");
    sel.value = etat.tri;
    sel.addEventListener("change", function () {
      etat.tri = sel.value;
      etat.inverse = false;
      // Trier sur une colonne masquée serait illisible : on l'affiche.
      if (etat.tri === "ecart") etat.ecart = true;
      if (etat.tri === "rang") etat.rang = true;
      rendre();
    });
  }

  // ---------- liste des métiers ----------
  var replie = null;   // fiche sélectionnée que l'on a repliée à la main
  function ligneMetier(base, prof, ouverts, plat) {
    var ind = fusion(base, 0), fr = dernier(ind, "FR"), enf = plat ? null : ENFANTS[base.id];
    var ouvert = enf && ouverts[base.id];
    var h = '<li><button type="button" data-id="' + base.id + '" style="padding-left:' + (0.3 + prof * 1.1) + 'rem"' +
      (base.id === etat.metier ? ' aria-current="true"' : "") +
      (enf ? ' aria-expanded="' + (ouvert ? "true" : "false") + '"' : "") + ">" +
      '<span class="emo" aria-hidden="true">' + ind.emoji + "</span>" +
      '<span class="nom">' + (plat && base.parent ? '<small class="de">' + esc(IND[base.parent].nom) + " › </small>" : "") +
      esc(ind.nom) + (enf ? ' <span class="chev" aria-hidden="true">' + (ouvert ? "▾" : "▸") + "</span>" : "") + "</span>" +
      '<span class="val">' + (fr ? val(fr.v) : "—") + "</span>" +
      (etat.ecart ? '<span class="ecart">' + (fr && ind.ue_moyenne ? ecart(fr.v, ind.ue_moyenne) : "") + "</span>" : "") +
      (etat.rang ? '<span class="rang">' + (fr ? ind.rang_fr + "<sup>" + (ind.rang_fr === 1 ? "er" : "e") +
        "</sup> / " + ind.ue_pays : "") + "</span>" : "") +
      "</button>";
    if (ouvert) {
      h += '<ul class="sous">' + enf.map(function (id) { return ligneMetier(IND[id], prof + 1, ouverts); }).join("") + "</ul>";
    }
    return h + "</li>";
  }
  function dessinerMetiers() {
    var ouverts = {};
    ancetres(etat.metier).concat([etat.metier]).forEach(function (id) { ouverts[id] = true; });
    if (replie) delete ouverts[replie];
    var html = "";
    if (etat.tri !== "famille") {
      // Liste à plat de toutes les fiches, détails compris, dans l'ordre demandé.
      var lignes = D.indicateurs.map(function (base) {
        var ind = fusion(base, 0), fr = dernier(ind, "FR");
        return { base: base, nom: ind.nom, rang: ind.rang_fr, sur: ind.ue_pays,
                 ecart: fr && ind.ue_moyenne ? fr.v / ind.ue_moyenne - 1 : null };
      });
      lignes.sort(function (a, b) {
        if (etat.tri === "ecart" && a.ecart !== b.ecart) {
          return a.ecart === null ? 1 : b.ecart === null ? -1 : b.ecart - a.ecart;
        }
        if (etat.tri === "rang" && (a.rang !== b.rang || a.sur !== b.sur)) return a.rang - b.rang || b.sur - a.sur;
        return a.nom.localeCompare(b.nom, "fr");
      });
      if (etat.inverse) lignes.reverse();
      // L'en-tête de la liste dit le sens du tri ; cliquer dessus l'inverse.
      var titre = { nom: ["De A à Z", "De Z à A"],
                    ecart: ["Du plus au-dessus au plus en dessous de la moyenne européenne",
                            "Du plus en dessous au plus au-dessus de la moyenne européenne"],
                    rang: ["Du meilleur au moins bon rang de la France",
                           "Du moins bon au meilleur rang de la France"] }[etat.tri][etat.inverse ? 1 : 0];
      html = '<h3><button type="button" id="sens" title="Inverser l’ordre">' +
        '<svg class="ico-tri' + (etat.inverse ? " inverse" : "") + '" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">' +
        '<path class="bas" d="M5 2.5v10M2.2 9.8 5 12.6l2.8-2.8"/><path class="haut" d="M11 13.5v-10M8.2 6.2 11 3.4l2.8 2.8"/></svg> ' + titre +
        "</button></h3><ul>" +
        lignes.map(function (l) { return ligneMetier(l.base, 0, {}, true); }).join("") + "</ul>";
      $("metiers").innerHTML = html;
      $("metiers").className = "metiers plat" + (etat.ecart ? " avec-ecart" : "") + (etat.rang ? " avec-rang" : "");
      return;
    }
    D.groupes.forEach(function (g, n) {
      var racines = D.indicateurs.filter(function (i) { return i.groupe === g && !i.parent; });
      if (!racines.length) return;
      html += "<h3><span>" + esc(g) + "</span>" + (n === 0 ? "<small>France" + (etat.ecart ? " · écart à la moyenne" : "") + (etat.rang ? " · rang" : "") + "</small>" : "") + "</h3><ul>" +
        racines.map(function (i) { return ligneMetier(i, 0, ouverts); }).join("") + "</ul>";
    });
    $("metiers").innerHTML = html;
    $("metiers").className = "metiers" + (etat.ecart ? " avec-ecart" : "") + (etat.rang ? " avec-rang" : "");
  }

  // ---------- fil d'Ariane et détail ----------
  function dessinerFil(ind) {
    var chemin = ancetres(ind.id);
    $("crumb").innerHTML = '<span>' + esc(ind.groupe) + "</span>" + chemin.map(function (id) {
      return ' › <button type="button" data-id="' + id + '">' + esc(IND[id].nom) + "</button>";
    }).join("") + (chemin.length ? " › <b>" + esc(ind.nom) + "</b>" : "");
  }
  function dessinerDetail(ind) {
    var el = $("detail"), enf = ENFANTS[ind.id];
    el.hidden = !enf;
    if (!enf) { el.innerHTML = ""; return; }
    // Les lignes sont regroupées par axe de découpage ; quand un axe a plusieurs lignes,
    // leur somme est comparée au total de la fiche pour montrer ce que le détail couvre.
    var axes = [], parAxe = {};
    enf.forEach(function (id) {
      var a = (IND[id].axes || {})[ind.id] || "";
      if (!parAxe[a]) { parAxe[a] = []; axes.push(a); }
      parAxe[a].push(id);
    });
    var total = dernier(ind, "FR"), h = "";
    axes.forEach(function (a) {
      var somme = 0, complet = true;
      h += '<tr class="axe"><th scope="colgroup" colspan="4">' + esc(a) + "</th></tr>";
      parAxe[a].forEach(function (id) {
        var e = fusion(IND[id], 0), fr = dernier(e, "FR");
        if (fr) somme += fr.v; else complet = false;
        h += '<tr><th scope="row"><button type="button" data-id="' + id + '"><span class="emo" aria-hidden="true">' +
          e.emoji + "</span> " + esc(e.nom) + (ENFANTS[id] ? " ▸" : "") + "</button></th>" +
          '<td class="num">' + (fr ? val(fr.v) : "—") + '</td><td class="num">' + (e.ue_moyenne ? val(e.ue_moyenne) : "—") +
          '</td><td class="num">' + (fr && e.ue_moyenne ? ecart(fr.v, e.ue_moyenne) : "") + "</td></tr>";
      });
      if (parAxe[a].length > 1 && complet && total) {
        var part = somme / total.v * 100;
        h += '<tr class="somme"><th scope="row">Somme de ces lignes</th><td class="num">' + val(somme) +
          '</td><td colspan="2" class="num">' + (Math.abs(part - 100) < 0.6 ? "= le total de la fiche"
            : nombre(part, 0) + " % du total de la fiche (" + val(total.v) + ")") + "</td></tr>";
      }
    });
    el.innerHTML = "<h3>Le détail</h3>" +
      '<table><thead><tr><th scope="col"></th><th scope="col" class="num">France</th>' +
      '<th scope="col" class="num">Moyenne Europe</th><th scope="col" class="num">Écart</th></tr></thead><tbody>' +
      h + "</tbody></table>" +
      '<p class="note">Quand la somme n’atteint pas le total, le reste correspond à des catégories non détaillées ' +
      "par la source ou à une définition différente ; « Dont » désigne une partie isolée, sans son complément.</p>";
  }

  // ---------- fiche ----------
  function dessinerResume(ind) {
    var fr = dernier(ind, "FR"), u = unite();
    $("titre").innerHTML = '<span class="emo" aria-hidden="true">' + ind.emoji + "</span> " + esc(ind.nom);
    if (!fr) { $("resume").textContent = "Pas de valeur récente pour la France."; return; }
    var quoi = ind.quoi ? esc(ind.quoi) : estBranche(ind)
      ? "emplois dans la branche « " + esc(ind.nom.toLowerCase()) + " »"
      : esc(ind.nom.toLowerCase());
    var e = (fr.v / ind.ue_moyenne - 1) * 100;
    var comp = Math.abs(e) < 1 ? "autant que" :
      nombre(Math.abs(e), Math.abs(e) < 10 ? 1 : 0) + " % de " + (e > 0 ? "plus" : "moins") + " que";
    $("resume").innerHTML =
      "En " + fr.an + ", la France compte " + (fr.n != null
        ? "<b>" + nombre(fr.n, 0) + "</b> " + quoi + ", soit <b>" + valLongue(fr.v) + "</b>"
        : "<b>" + valLongue(fr.v).replace(/^1 pour/, "1 pour") + "</b> (" + quoi + " ; effectif non publié par la source)") +
      ". C'est " + comp + " la moyenne européenne (" +
      val(ind.ue_moyenne) + ") : la France est au <b>" + ind.rang_fr + (ind.rang_fr === 1 ? "er" : "e") +
      " rang sur " + ind.ue_pays + "</b> pays d'Europe disposant de données (médiane : " + val(ind.ue_mediane) + ").";
  }

  function dessinerBarres(ind) {
    var u = unite(), lignes = [];
    Object.keys(ind.dernier).forEach(function (g) {
      var c = dernier(ind, g);
      lignes.push({ g: g, nom: D.pays[g], v: c.v, c: c });
    });
    lignes.push({ g: "UE", nom: "Moyenne Europe", v: ind.ue_moyenne });
    lignes.sort(function (a, b) { return b.v - a.v; });
    var max = lignes[0].v || 1;
    $("t-pays").textContent = "Par pays, " + (etat.unite === "inv" ? "en habitants pour un professionnel" : u.lib) +
      " (dernière année disponible)";
    $("barres").innerHTML = lignes.map(function (l) {
      var cls = l.g === "UE" ? "ue" : l.g === "FR" ? "fr" : l.g === etat.pays ? "cmp" : "";
      var marque = l.c && (l.c.f || (ind.concept && ind.concept[l.g] !== "PRACT")) ? " *" : "";
      return '<li class="' + cls + '"><button type="button" class="' + cls + '" data-g="' + l.g + '"' +
        (l.g === etat.pays ? ' aria-pressed="true"' : "") + ">" +
        '<span class="p">' + esc(l.nom) + "</span>" +
        '<span class="piste"><i style="width:' + (l.v / max * 100).toFixed(2) + '%"></i></span>' +
        '<span class="v">' + val(l.v) + marque + "</span>" +
        '<span class="an">' + (l.c ? l.c.an : "") + "</span></button></li>";
    }).join("");
    decrire(ind, "FR");
  }

  var STATUT = { PACT: "professionnellement actifs", LIC: "habilités à exercer" };
  function decrire(ind, g) {
    var el = $("cellule");
    if (g === "UE") {
      el.innerHTML = "<b>Moyenne européenne : " + valLongue(ind.ue_moyenne) + "</b>. " +
        "Somme des effectifs des " + ind.ue_pays + " pays d'Europe disposant de données, divisée par leur population " +
        "(Europe : les 27 pays de l'Union européenne, l'Islande, la Norvège et la Suisse)." +
        " Médiane : " + val(ind.ue_mediane) + ".";
      return;
    }
    var c = dernier(ind, g);
    var notes = drapeaux(c.f);
    if (ind.concept && STATUT[ind.concept[g]]) notes.push("concept « " + STATUT[ind.concept[g]] + " »");
    if (c.calc) notes.push("taux calculé avec la population au 1er janvier " + c.an);
    else notes.push("taux publié par Eurostat");
    if (ind.cellules && ind.cellules[g]) notes.push("cellule " + ind.cellules[g] + " du classeur");
    el.innerHTML = "<b>" + esc(D.pays[g]) + ", " + c.an + " : " + valLongue(c.v) + "</b>" +
      (c.n != null ? ", soit " + nombre(c.n, 0) + " personnes" : "") + ". " +
      notes.join(" ; ").replace(/^./, function (x) { return x.toUpperCase(); }) + "." +
      (g === "FR" ? "" : g === etat.pays ? " Cliquer de nouveau pour ne plus comparer ce pays."
        : " Cliquer pour comparer avec la France dans le graphique d'évolution.");
  }

  // ---------- évolution ----------
  function serie(ind, g) {
    var s = g === "MED" ? ind.mediane_annuelle : ind.series[g] || {};
    return Object.keys(s).map(Number).sort(function (a, b) { return a - b; }).map(function (a) {
      return { a: a, v: g === "MED" ? s[a] : s[a].v };
    });
  }
  function graduations(max) {
    var brut = max / 4, p = Math.pow(10, Math.floor(Math.log10(brut))), m = brut / p;
    var pas = (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p, t = [];
    for (var x = 0; x < max + pas * 0.999; x += pas) t.push(x);
    return t;
  }
  function dessinerEvol(ind) {
    var boite = $("evol"), u = unite();
    var courbes = [
      { g: "FR", nom: "France", coul: "var(--s1)" },
      { g: etat.pays, nom: D.pays[etat.pays], coul: "var(--s2)" },
      { g: "MED", nom: "Médiane des pays d'Europe", coul: "var(--ink-3)" }
    ].map(function (c) { c.pts = serie(ind, c.g); return c; })
      .filter(function (c) { return c.pts.length > 0; });
    var annees = {};
    courbes.forEach(function (c) { c.pts.forEach(function (p) { annees[p.a] = 1; }); });
    annees = Object.keys(annees).map(Number).sort();
    $("t-evol").textContent = "Évolution, " + u.lib;
    if (annees.length < 3) {
      $("legende").innerHTML = "";
      boite.innerHTML = '<p class="vide">Une seule année publiée pour cet indicateur : pas d\'évolution à tracer.</p>';
      return;
    }
    $("legende").innerHTML = courbes.map(function (c) {
      return '<li><i style="border-color:' + c.coul + '"></i>' + esc(c.nom) + "</li>";
    }).join("");

    var L = Math.max(300, boite.clientWidth), H = Math.round(Math.min(300, Math.max(210, L * 0.42)));
    var mg = { h: 12, d: 62, b: 24, g: 44 };
    var a0 = annees[0], a1 = annees[annees.length - 1];
    var vmax = 0;
    courbes.forEach(function (c) { c.pts.forEach(function (p) { vmax = Math.max(vmax, p.v / u.div); }); });
    var gr = graduations(vmax), haut = gr[gr.length - 1];
    var X = function (a) { return mg.g + (a - a0) / (a1 - a0) * (L - mg.g - mg.d); };
    var Y = function (v) { return H - mg.b - (v / u.div) / haut * (H - mg.h - mg.b); };
    var s = '<svg viewBox="0 0 ' + L + " " + H + '" width="' + L + '" height="' + H + '" role="img" aria-label="' +
      esc("Évolution : " + ind.nom + ", " + u.lib) + '">';
    gr.forEach(function (t) {
      s += '<line class="' + (t === 0 ? "base" : "grille") + '" x1="' + mg.g + '" x2="' + (L - mg.d) +
        '" y1="' + Y(t * u.div) + '" y2="' + Y(t * u.div) + '"/>' +
        '<text x="' + (mg.g - 8) + '" y="' + (Y(t * u.div) + 4) + '" text-anchor="end">' + auto(t).replace(/,0+$/, "") + "</text>";
    });
    var pasA = L < 480 ? 4 : 2;
    annees.forEach(function (a) {
      if ((a1 - a) % pasA === 0) s += '<text x="' + X(a) + '" y="' + (H - 6) + '" text-anchor="middle">' + a + "</text>";
    });
    // Étiquettes de fin : écartées d'au moins 15 px pour ne pas se chevaucher.
    var fins = courbes.map(function (c) {
      var p = c.pts[c.pts.length - 1];
      return { c: c, p: p, y: Y(p.v) };
    }).sort(function (a, b) { return a.y - b.y; });
    for (var i = 1; i < fins.length; i++) if (fins[i].y - fins[i - 1].y < 15) fins[i].y = fins[i - 1].y + 15;
    courbes.slice().reverse().forEach(function (c) {
      s += '<path stroke="' + c.coul + '" d="' + c.pts.map(function (p, i) {
        return (i ? "L" : "M") + X(p.a).toFixed(1) + " " + Y(p.v).toFixed(1);
      }).join("") + '"/>';
    });
    fins.forEach(function (f) {
      s += '<circle r="4" fill="' + f.c.coul + '" cx="' + X(f.p.a) + '" cy="' + Y(f.p.v) + '"/>' +
        '<text class="fin" x="' + (X(f.p.a) + 9) + '" y="' + (f.y + 4) + '">' + auto(f.p.v / u.div) + "</text>";
    });
    s += '<line class="curseur" y1="' + mg.h + '" y2="' + (H - mg.b) + '" visibility="hidden"/></svg><div class="bulle" hidden></div>';
    boite.innerHTML = s;

    var svg = boite.querySelector("svg"), cur = boite.querySelector(".curseur"), bulle = boite.querySelector(".bulle");
    function bouger(ev) {
      var r = svg.getBoundingClientRect();
      var x = (ev.clientX - r.left) * L / r.width;
      var a = Math.round(a0 + (x - mg.g) / (L - mg.g - mg.d) * (a1 - a0));
      a = Math.max(a0, Math.min(a1, a));
      cur.setAttribute("x1", X(a)); cur.setAttribute("x2", X(a)); cur.setAttribute("visibility", "visible");
      var h = "<b>" + a + "</b>";
      courbes.forEach(function (c) {
        var p = c.pts.filter(function (q) { return q.a === a; })[0];
        h += '<span><i style="border-color:' + c.coul + '"></i>' + esc(c.g === "MED" ? "Médiane Europe" : c.nom) + " : " +
          (p ? val(p.v) : "—") + "</span><br>";
      });
      bulle.innerHTML = h; bulle.hidden = false;
      var px = X(a) * r.width / L;
      bulle.style.left = (px > r.width * 0.6 ? px - bulle.offsetWidth - 12 : px + 12) + "px";
    }
    svg.addEventListener("pointermove", bouger);
    svg.addEventListener("pointerdown", bouger);
    svg.addEventListener("pointerleave", function () { cur.setAttribute("visibility", "hidden"); bulle.hidden = true; });
  }

  // ---------- liens vers la source, au plus près des chiffres ----------
  function liensSource(ind, court) {
    return ind.sources.map(function (src, i) {
      var role = i === 0 ? "" : /population/i.test(src.filtre) ? "population : " : "";
      return role + '<a href="' + esc(src.vue) + '" target="_blank" rel="noopener">' +
        esc(i === 0 && src.titre.indexOf(ind.etiquette.split(/[ ,\/]/)[0]) < 0 ? ind.etiquette + " — " + src.titre : src.titre) + "</a>" +
        " (<code>" + esc(src.code) + "</code>" + (court ? "" : ", mise à jour du " + src.maj.split("-").reverse().join("/")) +
        ' · <a href="' + esc(src.api) + '" target="_blank" rel="noopener">données brutes</a>)';
    }).join(" ; ");
  }
  function dessinerLiens(ind) {
    $("src").innerHTML = "<b>Source :</b> " + liensSource(ind, false) + ".";
    var court = "Source : " + ind.sources.slice(0, 1).map(function (src) {
      return '<a href="' + esc(src.vue) + '" target="_blank" rel="noopener">' + esc(ind.etiquette) + ", " +
        esc(src.code) + "</a>";
    }).join("") + ".";
    $("src-barres").innerHTML = court;
    $("src-evol").innerHTML = $("evol").querySelector("svg") ? court : "";
  }

  // ---------- définition et sources ----------
  function dessinerCaption(ind) {
    var h = "<p><b>Définition :</b> " + esc(ind.definition) + "</p>";
    if (ind.notes.length) {
      h += "<p><b>À savoir avant de comparer :</b></p><ul>" +
        ind.notes.map(function (n) { return "<li>" + esc(n) + "</li>"; }).join("") + "</ul>";
    }
    h += "<p><b>Lecture :</b> « Europe » désigne ici 30 pays : les 27 de l'Union européenne, l'Islande, la Norvège " +
      "et la Suisse ; la moyenne, la médiane et le rang portent sur ceux qui publient la donnée. " +
      "Chaque pays est pris à sa dernière année publiée (colonne de droite). " +
      "Un astérisque signale une valeur assortie d'une réserve, détaillée au survol.</p>";
    h += "<p><b>Source" + (ind.sources.length > 1 ? "s" : "") + " :</b></p><ul>" + ind.sources.map(function (s) {
      return "<li>" + esc(s.titre) + " — <code>" + esc(s.code) + "</code>, mise à jour du " +
        s.maj.split("-").reverse().join("/") + ". " + esc(s.filtre.replace(/^./, function (x) { return x.toUpperCase(); })) + ". " +
        '<a href="' + esc(s.vue) + '" target="_blank" rel="noopener">Page de référence</a> · <a href="' + esc(s.api) +
        '" target="_blank" rel="noopener">données brutes</a>.</li>';
    }).join("") + "</ul>";
    $("caption").innerHTML = h;
  }

  // ---------- choix de la source ----------
  function dessinerSources(ind) {
    var el = $("sources"), vs = IND[etat.metier].variantes;
    el.hidden = vs.length < 2;
    if (vs.length < 2) { el.innerHTML = ""; return; }
    el.innerHTML = "<legend>Source</legend>" + vs.map(function (v, i) {
      return '<label><input type="radio" name="source" value="' + i + '"' + (i === etat.source ? " checked" : "") +
        "><span>" + esc(v.etiquette) + "</span></label>";
    }).join("");
  }
  $("sources").addEventListener("change", function (ev) {
    etat.source = parseInt(ev.target.value, 10) || 0;
    rendre();
  });

  // ---------- chiffres nationaux ----------
  function dessinerNational(ind) {
    var el = $("national"), liste = IND[etat.metier].national || [];
    el.hidden = !liste.length;
    if (!liste.length) return;
    var pop = D.population.FR;
    el.innerHTML = "<h3>En France, selon les organismes nationaux</h3>" +
      '<table><thead><tr><th scope="col">Ce qui est compté</th><th scope="col">Année</th>' +
      '<th scope="col" class="num">Effectif</th><th scope="col" class="num">' + esc(unite().court) + "</th></tr></thead><tbody>" +
      liste.map(function (x) {
        var p = pop[x.annee] || pop[Object.keys(pop).sort().pop()];
        return '<tr><th scope="row">' + esc(x.libelle) + "<small>" + esc(x.organisme) + " — " +
          '<a href="' + esc(x.vue) + '" target="_blank" rel="noopener">' + esc(x.titre) + '</a> · <a href="' + esc(x.api) +
          '" target="_blank" rel="noopener">données</a></small></th>' +
          "<td>" + x.annee + '</td><td class="num">' + nombre(x.n, 0) + '</td><td class="num" data-u="' +
          (etat.unite === "inv" ? "habitants" : "pour 1 000") + '">' + val(x.n / p * 1e5) + "</td></tr>";
      }).join("") + "</tbody></table>" +
      '<p class="note">Ces chiffres nationaux n’ont pas le même périmètre que la valeur européenne : ' +
      "ils servent à situer l’écart, pas à la corriger.</p>";
  }

  // ---------- orchestration ----------
  function rendre() {
    // La colonne qui sert au tri reste affichée, y compris en arrivant par un lien.
    if (etat.tri === "ecart") etat.ecart = true;
    if (etat.tri === "rang") etat.rang = true;
    var ind = courant();
    ecrireHash();
    Array.prototype.forEach.call(document.querySelectorAll('#unites input'), function (i) {
      i.checked = i.value === etat.unite;
    });
    Array.prototype.forEach.call(document.querySelectorAll('#colonnes input'), function (i) {
      i.checked = etat[i.value];
    });
    $("tri").value = etat.tri;
    dessinerMetiers();
    dessinerFil(ind);
    dessinerDetail(ind);
    dessinerSources(ind);
    dessinerResume(ind);
    dessinerBarres(ind);
    dessinerEvol(ind);
    dessinerCaption(ind);
    dessinerLiens(ind);
    dessinerNational(ind);
  }

  $("metiers").addEventListener("click", function (ev) {
    if (ev.target.closest("#sens")) {
      etat.inverse = !etat.inverse;
      ecrireHash();
      dessinerMetiers();
      $("sens").focus();
      return;
    }
    var b = ev.target.closest("button[data-id]");
    if (!b) return;
    if (b.dataset.id === etat.metier && ENFANTS[etat.metier] && etat.tri === "famille") {
      // Recliquer sur la fiche ouverte la replie (ou la redéplie), sans changer de fiche.
      replie = replie === etat.metier ? null : etat.metier;
      dessinerMetiers();
      return;
    }
    replie = null;
    etat.metier = b.dataset.id;
    etat.source = 0;
    rendre();
    if (window.matchMedia("(max-width: 919px)").matches) $("fiche").scrollIntoView({ behavior: "smooth" });
  });
  function aller(ev) {
    var b = ev.target.closest("button[data-id]");
    if (!b) return;
    replie = null;
    etat.metier = b.dataset.id;
    etat.source = 0;
    rendre();
  }
  $("retour").addEventListener("click", function (ev) {
    ev.preventDefault();   // le hash porte l'état : on défile sans le modifier
    $("metiers").scrollIntoView({ behavior: "smooth" });
  });
  $("crumb").addEventListener("click", aller);
  $("detail").addEventListener("click", aller);
  var barres = $("barres");
  function survol(ev) {
    var b = ev.target.closest("button[data-g]");
    if (b) decrire(courant(), b.dataset.g);
  }
  barres.addEventListener("pointerover", survol);
  barres.addEventListener("focusin", survol);
  barres.addEventListener("click", function (ev) {
    var b = ev.target.closest("button[data-g]");
    if (!b || b.dataset.g === "UE" || b.dataset.g === "FR") return;
    var g = b.dataset.g;
    etat.pays = g === etat.pays ? "" : g;   // recliquer sur le pays comparé le retire
    var ind = courant();
    ecrireHash(); dessinerBarres(ind); dessinerEvol(ind); dessinerLiens(ind); decrire(ind, g);
  });
  var attente;
  window.addEventListener("resize", function () {
    clearTimeout(attente);
    attente = setTimeout(function () { dessinerEvol(courant()); }, 120);
  });
  window.addEventListener("hashchange", function () { replie = null; lireHash(); rendre(); });

  // ---------- largeur de la liste (poignée) ----------
  (function () {
    var poignee = $("poignee"), deux = poignee.parentNode, CLE = "largeur-liste";
    function borner(px) {
      // La fiche garde au moins 22rem ; la liste entre 14rem et 60 % de la colonne.
      var rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
      return Math.round(Math.max(14 * rem, Math.min(px, deux.clientWidth * 0.6, deux.clientWidth - 22 * rem)));
    }
    function poser(px, garder) {
      px = borner(px);
      deux.style.setProperty("--liste", px + "px");
      poignee.setAttribute("aria-valuenow", px);
      if (garder) { try { localStorage.setItem(CLE, px); } catch (e) {} }
      dessinerEvol(courant());
    }
    function defaut() {
      deux.style.removeProperty("--liste");
      poignee.removeAttribute("aria-valuenow");
      try { localStorage.removeItem(CLE); } catch (e) {}
      dessinerEvol(courant());
    }
    var garde = null;
    try { garde = parseInt(localStorage.getItem(CLE), 10); } catch (e) {}
    if (garde) deux.style.setProperty("--liste", borner(garde) + "px");

    poignee.addEventListener("pointerdown", function (ev) {
      ev.preventDefault();
      poignee.setPointerCapture(ev.pointerId);
      poignee.classList.add("glisse");
      document.body.classList.add("redimensionne");
      var gauche = deux.getBoundingClientRect().left, dernier = 0;
      function bouge(e) { dernier = e.clientX - gauche - 6; deux.style.setProperty("--liste", borner(dernier) + "px"); }
      function fin() {
        poignee.removeEventListener("pointermove", bouge);
        poignee.removeEventListener("pointerup", fin);
        poignee.removeEventListener("pointercancel", fin);
        poignee.classList.remove("glisse");
        document.body.classList.remove("redimensionne");
        if (dernier) poser(dernier, true);
      }
      poignee.addEventListener("pointermove", bouge);
      poignee.addEventListener("pointerup", fin);
      poignee.addEventListener("pointercancel", fin);
    });
    poignee.addEventListener("dblclick", defaut);
    poignee.addEventListener("keydown", function (ev) {
      var pas = ev.key === "ArrowLeft" ? -24 : ev.key === "ArrowRight" ? 24 : 0;
      if (ev.key === "Home") { defaut(); ev.preventDefault(); return; }
      if (!pas) return;
      ev.preventDefault();
      poser($("metiers").getBoundingClientRect().width + pas, true);
    });
  })();

  $("maj").textContent = D.maj.split("-").reverse().join("/");
  lireHash();
  dessinerUnites();
  dessinerColonnes();
  dessinerTri();
  rendre();
})();
