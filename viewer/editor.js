/* Flatee viewer editor: pure functions (no DOM) so they can be tested with node. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.FlateeEditor = factory();
})(typeof self !== "undefined" ? self : this, function () {
  function pointInPolygon(x, y, poly) {
    let c = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const xi = poly[i][0], yi = poly[i][1], xj = poly[j][0], yj = poly[j][1];
      if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c;
    }
    return c;
  }

  function hitPanel(panels, x, y) {
    for (const p of panels) {
      const poly = p.cut && p.cut.length ? p.cut : p.outline;
      if (poly && poly.length && pointInPolygon(x, y, poly)) return p.id;
    }
    return -1;
  }

  function toPoint3D(panel, x, y) {
    const uv = panel.uv, P = panel.positions3d, F = panel.faces;
    for (let f = 0; f < F.length; f += 3) {
      const a = F[f], b = F[f + 1], c = F[f + 2];
      const ax = uv[a * 2], ay = uv[a * 2 + 1];
      const v0x = uv[b * 2] - ax, v0y = uv[b * 2 + 1] - ay, v1x = uv[c * 2] - ax, v1y = uv[c * 2 + 1] - ay;
      const den = v0x * v1y - v1x * v0y;
      if (Math.abs(den) < 1e-12) continue;
      const u = ((x - ax) * v1y - v1x * (y - ay)) / den, v = (v0x * (y - ay) - (x - ax) * v0y) / den, w = 1 - u - v;
      if (u >= -1e-6 && v >= -1e-6 && w >= -1e-6) {
        return [0, 1, 2].map((k) => w * P[a * 3 + k] + u * P[b * 3 + k] + v * P[c * 3 + k]);
      }
    }
    return null;
  }

  /* A straight line drawn on a flat piece becomes two points on the 3D surface: where the line enters and leaves the
     piece. The CLI re-flattens the piece and splits it by exactly that line, so tubes and darts work too. */
  function lineTo3D(panel, p0, p1) {
    const poly = panel.outline;
    if (!poly || poly.length < 3) return null;
    const N = 400, inside = [];
    for (let i = 0; i <= N; i++) {
      const t = i / N, x = p0[0] + (p1[0] - p0[0]) * t, y = p0[1] + (p1[1] - p0[1]) * t;
      if (pointInPolygon(x, y, poly)) inside.push([x, y]);
    }
    if (inside.length < 2) return null;
    let A = null, B = null;
    for (let i = 0; i < inside.length && !A; i++) A = toPoint3D(panel, inside[i][0], inside[i][1]);
    for (let i = inside.length - 1; i >= 0 && !B; i--) B = toPoint3D(panel, inside[i][0], inside[i][1]);
    if (!A || !B) return null;
    const d = Math.hypot(A[0] - B[0], A[1] - B[1], A[2] - B[2]);
    return d < 1e-6 ? null : [A, B];
  }

  function opMerge(ids) {
    return { op: "merge", panels: ids.slice().sort((a, b) => a - b) };
  }

  function opSplit(panelId, line3d) {
    return { op: "split", panel: panelId, line3d: line3d.map((p) => p.map((v) => +v.toFixed(3))) };
  }

  function planJSON(ops) {
    return JSON.stringify({ ops: ops.map((o) => ({ op: o.op, panel: o.panel, panels: o.panels, line3d: o.line3d })).map(clean) }, null, 1);
  }
  function clean(o) {
    Object.keys(o).forEach((k) => o[k] === undefined && delete o[k]);
    return o;
  }

  function stretchColor(v, lo, hi) {
    const t = Math.min(1, Math.max(0, (v - lo) / (hi - lo)));
    const stops = [[38, 70, 166], [43, 163, 168], [240, 215, 70], [214, 48, 49]];
    const x = t * 3, i = Math.min(2, Math.floor(x)), f = x - i;
    return stops[i].map((c, k) => (c * (1 - f) + stops[i + 1][k] * f) / 255);
  }

  return { pointInPolygon, hitPanel, toPoint3D, lineTo3D, opMerge, opSplit, planJSON, stretchColor };
});
