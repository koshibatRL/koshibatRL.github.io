// The name lies under water. A wave equation runs on a coarse grid, a second pass draws the
// slow swell, and the last pass bends the light that comes up from the photo and the letters.
import { motion, animate } from './motion.js';

const canvas = document.getElementById('water');
const pool = document.querySelector('.pool');
const still = pool.querySelector('img');
const title = document.querySelector('h1');
const role = document.querySelector('.role');
const root = document.documentElement;
let gl;

// Without a graphics chip the processor would have to draw the water, and merely asking for a
// context can stop the page for seconds. So a worker asks first, and then the still photo stays.
const SOFTWARE = /swiftshader|llvmpipe|softpipe|software|basic render/i;
const graphics = new Promise(done => {
  if (!self.OffscreenCanvas) return done('');
  const ask = () => {
    let name = '';
    try {
      const gl = new OffscreenCanvas(1, 1).getContext('webgl2');
      name = gl.getParameter(gl.getExtension('WEBGL_debug_renderer_info') ? 0x9246 : gl.RENDERER);
    } catch {}
    postMessage(name);
  };
  const url = URL.createObjectURL(new Blob([`(${ask})()`], { type: 'text/javascript' }));
  const worker = new Worker(url);
  worker.onmessage = e => { done(e.data); worker.terminate(); URL.revokeObjectURL(url); };
  worker.onerror = () => done('');
});

const VERT = `#version 300 es
in vec2 p; out vec2 uv;
void main() { uv = p * .5 + .5; gl_Position = vec4(p, 0, 1); }`;

const HEAD = `#version 300 es
precision highp float;
in vec2 uv; out vec4 o;`;

const WAVE = HEAD + `
uniform sampler2D s; uniform vec2 px; uniform vec4 drop; uniform vec2 aspect;
void main() {
  vec2 h = texture(s, uv).rg;
  float around = texture(s, uv + vec2(px.x, 0)).r + texture(s, uv - vec2(px.x, 0)).r
               + texture(s, uv + vec2(0, px.y)).r + texture(s, uv - vec2(0, px.y)).r;
  float next = (2. * h.r - h.g + .22 * (around - 4. * h.r)) * .9935;
  float d = length((uv - drop.xy) * aspect) / drop.z;
  next += drop.w * (1. - d * d) * exp(-d * d);
  o = vec4(next, h.r, 0, 1);
}`;

const SWELL = HEAD + `
uniform float t; uniform vec2 aspect;
vec3 perm(vec3 x) { return mod((x * 34. + 1.) * x, 289.); }
float sn(vec2 v) {
  const vec4 C = vec4(.211324865405187, .366025403784439, -.577350269189626, .024390243902439);
  vec2 i = floor(v + dot(v, C.yy)), x0 = v - i + dot(i, C.xx);
  vec2 i1 = x0.x > x0.y ? vec2(1, 0) : vec2(0, 1);
  vec4 x12 = x0.xyxy + C.xxzz; x12.xy -= i1; i = mod(i, 289.);
  vec3 q = perm(perm(i.y + vec3(0, i1.y, 1)) + i.x + vec3(0, i1.x, 1));
  vec3 m = max(.5 - vec3(dot(x0, x0), dot(x12.xy, x12.xy), dot(x12.zw, x12.zw)), 0.); m *= m; m *= m;
  vec3 x = 2. * fract(q * C.www) - 1., h = abs(x) - .5, a0 = x - floor(x + .5);
  m *= 1.79284291400159 - .85373472095314 * (a0 * a0 + h * h);
  vec3 g; g.x = a0.x * x0.x + h.x * x0.y; g.yz = a0.yz * x12.xz + h.yz * x12.yw;
  return 130. * dot(m, g);
}
void main() {
  vec2 p = uv * aspect * 1.7;
  p = mat2(.94, -.34, .34, .94) * p * vec2(1., 1.45);
  vec2 q = p + .42 * vec2(sn(p * .7 + t * .07), sn(p * .7 + 7. - t * .06));
  q += .16 * vec2(sn(q * 1.9 - t * .11), sn(q * 1.9 + 3. + t * .1));
  float a = sn(q * 1.1 + t * .04), b = sn(q * 2.4 - t * .09), c = sn(q * 5.2 + t * .16);
  float h = .6 * a + .22 * b + .035 * c;
  o = vec4(h, 0, 0, 1);
}`;

