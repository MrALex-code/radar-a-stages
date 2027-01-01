"use strict";

const $ = id => document.getElementById(id);
const statusNames = {favorite:"Favori", save:"À revoir", applied:"Candidature envoyée", reject:"Écartée"};
const sampleOffers = [
  {id:"demo-1", title:"Stage – Assistant ingénieur logiciel", source:"Entreprise exemple · Paris · RSS", description:"Annonce fictive de découverte."},
  {id:"demo-2", title:"Stage – Développement Python", source:"Entreprise exemple · Lyon · HTML", description:"Annonce fictive de développement."},
  {id:"demo-3", title:"Alternance – Cybersécurité", source:"Entreprise exemple · Lille · RSS", description:"Annonce fictive de sécurité."}
];
const storageKey = "stagevigie-tracking-v1";
const configStorageKey = "stagevigie-config-v1";
let sources = [], offers = [], sourceResults = new Map(), editIndex = -1, demo = false, busy = false;
let resultLabel = "RECHERCHE + SUIVI";
const pageSize = 30;
let resultPage = 0;
let tracked = Object.create(null), storageWarning = false;
try {
  const saved = JSON.parse(localStorage.getItem(storageKey) || "{}");
  if (saved && typeof saved === "object" && !Array.isArray(saved)) {
    for (const [id, value] of Object.entries(saved)) {
      if (/^[a-f0-9]{64}$/.test(id) && value && Object.hasOwn(statusNames, value.status)
          && typeof value.title === "string" && typeof value.source === "string"
          && typeof value.description === "string" && typeof value.url === "string") {
        tracked[id] = {...value, id};
      }
    }
  }
} catch (_) { storageWarning = true; }

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function button(text, className, click) {
  const node = element("button", text, className);
  node.type = "button";
  node.addEventListener("click", click);
  return node;
}
function message(id, text, error=false) {
  $(id).textContent = text;
  $(id).classList.toggle("error", error);
}
function showPage(page) {
  const titles = {overview:"Mon espace", sources:"Sources & filtres", alerts:"Alertes Discord"};
  for (const node of document.querySelectorAll(".screen")) node.hidden = node.id !== page;
  for (const node of document.querySelectorAll("nav [data-page]")) {
    if (node.dataset.page === page) node.setAttribute("aria-current","page");
    else node.removeAttribute("aria-current");
  }
  $("page-title").textContent = titles[page];
  $(page).querySelector("h1").setAttribute("tabindex", "-1");
  $(page).querySelector("h1").focus({preventScroll:true});
  window.scrollTo({top:0});
}
for (const node of document.querySelectorAll("[data-page]")) {
  node.addEventListener("click", () => showPage(node.dataset.page));
}

