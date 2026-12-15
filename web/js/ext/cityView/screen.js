// The city screen: a docked dashboard (a bottom sheet on phones) for one travel to work area: the header, People,
// Economy, Workforce and Compare. Plain HTML strings + inline SVG charts; render(el, model, handlers) fills `el`.
// The member local authorities load on demand (counties.json) and fill their table when they arrive.
import { esc, int, pct } from "../../format.js";
import { compact, money, popShort, yieldValue } from "./fmt.js";
import { icon, glyph } from "../../ui/icon.js";
import { css } from "../../color.js";
import { isCapital } from "../../world.js";
import { sparkline, meter, bar } from "./charts.js";
import { popSeries, rankCount, LAND } from "./model.js";

const TABS = [
  ["people", "People", "pop"],
  ["economy", "Economy", "y-gold"],
  ["workforce", "Workforce", "y-production"],
  ["compare", "Compare", "layers"],
];
const AREAS = "travel to work areas";

const signed = (g, d = 1) => (g == null ? "–" : `${g >= 0 ? "+" : "−"}${Math.abs(g * 100).toFixed(d)}%`);

const rankCache = new WeakMap();
function countOf(cities, key) {
  let m = rankCache.get(cities);
  if (!m) rankCache.set(cities, (m = new Map()));
  if (!m.has(key)) m.set(key, rankCount(cities, key));
  return m.get(key);
}

function rankBadge(rank, of, label, tip) {
  if (rank == null) return "";
  const tier = rank <= 10 ? "gold" : rank <= 50 ? "silver" : "bronze";
  return `<div class="cv-rank ${tier}" title="${esc(tip || `${label}: #${rank} of ${of} ${AREAS} (1 = highest)`)}">
    <span class="cv-medal">#${rank}</span><span class="cv-rank-l">${esc(label)}</span></div>`;
}

function lqBadge(lq) {
  if (lq == null) return "";
  const tip = `Location quotient: this share is ${lq.toFixed(2)}× the UK's share`;
  const cls = lq >= 1.25 ? "hi" : lq <= 0.75 ? "lo" : "mid";
  return `<span class="cv-lq ${cls}" title="${esc(tip)}">×${lq.toFixed(1)}</span>`;
}

function medallion(id, fallback, bg, size = 18) {
  return `<span class="cv-med" style="--bg:${esc(bg)}">${icon(id, fallback, { size })}</span>`;
}

