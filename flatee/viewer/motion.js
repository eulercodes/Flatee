/* Flatee viewer: assembly motion (pure functions, no DOM, testable with node).
   Stage 1 (t 0 to 0.5): every piece moves as a rigid flat piece from its place on the sheet to the pose that best matches its
   3D patch (rotation by slerp, centre by lerp, scale from the sheet scale to 1). Stage 2 (t 0.5 to 1): it bends into the 3D shape. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.FlateeMotion = factory();
})(typeof self !== "undefined" ? self : this, function () {
  const ease = (x) => x * x * (3 - 2 * x);
  const lerp = (a, b, t) => a + (b - a) * t;
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const norm = (a) => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

  /* Best rigid frame for the flat piece: 3D position ~ c + f1*q.x + f2*q.y (polar decomposition of the 3x2 cross-covariance). */
  function fitFrame(panel) {
    const uv = panel.uv, P = panel.positions3d, n = uv.length / 2;
    let mx = 0, my = 0, c = [0, 0, 0];
    for (let i = 0; i < n; i++) { mx += uv[i * 2]; my += uv[i * 2 + 1]; for (let k = 0; k < 3; k++) c[k] += P[i * 3 + k]; }
    mx /= n; my /= n; c = c.map((v) => v / n);
    const q = new Float64Array(n * 2), H = [[0, 0], [0, 0], [0, 0]];
    for (let i = 0; i < n; i++) {
      const qx = uv[i * 2] - mx, qy = uv[i * 2 + 1] - my;
      q[i * 2] = qx; q[i * 2 + 1] = qy;
      for (let a = 0; a < 3; a++) { const pa = P[i * 3 + a] - c[a]; H[a][0] += pa * qx; H[a][1] += pa * qy; }
    }
    const A00 = H[0][0] ** 2 + H[1][0] ** 2 + H[2][0] ** 2, A11 = H[0][1] ** 2 + H[1][1] ** 2 + H[2][1] ** 2;
    const A01 = H[0][0] * H[0][1] + H[1][0] * H[1][1] + H[2][0] * H[2][1];
    const tr = (A00 + A11) / 2, dd = Math.sqrt(((A00 - A11) / 2) ** 2 + A01 ** 2);
    const l1 = tr + dd, l2 = Math.max(tr - dd, 0);
    let v1 = Math.abs(A01) > 1e-12 ? [A01, l1 - A00] : (A00 >= A11 ? [1, 0] : [0, 1]);
    const vl = Math.hypot(v1[0], v1[1]) || 1; v1 = [v1[0] / vl, v1[1] / vl];
    const v2 = [-v1[1], v1[0]];
    const col = (v) => [0, 1, 2].map((a) => H[a][0] * v[0] + H[a][1] * v[1]);       // H v
    let u1 = col(v1), u2 = col(v2);
    const s1 = Math.hypot(...u1), s2 = Math.hypot(...u2);
    u1 = s1 > 1e-12 ? u1.map((x) => x / s1) : [1, 0, 0];
    u2 = s2 > 1e-9 * Math.max(s1, 1e-12) ? u2.map((x) => x / s2) : norm(cross(cross(u1, Math.abs(u1[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0]), u1));
    // R2 = U V^T: columns f1, f2 are the images of the q-axes
    const f1 = [0, 1, 2].map((a) => u1[a] * v1[0] + u2[a] * v2[0]);
    const f2 = [0, 1, 2].map((a) => u1[a] * v1[1] + u2[a] * v2[1]);
    const f3 = norm(cross(f1, f2));
    const M = [f1[0], f2[0], f3[0], f1[1], f2[1], f3[1], f1[2], f2[2], f3[2]];          // row-major, columns f1 f2 f3
    return { c, M, q, m: [mx, my], n, l1, l2 };
  }

  function matToQuat(m) {
    const t = m[0] + m[4] + m[8];
    let w, x, y, z;
    if (t > 0) { const s = Math.sqrt(t + 1) * 2; w = s / 4; x = (m[7] - m[5]) / s; y = (m[2] - m[6]) / s; z = (m[3] - m[1]) / s; }
    else if (m[0] > m[4] && m[0] > m[8]) { const s = Math.sqrt(1 + m[0] - m[4] - m[8]) * 2; w = (m[7] - m[5]) / s; x = s / 4; y = (m[1] + m[3]) / s; z = (m[2] + m[6]) / s; }
    else if (m[4] > m[8]) { const s = Math.sqrt(1 + m[4] - m[0] - m[8]) * 2; w = (m[2] - m[6]) / s; x = (m[1] + m[3]) / s; y = s / 4; z = (m[5] + m[7]) / s; }
    else { const s = Math.sqrt(1 + m[8] - m[0] - m[4]) * 2; w = (m[3] - m[1]) / s; x = (m[2] + m[6]) / s; y = (m[5] + m[7]) / s; z = s / 4; }
    const l = Math.hypot(w, x, y, z); return [w / l, x / l, y / l, z / l];
  }
  function quatToMat(q) {
    const [w, x, y, z] = q;
    return [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
            2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
            2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)];
  }
  function slerp(a, b, t) {
    let d = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3];
    if (d < 0) { b = b.map((v) => -v); d = -d; }
    if (d > 0.9995) { const r = a.map((v, i) => lerp(v, b[i], t)); const l = Math.hypot(...r); return r.map((v) => v / l); }
    const th = Math.acos(d), s = Math.sin(th), wa = Math.sin((1 - t) * th) / s, wb = Math.sin(t * th) / s;
    return a.map((v, i) => wa * v + wb * b[i]);
  }

  /* sheet = {W, H, scale, center:[cx,cy,cz], gap, yup}: the same placement the viewer uses for the flat sheet. */
  function make(panel, sheet) {
    const f = fitFrame(panel), n = f.n;
    const Rflat = sheet.yup ? [1, 0, 0, 0, -1, 0, 0, 0, -1] : [1, 0, 0, 0, 0, 1, 0, -1, 0];
    const [cx, cy, cz] = sheet.center, u = (f.m[0] - sheet.W / 2) * sheet.scale, v = (sheet.H / 2 - f.m[1]) * sheet.scale;
    const Cflat = sheet.yup ? [cx + u, cy + v, cz - sheet.gap] : [cx + u, cy - sheet.gap, cz + v];
    const qFlat = matToQuat(Rflat), qAl = matToQuat(f.M), P = panel.positions3d;
    const apply = (m, s, C, i, out) => {
      const x = f.q[i * 2] * s, y = f.q[i * 2 + 1] * s;
      out[i * 3] = C[0] + m[0] * x + m[1] * y; out[i * 3 + 1] = C[1] + m[3] * x + m[4] * y; out[i * 3 + 2] = C[2] + m[6] * x + m[7] * y;
    };
    return {
      n, frame: f,
      /* writes the positions of all vertices at assembly time t (0 = flat sheet, 1 = assembled) into out */
      positions(t, out) {
        const e1 = ease(Math.min(1, Math.max(0, t / 0.5)));
        const C = [0, 1, 2].map((k) => lerp(Cflat[k], f.c[k], e1));
        const m = quatToMat(slerp(qFlat, qAl, e1)), s = lerp(sheet.scale, 1, e1);
        for (let i = 0; i < n; i++) apply(m, s, C, i, out);
        if (t > 0.5) {
          const e2 = ease(Math.min(1, (t - 0.5) / 0.5));
          for (let i = 0; i < n * 3; i++) out[i] = lerp(out[i], P[i], e2);
        }
        return out;
      },
    };
  }
  return { fitFrame, make, matToQuat, quatToMat, slerp, ease };
});
