// usage: node editor_check.js pattern.json  -> prints a split op for the largest piece and the drawn line
const fs = require("fs");
const path = require("path");
const E = require(path.join(__dirname, "..", "flatee", "viewer", "editor.js"));
const pat = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const panel = pat.panels.slice().sort((a, b) => b.area_mm2 - a.area_mm2)[0];
const poly = panel.outline;
const cx = poly.reduce((s, p) => s + p[0], 0) / poly.length, cy = poly.reduce((s, p) => s + p[1], 0) / poly.length;
const ang = (20 * Math.PI) / 180;
const p0 = [cx - 400 * Math.sin(ang), cy - 400 * Math.cos(ang)], p1 = [cx + 400 * Math.sin(ang), cy + 400 * Math.cos(ang)];
const hit = E.hitPanel(pat.panels, cx, cy);
const line3d = E.lineTo3D(panel, p0, p1);
const op = E.opSplit(panel.id, line3d);
const merge = E.opMerge([3, 1]);
console.log(JSON.stringify({ hit, panel: panel.id, p0, p1, op, merge, plan: JSON.parse(E.planJSON([op, merge])) }));
