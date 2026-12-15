// Map-art extension: tile improvements (motorways and major roads, railways, ports, airports), each as a static layer
// drawn into the cached map (nothing animates; an idle map draws no frames), with a switch in the "Map" menu.
//
// Data: infrastructure.json (loaded eagerly by main.js right after the first frame; app.loadData returns the same
// promise). The model and layers also handle usaciv's military, wonders and trade files, which ukciv does not build
// yet: add their switches and names below once it does. Defaults: all on (only from the region view in: see each
// layer's minRpx).
import { createModel } from "./model.js";
import { makeLayers } from "./layers.js";
import { tips } from "./tips.js";

const TOGGLES = [
  { id: "roads", label: "Roads", icon: "t-road", def: true, title: "Motorways and major roads (Natural Earth, as map art)", layers: ["roads"] },
  { id: "rail", label: "Railways", icon: "t-rail", def: true, title: "Main and secondary railway lines (Natural Earth, as map art)", layers: ["rail"] },
  { id: "hubs", label: "Ports & airports", icon: "d-harbor", def: true, title: "DfT major ports by freight tonnage, CAA airports by passengers", layers: ["hubs"] },
];
const DATA = ["infrastructure"];

export function install(app) {
  const model = createModel(app.w);
  const on = Object.fromEntries(TOGGLES.map((t) => [t.id, t.def]));
  const layers = makeLayers(model, on, { tips, app });
  for (const l of layers) app.registerStaticLayer(l);

  for (const t of TOGGLES) {
    app.ui.addMapToggle({
      id: t.id, label: t.label, icon: t.icon, title: t.title, default: t.def,
      get: () => on[t.id],
      set: (v) => {
        on[t.id] = !!v;
        app.requestDraw();
      },
    });
  }

  const apply = (name, data) => {
    model.setData(name, data);
    app.requestDraw();
  };
  for (const name of DATA) {
    if (app.data[name] !== undefined) apply(name, app.data[name]);
    else app.loadData(name).then((d) => apply(name, d), (err) => console.warn(`map layers: ${name} failed to load`, err));
  }

  // For debugging and the gallery: the model and switches.
  app.mapArt = { model, on, layers };
}