const LIGHT = HEAD + `
uniform sampler2D wave, swell, name, photo; uniform vec2 aspect, gridPx, swellPx, fit, focus; uniform float line; uniform vec4 caret; uniform vec3 lamp; uniform float em;
vec2 slopeOf(sampler2D s, vec2 px) {
  return vec2(texture(s, uv + vec2(px.x, 0)).r - texture(s, uv - vec2(px.x, 0)).r,
              texture(s, uv + vec2(0, px.y)).r - texture(s, uv - vec2(0, px.y)).r) / (2. * px.y);
}
void main() {
  vec2 g = slopeOf(swell, swellPx), r = slopeOf(wave, gridPx);
  float reach = min(1., .22 + .5 * aspect.x);      // letters are small on a phone, so bend less
  vec2 bend = (g * .0011 + r * .007) * reach / aspect;
  vec2 at = vec2(uv.x, 1. - uv.y) + bend * vec2(1., -1.);
  vec3 col = texture(photo, (at - focus) * fit + focus).rgb;

  vec2 sun = normalize(vec2(-.45, .9));
  float ring = dot(r, sun) * .11, soft = dot(g, sun) * .055;
  float shade = 1. + clamp(ring, -.35, .3) * .5 + clamp(soft, -.3, .3) * .12;
  col = mix(col * shade, vec3(1.), smoothstep(.10, .7, ring) * .35);

  // deeper and calmer where the letters are, so that white on it keeps a contrast of 3 to 1
  float under = smoothstep(line - .32, line - .02, 1. - uv.y);
  vec3 top = vec3(.34, .62, .64), deep = col * vec3(.66, .84, .855);
  deep /= pow(1. + pow(deep / top, vec3(5.)), vec3(.2));      // nears the limit softly, so bubbles stay round
  col = mix(col, deep, under);

  // the letters follow only the broad swell, or their edges would look torn when nobody touches the water
  vec2 broad = slopeOf(swell, swellPx * 14.);
  vec2 push = r * .0036;
  push /= 1. + length(push) / .007;                // however hard the water is stirred, the name can be read
  vec2 n = vec2(uv.x, 1. - uv.y) + (broad * .00022 + push) * min(1., em / .3) / aspect * vec2(1., -1.);   // small letters bend less

  // the line where the next letter goes is a small lamp: what has just been typed is still aqua in its light
  vec2 away = (vec2(uv.x, 1. - uv.y) - lamp.xy) * aspect;
  float lit = lamp.z * exp(-dot(away, away) * 3. / (em * em));
  col *= 1. + lit * .3 * (1. - under);             // not behind the letters, which need the contrast
  col = mix(col, mix(vec3(1.), vec3(.72, .95, .965), lit) * (1. + min(0., clamp(ring, -.35, 0.) * .25)), texture(name, n).a);
  vec2 from = n - caret.xy, edge = fwidth(n), bar = 1. - smoothstep(caret.zw - edge, caret.zw + edge, abs(from));
  if (caret.z > 0.) col = mix(col, mix(vec3(1.), vec3(.4, .85, .885), smoothstep(-.7, .9, from.y / caret.w)), bar.x * bar.y);
  o = vec4(col, 1);
}`;

// without the water, the still photo and the plain title stay
const plain = why => {
  root.classList.remove('water', 'wait');
  console.warn('Water is off:', why);
};

const load = async src => {
  const image = new Image();
  image.src = src;
  await image.decode();
  return image;
};

