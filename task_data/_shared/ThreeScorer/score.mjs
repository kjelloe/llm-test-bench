// Renders a createModel() Three.js module headless (Chromium, SwiftShader WebGL) and scores it against a reference.
//
//   node score.mjs --model src/createModel.ts --dump ref-views.json            reference views from a known-good build
//   node score.mjs --svg ref.svg --drop 0,1 --dump ref-views.json              reference front view from an SVG drawing
//   node score.mjs --svg traced.svg --drop-ids background,ground-shadow --dump ref-views.json   by layer id instead
//   node score.mjs --model src/createModel.ts --ref ref-views.json --out score.json [--png-dir renders]
//   node score.mjs --glb model.glb --ref ref-views.json --out score.json   a glTF binary (the Blender tasks) instead of a module
//   --rotate-y DEG turns the model about Y before rendering (i2t-trellis.py tries 0/90/180/270: TRELLIS has no fixed facing)
//
// The model module exports createModel(): THREE.Object3D, +Y up, front facing +Z. Each view is an orthographic render in
// flat colours (MeshBasicMaterial, no lights or tone mapping), cropped to the silhouette and scaled to fit G x G with its
// aspect kept, so the score ignores size and position but not proportions. node_modules: I2T_NODE_MODULES, else
// BENCH_SHARED_DIR/ThreeScorer/node_modules, else the folder beside this file.
import { createRequire } from 'node:module';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const NM = process.env.I2T_NODE_MODULES
  || (process.env.BENCH_SHARED_DIR && path.join(process.env.BENCH_SHARED_DIR, 'ThreeScorer', 'node_modules'))
  || path.join(HERE, 'node_modules');
const require = createRequire(path.join(NM, 'x.js'));
const G = 128;
const N = 512;

function args() {
  const a = {}; const v = process.argv.slice(2);
  for (let i = 0; i < v.length; i += 2) a[v[i].replace(/^--/, '')] = v[i + 1];
  return a;
}

async function bundle(modelPath) {
  const esbuild = require('esbuild');
  const entry = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'i2t-')), 'entry.js');
  // modelPath null: a glTF binary passed in window.__GLB (base64) and parsed by three's GLTFLoader
  fs.writeFileSync(entry, modelPath
    ? `import * as THREE from 'three';\nimport { createModel } from ${JSON.stringify(path.resolve(modelPath))};\n` +
      `window.__THREE = THREE; window.__createModel = createModel;\n`
    : `import * as THREE from 'three';\nimport { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';\n` +
      `window.__THREE = THREE; window.__createModel = async () => {\n` +
      `  const bin = Uint8Array.from(atob(window.__GLB), (c) => c.charCodeAt(0));\n` +
      `  return (await new GLTFLoader().parseAsync(bin.buffer, '')).scene; };\n`);
  try {
    const r = await esbuild.build({ entryPoints: [entry], bundle: true, format: 'iife', write: false, platform: 'browser',
      nodePaths: [NM], logLevel: 'silent', target: 'es2022' });
    return { code: r.outputFiles[0].text };
  } catch (e) {
    return { error: (e.errors || []).map((x) => `${x.location ? x.location.file.split('/').pop() + ':' + x.location.line + ': ' : ''}${x.text}`).join('\n') || String(e) };
  }
}

