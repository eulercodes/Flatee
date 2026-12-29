// usage: node motion_check.js pattern.json -> checks of the assembly motion on every piece
const fs = require("fs"), path = require("path");
const M = require(path.join(__dirname, "..", "flatee", "viewer", "motion.js"));
const pat = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const W = pat.sheet.width, H = pat.sheet.height;
const lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9];
pat.panels.forEach((pn) => { for (let i = 0; i < pn.positions3d.length; i += 3) for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], pn.positions3d[i + k]); hi[k] = Math.max(hi[k], pn.positions3d[i + k]); } });
const center = lo.map((v, k) => (v + hi[k]) / 2), ext = hi.map((v, k) => v - lo[k]);
const scale = Math.max(...ext) / Math.max(W, H), gap = Math.max(...ext) * 1.1;
const sheet = { W, H, scale, center, gap, yup: pat.meta.up === "y" };
const dist = (a, i, j) => Math.hypot(a[i * 3] - a[j * 3], a[i * 3 + 1] - a[j * 3 + 1], a[i * 3 + 2] - a[j * 3 + 2]);
const res = { pieces: pat.panels.length, flatErr: 0, endErr: 0, rigidErr: 0, alignRms: 0, rotDet: 0 };
for (const pn of pat.panels) {
  const mo = M.make(pn, sheet), n = pn.positions3d.length / 3, buf = new Float64Array(n * 3), flat = new Float64Array(n * 3);
  // the viewer's own flat placement of every vertex
  for (let i = 0; i < n; i++) {
    const u = (pn.uv[i * 2] - W / 2) * scale, v = (H / 2 - pn.uv[i * 2 + 1]) * scale;
    if (sheet.yup) { flat[i * 3] = center[0] + u; flat[i * 3 + 1] = center[1] + v; flat[i * 3 + 2] = center[2] - gap; }
    else { flat[i * 3] = center[0] + u; flat[i * 3 + 1] = center[1] - gap; flat[i * 3 + 2] = center[2] + v; }
  }
  mo.positions(0, buf); for (let i = 0; i < n * 3; i++) res.flatErr = Math.max(res.flatErr, Math.abs(buf[i] - flat[i]));
  mo.positions(1, buf); for (let i = 0; i < n * 3; i++) res.endErr = Math.max(res.endErr, Math.abs(buf[i] - pn.positions3d[i]));
  // stage 1 is rigid (up to the scale change): all pairwise distances scale by the same factor
  const t = 0.25, e = M.ease(t / 0.5), s = scale + (1 - scale) * e;
  mo.positions(t, buf);
  for (let k = 0; k < 40; k++) { const i = (k * 7919) % n, j = (k * 104729 + 13) % n; if (i === j) continue; const d0 = dist(flat, i, j); if (d0 > 1e-6) res.rigidErr = Math.max(res.rigidErr, Math.abs(dist(buf, i, j) / d0 - s / scale)); }
  // the half-way pose is the flat piece laid against its 3D patch: how far from the real surface, relative to the piece size?
  mo.positions(0.5, buf);
  let se = 0, mn = [1e9, 1e9, 1e9], mxv = [-1e9, -1e9, -1e9];
  for (let i = 0; i < n; i++) { for (let k = 0; k < 3; k++) { const d = buf[i * 3 + k] - pn.positions3d[i * 3 + k]; se += d * d; mn[k] = Math.min(mn[k], pn.positions3d[i * 3 + k]); mxv[k] = Math.max(mxv[k], pn.positions3d[i * 3 + k]); } }
  const diag = Math.hypot(mxv[0] - mn[0], mxv[1] - mn[1], mxv[2] - mn[2]);
  res.alignRms = Math.max(res.alignRms, Math.sqrt(se / n) / diag);
  const m = M.make(pn, sheet).frame.M, det = m[0] * (m[4] * m[8] - m[5] * m[7]) - m[1] * (m[3] * m[8] - m[5] * m[6]) + m[2] * (m[3] * m[7] - m[4] * m[6]);
  res.rotDet = Math.max(res.rotDet, Math.abs(det - 1));
}
console.log(JSON.stringify(res));