// --- header --------------------------------------------------------------------------------------------------------
function header(m) {
  const c = m.city, n = m.nation.nation;
  const cities = m.cityList;
  const col = css(m.stateRGB);
  const chips = m.states.map((s) => (s.index >= 0
    ? `<button class="chip" data-state="${s.index}" title="Open ${esc(s.name)}">${esc(s.abbr)}</button>`
    : `<span class="chip">${esc(s.abbr)}</span>`)).join("");
  const g = Number.isFinite(c.growth) ? c.growth : null;
  const yrs = Array.isArray(c.growth_years) ? c.growth_years : null;
  const growth = g == null ? "" : `<span class="cv-growth ${g >= 0 ? "good" : "bad"}" title="Population change ${yrs ? `${yrs[0]}–${yrs[1]}` : ""}, mid-year population estimates. UK: ${signed(n.growth)}">${g >= 0 ? "▲" : "▼"} ${Math.abs(g * 100).toFixed(1)}%${yrs ? ` <small>since ${yrs[0]}</small>` : ""}</span>`;
  const perCap = c.gdp != null && c.population ? c.gdp / c.population : null;
  const r = c.ranks || {};
  const N = (k) => countOf(cities, k);
  return `
  <div class="sheet-grip cv-grip" aria-hidden="true"></div>
  <header class="cv-head" style="--sc:${col}">
    <div class="cv-ribbon" aria-hidden="true"></div>
    <button class="icon-btn cv-close" data-close aria-label="Close the City View (Esc)" title="Back to the map (Esc)">${icon("close", "✕", { size: 13 })}</button>
    <div class="cv-kind">City View · Travel to work area</div>
    <div class="cv-title">
      <div class="cv-crest" aria-hidden="true"><span>${esc(popShort(c.population))}</span></div>
      <div class="cv-tt">
        <h2 class="cv-name" tabindex="-1">${isCapital(c) ? `<span class="cv-cap" title="National capital">★</span> ` : ""}${esc(c.name)}</h2>
        <div class="cv-full">${esc(c.full || "")}</div>
        ${chips ? `<div class="chips">${chips}</div>` : ""}
      </div>
    </div>
    <div class="cv-headline">
      <div class="cv-big"><span class="lbl">${icon("pop", "👥", { size: 13 })} Population</span><b>${int(c.population)}</b>${growth}</div>
      <div class="cv-big"><span class="lbl">${icon("y-gold", "💰", { size: 13 })} GDP${c.gdp_year ? ` ${c.gdp_year}` : ""}</span><b>${money(c.gdp)}</b>${
        perCap != null ? `<span class="cv-sub">${money(perCap)} per person</span>` : ""}</div>
    </div>
    <div class="cv-ranks" aria-label="Ranks among ${cities.length} ${AREAS}">
      ${rankBadge(r.population, N("population"), "Population")}
      ${rankBadge(r.gdp, N("gdp"), "GDP")}
      ${rankBadge(r.gdp_per_capita, N("gdp_per_capita"), "GDP / person")}
      ${rankBadge(r.growth, N("growth"), "Growth", r.growth != null ? `Growth: #${r.growth} of ${N("growth")} (1 = fastest growing)` : "")}
    </div>
  </header>
  <nav class="cv-tabs" aria-label="City View sections">
    ${TABS.map(([id, label, ic]) => `<button type="button" data-tab="${id}">${icon(ic, "•", { size: 14 })}<span>${label}</span></button>`).join("")}
  </nav>`;
}

// --- people --------------------------------------------------------------------------------------------------------
function people(m) {
  const c = m.city, n = m.nation.nation;
  const series = popSeries(c);
  const ch = series.length >= 2 ? series.at(-1).value / series[0].value - 1 : null;
  const jobsPer = c.employed != null && c.population > 0 ? c.employed / c.population : null;
  const unemp = `
    <div class="cv-stat">
      <div class="cv-stat-top"><span class="sl">${icon("unemployment", "😐", { size: 14 })}Unemployment</span>
        <span class="sv"><b>${c.unemployment == null ? "–" : pct(c.unemployment)}</b>${n.unemployment != null ? `<small>UK ${pct(n.unemployment)}</small>` : ""}</span></div>
      ${meter(c.unemployment, n.unemployment, Math.max(c.unemployment || 0, n.unemployment || 0) * 1.35, "low")}
    </div>`;
  const jobs = `
    <div class="cv-stat">
      <div class="cv-stat-top"><span class="sl">${icon("y-production", "⚙️", { size: 14 })}Jobs based here</span>
        <span class="sv"><b>${c.employed == null ? "–" : int(c.employed)}</b>${jobsPer != null ? `<small>${Math.round(jobsPer * 100)} per 100 residents</small>` : ""}</span></div>
      ${meter(c.employed, null, c.population, null)}
    </div>`;
  const multi = m.tiles.length > 1;
  const tilesNote = multi
    ? `On the map each hex shows <b>≈ residents</b> (local authority population density × hex area, an estimate)
       and its <b>main land use</b> (share of the hex's land)${m.residentsSum > 0
        ? `. Together the ${m.tiles.length} hexes hold about ${compact(m.residentsSum)} people by that estimate` : ""}.`
    : `This area fits inside one map hex (about ${compact(m.hexArea)} km²), shown with its city.`;
  return `
  <section class="cv-sec" id="cv-people" data-sec="people" aria-labelledby="cv-h-people">
    <h3 id="cv-h-people">${icon("pop", "👥", { size: 15 })}People</h3>
    <div class="cv-card">
      <div class="cv-card-h"><span>Population ${series.length ? `${series[0].year}–${series.at(-1).year}` : ""}</span>${
        ch != null ? `<span class="${ch >= 0 ? "good" : "bad"}">${signed(ch)}</span>` : ""}</div>
      ${sparkline(series, { fmt: (v) => popShort(v), title: `Population of ${c.name} by year` })}
      <p class="cv-note">Mid-year population estimates (ONS, NRS, NISRA) for each local authority, shared out to the
        travel to work area by where its residents lived in 2019.</p>
    </div>
    <div class="cv-stats">${jobs}${unemp}</div>
    ${c.employed == null ? `<p class="cv-note">No jobs count is published for this area.</p>` : ""}
    ${c.unemployment == null ? `<p class="cv-note">No unemployment rate: ONS models local authority rates for Great Britain only, and the survey's own estimate is not published for this area.</p>` : ""}
    <div class="cv-legend-tiles">${tileLegend(m)}<p>${tilesNote}</p></div>
    <h4 class="cv-h4">Local authorities <span class="muted">(${(c.counties || []).length})</span></h4>
    <div class="cv-counties" data-counties><p class="muted cv-note">Loading local authorities…</p></div>
  </section>`;
}

function tileLegend(m) {
  const counts = new Map();
  for (const t of m.tiles) if (t.land) counts.set(t.land.key, (counts.get(t.land.key) || 0) + 1);
  return `<div class="cv-tl">${LAND.filter((g) => counts.has(g.key)).map((g) =>
    `<span class="cv-tl-i"><i style="background:${esc(m.landColor(g.key))}"></i>${esc(g.label)} <small>${counts.get(g.key)}</small></span>`).join("")}</div>`;
}

export function countiesTable(m, data) {
  const c = m.city;
  const none = `<p class="muted cv-note">Local authority table not available.</p>`;
  if (!data || !Array.isArray(data.rows)) return none;
  const col = Object.fromEntries(data.columns.map((k, j) => [k, j]));
  const want = new Set(c.counties || []);
  const rows = data.rows.filter((r) => want.has(r[col.geoid])).sort((a, b) => (b[col.population] || 0) - (a[col.population] || 0));
  if (!rows.length) return none;
  const maxPop = rows[0][col.population] || 1;
  const show = rows.slice(0, 8);
  return `<div class="cv-ctable" role="table" aria-label="Local authorities">
    <div class="cv-cr cv-cr-h" role="row"><span role="columnheader">Local authority</span><span role="columnheader">People</span><span role="columnheader">/km²</span><span role="columnheader">GDP / person</span></div>
    ${show.map((r) => `<div class="cv-cr" role="row">
      <span role="cell" class="cv-cn">${esc(r[col.name])} <small>${esc(r[col.state])}</small>${bar(r[col.population] / maxPop, "var(--sc, #c9a45c)")}</span>
      <span role="cell">${compact(r[col.population])}</span><span role="cell">${r[col.density] != null ? int(r[col.density]) : "–"}</span>
      <span role="cell">${money(r[col.gdp_per_head])}</span></div>`).join("")}
    ${rows.length > show.length ? `<p class="muted cv-note">and ${rows.length - show.length} more.</p>` : ""}
    <p class="cv-note">Whole local authorities, including any part outside this travel to work area. People: mid-year
      estimates${data.vintage ? ` (${esc(data.vintage)})` : ""}. GDP per person: ONS regional GDP, counted where the work is done.</p>
  </div>`;
}

// --- economy -------------------------------------------------------------------------------------------------------
function economy(m) {
  const c = m.city, nat = m.nation, n = nat.nation;
  const r = c.ranks || {};
  const cities = m.cityList;
  const perCap = c.gdp != null && c.population ? c.gdp / c.population : null;
  const ukPerCap = n.gdp && n.population ? n.gdp / n.population : null;
  const yields = nat.yields.map((y) => {
    const v = c.yields?.[y.key];
    const rk = r[y.key];
    return `<div class="cv-yield" style="--yc:${esc(y.color)}" title="${esc(y.label)}: ${esc(y.description || "")}">
      <div class="ico">${glyph(y, 20)}</div><div class="val">${yieldValue(y, v)}</div>
      <div class="lbl">${esc(y.key === "gold" ? "GDP" : y.label)}</div>
      ${rk != null ? `<div class="rk">#${rk} <small>of ${countOf(cities, y.key)}</small></div>` : ""}</div>`;
  }).join("");
  return `
  <section class="cv-sec" id="cv-economy" data-sec="economy" aria-labelledby="cv-h-economy">
    <h3 id="cv-h-economy">${icon("y-gold", "💰", { size: 15 })}Economy</h3>
    <div class="cv-gdp">
      <div><span class="lbl">GDP${c.gdp_year ? ` (${c.gdp_year})` : ""}</span><b>${money(c.gdp)}</b>${r.gdp != null ? `<small>#${r.gdp} of ${countOf(cities, "gdp")}</small>` : ""}</div>
      <div><span class="lbl">GDP per person</span><b>${money(perCap)}</b>${
        ukPerCap ? `<small class="${perCap >= ukPerCap ? "good" : "bad"}">UK ${money(ukPerCap)}</small>` : ""}</div>
      <div><span class="lbl">Share of UK GDP</span><b>${c.gdp != null && n.gdp ? pct(c.gdp / n.gdp, 2) : "–"}</b><small>${pct(c.population / n.population, 2)} of people</small></div>
    </div>
    <div class="cv-gdp cv-home">
      <div><span class="lbl" title="Gross disposable household income per resident">Income / person</span><b>${money(c.income_per_head)}</b>${
        n.income_per_head ? `<small class="${c.income_per_head >= n.income_per_head ? "good" : "bad"}">UK ${money(n.income_per_head)}</small>` : ""}</div>
      <div><span class="lbl" title="Average price of a home sold">House price</span><b>${money(c.house_price)}</b>${
        n.house_price ? `<small>UK ${money(n.house_price)}</small>` : ""}</div>
      <div title="Average house price ÷ household income per person"><span class="lbl">Price ÷ income</span><b>${
        c.house_price && c.income_per_head ? `${(c.house_price / c.income_per_head).toFixed(1)}×` : "–"}</b>${
        n.house_price && n.income_per_head ? `<small>UK ${(n.house_price / n.income_per_head).toFixed(1)}×</small>` : ""}</div>
    </div>
    <h4 class="cv-h4">Yields <span class="muted">rank among ${AREAS}</span></h4>
    <div class="cv-yields">${yields}</div>
    <p class="cv-note">${esc(nat.gdp_vintage || "ONS regional GDP")}. ONS publishes GDP for local authorities, not travel
      to work areas, so each authority's GDP is shared out by where its residents live. GDP is counted where the work is
      done, so areas that draw commuters in (London, Edinburgh) read higher per person than their residents earn.
      Household income is ${esc(nat.income_vintage || "ONS GDHI")} (what residents have after taxes and benefits, counted
      where they live), shared out the same way; the house price is ${esc(nat.house_price_vintage || "the UK HPI")}, its
      local authorities' average prices weighted by residents.</p>
  </section>`;
}

// --- workforce -----------------------------------------------------------------------------------------------------
function workforce(m) {
  const cards = m.inds.map((d) => {
    const spec = d.lq != null && d.lq >= 1.25;
    return `<div class="cv-bld${spec ? " spec" : ""}" title="${esc(d.label)}: ${int(d.jobs)} jobs (${pct(d.share)}; UK ${pct(d.natShare)})">
      ${medallion(d.icon, "•", d.color, 17)}
      <div class="cv-bld-t"><span class="cv-bld-n">${esc(d.short)}</span>
        <span class="cv-bld-v">${compact(d.jobs)} <small>${pct(d.share, 1)}</small></span></div>
      ${lqBadge(d.lq)}
    </div>`;
  }).join("");
  const lead = m.city.employed == null
    ? `<p class="muted cv-note">No industry breakdown is published for this area.</p>`
    : `<p class="cv-lead">The ${int(m.city.employed)} jobs based in the area, by industry. <span class="cv-lq hi">×N</span> compares an industry's share of jobs with its share in the UK.</p>`;
  return `
  <section class="cv-sec" id="cv-workforce" data-sec="workforce" aria-labelledby="cv-h-workforce">
    <h3 id="cv-h-workforce">${icon("y-production", "⚙️", { size: 15 })}Workforce</h3>
    ${lead}
    ${cards ? `<div class="cv-blds">${cards}</div>` : ""}
    <p class="cv-note">${esc(m.nation.jobs_vintage || "BRES")}: employee jobs counted at the workplace, rounded by ONS.
      The self-employed are not included.</p>
  </section>`;
}

