// Turns a photo into a squishy, all on this device: finds the object inside a hand-drawn ring,
// then puffs its outline up into a soft shape with the picture on it.
const Snap = (() => {
  const { min, max, abs, sqrt, exp, log, hypot, round, floor } = Math;
  const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = max(1, round(w)); c.height = max(1, round(h)); return c };
  const cx = c => c.getContext('2d', { willReadFrequently: true });

  // squared distance to the nearest marked cell (Felzenszwalb and Huttenlocher)
  function edt(on, w, h) {
    const f = Float64Array.from(on, v => v ? 0 : 1e9), n = max(w, h), v = new Int32Array(n), z = new Float64Array(n + 1), g = new Float64Array(n);
    const line = (o, s, m) => {
      let k = 0; v[0] = 0; z[0] = -1e18; z[1] = 1e18; for (let i = 0; i < m; i++) g[i] = f[o + i * s];
      for (let q = 1; q < m; q++) { let t; do { const r = v[k]; t = (g[q] + q * q - g[r] - r * r) / (2 * q - 2 * r) } while (t <= z[k] && --k > -1); k++; v[k] = q; z[k] = t; z[k + 1] = 1e18 }
      for (let q = 0, j = 0; q < m; q++) { while (z[j + 1] < q) j++; f[o + q * s] = (q - v[j]) ** 2 + g[v[j]] }
    };
    for (let x = 0; x < w; x++) line(x, w, h); for (let y = 0; y < h; y++) line(y * w, 1, w); return f;
  }
  function blur(a, w, h, r, times = 2) {
    let s = a, d = new Float32Array(a.length);
    for (let t = 0; t < times; t++) for (const [n, m, p, q] of [[w, h, 1, w], [h, w, w, 1]]) {
      for (let j = 0; j < m; j++) for (let i = 0; i < n; i++) { let c = 0, k = 0; for (let e = -r; e <= r; e++) { const u = i + e; if (u >= 0 && u < n) { c += s[j * q + u * p]; k++ } } d[j * q + i * p] = c / k }
      s = d; d = new Float32Array(a.length);
    } return s;
  }
  // joined-up patches of cells where test(i) is true: [size, cells, touches the edge]
  function patches(w, h, test) {
    const seen = new Uint8Array(w * h), out = [];
    for (let s = 0; s < w * h; s++) if (!seen[s] && test(s)) {
      const q = [s]; let edge = false; seen[s] = 1;
      for (let k = 0; k < q.length; k++) { const i = q[k], x = i % w, y = i / w | 0; if (!x || !y || x === w - 1 || y === h - 1) edge = true; for (const [j, ok] of [[i - 1, x > 0], [i + 1, x < w - 1], [i - w, y > 0], [i + w, y < h - 1]]) if (ok && !seen[j] && test(j)) { seen[j] = 1; q.push(j) } }
      out.push({ n: q.length, q, edge });
    } return out.sort((a, b) => b.n - a.n);
  }
  // a handful of typical colours, with how much each varies
  function palette(col, idx, k = 7) {
    const N = min(idx.length, 2500), S = Array.from({ length: N }, (_, i) => idx[floor(i * idx.length / N)] * 3); let c = [];
    if (!N) return c; c.push([...col.subarray(S[0], S[0] + 3)]);
    const d2 = (i, m) => (col[i] - m[0]) ** 2 + (col[i + 1] - m[1]) ** 2 + (col[i + 2] - m[2]) ** 2;
    while (c.length < k) { let b = 0, bi = S[0]; for (let j = 0; j < N; j += 3) { const d = min(...c.map(m => d2(S[j], m))); if (d > b) { b = d; bi = S[j] } } c.push([col[bi], col[bi + 1], col[bi + 2]]) }
    let r; for (let t = 0; t < 7; t++) { r = c.map(() => [0, 0, 0, 0, 0]); for (const i of S) { let b = 1e9, bk = 0; c.forEach((m, k) => { const d = d2(i, m); if (d < b) { b = d; bk = k } }); const a = r[bk]; a[0] += col[i]; a[1] += col[i + 1]; a[2] += col[i + 2]; a[3]++; a[4] += b } c = c.map((m, k) => r[k][3] ? [r[k][0] / r[k][3], r[k][1] / r[k][3], r[k][2] / r[k][3]] : m) }
    return c.map((m, k) => ({ m, v: r[k][4] / max(1, r[k][3]) / 3 + 14, w: r[k][3] / N })).filter(m => m.w > .004);
  }
  const cost = (P, r, g, b) => { let c = 1e9; for (const { m, v, w } of P) { const d = ((r - m[0]) ** 2 + (g - m[1]) ** 2 + (b - m[2]) ** 2) / (2 * v) + 1.5 * log(v) - log(w); if (d < c) c = d } return c };

  // photo: canvas. ring, add, rub: canvases of the same size with the drawn marks. Gives the chance (0 to 1) of each cell being the object.
  function find(photo, ring, add, rub, whole) {
    const k = min(1, 200 / max(photo.width, photo.height)), w = round(photo.width * k), h = round(photo.height * k), N = w * h;
    const read = c => { const s = canvas(w, h), x = cx(s); x.imageSmoothingQuality = 'high'; x.drawImage(c, 0, 0, w, h); return x.getImageData(0, 0, w, h).data };
    const px = read(photo), rg = read(ring), ad = read(add), rb = read(rub), col = new Float32Array(N * 3), inn = new Uint8Array(N); let area = 0;
    for (let i = 0; i < N; i++) { const r = px[i * 4], g = px[i * 4 + 1], b = px[i * 4 + 2]; col[i * 3] = (.3 * r + .59 * g + .11 * b) * .75; col[i * 3 + 1] = (r - g) * .9; col[i * 3 + 2] = (.5 * (r + g) - b) * .7; area += inn[i] = rg[i * 4 + 3] > 127 ? 1 : 0 }
    if (area < N * .015) return null;
    if (whole) return { p: blur(Float32Array.from(inn, (v, i) => v && rb[i * 4 + 3] < 100 ? 1 : 0), w, h, 2, 2), w, h };
    const deep = edt(Uint8Array.from(inn, v => !v), w, h); let D = 1; for (let i = 0; i < N; i++) { deep[i] = sqrt(deep[i]); D = max(D, deep[i]) }
    // how alike neighbours are
    let mean = 0, m = 0; const diff = (i, j) => (col[i * 3] - col[j * 3]) ** 2 + (col[i * 3 + 1] - col[j * 3 + 1]) ** 2 + (col[i * 3 + 2] - col[j * 3 + 2]) ** 2;
    for (let i = 0; i < N - w - 1; i += 3) { mean += diff(i, i + 1) + diff(i, i + w); m += 2 } const beta = 1 / (2 * mean / m + 8), R = new Float32Array(N), B = new Float32Array(N);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const i = y * w + x; if (x < w - 1) R[i] = 1.9 * exp(-beta * diff(i, i + 1)) + .12; if (y < h - 1) B[i] = 1.9 * exp(-beta * diff(i, i + w)) + .12 }
    let p = new Float32Array(N), u = new Float32Array(N); const out = []; for (let i = 0; i < N; i++) if (!inn[i]) out.push(i);
    if (out.length > 60) { // start from what looks least like the surroundings
      const near = edt(inn, w, h), close = out.filter(i => near[i] < (D * .9) ** 2), P = palette(col, close.length > 200 ? close : out, 10), c = new Float32Array(N), s = []; for (let i = 0; i < N; i++) if (inn[i]) { c[i] = cost(P, col[i * 3], col[i * 3 + 1], col[i * 3 + 2]) + 3 * deep[i] / D; s.push(c[i]) }
      s.sort((a, b) => a - b); const hi = s[floor(s.length * .55)], lo = s[floor(s.length * .2)]; for (let i = 0; i < N; i++) p[i] = !inn[i] ? 0 : c[i] > hi ? .95 : c[i] < lo ? .2 : .5;
    } else for (let i = 0; i < N; i++) p[i] = inn[i] ? .9 : 0;
    for (let round = 0; round < 5; round++) {
      const F = [], G = []; for (let i = 0; i < N; i++) { if (ad[i * 4 + 3] > 99 || p[i] > .7) F.push(i); if (!inn[i] || p[i] < .3) G.push(i) }
      if (F.length < 20 || G.length < 20) break; const pf = palette(col, F), pb = palette(col, G);
      for (let i = 0; i < N; i++) u[i] = !inn[i] ? -20 : max(-3.2, min(3.2, .55 * (cost(pb, ...col.subarray(i * 3, i * 3 + 3)) - cost(pf, ...col.subarray(i * 3, i * 3 + 3))))) + 1.1 * min(1, deep[i] / (D * .55)) - .6;
      for (let i = 0; i < N; i++) { if (ad[i * 4 + 3] > 99) u[i] = 25; if (rb[i * 4 + 3] > 99) u[i] = -25 }
      for (let t = 0; t < 34; t++) for (let odd = 0; odd < 2; odd++) for (let y = 0; y < h; y++) for (let x = (y + odd) & 1; x < w; x += 2) {
        const i = y * w + x; let s = u[i]; if (x) s += R[i - 1] * (2 * p[i - 1] - 1); if (x < w - 1) s += R[i] * (2 * p[i + 1] - 1); if (y) s += B[i - w] * (2 * p[i - w] - 1); if (y < h - 1) s += B[i] * (2 * p[i + w] - 1); p[i] = 1 / (1 + exp(-1.6 * s)) }
    }
    // one piece, without holes (unless they were rubbed out)
    const on = i => p[i] > .5, big = patches(w, h, on); if (big.length) for (const b of big.slice(1)) if (!b.q.some(i => ad[i * 4 + 3] > 99)) for (const i of b.q) p[i] = 0;
    for (const b of patches(w, h, i => !on(i))) if (!b.edge && !b.q.some(i => rb[i * 4 + 3] > 99)) for (const i of b.q) p[i] = 1;
    let got = 0; for (let i = 0; i < N; i++) got += p[i] > .5; const marked = ad.some((v, i) => i % 4 === 3 && v > 99) || rb.some((v, i) => i % 4 === 3 && v > 99);
    if (got < area * .12 && !marked) for (let i = 0; i < N; i++) p[i] = inn[i]; // couldn't tell it apart: trust the ring
    return { p: blur(p, w, h, 2, 2), w, h };
  }
  // a picture that is already cut out (see-through background)
  function clear(photo) {
    const k = min(1, 200 / max(photo.width, photo.height)), s = canvas(photo.width * k, photo.height * k), x = cx(s); x.drawImage(photo, 0, 0, s.width, s.height); const d = x.getImageData(0, 0, s.width, s.height).data, p = new Float32Array(s.width * s.height); let n = 0;
    for (let i = 0; i < p.length; i++) { p[i] = d[i * 4 + 3] / 255; n += p[i] < .1 } return n > p.length * .06 && n < p.length * .97 ? { p: blur(p, s.width, s.height, 1, 1), w: s.width, h: s.height } : null;
  }
  // the mask as a picture: solid where the object is
  function mask({ p, w, h }, W, H, lo = .4, hi = .62) {
    const s = canvas(w, h), x = cx(s), d = x.createImageData(w, h); for (let i = 0; i < p.length; i++) { const v = p[i]; d.data[i * 4 + 3] = 255 * v } x.putImageData(d, 0, 0);
    const o = canvas(W, H), y = cx(o); y.imageSmoothingQuality = 'high'; y.drawImage(s, 0, 0, W, H); const e = y.getImageData(0, 0, W, H); for (let i = 3; i < e.data.length; i += 4) { const t = max(0, min(1, (e.data[i] / 255 - lo) / (hi - lo))); e.data[i] = 255 * t * t * (3 - 2 * t) } y.putImageData(e, 0, 0); return o;
  }

  // everything a squishy needs from the photo, small enough to keep
  function make(photo, cut) {
    const { p, w, h } = cut; let x0 = w, x1 = 0, y0 = h, y1 = 0, sx = 0, n = 0; for (let i = 0; i < p.length; i++) if (p[i] > .5) { const x = i % w, y = i / w | 0; x0 = min(x0, x); x1 = max(x1, x); y0 = min(y0, y); y1 = max(y1, y); sx += x; n++ }
    if (n < 60) return null; const bw = x1 - x0 + 1, bh = y1 - y0 + 1, unit = min(2.25 / bw, 2.15 / bh), M = 104, cell = max(bw, bh) / M, pad = 12, gw = floor(bw / cell) + 2 * pad + 1, gh = floor(bh / cell) + 2 * pad + 1;
    // distance to the outline on a grid, positive inside
    const on = new Uint8Array(gw * gh), at = (x, y) => { x = max(0, min(w - 1.001, x)); y = max(0, min(h - 1.001, y)); const i = floor(x), j = floor(y), a = x - i, b = y - j, k = j * w + i; return (p[k] * (1 - a) + p[k + 1] * a) * (1 - b) + ((p[k + w] ?? 0) * (1 - a) + (p[k + w + 1] ?? 0) * a) * b };
    for (let j = 0; j < gh; j++) for (let i = 0; i < gw; i++) { const x = x0 + (i - pad) * cell, y = y0 + (j - pad) * cell; on[j * gw + i] = x < 0 || y < 0 || x > w - 1 || y > h - 1 ? 0 : at(x, y) > .5 ? 1 : 0 }
    const a = edt(on, gw, gh), b = edt(on.map(v => !v), gw, gh), size = cell * unit; let f = Float32Array.from(a, (v, i) => (sqrt(b[i]) - sqrt(v)) * size); f = blur(f, gw, gh, 2, 2);
    let deep = 0, di = 0; f.forEach((v, i) => { if (v > deep) { deep = v; di = i } });
    const mx = (sx / n - x0) / cell + pad, X = i => (i - mx) * size, low = floor(f.findLastIndex(v => v > 0) / gw), top = -1 + (low - pad) * size, Y = j => top - (j - pad) * size;
    // the picture, with its edge colours spread outwards so no background shows round the sides
    const k = photo.width / w, m = 4, cw = (bw + 2 * m) * k, ch = (bh + 2 * m) * k, s = min(1, 560 / max(cw, ch)), T = canvas(cw * s, ch * s), t = cx(T), whole = canvas(photo.width, photo.height), q = cx(whole);
    q.drawImage(photo, 0, 0); q.globalCompositeOperation = 'destination-in'; q.drawImage(mask(cut, photo.width, photo.height, .55, .85), 0, 0);
    t.imageSmoothingQuality = 'high'; t.drawImage(whole, (x0 - m) * k, (y0 - m) * k, cw, ch, 0, 0, T.width, T.height);
    let tiny = T; t.globalCompositeOperation = 'destination-over'; for (let z = 2; z < 700; z *= 2) { const c = canvas(T.width / z, T.height / z), y = cx(c); y.imageSmoothingQuality = 'high'; y.drawImage(tiny, 0, 0, c.width, c.height); tiny = c; t.drawImage(c, 0, 0, T.width, T.height); t.drawImage(c, 0, 0, T.width, T.height) }
    const c1 = cx(tiny).getImageData(0, 0, 1, 1).data, av = '#' + [0, 1, 2].map(i => c1[i].toString(16).padStart(2, '0')).join(''); t.fillStyle = av; t.fillRect(0, 0, T.width, T.height);
    const left = X((-m) / cell + pad), up = Y((-m) / cell + pad);
    return { img: T.toDataURL('image/jpeg', .88), f, gw, gh, size, x: X(0), y: Y(0), deep, face: [Y(floor(di / gw)), max(.45, min(1, deep / .95))], c: av, box: [left, up - (bh + 2 * m) * unit, 1 / ((bw + 2 * m) * unit), 1 / ((bh + 2 * m) * unit)] };
  }
  // the puffed-up shape as a distance function
  function shape(r) {
    const { f, gw, gh, size } = r, R = max(.2, min(.62, r.deep * .96)), flat = .86, g = (i, j) => f[max(0, min(gh - 1, j)) * gw + max(0, min(gw - 1, i))];
    return (x, y, z) => {
      const u = (x - r.x) / size, v = (r.y - y) / size, U = max(0, min(gw - 1, u)), W = max(0, min(gh - 1, v)), i = round(U), j = round(W), a = U - i, b = W - j; // smooth (quadratic) blend of 3 by 3 cells
      const wx = [.5 * (.5 - a) ** 2, .75 - a * a, .5 * (.5 + a) ** 2], wy = [.5 * (.5 - b) ** 2, .75 - b * b, .5 * (.5 + b) ** 2]; let d = 0; for (let m = 0; m < 3; m++) d += wy[m] * (wx[0] * g(i - 1, j + m - 1) + wx[1] * g(i, j + m - 1) + wx[2] * g(i + 1, j + m - 1));
      d -= hypot(u - U, v - W) * size; const e = R - d, s = .5 * (e + sqrt(e * e + .0016)); return (hypot(s, z / flat) - R) * flat;
    };
  }

  // kept in this browser only
  const db = () => new Promise((ok, no) => { const q = indexedDB.open('squishy-photos', 1); q.onupgradeneeded = () => q.result.createObjectStore('p', { keyPath: 'id' }); q.onsuccess = () => ok(q.result); q.onerror = () => no(q.error) });
  const run = async (mode, fn) => { const d = await db(); try { return await new Promise((ok, no) => { const t = d.transaction('p', mode), q = fn(t.objectStore('p')); t.oncomplete = () => ok(q.result); t.onerror = t.onabort = () => no(t.error) }) } finally { d.close() } };
  return { canvas, find, clear, mask, make, shape, all: () => run('readonly', s => s.getAll()), keep: r => run('readwrite', s => s.put(r)), forget: id => run('readwrite', s => s.delete(id)) };
})();
