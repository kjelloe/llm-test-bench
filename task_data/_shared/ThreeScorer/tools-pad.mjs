// node tools-pad.mjs in.png out.png 2048 -- Unlimited-SVG's input: alpha composited onto white, the long edge scaled to N,
// centred on a grey N x N canvas (its README's ImageOps.pad), via Chromium's canvas (no extra deps)
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const require = createRequire(path.join(path.dirname(fileURLToPath(import.meta.url)), 'node_modules', 'x.js'));
const [src, dst, n] = process.argv.slice(2);
const { chromium } = require('playwright-core');
const b = await chromium.launch(); const p = await b.newPage();
const url = 'data:image/png;base64,' + fs.readFileSync(src).toString('base64');
const out = await p.evaluate(async ({ url, N }) => {
  const img = new Image(); img.src = url; await img.decode();
  const s = N / Math.max(img.width, img.height), w = Math.round(img.width * s), h = Math.round(img.height * s);
  const flat = document.createElement('canvas'); flat.width = w; flat.height = h;
  const f = flat.getContext('2d'); f.fillStyle = '#ffffff'; f.fillRect(0, 0, w, h); f.drawImage(img, 0, 0, w, h);
  const c = document.createElement('canvas'); c.width = N; c.height = N;
  const x = c.getContext('2d'); x.fillStyle = 'rgb(128,128,128)'; x.fillRect(0, 0, N, N);
  x.drawImage(flat, Math.floor((N - w) / 2), Math.floor((N - h) / 2)); return c.toDataURL('image/png');
}, { url, N: Number(n) });
fs.writeFileSync(dst, Buffer.from(out.split(',')[1], 'base64')); await b.close();
