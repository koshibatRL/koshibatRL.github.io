// The sphere of github.com/koshibatRL/agent-orb, for the browser. Same film, same waves.
import { motion, animate } from './motion.js';

const TAU = 2 * Math.PI, INDEX = 2.02, STEP = 6, MAX_NM = 480, INKS = 12;
const RAMP = ' .:~+*xo%#&@', STROKES = '-/|\\';

// ── Film: light reflected by silicon nitride on silicon, as Oklab a/L and b/L ──
function tint(nm) {
  const lobe = (l, mid, lo, hi) => Math.exp(-.5 * ((l - mid) / (l < mid ? lo : hi)) ** 2);
  const xyz = [0, 0, 0], white = [0, 0, 0];
  for (let l = 390; l <= 730; l += 10) {
    const um2 = (l / 1000) ** 2;
    const nitride = Math.sqrt(1 + 2.8939 / (1 - .13967 ** 2 / um2)), silicon = 3.457 + .126 / (um2 - .1004);
    const r1 = (1 - nitride) / (1 + nitride), r2 = (nitride - silicon) / (nitride + silicon);
    const c = Math.cos(4 * Math.PI * nitride * nm / l);
    const seen = (r1 * r1 + r2 * r2 + 2 * r1 * r2 * c) / (1 + r1 * r1 * r2 * r2 + 2 * r1 * r2 * c);
    [1.056 * lobe(l, 599.8, 37.9, 31) + .362 * lobe(l, 442, 16, 26.7) - .065 * lobe(l, 501.1, 20.4, 26.2),
     .821 * lobe(l, 568.8, 46.9, 40.5) + .286 * lobe(l, 530.9, 16.3, 31.1),
     1.217 * lobe(l, 437, 11.8, 36) + .681 * lobe(l, 459, 26, 13.8)]
      .forEach((e, i) => { xyz[i] += e * seen; white[i] += e; });
  }
  const [x, y, z] = [.9505, 1, 1.089].map((d, i) => xyz[i] / white[i] * d);
  const l = Math.cbrt(.8189330101 * x + .3618667424 * y - .1288597137 * z);
  const m = Math.cbrt(.0329845436 * x + .9293118715 * y + .0361456387 * z);
  const s = Math.cbrt(.0482003018 * x + .2643662691 * y + .633851707 * z);
  const L = .2104542553 * l + .793617785 * m - .0040720468 * s;
  return [(1.9779984951 * l - 2.428592205 * m + .4505937099 * s) / L, (.0259040371 * l + .7827717662 * m - .808675766 * s) / L];
}
function css(L, a, b) {
  const l = (L + .3963377774 * a + .2158037573 * b) ** 3, m = (L - .1055613458 * a - .0638541728 * b) ** 3, s = (L - .0894841775 * a - 1.291485548 * b) ** 3;
  const enc = c => { c = Math.min(1, Math.max(0, c)); return Math.round(255 * (c <= .0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - .055)); };
  return `rgb(${enc(4.0767416621 * l - 3.3077115913 * m + .2309699292 * s)} ${enc(-1.2684380046 * l + 2.6097574011 * m - .3413193965 * s)} ${enc(-.0041960863 * l - .7034186147 * m + 1.707614701 * s)})`;
}
const palette = [];
for (let nm = 0; nm < MAX_NM; nm += STEP) {
  const [a, b] = tint(nm), size = Math.hypot(a, b);
  palette.push(Array.from({ length: INKS }, (_, k) => {
    const u = k / (INKS - 1), L = .62 - .28 * u, cap = .15;                 // agent-orb's colours for a light terminal
    const chroma = Math.min(cap, Math.sqrt(size * L * cap)) / Math.max(size, 1e-6);
    return css(L, a * chroma, b * chroma);
  }));
}

// ── Waves: the round modes of a sphere, each swinging at its own frequency ──
const SIZE = 640, LIFE = 5.2, RATE = 30, MODES = 42, HALF = (SIZE - 1) / 2;
const gain = Array.from({ length: MODES }, (_, l) => l ? (2 * l + 1) * Math.exp(-.5 * l * (l + 1) * .085 ** 2) : 0);
const total = gain.reduce((x, y) => x + y);
const legendre = [], slopes = [], rows = new Map();
for (let k = 0; k < SIZE; k++) {
  const x = k / HALF - 1, p = [1, x], d = [0, 1];
  for (let l = 2; l < MODES; l++) {
    p.push(((2 * l - 1) * x * p[l - 1] - (l - 1) * p[l - 2]) / l);
    d.push(l * p[l - 1] + x * d[l - 1]);
  }
  legendre.push(p); slopes.push(d);
}
function waveAt(age) {
  const k = Math.floor(age * RATE);
  if (!rows.has(k)) {
    const t = k / RATE;
    const env = Math.exp(-.62 * t) * Math.min(1, .35 + t / .12) * Math.max(0, Math.min(1, (LIFE - t) / .8));
    const now = gain.map((g, l) => g / total * env * Math.exp(-.0007 * l * l * t) * Math.cos((l + .5) * 1.55 * t));
    const sum = table => Float32Array.from(table, r => { let v = 0; for (let l = 1; l < MODES; l++) v += now[l] * r[l]; return v; });
    rows.set(k, [sum(legendre), sum(slopes)]);
  }
  return rows.get(k);
}