// Runs in the page. Returns per-view normalised masks and colours, plus model statistics.
async function pageScore({ G, N, views, png, rotateY }) {
  const THREE = window.__THREE;
  const out = { views: {}, stats: {}, png: {} };
  let root;
  try { root = await window.__createModel(); } catch (e) { return { error: 'createModel() threw: ' + (e && e.stack || e) }; }
  if (!root || !root.isObject3D) return { error: 'createModel() did not return a THREE.Object3D' };
  if (rotateY) { const g = new THREE.Group(); g.add(root); g.rotation.y = rotateY * Math.PI / 180; root = g; }   // --rotate-y: a generator with no fixed facing
  root.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(root);
  let tris = 0; let meshes = 0;
  root.traverse((o) => {
    if (!o.isMesh) return; meshes++;
    const g = o.geometry; if (!g) return;
    const n = g.index ? g.index.count : (g.attributes.position ? g.attributes.position.count : 0);
    tris += Math.floor(n / 3) * (o.isInstancedMesh ? o.count : 1);
  });
  const size = box.getSize(new THREE.Vector3());
  out.stats = { meshes, triangles: tris, size: box.isEmpty() ? null : [size.x, size.y, size.z] };
  if (box.isEmpty() || meshes === 0) return { ...out, error: 'the model is empty (no meshes or no extent)' };

  const flat = root.clone(true);
  flat.traverse((o) => {
    if (!o.isMesh) return;
    const conv = (m) => new THREE.MeshBasicMaterial({ color: m.color ? m.color.clone() : new THREE.Color(1, 1, 1),
      map: m.map || null, vertexColors: !!m.vertexColors, side: m.side ?? THREE.FrontSide, alphaTest: m.alphaTest || 0,
      visible: m.visible !== false });
    o.material = Array.isArray(o.material) ? o.material.map(conv) : conv(o.material);
  });
  const renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(1); renderer.setSize(N, N); renderer.setClearColor(0x000000, 0);
  renderer.outputColorSpace = THREE.SRGBColorSpace; renderer.toneMapping = THREE.NoToneMapping;
  const flatScene = new THREE.Scene(); flatScene.add(flat);
  const litScene = new THREE.Scene(); litScene.add(root);
  litScene.add(new THREE.HemisphereLight(0xdfe8f0, 0x8a8478, 1.6));
  const key = new THREE.DirectionalLight(0xffffff, 2.2); key.position.set(3, 6, 5); litScene.add(key);
  const c2 = document.createElement('canvas'); c2.width = N; c2.height = N;
  const ctx = c2.getContext('2d', { willReadFrequently: true });
  const centre = box.getCenter(new THREE.Vector3());
  const radius = size.length() / 2 || 1;
  const DIRS = { front: [[0, 0, 1], [0, 1, 0]], side: [[1, 0, 0], [0, 1, 0]], top: [[0, 1, 0], [0, 0, -1]] };
  const corners = [];
  for (const x of [box.min.x, box.max.x]) for (const y of [box.min.y, box.max.y]) for (const z of [box.min.z, box.max.z]) corners.push(new THREE.Vector3(x, y, z));
  for (const v of views) {
    const [d, u] = DIRS[v];
    const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.001, radius * 8);
    cam.up.set(...u); cam.position.copy(centre).add(new THREE.Vector3(...d).multiplyScalar(radius * 3)); cam.lookAt(centre);
    cam.updateMatrixWorld(true);
    const inv = cam.matrixWorldInverse; let half = 0;
    for (const c of corners) { const p = c.clone().applyMatrix4(inv); half = Math.max(half, Math.abs(p.x), Math.abs(p.y)); }
    half *= 1.05; cam.left = -half; cam.right = half; cam.top = half; cam.bottom = -half; cam.updateProjectionMatrix();
    renderer.toneMapping = THREE.NoToneMapping;
    renderer.render(flatScene, cam);
    ctx.clearRect(0, 0, N, N); ctx.drawImage(renderer.domElement, 0, 0);
    out.views[v] = window.__normalise(ctx.getImageData(0, 0, N, N).data, N, G);
    if (png) {
      renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.setClearColor(0xffffff, 1);
      renderer.render(litScene, cam); out.png[v] = renderer.domElement.toDataURL('image/png');
      renderer.setClearColor(0x000000, 0);
    }
  }
  return out;
}


function normalise(px, N, G) {
  // Frame on the 1st-99th percentile of silhouette pixels per axis, so a thin protrusion (an antenna, a propeller tip)
  // does not rescale the whole view; then fit G x G with the aspect kept.
  const xs = new Uint32Array(N), ys = new Uint32Array(N); let n = 0;
  for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) if (px[(y * N + x) * 4 + 3] > 127) { xs[x]++; ys[y]++; n++; }
  const mask = new Uint8Array(G * G); const rgb = new Uint8Array(G * G * 3);
  if (!n) return { mask: '', rgb: '', area: 0, aspect: 0 };
  const pct = (h, q) => { let acc = 0; for (let i = 0; i < N; i++) { acc += h[i]; if (acc > q * n) return i; } return N - 1; };
  const x0 = pct(xs, 0.01), x1 = pct(xs, 0.99), y0 = pct(ys, 0.01), y1 = pct(ys, 0.99);
  const w = x1 - x0 + 1, h = y1 - y0 + 1, s = G / Math.max(w, h), ox = (G - w * s) / 2, oy = (G - h * s) / 2;
  let area = 0;
  for (let y = 0; y < G; y++) for (let x = 0; x < G; x++) {
    const sx = Math.floor(x0 + (x + 0.5 - ox) / s), sy = Math.floor(y0 + (y + 0.5 - oy) / s);
    if (sx < 0 || sx >= N || sy < 0 || sy >= N) continue;
    const i = (sy * N + sx) * 4;
    if (px[i + 3] > 127) { mask[y * G + x] = 1; area++; rgb.set([px[i], px[i + 1], px[i + 2]], (y * G + x) * 3); }
  }
  const b64 = (a) => { let s = ''; for (let i = 0; i < a.length; i++) s += String.fromCharCode(a[i]); return btoa(s); };
  return { mask: b64(mask), rgb: b64(rgb), area, aspect: w / h };
}

