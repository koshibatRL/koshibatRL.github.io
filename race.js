// Fills the bars of the DRAM figure in the time each run took, five times slower.
import { motion } from './motion.js';

const SLOWER = 5;
const rows = [...document.querySelectorAll('.race tbody tr')].map(tr => ({
  gb: +tr.dataset.gb, s: +tr.dataset.s,
  bar: tr.querySelector('i'), read: tr.querySelector('b'), time: tr.querySelector('.sec span'),
}));
const most = Math.max(...rows.map(r => r.gb));
const button = document.getElementById('run');
let id = 0;

function show(t) {
  for (const r of rows) {
    const done = Math.min(1, t / r.s);
    r.bar.style.setProperty('--w', r.gb * done / most);
    r.read.textContent = `${Math.round(r.gb * done)} GB`;
    r.time.textContent = `${Math.min(t, r.s).toFixed(2)} s`;
  }
}
function run() {
  cancelAnimationFrame(id);
  const from = performance.now(), end = Math.max(...rows.map(r => r.s));
  const tick = now => {
    const t = Math.max(0, now - from) / 1000 / SLOWER;
    show(t);
    if (t < end) id = requestAnimationFrame(tick);
  };
  show(0);
  id = requestAnimationFrame(tick);
}
show(Infinity);
motion.watch(on => { if (!on) { cancelAnimationFrame(id); show(Infinity); } });
button.hidden = false;
button.addEventListener('click', run);
new IntersectionObserver((entries, watch) => {
  if (!entries[0].isIntersecting) return;
  watch.disconnect();
  if (motion.on) run();
}, { threshold: .6 }).observe(document.querySelector('.race table'));