// ── Sphere ──
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = a => { const n = Math.hypot(...a) || 1; return a.map(v => v / n); };
const LIGHT = unit([-.52, .58, .62]), AXIS = unit([-.227, .912, .342]);
const FRONT = unit(cross(unit(cross(AXIS, [0, 0, 1])), AXIS)), SIDE = cross(AXIS, FRONT);
const toView = ([lat, lon], spin) => {
  const c = Math.cos(lat) * Math.cos(lon + spin), s = Math.cos(lat) * Math.sin(lon + spin), z = Math.sin(lat);
  return [0, 1, 2].map(i => c * FRONT[i] + s * SIDE[i] + z * AXIS[i]);
};
const toSite = (n, spin) => [Math.asin(Math.max(-1, Math.min(1, dot(n, AXIS)))), Math.atan2(dot(n, SIDE), dot(n, FRONT)) - spin];

// slow hills in the film: height, and slope to the east and to the north
const RW = 256, RH = 128, height = new Float32Array(RW * RH), ge = new Float32Array(RW * RH), gn = new Float32Array(RW * RH);
{
  let seed = 7;
  const random = () => { seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 2 ** 32; };
  const gauss = () => Math.sqrt(-2 * Math.log(1 - random())) * Math.cos(TAU * random());
  const waves = [];
  for (const [scale, g, count] of [[1.6, 1, 5], [3.1, .55, 6], [6.2, .22, 6]])
    for (let i = 0; i < count; i++) waves.push([...unit([gauss(), gauss(), gauss()]).map(v => v * scale), random() * TAU, g]);
  const step = TAU / RW;
  let peak = 0;
  for (let j = 0; j < RH; j++) {
    const lat = (j + .5) / RH * Math.PI - Math.PI / 2, z = Math.sin(lat), r = Math.cos(lat);
    for (let i = 0; i < RW; i++) {
      const v = waves.reduce((sum, [a, b, c, p, g]) => sum + g * Math.sin(a * r * Math.cos(i * step) + b * r * Math.sin(i * step) + c * z + p), 0);
      height[j * RW + i] = v; peak = Math.max(peak, Math.abs(v));
    }
  }
  for (let i = 0; i < height.length; i++) height[i] /= peak;
  for (let j = 0; j < RH; j++) {
    const r = Math.max(.2, Math.cos((j + .5) / RH * Math.PI - Math.PI / 2)), here = j * RW, up = Math.min(RH - 1, j + 1) * RW, down = Math.max(0, j - 1) * RW;
    for (let i = 0; i < RW; i++) {
      ge[here + i] = (height[here + (i + 1) % RW] - height[here + (i + RW - 1) % RW]) / (2 * step * r);
      gn[here + i] = (height[up + i] - height[down + i]) / (2 * step);
    }
  }
}

const canvas = document.getElementById('orb'), ctx = canvas.getContext('2d');
const slider = document.getElementById('nm'), out = document.getElementById('nm-out');
const ASPECT = 1.9;                          // height of a character cell over its width
let side = 0, cellW = 0, cellH = 0, cols = 0, lines = 0, radius = 0, cells = [];
let film = +slider.value, spin = .6, drift = 0, clock = 0, next = 1, drops = [];

