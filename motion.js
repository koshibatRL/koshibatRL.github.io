// One switch for everything that moves by itself. Starts off when the visitor prefers less motion.
const listeners = new Set();
export const motion = {
  on: !matchMedia('(prefers-reduced-motion: reduce)').matches,
  watch(f) { listeners.add(f); f(this.on); },
  set(on) { this.on = on; listeners.forEach(f => f(on)); },
};
const buttons = document.querySelectorAll('.motion');
buttons.forEach(b => {
  b.hidden = false;
  b.addEventListener('click', () => motion.set(!motion.on));
});
motion.watch(on => buttons.forEach(b => { b.textContent = on ? 'Pause motion' : 'Play motion'; }));

// The diagrams are animated images. The still one stands there until the reader comes to it;
// then the animated one plays over and over. If it came to an end, Safari would show only that end after a reload.
document.querySelectorAll('.crisp figure, .dram figure').forEach(figure => {
  let reached = false;
  const show = () => figure.querySelectorAll('source, img').forEach(p => {
    const key = p.localName === 'img' ? 'src' : 'srcset', now = p.getAttribute(key);
    const want = now.replace(/(-still)?\.svg$/, reached && motion.on ? '.svg' : '-still.svg');
    if (want !== now) p.setAttribute(key, want);
  });
  motion.watch(show);
  new IntersectionObserver((entries, watch) => {
    if (!entries.some(e => e.isIntersecting)) return;
    watch.disconnect(); reached = true; show();
  }, { threshold: .3 }).observe(figure);
});

/** Calls frame(seconds, dt) while the element is on screen and motion is on. */
export function animate(element, frame) {
  let id = 0, last = 0, seen = false;
  const tick = now => {
    id = requestAnimationFrame(tick);
    const dt = Math.min(.05, (now - last) / 1000);
    last = now;
    frame(now / 1000, dt);
  };
  const update = () => {
    const run = seen && motion.on;
    if (run && !id) { last = performance.now(); id = requestAnimationFrame(tick); }
    if (!run && id) { cancelAnimationFrame(id); id = 0; }
  };
  new IntersectionObserver(entries => { seen = entries.at(-1).isIntersecting; update(); }).observe(element);
  motion.watch(update);
}