// --- compare -------------------------------------------------------------------------------------------------------
const share = (c, ...keys) => (c.employed > 0 && c.jobs ? keys.reduce((a, k) => a + (c.jobs[k] || 0), 0) / c.employed : null);
const COMPARE = {
  size: [
    ["Population", (c) => c.population, (v) => popShort(v)],
    ["GDP / person", (c) => (c.gdp != null && c.population ? c.gdp / c.population : null), money],
    ["Growth", (c) => (Number.isFinite(c.growth) ? c.growth : null), (v) => signed(v)],
    ["Jobless", (c) => c.unemployment, (v) => pct(v)],
  ],
  jobs: [
    ["Jobs / 100", (c) => (c.employed != null && c.population ? (100 * c.employed) / c.population : null), (v) => String(Math.round(v))],
    ["Science", (c) => share(c, "professional", "information"), (v) => pct(v, 0)],
    ["Making", (c) => share(c, "manufacturing", "construction", "mining"), (v) => pct(v, 0)],
    ["Culture", (c) => share(c, "arts"), (v) => pct(v, 1)],
  ],
};

export function compareTable(m, set = "size") {
  const rows = [m.city, ...m.peers];
  const cols = COMPARE[set] || COMPARE.size;
  const max = cols.map(([, f]) => Math.max(...rows.map((c) => Math.abs(f(c) ?? 0))) || 1);
  return `<div class="cv-cmp" role="table" aria-label="${esc(m.city.name)} and its peers">
    <div class="cv-cmp-r cv-cmp-h" role="row"><span role="columnheader">Area</span>${cols.map(([l]) => `<span role="columnheader">${esc(l)}</span>`).join("")}</div>
    ${rows.map((c, k) => `<div class="cv-cmp-r${k === 0 ? " me" : ""}" role="row">
      <span role="cell">${k === 0 ? `<b class="cv-cmp-n">${esc(c.name)}</b>` : `<button type="button" class="cv-cmp-n" data-peer="${esc(c.id)}" title="Open ${esc(c.full || c.name)} in the City View">${esc(c.name)}</button>`}<small>${esc((c.states || []).join("–"))}</small></span>
      ${cols.map(([, f, fmt], j) => {
        const v = f(c);
        const col = v != null && v < 0 ? "#f08a6a" : k === 0 ? "#ecd08e" : "#8fa6bd";
        return `<span role="cell"><em>${v == null ? "–" : esc(fmt(v))}</em>${bar(v == null ? 0 : Math.abs(v) / max[j], col)}</span>`;
      }).join("")}
    </div>`).join("")}
  </div>`;
}