function keywords(id) {
  const values = $(id).value.split(/[,\n]/).map(s => s.trim()).filter(Boolean);
  if (values.length > 40 || values.some(s => s.length > 200)) throw new Error("Respecte la limite de 40 mots-clés de 200 caractères.");
  return values;
}
function safeLink(value) {
  try {
    if (typeof value !== "string" || /[\u0000-\u0020\u007f]/.test(value)) return null;
    const url = new URL(value);
    return ["http:","https:"].includes(url.protocol) && !url.username && !url.password ? url : null;
  } catch (_) { return null; }
}
function validateSource(raw) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new Error("Source invalide.");
  const name = typeof raw.name === "string" ? raw.name.trim() : "";
  const url = typeof raw.url === "string" ? raw.url.trim() : "";
  const target = safeLink(url);
  if (!name || name.length > 120 || !target || url.length > 2048) throw new Error("Renseigne un nom et une adresse HTTP(S) publique sans identifiants.");
  if (target.port || /(^|\.)(example\.(com|net|org)|example|invalid|test|localhost|local|internal)\.?$/i.test(target.hostname)) {
    throw new Error("Adresse d’exemple, locale ou port non standard : choisis une vraie source publique.");
  }
  if (!["rss","html"].includes(raw.type)) throw new Error("Choisis un type de source.");
  const source = {name, url, type:raw.type};
  if (raw.type === "html") {
    const link = typeof raw.link_selector === "string" ? raw.link_selector.trim() : "";
    const empty = typeof raw.empty_selector === "string" ? raw.empty_selector.trim() : "";
    if (!link || link.length > 240 || empty.length > 240) throw new Error("Renseigne un sélecteur CSS valide (240 caractères maximum).");
    source.link_selector = link;
    if (empty) source.empty_selector = empty;
  }
  return source;
}
function configFor(list=sources) {
  if (!list.length || list.length > 8) throw new Error("Ajoute entre 1 et 8 sources avant de continuer.");
  const include = keywords("include");
  if (!include.length) throw new Error("Ajoute au moins un mot-clé à inclure.");
  return {sources:list.map(validateSource), include_keywords:include, exclude_keywords:keywords("exclude")};
}
function toggleHtml() {
  const html = $("source-type").value === "html";
  $("html-fields").hidden = !html;
  $("link-selector").required = html;
}
$("source-type").addEventListener("change", toggleHtml);
function resetForm() {
  editIndex = -1;
  $("source-form").reset();
  $("source-form-title").textContent = "Ajouter une source";
  $("add-source").textContent = "Ajouter";
  $("cancel-edit").hidden = true;
  toggleHtml();
}
$("cancel-edit").addEventListener("click", resetForm);
$("source-form").addEventListener("submit", event => {
  event.preventDefault();
  try {
    const source = validateSource({name:$("source-name").value, url:$("source-url").value,
      type:$("source-type").value, link_selector:$("link-selector").value, empty_selector:$("empty-selector").value});
    if (editIndex < 0 && sources.length >= 8) throw new Error("8 sources maximum.");
    if (sources.some((s, index) => index !== editIndex && sourceKey(s) === sourceKey(source))) throw new Error("Cette source est déjà configurée.");
    if (editIndex < 0) sources.push(source);
    else sources[editIndex] = source;
    resetForm();
    message("config-message", "Source enregistrée dans cet onglet. Aucun site consulté.");
    render();
  } catch (error) { message("config-message", error.message, true); }
});
function editSource(index) {
  const source = sources[index];
  editIndex = index;
  $("source-name").value = source.name;
  $("source-url").value = source.url;
  $("source-type").value = source.type;
  $("link-selector").value = source.link_selector || "";
  $("empty-selector").value = source.empty_selector || "";
  $("source-form-title").textContent = "Modifier la source";
  $("add-source").textContent = "Enregistrer";
  $("cancel-edit").hidden = false;
  toggleHtml();
  $("source-name").focus();
}
function sourceKey(source) { return JSON.stringify([source.url, source.type, source.link_selector || "", source.empty_selector || "", source.name]); }
function sourceRow(source, index, details) {
  const row = element("div", undefined, "source");
  const block = element("div");
  block.append(element("strong", source.name), element("p", source.type === "rss" ? "Flux RSS / Atom" : "Page HTML", "meta"));
  if (details) block.append(element("p", source.url, "meta"));
  const result = sourceResults.get(sourceKey(source));
  const status = result ? (result.status === "ok" ? result.matched + " retenue(s)" : "Échec") : "À tester";
  if (result) block.append(element("p", result.status === "ok" ? result.total + " analysée(s)" : result.message, "meta"));
  row.append(block, element("span", status, result?.status === "ok" ? "check" : "warn"));
  if (details) {
    const actions = element("div",undefined,"actions");
    const test = button("Tester", "secondary", () => runScan([source], true));
    test.disabled = busy;
    actions.append(test, button("Modifier","secondary",()=>editSource(index)),
      button("Retirer","ghost danger",()=>{sources.splice(index,1); resetForm(); render(); message("config-message","Source retirée de cet onglet."); $("source-name").focus();}));
    row.append(actions);
  }
  return row;
}
function renderSources() {
  const dashboard = $("dashboard-sources"), list = $("source-list");
  dashboard.replaceChildren();
  list.replaceChildren();
  if (demo) {
    dashboard.append(element("p","Deux sources fictives dans la maquette. Lance une recherche réelle après avoir ajouté tes propres sources.","empty"));
  } else if (!sources.length) {
    dashboard.append(element("p","Aucune source active. Ajoute ton premier flux RSS ou une page carrière.","empty"));
  } else sources.forEach((s,i)=>dashboard.append(sourceRow(s,i,false)));
  if (!sources.length) list.append(element("p","Aucune source ajoutée.","empty"));
  else sources.forEach((s,i)=>list.append(sourceRow(s,i,true)));
  $("source-badge").textContent = demo ? "EXEMPLES" : String(sources.length);
}
function setTracking(offer, status) {
  if (demo) return;
  if (tracked[offer.id]?.status === status) delete tracked[offer.id];
  else {
    if (!tracked[offer.id] && Object.keys(tracked).length >= 500) {
      message("scan-message", "Ton suivi contient 500 offres. Retire un statut avant d’en conserver une autre.", true);
      return;
    }
    const {id,title,url,description,source} = offer;
    tracked[id] = {id,title,url,description,source,status};
  }
  try {
    localStorage.setItem(storageKey, JSON.stringify(tracked));
    storageWarning = false;
  } catch (_) { storageWarning = true; }
  message("scan-message", storageWarning ? "Stockage local indisponible : ce changement ne survivra peut-être pas au rechargement." : "Suivi enregistré dans ce navigateur.", storageWarning);
  render();
  const next = [...$("offers").querySelectorAll("button[data-offer][data-status]")]
    .find(node => node.dataset.offer === offer.id && node.dataset.status === status);
  if (next) next.focus({preventScroll:true});
  else {
    $("offer-heading").setAttribute("tabindex","-1");
    $("offer-heading").focus({preventScroll:true});
  }
}
function offerCard(offer, historical) {
  const card = element("article",undefined,"offer");
  const badge = element("div", Array.from(offer.source)[0]?.toUpperCase() || "•", "brandbadge");
  badge.setAttribute("aria-hidden","true");
  const body = element("div");
  body.append(element("h3",offer.title),element("p",offer.source + (historical ? " · Recherche précédente" : ""), "meta"));
  if (offer.description && offer.description !== offer.title) body.append(element("p",offer.description,"description"));
  if (!demo) {
    const actions = element("div",undefined,"actions");
    const target = safeLink(offer.url);
    if (target) {
      const link = element("a","Ouvrir ↗","offerlink");
      link.href = target.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      actions.append(link);
    }
    for (const [status,text] of Object.entries(statusNames)) {
      const node = button(text,"secondary",()=>setTracking(offer,status));
      node.setAttribute("aria-pressed", String(tracked[offer.id]?.status === status));
      node.dataset.offer = offer.id;
      node.dataset.status = status;
      actions.append(node);
    }
    body.append(actions);
  }
  card.append(badge,body);
  return card;
}
function renderOffers() {
  const container = $("offers");
  container.replaceChildren();
  const current = demo ? sampleOffers : offers;
  const currentIds = new Set(current.map(offer => offer.id));
  const combined = demo ? sampleOffers : [...current, ...Object.values(tracked).filter(o=>!currentIds.has(o.id))];
  const query = $("search-results").value.trim().toLocaleLowerCase("fr");
  const filter = $("status-filter").value;
  const visible = combined.filter(offer => {
    const state = demo ? "new" : tracked[offer.id]?.status || "new";
    return (filter === "all" || filter === state) &&
      [offer.title,offer.source,offer.description].some(s=>s.toLocaleLowerCase("fr").includes(query));
  });
  const lastPage = Math.max(0, Math.ceil(visible.length / pageSize) - 1);
  resultPage = Math.min(resultPage, lastPage);
  const start = resultPage * pageSize;
  const end = Math.min(start + pageSize, visible.length);
  if (!visible.length) {
    const empty = element("div",undefined,"empty");
    empty.append(element("strong",combined.length ? "Aucun résultat pour ce filtre." : "Tes prochaines pistes seront ici."),
      element("p",combined.length ? "Essaie un autre filtre ou mot-clé." : "Configure une source et lance une recherche, ou explore la démo."));
    container.append(empty);
  } else {
    const fragment = document.createDocumentFragment();
    visible.slice(start,end).forEach(offer=>fragment.append(offerCard(offer,!currentIds.has(offer.id))));
    container.append(fragment);
  }
  $("pagination-label").textContent = visible.length ? (start+1) + "–" + end + " sur " + visible.length : "0 offre";
  $("previous-results").disabled = resultPage === 0;
  $("next-results").disabled = resultPage === lastPage;
  $("count-offers").textContent = String(current.length);
  $("count-sources").textContent = demo ? "2" : String(sources.length);
  $("label-offers").textContent = demo ? "Offres dans la démo" : "Offres dans la recherche";
  $("label-sources").textContent = demo ? "Sources fictives" : "Sources configurées";
  $("count-tracked").textContent = demo ? "0" : String(Object.keys(tracked).length);
  $("results-label").textContent = demo ? "FICTIF" : resultLabel;
}
function render() { renderOffers(); renderSources(); }
function resetResultsPage() { resultPage = 0; renderOffers(); }
$("search-results").addEventListener("input", resetResultsPage);
$("status-filter").addEventListener("change", resetResultsPage);
$("previous-results").addEventListener("click", () => changePage(-1));
$("next-results").addEventListener("click", () => changePage(1));
function changePage(delta) {
  resultPage = Math.max(0, resultPage + delta);
  renderOffers();
  // Move to the first result after changing page, rather than the bottom of the next page.
  const heading = $("offer-heading");
  heading.setAttribute("tabindex","-1");
  heading.focus();
  heading.scrollIntoView({block:"start"});
}
function setDemo(on) {
  demo = on;
  resultPage = 0;
  $("demo-toggle").textContent = demo ? "Quitter la démo" : "Démo sans réseau";
  $("demo-toggle").setAttribute("aria-pressed", String(demo));
  $("demo-banner").hidden = !demo;
  $("status-filter").value = "all";
  $("status-filter").disabled = demo;
  $("search-results").value = "";
  message("scan-message", "");
  render();
}
$("demo-toggle").addEventListener("click",()=>setDemo(!demo));

