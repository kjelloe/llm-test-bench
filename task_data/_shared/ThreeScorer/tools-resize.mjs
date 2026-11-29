// node tools-resize.mjs in.png out.png 1280 -- scale an image to at most W pixels wide (Chromium's canvas, no extra deps)
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const require = createRequire(path.join(path.dirname(fileURLToPath(import.meta.url)), 'node_modules', 'x.js'));
const [src, dst, w] = process.argv.slice(2);
const { chromium } = require('playwright-core');
const b = await chromium.launch(); const p = await b.newPage();
const url = 'data:image/png;base64,' + fs.readFileSync(src).toString('base64');
const out = await p.evaluate(async ({ url, W }) => {
  const img = new Image(); img.src = url; await img.decode();
  const s = Math.min(1, W / img.width); const c = document.createElement('canvas');
  c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
  c.getContext('2d').drawImage(img, 0, 0, c.width, c.height); return c.toDataURL('image/png');
}, { url, W: Number(w) });
fs.writeFileSync(dst, Buffer.from(out.split(',')[1], 'base64')); await b.close();