function compare(m) {
  return `
  <section class="cv-sec" id="cv-compare" data-sec="compare" aria-labelledby="cv-h-compare">
    <h3 id="cv-h-compare">${icon("layers", "⚖️", { size: 15 })}Compare</h3>
    <p class="cv-lead">The ${m.peers.length} ${AREAS} closest in population. Click one to open it.</p>
    <div class="cv-seg" role="group" aria-label="Metrics">
      <button type="button" data-set="size" aria-pressed="true">Size &amp; wealth</button>
      <button type="button" data-set="jobs" aria-pressed="false">Jobs mix</button>
    </div>
    <div data-compare>${compareTable(m, "size")}</div>
  </section>`;
}

function footer(m) {
  const nat = m.nation;
  return `<div class="cv-foot">Sources: ${esc(nat.vintage)}; ${esc(nat.jobs_vintage || "BRES")};
    ${esc(nat.unemployment_vintage || "Annual Population Survey")}; ${esc(nat.gdp_vintage || "ONS regional GDP")};
    ${esc(nat.income_vintage || "ONS GDHI")}; ${esc(nat.house_price_vintage || "UK HPI")}. Ranks are among all ${m.cityList.length} ${AREAS} on the map.
    <a href="#" data-pedia>Almanac ›</a></div>`;
}