async function runScan(list=sources, testing=false) {
  if (busy) return;
  let config;
  try { config = configFor(list); }
  catch (error) {
    showPage("sources");
    message("config-message",error.message,true);
    return;
  }
  busy = true;
  $("scan").disabled = $("scan-from-sources").disabled = $("demo-toggle").disabled = true;
  setDemo(false);
  showPage("overview");
  message("scan-message", testing ? "Test de la source en cours…" : "Recherche en cours sur les sources configurées…");
  try {
    // Session and scan network calls occur only after a deliberate scan/test click.
    const session = await fetch("/api/session", {cache:"no-store"});
    if (!session.ok) throw new Error("Session locale indisponible. Relance StageVigie.");
    const {csrf} = await session.json();
    const response = await fetch("/api/scan", {method:"POST",
      headers:{"Content-Type":"application/json","X-CSRF-Token":csrf},
      body:JSON.stringify(config)});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Recherche impossible.");
    offers = result.offers;
    resultPage = 0;
    resultLabel = testing ? "TEST D’UNE SOURCE + SUIVI" : "RECHERCHE + SUIVI";
    config.sources.forEach((source,index)=>sourceResults.set(sourceKey(source),result.sources[index]));
    const failed = result.sources.filter(s=>s.status!=="ok").length;
    $("status-filter").value = "all";
    const text = (testing ? "Test terminé : " : "Recherche terminée : ") + offers.length + " offre(s), " +
      (result.sources.length-failed) + "/" + result.sources.length + " source(s) consultée(s)." +
      (result.truncated ? " Aperçu limité à 250 offres." : "") +
      (failed ? " Vérifie les sources en échec." : "") + " Aucun envoi Discord.";
    message("scan-message",text,Boolean(failed));
  } catch (error) {
    resultLabel = "RÉSULTATS PRÉCÉDENTS + SUIVI";
    message("scan-message",(error.message || "Recherche impossible. Relance StageVigie.") + " Les résultats affichés ne proviennent pas de cette tentative.",true);
  } finally {
    busy = false;
    $("scan").disabled = $("scan-from-sources").disabled = $("demo-toggle").disabled = false;
    render();
  }
}
$("scan").addEventListener("click",()=>runScan());
$("scan-from-sources").addEventListener("click",()=>runScan());
$("export").addEventListener("click",()=>{
  try {
    const config = configFor();
    const blob = new Blob([JSON.stringify(config,null,2)+"\n"],{type:"application/json"});
    const url = URL.createObjectURL(blob);
    const anchor = element("a");
    anchor.href = url; anchor.download = "config.json";
    document.body.append(anchor); anchor.click(); anchor.remove();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
    message("config-message","Configuration exportée, sans webhook. Aucun envoi.");
  } catch (error) { message("config-message",error.message,true); }
});
function normalizeConfig(data) {
  if (!data || !Array.isArray(data.sources) || data.sources.length > 8 ||
      !Array.isArray(data.include_keywords) || (!Array.isArray(data.exclude_keywords) && data.exclude_keywords !== undefined)) {
    throw new Error("Le format de configuration est invalide.");
  }
  const check = items => {
    if (items.length > 40 || items.some(x=>typeof x!=="string" || !x.trim() || x.length>200 || /[,\n]/.test(x))) {
      throw new Error("Liste de mots-clés invalide.");
    }
    return items;
  };
  return {sources:data.sources.map(validateSource), include_keywords:check(data.include_keywords),
    exclude_keywords:check(data.exclude_keywords || [])};
}
function applyConfig(data) {
  sources = data.sources;
  $("include").value = data.include_keywords.join(", ");
  $("exclude").value = data.exclude_keywords.join(", ");
  sourceResults.clear();
  resetForm();
}
function safeLocalConfig(config) {
  for (const source of config.sources) {
    const url = safeLink(source.url);
    const path = url ? decodeURIComponent(url.pathname) : "";
    if (!url || url.search || url.hash ||
        /(?:^|\/)(?:tokens?|secrets?|api[-_]?key|credentials?|webhooks?|auth)(?:\/|$)/i.test(path)) {
      throw new Error("La copie locale accepte uniquement des adresses publiques sans paramètre, fragment ou chemin d’authentification. Aucun secret enregistré.");
    }
  }
  return config;
}
$("save-config-local").addEventListener("click",()=>{
  try {
    const config = safeLocalConfig(configFor());
    localStorage.setItem(configStorageKey,JSON.stringify(config));
    $("settings-local-status").textContent = "Copie locale enregistrée. Elle sera restaurée au prochain démarrage.";
    message("config-message","Configuration conservée dans ce navigateur, sans lancer de recherche.");
  } catch(error) {
    message("config-message",error.message || "Impossible d’enregistrer la copie locale.",true);
  }
});
$("clear-config-local").addEventListener("click",()=>{
  try {
    localStorage.removeItem(configStorageKey);
    $("settings-local-status").textContent = "Aucune copie locale.";
    message("config-message","Copie locale oubliée. La configuration de cet onglet reste disponible.");
  } catch(_) {
    message("config-message","Impossible d’effacer la copie locale dans ce navigateur.",true);
  }
});
function restoreLocalConfig() {
  try {
    const raw = localStorage.getItem(configStorageKey);
    if (!raw) return;
    applyConfig(safeLocalConfig(normalizeConfig(JSON.parse(raw))));
    $("settings-local-status").textContent = "Copie locale restaurée. Aucun site consulté.";
  } catch(_) {
    $("settings-local-status").textContent = "Copie locale inaccessible ou invalide. Tu peux l’oublier et recommencer.";
  }
}
$("import-config").addEventListener("change",async event=>{
  const file = event.target.files[0];
  if (!file) return;
  try {
    if (file.size > 32768) throw new Error("Fichier trop volumineux (32 Kio maximum).");
    applyConfig(normalizeConfig(JSON.parse(await file.text())));
    message("config-message","Configuration importée. Aucun webhook conservé et aucune source consultée.");
    render();
  } catch (error) { message("config-message",error.message,true); }
  finally { event.target.value = ""; }
});
restoreLocalConfig();
render();
if (storageWarning) message("scan-message","Le stockage du navigateur est indisponible : le suivi pourrait ne pas être conservé.",true);