function pageSvg({ G, N, svg }) {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => {
      const c = document.createElement('canvas'); c.width = N; c.height = N;
      const ctx = c.getContext('2d', { willReadFrequently: true });
      const s = Math.min(N / img.width, N / img.height);
      ctx.drawImage(img, 0, 0, img.width * s, img.height * s);
      resolve({ views: { front: window.__normalise(ctx.getImageData(0, 0, N, N).data, N, G) } });
    };
    img.onerror = () => resolve({ error: 'the SVG did not load' });
    img.src = 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(svg)));
  });
}

async function withPage(fn) {
  const { chromium } = require('playwright-core');
  const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  try {
    const page = await browser.newPage();
    const logs = [];
    page.on('pageerror', (e) => logs.push(String(e)));
    page.on('console', (m) => { if (m.type() === 'error') logs.push(m.text()); });
    await page.setContent('<!doctype html><html><body></body></html>');
    await page.addScriptTag({ content: `window.__normalise = ${normalise.toString()};` });
    const r = await fn(page);
    if (logs.length) r.page_errors = logs.slice(0, 10);
    return r;
  } finally { await browser.close(); }
}

// --- colour difference (CIEDE2000) ---
function lab([r, g, b]) {
  const lin = (c) => { c /= 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
  const [R, Gg, B] = [lin(r), lin(g), lin(b)];
  const f = (t) => (t > 216 / 24389 ? Math.cbrt(t) : (24389 / 27 * t + 16) / 116);
  const X = (0.4124 * R + 0.3576 * Gg + 0.1805 * B) / 0.95047, Y = 0.2126 * R + 0.7152 * Gg + 0.0722 * B, Z = (0.0193 * R + 0.1192 * Gg + 0.9505 * B) / 1.08883;
  return [116 * f(Y) - 16, 500 * (f(X) - f(Y)), 200 * (f(Y) - f(Z))];
}
export function deltaE2000(c1, c2) {
  const [L1, a1, b1] = lab(c1), [L2, a2, b2] = lab(c2);
  const rad = Math.PI / 180, C1 = Math.hypot(a1, b1), C2 = Math.hypot(a2, b2), Cm = (C1 + C2) / 2;
  const Gf = 0.5 * (1 - Math.sqrt(Cm ** 7 / (Cm ** 7 + 25 ** 7)));
  const ap1 = a1 * (1 + Gf), ap2 = a2 * (1 + Gf), Cp1 = Math.hypot(ap1, b1), Cp2 = Math.hypot(ap2, b2);
  const hp = (b, a) => { if (a === 0 && b === 0) return 0; const h = Math.atan2(b, a) / rad; return h < 0 ? h + 360 : h; };
  const h1 = hp(b1, ap1), h2 = hp(b2, ap2);
  const dL = L2 - L1, dC = Cp2 - Cp1;
  let dh = 0; if (Cp1 * Cp2 !== 0) { dh = h2 - h1; if (dh > 180) dh -= 360; else if (dh < -180) dh += 360; }
  const dH = 2 * Math.sqrt(Cp1 * Cp2) * Math.sin(dh * rad / 2);
  const Lm = (L1 + L2) / 2, Cpm = (Cp1 + Cp2) / 2;
  let hm = h1 + h2; if (Cp1 * Cp2 !== 0) { hm = Math.abs(h1 - h2) > 180 ? (h1 + h2 + (h1 + h2 < 360 ? 360 : -360)) / 2 : (h1 + h2) / 2; }
  const T = 1 - 0.17 * Math.cos((hm - 30) * rad) + 0.24 * Math.cos(2 * hm * rad) + 0.32 * Math.cos((3 * hm + 6) * rad) - 0.2 * Math.cos((4 * hm - 63) * rad);
  const SL = 1 + 0.015 * (Lm - 50) ** 2 / Math.sqrt(20 + (Lm - 50) ** 2), SC = 1 + 0.045 * Cpm, SH = 1 + 0.015 * Cpm * T;
  const RT = -2 * Math.sqrt(Cpm ** 7 / (Cpm ** 7 + 25 ** 7)) * Math.sin(60 * Math.exp(-(((hm - 275) / 25) ** 2)) * rad);
  return Math.sqrt((dL / SL) ** 2 + (dC / SC) ** 2 + (dH / SH) ** 2 + RT * (dC / SC) * (dH / SH));
}

// Soft overlap on B x B blocks: per block, the share of covered pixels on each side; IoU = sum(min) / sum(max). Colour: the
// mean colour of each block on each side, CIEDE2000 between them, weighted by the reference's coverage, so a part the model
// leaves out scores 0 there. Both tolerate an offset of a few pixels, which thin parts would otherwise turn into zero overlap.
const B = 4;
function compare(cand, ref) {
  const dec = (s) => Uint8Array.from(Buffer.from(s, 'base64'));
  const cm = dec(cand.mask), rm = dec(ref.mask), cc = dec(cand.rgb), rc = dec(ref.rgb);
  if (!cm.length || !rm.length) return { iou: 0, colour: 0 };
  let mins = 0, maxs = 0, csum = 0, rsum = 0;
  for (let by = 0; by < G; by += B) for (let bx = 0; bx < G; bx += B) {
    let a = 0, b = 0; const ca = [0, 0, 0], cb = [0, 0, 0];
    for (let y = by; y < by + B; y++) for (let x = bx; x < bx + B; x++) {
      const i = y * G + x;
      if (cm[i]) { a++; for (let k = 0; k < 3; k++) ca[k] += cc[i * 3 + k]; }
      if (rm[i]) { b++; for (let k = 0; k < 3; k++) cb[k] += rc[i * 3 + k]; }
    }
    mins += Math.min(a, b); maxs += Math.max(a, b); rsum += b;
    if (a && b) csum += Math.min(a, b) * Math.max(0, 1 - deltaE2000(ca.map((v) => v / a), cb.map((v) => v / b)) / 30);
  }
  return { iou: maxs ? mins / maxs : 0, colour: rsum ? csum / rsum : 0 };
}

async function main() {
  const a = args();
  let data;
  if (a.svg) {
    let svg = fs.readFileSync(a.svg, 'utf8');
    const drop = new Set((a.drop || '').split(',').filter(Boolean).map(Number));
    for (const id of (a['drop-ids'] || '').split(',').filter(Boolean)) {   // drop <g id=".."> groups (Unlimited-SVG names its layers)
      svg = svg.replace(new RegExp(`<g\\b[^>]*\\bid="${id}"[^>]*>[\\s\\S]*?</g>`), '');
    }
    if (drop.size) {   // drop top-level elements by index (the background rect, a ground shadow): not part of the object
      let k = 0;
      svg = svg.replace(/<(rect|ellipse|path|g|circle|line|polygon)\b[^>]*?(\/>|>[\s\S]*?<\/\1>)/g, (m) => (drop.has(k++) ? '' : m));
    }
    data = await withPage(async (page) => {
      return page.evaluate(pageSvg, { G, N, svg });
    });
  } else {
    const b = a.glb && !fs.existsSync(a.glb) ? { error: `no glTF file ${a.glb} (the Blender script did not export one)` } : await bundle(a.glb ? null : a.model);
    if (b.error) data = { error: 'build failed: ' + b.error, build: false };
    else {
      data = await withPage(async (page) => {
        await page.addScriptTag({ content: b.code }).catch((e) => ({ error: String(e) }));
        if (a.glb) await page.evaluate((g) => { window.__GLB = g; }, fs.readFileSync(a.glb).toString('base64'));
        const views = (a.views || 'front,side,top').split(',');
        return page.evaluate(pageScore, { G, N, views, png: !!a['png-dir'], rotateY: Number(a['rotate-y'] || 0) });
      });
      data.build = true;
    }
  }
  if (a['png-dir'] && data.png) {
    fs.mkdirSync(a['png-dir'], { recursive: true });
    for (const [v, url] of Object.entries(data.png)) fs.writeFileSync(path.join(a['png-dir'], `${v}.png`), Buffer.from(url.split(',')[1], 'base64'));
  }
  delete data.png;
  if (a.dump) { fs.writeFileSync(a.dump, JSON.stringify(data)); console.log(JSON.stringify({ dumped: a.dump, error: data.error || null })); return; }
  const ref = JSON.parse(fs.readFileSync(a.ref, 'utf8'));
  const res = { build: !!data.build, error: data.error || null, page_errors: data.page_errors || [], stats: data.stats || {}, views: {} };
  for (const v of Object.keys(ref.views)) res.views[v] = data.views && data.views[v] ? compare(data.views[v], ref.views[v]) : { iou: 0, colour: 0 };
  const sz = (data.stats && data.stats.size) || [0, 0, 0];
  res.depth_ratio = Math.min(...sz) / (Math.max(...sz) || 1);
  fs.writeFileSync(a.out, JSON.stringify(res, null, 1));
  console.log(JSON.stringify(res));
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((e) => { console.error(e); process.exit(2); });
}