function pick(x, y) {
  const px = (x + .5 - cols / 2) / ASPECT / radius, py = (lines / 2 - y - .5) / radius, r2 = px * px + py * py;
  return r2 <= 1 ? [px, py, Math.sqrt(1 - r2)] : null;
}
function layout() {
  side = canvas.clientWidth;
  const scale = Math.min(2, devicePixelRatio || 1);
  canvas.width = canvas.height = Math.round(side * scale);
  lines = side < 420 ? 30 : 38;
  cellH = side / lines; cellW = cellH / ASPECT; cols = Math.floor(side / cellW);
  radius = lines / 2 - .5;
  ctx.setTransform(scale, 0, 0, scale, (side - cols * cellW) / 2 * scale, 0);
  ctx.font = `500 ${cellW / .602}px ui-monospace, "SF Mono", Menlo, Consolas, monospace`;
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  cells = [];
  const at = new Map();
  for (let y = 0; y < lines; y++) for (let x = 0; x < cols; x++) {
    const n = pick(x, y);
    if (!n) continue;
    const [lat, lon] = toSite(n, 0), east = unit(cross(AXIS, n)), row = Math.min(RH - 1, Math.floor((lat / Math.PI + .5) * RH));
    at.set(y * cols + x, cells.length);
    cells.push({ x, y, n, lit: dot(n, LIGHT), near: row * RW, far: (RH - 1 - row) * RW, lon: lon / TAU * RW,
      east: dot(east, LIGHT) * .16, north: dot(cross(n, east), LIGHT) * .16,
      path: Math.sqrt(1 - (1 - n[2] ** 2) / INDEX ** 2) / STEP, rim: .1 + .17 * (1 - n[2]) ** 3, crest: 0, l: 0, nm: 0 });
  }
  cells.forEach((c, i) => { c.beside = [-1, 1, -cols, cols].map(d => cells[at.get(c.y * cols + c.x + d) ?? i]); });
}

const wrap = v => ((Math.floor(v) % RW) + RW) % RW;
function draw() {
  const a = -spin / TAU * RW, b = (spin + drift) / TAU * RW, uneven = 60 * Math.min(1, .35 + film / 150);
  for (const c of cells) {
    const i = c.near + wrap(c.lon + a), j = c.far + wrap(-c.lon + b);
    c.l = c.lit - (ge[i] - ge[j]) * c.east - (gn[i] - gn[j]) * c.north;
    c.nm = film + uneven * (height[i] + height[j]);
    c.crest = 0;
  }
  for (const d of drops) {
    const v = toView(d.site, spin), [rise, slope] = waveAt(clock - d.born), glow = dot(v, LIGHT);
    for (const c of cells) {
      const cos = dot(v, c.n), k = Math.round((cos + 1) * HALF);
      c.crest += d.weight * rise[k];
      c.l -= d.weight * .9 * slope[k] * (glow - cos * c.lit);
    }
  }
  ctx.clearRect(-side, 0, side * 3, side);
  for (const c of cells) {
    const l = Math.max(0, c.l), u = c.crest;
    const ink = Math.min(1, Math.max(.05, c.rim + .44 * l + .16 * l ** 10 + 3.4 * u));
    let char = RAMP[Math.floor(ink * (RAMP.length - 1) + .5)];
    if (u > .02 && ink < .62) {
      const [w, e, up, down] = c.beside, x = (e.crest - w.crest) * ASPECT, y = up.crest - down.crest;
      if (x * x + y * y > .0009) char = STROKES[Math.floor(Math.atan2(x, y) / Math.PI * 4 + 8.5) % 4];
    }
    const t = Math.max(0, Math.min(palette.length - 1, Math.floor((c.nm + 260 * u) * c.path)));
    ctx.fillStyle = palette[t][Math.floor(ink * (INKS - 1))];
    ctx.fillText(char, (c.x + .5) * cellW, (c.y + .5) * cellH);
  }
}
function drop(site, weight) { drops.push({ site, weight, born: clock }); if (drops.length > 8) drops.shift(); }

function thickness() {
  film = +slider.value;
  out.textContent = `${film} nm`;
  slider.setAttribute('aria-valuetext', `${film} nanometers`);
  if (!motion.on) draw();
}
slider.addEventListener('input', thickness);
slider.style.setProperty('--film', `linear-gradient(to right, ${Array.from({ length: 51 }, (_, i) => palette[i][4]).join(',')})`);
const button = document.getElementById('drop');
button.addEventListener('click', () => { drop([Math.random() * .9 - .2, -spin + Math.random() * 1.2 - .6], 1); next = clock + 3; });
canvas.addEventListener('pointerdown', e => {
  if (!motion.on) return;
  const r = canvas.getBoundingClientRect(), n = pick((e.clientX - r.left - (side - cols * cellW) / 2) / cellW - .5, (e.clientY - r.top) / cellH - .5);
  if (n) { drop(toSite(n, spin), 1); next = clock + 3; }
});
document.querySelector('.film').hidden = false;
motion.watch(on => { button.hidden = !on; });

layout(); thickness(); draw();
new ResizeObserver(() => { if (canvas.clientWidth !== side) { layout(); draw(); } }).observe(canvas);
animate(canvas, (_, dt) => {
  clock += dt; spin += dt * .14; drift += dt * .035;
  drops = drops.filter(d => clock - d.born < LIFE);
  if (clock > next) { drop([Math.random() * 1.6 - .8, -spin + Math.random() * 1.8 - .9], .75); next = clock + 4.5 + 3 * Math.random(); }
  draw();
});