/**
 * Scrolls the dock to a section (its tab id, e.g. "economy"). The local authority table arrives later and changes
 * the heights above, so the section is re-aligned as it does, for up to 4 s or until the user scrolls themselves.
 */
export function goToSection(el, id) {
  const sec = el?.querySelector(`[data-sec="${id}"]`);
  if (!sec) return false;
  const align = () => {
    const nav = el.querySelector(".cv-tabs");
    el.scrollTop = Math.max(0, sec.offsetTop - (nav?.offsetHeight || 0) - 4);
    el.onscroll?.(); // the tab spy (a scroll event is not always sent for a programmatic jump)
  };
  align();
  let ro = null;
  const stop = () => {
    ro?.disconnect();
    ro = null;
    for (const t of ["wheel", "touchstart", "keydown", "pointerdown"]) el.removeEventListener(t, stop);
  };
  for (const t of ["wheel", "touchstart", "keydown", "pointerdown"]) el.addEventListener(t, stop, { passive: true });
  if (typeof ResizeObserver === "function") {
    ro = new ResizeObserver(() => { if (sec.isConnected) align(); else stop(); });
    for (const c of el.children) ro.observe(c);
  }
  setTimeout(stop, 4000);
  return true;
}

/** Fill the dock. handlers: {onClose, onState(idx), onPeer(id), onPedia, loadCounties() → Promise<counties.json|null>}. */
export function render(el, m, h) {
  el.classList.add("cv-dock");
  el.style.setProperty("--sc", css(m.stateRGB));
  el.innerHTML = header(m) + people(m) + economy(m) + workforce(m) + compare(m) + footer(m);
  el.scrollTop = 0;

  el.querySelector("[data-close]").onclick = () => h.onClose();
  el.querySelectorAll("[data-state]").forEach((b) => (b.onclick = () => h.onState(+b.dataset.state)));
  el.querySelector("[data-pedia]").onclick = (e) => { e.preventDefault(); h.onPedia(); };

  // Compare: metric sets and peer links (delegated, the table is re-rendered).
  const cmp = el.querySelector("[data-compare]");
  el.querySelectorAll("[data-set]").forEach((b) => (b.onclick = () => {
    el.querySelectorAll("[data-set]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    cmp.innerHTML = compareTable(m, b.dataset.set);
  }));
  cmp.addEventListener("click", (e) => {
    const b = e.target.closest("[data-peer]");
    if (b) h.onPeer(b.dataset.peer);
  });

  // Tabs scroll to their section; the active tab follows the scroll position.
  const nav = el.querySelector(".cv-tabs");
  const tabs = [...el.querySelectorAll("[data-tab]")];
  const secs = tabs.map((t) => el.querySelector(`[data-sec="${t.dataset.tab}"]`));
  tabs.forEach((t, k) => (t.onclick = () => {
    const top = secs[k].offsetTop - nav.offsetHeight - 4;
    el.scrollTo({ top, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }));
  const spy = () => {
    const y = el.scrollTop + nav.offsetHeight + 24;
    let k = 0;
    secs.forEach((s, j) => { if (s.offsetTop <= y) k = j; });
    if (el.scrollTop + el.clientHeight >= el.scrollHeight - 4) k = secs.length - 1;
    tabs.forEach((t, j) => t.classList.toggle("on", j === k));
  };
  el.onscroll = spy;
  spy();

  // The member local authorities arrive with counties.json (loaded once, on demand).
  const host = el.querySelector("[data-counties]");
  Promise.resolve(h.loadCounties()).then((data) => {
    if (host.isConnected) host.innerHTML = countiesTable(m, data);
  }, () => { if (host.isConnected) host.innerHTML = `<p class="muted cv-note">Local authority table not available.</p>`; });
}