function start(surface) {
  gl = canvas.getContext('webgl2', { alpha: false, antialias: false, powerPreference: 'low-power', failIfMajorPerformanceCaveat: true });
  if (!gl) return plain('no WebGL2');
  if (!gl.getExtension('EXT_color_buffer_float') && !gl.getExtension('EXT_color_buffer_half_float')) return plain('no float targets');

  const program = frag => {
    const p = gl.createProgram();
    for (const [type, src] of [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, frag]]) {
      const s = gl.createShader(type);
      gl.shaderSource(s, src); gl.compileShader(s); gl.attachShader(p, s);
    }
    gl.bindAttribLocation(p, 0, 'p');
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) || 'shader');
    const u = {};
    for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) {
      const { name } = gl.getActiveUniform(p, i);
      u[name] = gl.getUniformLocation(p, name);
    }
    return { p, u };
  };
  const wave = program(WAVE), swell = program(SWELL), light = program(LIGHT);

  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);

  const texture = () => {
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    for (const k of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, k, gl.LINEAR);
    for (const k of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE);
    return tex;
  };
  const target = (w, h) => {
    const tex = texture();
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, null);
    const fb = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
    gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT);
    return { tex, fb, w, h };
  };
  const free = t => { if (t) { gl.deleteTexture(t.tex); gl.deleteFramebuffer(t.fb); } };

  const picture = image => {
    const tex = texture();
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    return { tex, ratio: image.naturalWidth / image.naturalHeight };
  };
  const focus = [.42, .5];
  let photo = picture(surface), shown = still.currentSrc;
  still.addEventListener('load', () => {             // turning a phone brings the other cut of the photo
    if (still.currentSrc === shown) return;
    shown = still.currentSrc;
    gl.deleteTexture(photo.tex); photo = picture(still); draw();
  });

  const letters = texture();
  const paper = document.createElement('canvas');
  let W = 0, H = 0, em = .2, line = .65, aspect = 1, a, b, s, drops = [], clock = 20, owed = 0, sharp = 1;
  let keys = [], typed = Infinity;             // where each letter of the name sits, and how many are on the page
  let caret = null, lamp = [0, 0, 0];          // centre and half size of the line being typed at, and its light

  // a wider letter spacing set by the reader must not push the name out of the page
  function fitName() {
    title.style.fontSize = '';
    const box = getComputedStyle(pool), room = W - parseFloat(box.paddingLeft) - parseFloat(box.paddingRight);
    const widest = Math.max(...[...title.children].map(word => word.getBoundingClientRect().width));
    if (widest > room) title.style.fontSize = `${parseFloat(getComputedStyle(title).fontSize) * room / widest}px`;
  }
  function drawName(scale) {
    paper.width = Math.round(W * scale); paper.height = Math.round(H * scale);
    const c = paper.getContext('2d'), style = getComputedStyle(title);
    c.scale(scale, scale);
    c.font = `${style.fontWeight} ${style.fontSize} "Host Grotesk"`;
    if ('letterSpacing' in c) c.letterSpacing = style.letterSpacing;
    c.fillStyle = '#fff';
    const up = c.measureText('K').fontBoundingBoxAscent;
    const origin = pool.getBoundingClientRect();
    keys = []; caret = null;
    for (const word of title.children) {
      const range = document.createRange(), text = word.firstChild;
      range.selectNodeContents(word);
      const r = range.getBoundingClientRect(), left = r.left - origin.left, base = r.top - origin.top + up;
      c.fillText(text.data.slice(0, Math.max(0, typed - keys.length)), left, base);
      for (let i = 0; i < text.length; i++) {
        range.setStart(text, i); range.setEnd(text, i + 1);
        const k = range.getBoundingClientRect();
        if (keys.length === typed) {
          const half = Math.max(2, up * .021);
          caret = [(k.left - origin.left + up * .07 + half) / W, (base - up * .38) / H, half / W, up * .4 / H];
        }
        keys.push({ char: text.data[i], x: k.left - origin.left + k.width / 2, y: base - up * .33, first: i === 0 });
      }
    }
    gl.bindTexture(gl.TEXTURE_2D, letters);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, paper);
  }

  function resize() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const scale = Math.min(devicePixelRatio || 1, w > 1600 ? 1.5 : 2);
    canvas.width = Math.round(w * scale); canvas.height = Math.round(h * scale);
    W = w; H = h; aspect = w / h;
    [a, b, s].forEach(free);
    const rows = 260, cols = Math.round(rows * aspect);
    a = target(cols, rows); b = target(cols, rows);
    s = target(Math.round(w * .6), Math.round(h * .6));
    sharp = scale;
    fitName();
    em = parseFloat(getComputedStyle(title).fontSize) / H;
    line = (title.getBoundingClientRect().top - pool.getBoundingClientRect().top) / H;
    drawName(scale);
  }

  const pass = (prog, out, textures, set) => {
    gl.bindFramebuffer(gl.FRAMEBUFFER, out ? out.fb : null);
    gl.viewport(0, 0, out ? out.w : canvas.width, out ? out.h : canvas.height);
    gl.useProgram(prog.p);
    textures.forEach(([name, tex], i) => {
      gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, tex); gl.uniform1i(prog.u[name], i);
    });
    set(prog.u);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.activeTexture(gl.TEXTURE0);
  };

  function step() {
    const d = drops.shift() || [0, 0, 1, 0];
    pass(wave, b, [['s', a.tex]], u => {
      gl.uniform2f(u.px, 1 / a.w, 1 / a.h);
      gl.uniform2f(u.aspect, aspect, 1);
      gl.uniform4f(u.drop, ...d);
    });
    [a, b] = [b, a];
  }
  function draw() {
    pass(swell, s, [], u => { gl.uniform1f(u.t, clock); gl.uniform2f(u.aspect, aspect, 1); });
    pass(light, null, [['wave', a.tex], ['swell', s.tex], ['name', letters], ['photo', photo.tex]], u => {
      gl.uniform2f(u.fit, .95 * Math.min(1, aspect / photo.ratio), .95 * Math.min(1, photo.ratio / aspect));
      gl.uniform2f(u.focus, ...focus);
      gl.uniform1f(u.line, line);
      gl.uniform4f(u.caret, ...(caret || [0, 0, 0, 0]));
      gl.uniform3f(u.lamp, ...lamp);
      gl.uniform1f(u.em, em);
      gl.uniform2f(u.aspect, aspect, 1);
      gl.uniform2f(u.gridPx, 1 / a.w, 1 / a.h);
      gl.uniform2f(u.swellPx, 1 / s.w, 1 / s.h);
    });
  }

  const fall = (x, y, size, force) => { if (motion.on && drops.length < 24) drops.push([x / W, 1 - y / H, size, force]); };
  let from = null, touched = 0, next = 0;
  const place = e => { const r = pool.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  pool.addEventListener('pointermove', e => {
    const at = place(e);
    if (from) {
      const far = Math.hypot(at[0] - from[0], at[1] - from[1]);
      if (far < 6) return;
      fall(...at, .022, Math.min(.04, far * .0012));
    }
    from = at; touched = clock;
  }, { passive: true });
  pool.addEventListener('pointerleave', () => { from = null; });
  pool.addEventListener('pointerdown', e => { fall(...place(e), .034, -.26); touched = clock; }, { passive: true });

  // The name and the line below it are typed. Every key lands on the water as a drop.
  const words = role.textContent;
  let told = Infinity, due = 0;
  function tell(n) {
    told = n;
    if (n > words.length) { role.textContent = words; return; }
    const whole = document.createElement('span'), show = document.createElement('span');
    const caret = document.createElement('i'), rest = document.createElement('span');
    whole.className = 'sr'; whole.textContent = words;
    show.setAttribute('aria-hidden', 'true');
    caret.className = n === words.length ? 'caret idle' : 'caret';
    rest.style.visibility = 'hidden'; rest.textContent = words.slice(n);
    show.append(n < 0 ? '' : words.slice(0, n), ...(n < 0 ? [] : [caret]), rest);
    if (n < 0) rest.textContent = words;
    role.replaceChildren(whole, show);
  }
  function shine(dt) {                               // the light glides after the line and goes out with it
    if (!caret) { lamp[2] *= Math.exp(-dt * 2.2); return; }
    const near = lamp[2] ? 1 - Math.exp(-dt * 13) : 1;
    lamp = [lamp[0] + (caret[0] - lamp[0]) * near, lamp[1] + (caret[1] - lamp[1]) * near, Math.min(1, lamp[2] + dt * 3)];
  }
  function type() {
    if (told > words.length || clock < due || canvas.clientWidth !== W || canvas.clientHeight !== H) return;
    if (typed < keys.length) {
      const k = keys[typed++];
      drawName(sharp);
      fall(k.x, k.y, .03, -.02);
      const after = keys[typed];
      due = clock + (after ? (after.first ? .26 : .085 + .09 * Math.random()) : .34);
    } else if (told < words.length) {
      tell(told + 1);
      due = clock + (words[told - 1] === ' ' ? .09 : .032 + .035 * Math.random());
      if (told === words.length) due = clock + 3;
    } else tell(Infinity);
  }
  motion.watch(on => {
    if (on || !a) return;
    if (told <= words.length) { typed = Infinity; tell(Infinity); drawName(sharp); }
    drops = []; lamp[2] = 0;                         // stop on calm water, not in the middle of a ripple
    for (const t of [a, b]) { gl.bindFramebuffer(gl.FRAMEBUFFER, t.fb); gl.clear(gl.COLOR_BUFFER_BIT); }
    draw();
  });

  // on a slow line the name is already up by now, and is not typed a second time
  if (motion.on && getComputedStyle(title).opacity === '0') { typed = 0; tell(-1); due = clock + .45; }
  root.classList.add('water');
  resize();
  next = clock + 9;
  draw();
  root.classList.remove('wait');

  // The visitor's own keyboard: a letter of the name answers where it stands.
  addEventListener('keydown', e => {
    if (e.key.length !== 1 || e.key === ' ' || e.metaKey || e.ctrlKey || e.altKey || scrollY > H * .6) return;
    const same = keys.slice(0, typed).filter(k => k.char.toLowerCase() === e.key.toLowerCase());
    const k = same[Math.floor(Math.random() * same.length)] || { x: W * (.1 + .8 * Math.random()), y: H * (.12 + .4 * Math.random()) };
    fall(k.x, k.y, .024, -.16);
    touched = clock;
  });

  animate(pool, (_, dt) => {
    clock += dt; owed += dt * 120;
    type(); shine(dt);
    if (clock > next && clock - touched > 4) {       // a drop now and then above the name, when nobody plays
      fall(W * (.1 + .8 * Math.random()), H * line * (.15 + .5 * Math.random()), .03, -.16);
      next = clock + 5 + 5 * Math.random();
    }
    for (; owed >= 1; owed--) step();
    draw();
  });
  const measure = () => [pool.clientWidth, pool.clientHeight, title.offsetWidth, title.offsetHeight].join();
  let wait, size = measure();
  const watch = new ResizeObserver(() => {
    if (measure() === size) return;
    clearTimeout(wait);
    wait = setTimeout(() => { resize(); draw(); size = measure(); }, 120);
  });
  watch.observe(pool); watch.observe(title);
  canvas.addEventListener('webglcontextlost', () => plain('context lost'));
}

const photo = still.decode().then(() => still, () => load(still.currentSrc || still.src));
const font = document.fonts.load('500 100px "Host Grotesk"');
photo.catch(() => {}); font.catch(() => {});   // reported below, if the water gets that far
const late = setTimeout(() => root.classList.remove('wait'), 900);   // a slow answer must not hold back the name
graphics.then(chip => {
  clearTimeout(late);
  if (SOFTWARE.test(chip)) throw 'no graphics chip';
  return Promise.all([photo, font]);
}).then(([surface]) => start(surface)).catch(plain);
