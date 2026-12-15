// City View map layer: the area's glowing border (world space) and, in screen space, the per-hex "tile yields"
// (estimated residents + dominant land use). The border sits under the banners; the pills draw over the faded
// neighbour banners but under the open city's own (see drawMarks). Share images get both (snapshot: true).
import { drawIcon, hasIcon } from "../../icons.js";
import { compact } from "./fmt.js";
import { css } from "../../color.js";
import { LAND } from "./model.js";

const SANS = "-apple-system, 'Segoe UI', system-ui, sans-serif";
const reduced = (() => {
  try { return matchMedia("(prefers-reduced-motion: reduce)"); } catch { return { matches: false }; }
})();

function edgePath(grid, mask) {
  const p = new Path2D();
  const C = grid.corners;
  for (const i of mask) {
    const x = grid.cx(i), y = grid.cy(i);
    for (let d = 0; d < 6; d++) {
      const j = grid.neighbour(i, d);
      if (j >= 0 && mask.has(j)) continue;
      p.moveTo(x + C[d][0], y + C[d][1]);
      p.lineTo(x + C[(d + 1) % 6][0], y + C[(d + 1) % 6][1]);
    }
  }
  return p;
}

function fillPath(grid, mask) {
  const p = new Path2D();
  const C = grid.corners;
  for (const i of mask) {
    const x = grid.cx(i), y = grid.cy(i);
    p.moveTo(x + C[0][0], y + C[0][1]);
    for (let k = 1; k < 6; k++) p.lineTo(x + C[k][0], y + C[k][1]);
    p.closePath();
  }
  return p;
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

const overlaps = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/**
 * createMapLayer(app, {focusRect}) registers the overlays; set(model) shows a city (null: none).
 * focusRect(ctx, cam) → the open city's banner rect on screen (css px) or null: the marks keep out of its way.
 * Returns {set, landColor(key), dispose(), animates()}.
 */
// The border glows and marches for a short while after a city opens, then rests on a still frame, so an idle map
// draws nothing. The pulse period is 2π·520 ms; the animation stops one period plus a little in, where the pulse is
// 0.6 again (the still / reduced-motion value).
const ANIM_MS = Math.round(520 * (2 * Math.PI + Math.asin(0.2))); // ≈ 3.37 s

export function createMapLayer(app, { focusRect = () => null } = {}) {
  let view = null; // {model, edge, fill}
  let animT0 = 0;

  function set(model) {
    if (!model) { view = null; return; }
    const g = app.w.grid;
    if (view?.model !== model) animT0 = performance.now();
    view = { model, edge: edgePath(g, model.mask), fill: fillPath(g, model.mask) };
  }
  // ms into the border animation (it rests at ANIM_MS), or -1 for the still frame.
  const animTime = () => (reduced.matches ? -1 : Math.min(ANIM_MS, Math.max(0, performance.now() - animT0)));

  const border = {
    id: "cityview-border", z: 6, space: "world", snapshot: true,
    draw(ctx, cam) {
      if (!view) return;
      const s = cam.scale;
      const col = view.model.stateRGB;
      const t = animTime();
      const pulse = t >= 0 ? 0.5 + 0.5 * Math.sin(t / 520) : 0.6;
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      // A faint wash of the region colour lifts the area off the dimmed map.
      ctx.fillStyle = css(col, 0.07);
      ctx.fill(view.fill);
      // Glow: wide soft strokes in the region colour, then a crisp bronze-and-colour line.
      ctx.strokeStyle = css(col, 0.14 + 0.08 * pulse);
      ctx.lineWidth = 16 / s;
      ctx.stroke(view.edge);
      ctx.strokeStyle = css(col, 0.32 + 0.12 * pulse);
      ctx.lineWidth = 8 / s;
      ctx.stroke(view.edge);
      ctx.strokeStyle = "rgba(20,14,4,.9)";
      ctx.lineWidth = 4.2 / s;
      ctx.stroke(view.edge);
      ctx.strokeStyle = css(col, 1);
      ctx.lineWidth = 2.6 / s;
      ctx.stroke(view.edge);
      ctx.strokeStyle = "rgba(255,240,200,.75)";
      ctx.lineWidth = 0.9 / s;
      ctx.setLineDash([10 / s, 7 / s]);
      ctx.lineDashOffset = -((Math.max(0, t) / 1000) * 18) / s;
      ctx.stroke(view.edge);
      ctx.setLineDash([]);
    },
  };

  // The tile-yield pills, laid out so they keep clear of each other and of the open city's banner. Live, they draw
  // in two passes around the banners (render/banners.js runs between overlay z < 100 and z >= 100): a pill that
  // overlaps the open city's banner goes under it (z 8), the rest over the faded neighbour banners (z 120), so no
  // other city's plate can bury the area. Share images keep a single pass under all banners.
  function drawMarks(ctx, cam, pass) {
    if (!view) return;
    const m = view.model;
    const Rpx = app.w.grid.R * cam.scale;
    if (Rpx < 18) return;
    const onScreen = (sx, sy, pad) => sx > -pad && sy > -pad && sx < cam.w + pad && sy < cam.h + pad;
    ctx.textBaseline = "middle";
    const banner = cam === app.cam ? focusRect(ctx, cam) : null; // measured for the live view only
    const mine = (rect) => pass === "all" || (pass === "under") === !!(banner && overlaps(rect, banner));
    // [people ≈12K | land 41%] under each footprint hex (not the city's own hex: its banner). On phones only the
    // five most populous hexes get one.
    const full = Rpx >= 30;
    let tiles = m.tiles.filter((t) => !t.isCity);
    if (cam.w <= 700) tiles = [...tiles].sort((a, b) => (b.residents || 0) - (a.residents || 0)).slice(0, 5);
    const taken = [];
    for (const t of tiles) {
      const [sx, sy0] = cam.toScreen(t.x, t.y);
      if (!onScreen(sx, sy0, Rpx * 1.2)) continue;
      const sy = sy0 + Rpx * 0.56;
      const W = pillWidth(ctx, t, full), h = full ? 16 : 13;
      const rect = { x: sx - W / 2 - 2, y: sy - h / 2 - 2, w: W + 4, h: h + 4 };
      if (taken.some((o) => overlaps(o, rect))) continue;
      taken.push(rect);
      if (mine(rect)) pill(ctx, sx, sy, t, full);
    }
  }

  const live = (cam) => cam === app.cam;
  const marksUnder = {
    id: "cityview-marks", z: 8, space: "screen", snapshot: true,
    draw(ctx, cam) { drawMarks(ctx, cam, live(cam) ? "under" : "all"); },
  };
  const marksOver = {
    id: "cityview-marks-over", z: 120, space: "screen",
    draw(ctx, cam) { if (live(cam)) drawMarks(ctx, cam, "over"); },
  };

  function pillWidth(ctx, t, full) {
    const h = full ? 16 : 13;
    ctx.font = `600 ${full ? 10 : 9}px ${SANS}`;
    const resTxt = t.residents != null ? `≈${compact(t.residents)}` : "–";
    const landTxt = t.land && full ? `${Math.round(t.land.share * 100)}%` : "";
    const ic = h - 4;
    const wRes = ic + 2 + ctx.measureText(resTxt).width;
    const wLand = t.land ? ic + (landTxt ? 2 + ctx.measureText(landTxt).width : 0) : 0;
    return 8 + wRes + (t.land ? 6 : 0) + wLand;
  }

  function pill(ctx, sx, sy, t, full) {
    const h = full ? 16 : 13;
    const fs = full ? 10 : 9;
    ctx.font = `600 ${fs}px ${SANS}`;
    const resTxt = t.residents != null ? `≈${compact(t.residents)}` : "–";
    const landTxt = t.land && full ? `${Math.round(t.land.share * 100)}%` : "";
    const ic = h - 4;
    const wRes = ic + 2 + ctx.measureText(resTxt).width;
    const wLand = t.land ? ic + (landTxt ? 2 + ctx.measureText(landTxt).width : 0) : 0;
    const gap = t.land ? 6 : 0;
    const W = 8 + wRes + gap + wLand;
    const x = sx - W / 2, y = sy - h / 2;
    roundRect(ctx, x, y, W, h, h / 2);
    ctx.fillStyle = "rgba(8,12,18,.86)";
    ctx.fill();
    ctx.lineWidth = 1;
    ctx.strokeStyle = "rgba(201,164,92,.55)";
    ctx.stroke();
    let px = x + 4;
    drawIcon(ctx, "pop", px + ic / 2, sy, ic, { medallion: false, color: "#dfe8f2", shadow: false });
    px += ic + 2;
    ctx.fillStyle = "#f3e6c4";
    ctx.textAlign = "left";
    ctx.fillText(resTxt, px, sy + 0.5);
    px += wRes - ic - 2 + gap;
    if (t.land) {
      const rgb = LAND_COLORS[t.land.key];
      if (t.land.icon && hasIcon(t.land.icon)) {
        drawIcon(ctx, t.land.icon, px + ic / 2, sy, ic, { medallion: false, color: rgb, shadow: false });
      } else {
        ctx.beginPath();
        ctx.arc(px + ic / 2, sy, ic * 0.32, 0, Math.PI * 2);
        ctx.fillStyle = rgb;
        ctx.fill();
      }
      if (landTxt) {
        ctx.fillStyle = rgb;
        ctx.fillText(landTxt, px + ic + 2, sy + 0.5);
      }
    }
  }

  const LAND_COLORS = {};
  for (const g of LAND) {
    const rgb = app.w.coverRGB?.[g.cover];
    // Lifted a little so the glyph reads on the dark pill.
    LAND_COLORS[g.key] = rgb ? css(rgb.map((v) => Math.min(255, v * 0.55 + 255 * 0.45))) : "#d8cfb4";
  }

  const offs = [app.registerOverlay(border), app.registerOverlay(marksUnder), app.registerOverlay(marksOver)];
  return {
    set,
    landColor: (key) => LAND_COLORS[key],
    dispose() { offs.forEach((f) => f()); },
    /** True while the border animation runs (it settles a few seconds after a city opens). */
    animates: () => !reduced.matches && !!view && performance.now() - animT0 < ANIM_MS,
  };
}
