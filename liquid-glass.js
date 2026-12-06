// ===== HDSFD LIQUID GLASS SYSTEM v3 =====
// A site-wide liquid-glass material extracted from the MIT-licensed
// Liquid Glass System v3.0 by Hasib (HM-dev3 / HM-dev3/liquid-glass).
//
// One WebGL renderer draws every main-app glass surface into a single canvas
// that sits above the living tree and below the content. Surfaces are drawn
// from their real DOM rectangles, so a play, a tab switch, a theme change or a
// scroll never stacks a backdrop-filter. The renderer sleeps when nothing moves
// and wakes only for layout, pointer, theme or tree changes.
//
// Overlays that live above the app canvas (modals, menus, the music sheet, the
// dock) use .lg3-css: the same presets, tints and rim model translated to a
// static CSS material, never the old blur stack. Low Power Mode can move the
// whole app to that same static material without changing any content.

import { VERT_SRC, FRAG_SRC } from './liquid-glass-shader.js';

const VERSION = '3.1.1';
const SURFACE_SELECTOR = '.glass, .glass-card, .glass-panel, .glass-modal, .music-shell';
const CONTROL_SELECTOR = 'button, input:not([type="range"]):not([type="checkbox"]):not([type="radio"]):not([type="hidden"]):not([type="file"]):not([type="color"]), select, textarea, input[type="range"], input[type="checkbox"], input[type="radio"]';
const POWER_KEY = 'hdsfd_low_power_mode';
const POWER_REASON_KEY = 'hdsfd_low_power_reason';
const NOTICE_KEY = 'hdsfd_low_power_notice';
const BOOT_KEY = 'hdsfd_lg3_boot';

// Parameter sets from the studio. Only optics and motion are carried over;
// the site's themes supply tint, accent and polarity.
const PRESETS = {
  obsidian: {
    id: 'obsidian', name: 'Obsidian',
    ior: 2.40, thickness: 40, bevel: 1.00, dispersion: 1.00, frost: 0.11,
    caustic: 1.50, lensZoom: 1.24, tint: '#FFFFFF', tintDensity: 0.00,
    specular: 0.00, fresnel: 0.02, lightAzimuth: 275, lightElevation: 10, liquidMotion: 0.45
  },
  ios26: {
    id: 'ios26', name: 'iOS Bubble',
    ior: 1.72, thickness: 32, bevel: 0.92, dispersion: 0.72, frost: 0.08,
    caustic: 1.15, lensZoom: 1.32, tint: '#FFFFFF', tintDensity: 0.04,
    specular: 0.36, fresnel: 0.42, lightAzimuth: 300, lightElevation: 38, liquidMotion: 0.70
  },
  crown: {
    id: 'crown', name: 'Crystal',
    ior: 1.54, thickness: 34, bevel: 0.88, dispersion: 0.65, frost: 0.04,
    caustic: 1.25, lensZoom: 1.20, tint: '#FFFFFF', tintDensity: 0.05,
    specular: 0.55, fresnel: 0.48, lightAzimuth: 315, lightElevation: 42, liquidMotion: 0.35
  },
  hydro: {
    id: 'hydro', name: 'Hydro',
    ior: 1.33, thickness: 42, bevel: 1.00, dispersion: 0.55, frost: 0.02,
    caustic: 1.40, lensZoom: 1.36, tint: '#F0F9FF', tintDensity: 0.06,
    specular: 0.48, fresnel: 0.38, lightAzimuth: 295, lightElevation: 45, liquidMotion: 0.85
  },
  burgundy: {
    id: 'burgundy', name: 'Burgundy',
    ior: 1.92, thickness: 36, bevel: 0.95, dispersion: 0.85, frost: 0.14,
    caustic: 1.30, lensZoom: 1.22, tint: '#9E1B3B', tintDensity: 0.42,
    specular: 0.28, fresnel: 0.32, lightAzimuth: 285, lightElevation: 24, liquidMotion: 0.50
  },
  frosted: {
    id: 'frosted', name: 'Frosted',
    ior: 1.48, thickness: 28, bevel: 0.72, dispersion: 0.32, frost: 0.62,
    caustic: 0.50, lensZoom: 1.12, tint: '#F4F4F8', tintDensity: 0.18,
    specular: 0.18, fresnel: 0.24, lightAzimuth: 310, lightElevation: 40, liquidMotion: 0.25
  },
  daylight: {
    id: 'daylight', name: 'Daylight',
    ior: 1.65, thickness: 32, bevel: 0.90, dispersion: 0.68, frost: 0.10,
    caustic: 0.95, lensZoom: 1.28, tint: '#FFFFFF', tintDensity: 0.10,
    specular: 0.44, fresnel: 0.38, lightAzimuth: 305, lightElevation: 44, liquidMotion: 0.55
  },
  eco: {
    id: 'eco', name: 'Feather Eco',
    ior: 1.50, thickness: 24, bevel: 0.85, dispersion: 0.00, frost: 0.00,
    caustic: 0.60, lensZoom: 1.18, tint: '#FFFFFF', tintDensity: 0.04,
    specular: 0.16, fresnel: 0.20, lightAzimuth: 285, lightElevation: 28, liquidMotion: 0.30
  }
};

// The eight live themes. Theme colours win over the preset's demo colours.
const THEMES = {
  midnight: {
    preset: 'crown', accent: '#A855F7', tint: '#EDE9FE', veil: 0.17, polarity: 'dark',
    bg: ['#090D1A', '#151336', '#240C33', '#10061E'], surface: '11,15,31'
  },
  obsidian: {
    preset: 'obsidian', accent: '#C82B52', tint: '#F5F5F7', veil: 0.15, polarity: 'dark',
    bg: ['#050608', '#11141A', '#1A1D26', '#0A0C10'], surface: '9,11,15'
  },
  cyber: {
    preset: 'ios26', accent: '#E879F9', tint: '#F5E8FF', veil: 0.16, polarity: 'dark',
    bg: ['#2E0854', '#831843', '#0F172A', '#0284C7'], surface: '16,10,36'
  },
  ocean: {
    preset: 'hydro', accent: '#22D3EE', tint: '#E0F7FF', veil: 0.14, polarity: 'dark',
    bg: ['#083344', '#0369A1', '#0D9488', '#075985'], surface: '5,22,36'
  },
  sunset: {
    preset: 'burgundy', accent: '#FB923C', tint: '#FFE9DE', veil: 0.17, polarity: 'dark',
    bg: ['#7C2D12', '#9A3412', '#831843', '#581C87'], surface: '28,12,24'
  },
  forest: {
    preset: 'eco', accent: '#34D399', tint: '#E3FFF4', veil: 0.14, polarity: 'dark',
    bg: ['#064E3B', '#047857', '#115E59', '#022C22'], surface: '5,24,22'
  },
  aurora: {
    preset: 'crown', accent: '#5EEAD4', tint: '#E0FBFF', veil: 0.14, polarity: 'dark',
    bg: ['#064E3B', '#0E7490', '#4338CA', '#1E1B4B'], surface: '7,20,38'
  },
  rose: {
    preset: 'burgundy', accent: '#FB7185', tint: '#FFE4EF', veil: 0.17, polarity: 'dark',
    bg: ['#4C0519', '#831843', '#3B0764', '#1E1B4B'], surface: '26,8,24'
  }
};

const THEME_ALIASES = { cyberpunk: 'cyber' };
const glReady = { value: false };

const clamp = (v, min, max) => (v < min ? min : v > max ? max : v);
const lerp = (a, b, t) => a + (b - a) * t;

function hexToRgb(hex) {
  const clean = String(hex || '#FFFFFF').replace('#', '');
  const full = clean.length === 3 ? clean.split('').map(c => c + c).join('') : clean.padEnd(6, 'F');
  const n = parseInt(full, 16) || 0xFFFFFF;
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
}

function rgbCsv(hex) {
  const rgb = hexToRgb(hex);
  return `${Math.round(rgb[0] * 255)}, ${Math.round(rgb[1] * 255)}, ${Math.round(rgb[2] * 255)}`;
}

function nowStamp() {
  return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function themeName() {
  const app = document.getElementById('app');
  const match = app && String(app.className).match(/theme-([a-z0-9-]+)/i);
  const raw = match ? match[1].toLowerCase() : 'midnight';
  return THEME_ALIASES[raw] || (THEMES[raw] ? raw : 'midnight');
}

class PowerMode {
  constructor(engine) {
    this.engine = engine;
    this.setting = localStorage.getItem(POWER_KEY) || 'auto';
    if (!['auto', 'on', 'off'].includes(this.setting)) this.setting = 'auto';
    this.active = this.setting === 'on';
    this.autoTriggered = sessionStorage.getItem('hdsfd_lg3_auto') === '1';
    this.reason = sessionStorage.getItem(POWER_REASON_KEY) || '';
    this.reasonAt = sessionStorage.getItem(POWER_REASON_KEY + '_at') || '';
    this.cssFallback = false;
    this.bootedAt = performance.now();
    this.longTasks = [];
    this.errors = [];
    this.scrollingUntil = 0;
    this.readyAt = performance.now() + 7000;
    this.fpsStreak = 0;
    this.timer = null;
    this.fpsRunning = false;
    this.notice = null;
    this.bindCrashWatch();
    this.bindRuntimeTriggers();
    this.inspectDevice();
    if (this.setting === 'on') {
      this.active = true;
      this.reason = 'Turned on manually in Settings.';
      this.reasonAt = nowStamp();
    }
    if (this.autoTriggered && this.setting === 'auto') {
      this.active = true;
    }
    this.apply();
    // Let the first paint, auth refresh and tree capture settle before judging
    // the device. One short dip is not "sustained"; two consecutive windows
    // below 45 fps are required before Low Power Mode turns itself on.
    setTimeout(() => this.measureFps('boot'), 9000);
    this.timer = setInterval(() => this.measureFps('periodic'), 12000);
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) {
        this.updateSettings();
        this.measureFps('visible');
      }
    });
  }

  bindCrashWatch() {
    try {
      if (sessionStorage.getItem(BOOT_KEY) === '1') {
        this.autoTrigger('The page reloaded after a crash.');
      }
      sessionStorage.setItem(BOOT_KEY, '1');
      window.addEventListener('beforeunload', () => {
        try { sessionStorage.removeItem(BOOT_KEY); } catch (e) { /* private mode */ }
      }, { passive: true });
    } catch (e) { /* private mode */ }
  }

  bindRuntimeTriggers() {
    window.addEventListener('error', () => this.noteError(), { passive: true });
    window.addEventListener('unhandledrejection', () => this.noteError(), { passive: true });

    try {
      if ('PerformanceObserver' in window) {
        const obs = new PerformanceObserver(list => {
          const now = performance.now();
          // Long tasks during the initial paint or while the app is doing a
          // deliberate import are not glass-related. Count them only once the
          // page is settled and only near a scroll gesture, where visible jank
          // would actually be felt.
          if (now < this.readyAt || now > this.scrollingUntil) return;
          for (const entry of list.getEntries()) {
            if (entry.duration < 60) continue;
            this.longTasks.push({ at: now, duration: entry.duration });
          }
          this.longTasks = this.longTasks.filter(t => now - t.at < 9000);
          // A handful of 50ms frames is normal on a cold scroll. Require both
          // repetition and real blocking time before spending the user's GPU on
          // a mode they did not ask for.
          const blocked = this.longTasks.reduce((total, t) => total + t.duration, 0);
          if (this.longTasks.length >= 6 && blocked >= 450) {
            this.autoTrigger('Repeated long tasks while scrolling the glass.');
          }
        });
        obs.observe({ entryTypes: ['longtask'] });
      }
    } catch (e) { /* not supported */ }

    if (navigator.connection && navigator.connection.saveData) {
      this.autoTrigger('Data Saver is enabled in the browser.');
    }

    if (navigator.getBattery) {
      navigator.getBattery().then(battery => {
        const check = () => {
          if (!battery.charging && battery.level <= 0.2) {
            this.autoTrigger('The device battery is low and unplugged.');
          }
        };
        check();
        battery.addEventListener('levelchange', check);
        battery.addEventListener('chargingchange', check);
      }).catch(() => {});
    }

    this.engine.canvas.addEventListener('webglcontextlost', event => {
      event.preventDefault();
      this.autoTrigger('WebGL was lost while the glass was active.');
      this.fallback('The browser lost the WebGL context.');
    });
  }

  inspectDevice() {
    if (!glReady.value) {
      this.autoTrigger('WebGL is unavailable in this browser.');
      this.fallback('WebGL is unavailable in this browser.');
      return;
    }
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      this.autoTrigger('The operating system asks for reduced motion.');
    }
    const cores = Number(navigator.hardwareConcurrency) || 0;
    const memory = Number(navigator.deviceMemory) || 0;
    if (cores > 0 && cores <= 2) {
      this.autoTrigger('The device has very few CPU cores (' + cores + ').');
    } else if (memory > 0 && memory <= 2) {
      this.autoTrigger('The device reports very little memory (' + memory + ' GB).');
    }
    if (/Mobi|Android/i.test(navigator.userAgent || '')) {
      try {
        const ext = this.engine.gl && this.engine.gl.getExtension('WEBGL_debug_renderer_info');
        const renderer = ext ? String(this.engine.gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) || '') : '';
        if (/Adreno [3-5]\d\d|Mali-[T4]\d\d|PowerVR (SGX|GE)/i.test(renderer)) {
          this.autoTrigger('The mobile GPU is a low-end class.');
        }
      } catch (e) { /* renderer info is optional */ }
    }
  }

  noteError() {
    const now = performance.now();
    this.errors.push(now);
    this.errors = this.errors.filter(t => now - t < 10000);
    if (this.errors.length >= 3) {
      this.autoTrigger('Repeated uncaught errors in a short window.');
    }
  }

  measureFps(source) {
    if (this.fpsRunning || this.active || this.setting === 'off') return;
    if (performance.now() < this.readyAt + 2000) return;
    if (document.hidden || document.visibilityState !== 'visible') return;
    this.fpsRunning = true;
    const start = performance.now();
    let frames = 0;
    let last = start;
    let worst = 0;
    const tick = now => {
      const delta = now - last;
      last = now;
      if (delta < 250) {
        frames++;
        if (delta > worst) worst = delta;
      }
      if (now - start < 3200) {
        requestAnimationFrame(tick);
        return;
      }
      this.fpsRunning = false;
      const seconds = Math.max(0.5, (now - start) / 1000);
      const fps = frames / seconds;
      // A background/occluded tab can pause requestAnimationFrame entirely.
      // That is not a slow device; never turn Low Power Mode on for it.
      if (frames < 12 || seconds > 6) return;
      if (fps < 45 && worst > 0 && !document.hidden) {
        this.fpsStreak += 1;
        if (this.fpsStreak >= 2) {
          this.autoTrigger('Sustained low frame rate while the glass was active (' + Math.round(fps) + ' fps).');
        }
      } else {
        this.fpsStreak = 0;
      }
      void source;
    };
    requestAnimationFrame(tick);
  }

  autoTrigger(reason) {
    if (this.setting === 'off') return;
    if (this.active && this.autoTriggered) {
      this.reason = reason;
      this.reasonAt = nowStamp();
      this.persistReason();
      this.updateSettings();
      return;
    }
    if (this.active) return;
    this.active = true;
    this.autoTriggered = true;
    this.reason = reason;
    this.reasonAt = nowStamp();
    try {
      sessionStorage.setItem('hdsfd_lg3_auto', '1');
    } catch (e) { /* private mode */ }
    this.persistReason();
    this.apply();
    this.showNotice(reason);
  }

  fallback(reason) {
    this.cssFallback = true;
    this.engine.cssFallback = true;
    document.body.classList.add('lg3-css-fallback');
    if (!this.reason) {
      this.reason = reason;
      this.reasonAt = nowStamp();
      this.persistReason();
    }
    // A manually-off user still deserves one explanation when WebGL makes the
    // live material impossible. This notices the fallback without enabling Low
    // Power Mode or pretending the user's Off choice was overridden.
    if (!this.active) this.showNotice(reason, true);
    this.updateSettings();
  }

  setMode(value) {
    const next = ['auto', 'on', 'off'].includes(value) ? value : 'auto';
    this.setting = next;
    try { localStorage.setItem(POWER_KEY, next); } catch (e) { /* private mode */ }
    if (next === 'on') {
      this.active = true;
      // A manual On is the user's choice, not an auto trigger. Later jank must
      // not rewrite its reason or pretend the session auto-enabled itself.
      this.autoTriggered = false;
      try { sessionStorage.removeItem('hdsfd_lg3_auto'); } catch (e) { /* private mode */ }
      this.reason = 'Turned on manually in Settings.';
      this.reasonAt = nowStamp();
      this.persistReason();
      this.apply();
    } else if (next === 'off') {
      this.active = false;
      this.autoTriggered = false;
      try { sessionStorage.removeItem('hdsfd_lg3_auto'); } catch (e) { /* private mode */ }
      this.reason = 'Turned off in Settings.';
      this.reasonAt = nowStamp();
      this.persistReason();
      this.apply();
      this.hideNotice();
    } else {
      // Auto: keep the session's current state if it already triggered.
      this.active = this.autoTriggered || this.cssFallback;
      if (!this.active) {
        this.reason = '';
        this.reasonAt = '';
        this.persistReason();
      }
      this.apply();
      setTimeout(() => this.measureFps('manual-auto'), 1200);
    }
    this.updateSettings();
  }

  apply() {
    document.body.classList.toggle('lg3-low', this.active);
    if (this.cssFallback) document.body.classList.add('lg3-css-fallback');
    this.engine.powerActive = this.active;
    this.engine.applyPower();
    this.updateSettings();
  }

  persistReason() {
    try {
      sessionStorage.setItem(POWER_REASON_KEY, this.reason || '');
      sessionStorage.setItem(POWER_REASON_KEY + '_at', this.reasonAt || '');
    } catch (e) { /* private mode */ }
  }

  showNotice(reason, fallbackOnly) {
    try {
      if (sessionStorage.getItem(NOTICE_KEY) === '1') return;
    } catch (e) { /* private mode */ }
    if (this.notice) return;
    const fallback = !!fallbackOnly && !this.active;
    const notice = document.createElement('div');
    notice.id = 'lg3-low-power-notice';
    notice.className = 'lg3-surface lg3-css lg3-power-notice';
    notice.setAttribute('role', 'status');
    notice.innerHTML = '<div class="lg3-power-notice-copy"><b>' + (fallback ? 'Liquid glass fallback' : 'Low power mode is on') + '</b><span></span></div>' +
      '<button type="button" data-lg3-power-off>Turn off</button>' +
      '<button type="button" class="lg3-power-notice-close" aria-label="Dismiss" data-lg3-power-dismiss>×</button>';
    notice.querySelector('span').textContent = reason || 'Turned on automatically to keep things smooth.';
    const offButton = notice.querySelector('[data-lg3-power-off]');
    if (fallback) offButton.remove();
    else offButton.addEventListener('click', () => this.setMode('off'));
    notice.querySelector('[data-lg3-power-dismiss]').addEventListener('click', () => this.hideNotice());
    document.body.appendChild(notice);
    this.notice = notice;
    try { sessionStorage.setItem(NOTICE_KEY, '1'); } catch (e) { /* private mode */ }
    requestAnimationFrame(() => notice.classList.add('is-shown'));
  }

  hideNotice() {
    if (!this.notice) return;
    const node = this.notice;
    this.notice = null;
    node.classList.remove('is-shown');
    setTimeout(() => node.remove(), 260);
  }

  updateSettings() {
    const select = document.getElementById('lg3-power-mode');
    if (select && select.value !== this.setting) select.value = this.setting;
    const reason = document.getElementById('lg3-power-reason');
    if (!reason) return;
    if (this.setting === 'off') {
      reason.textContent = 'Off · Glass animation and refraction stay on unless WebGL is unavailable.';
    } else if (this.active) {
      reason.textContent = (this.setting === 'on' ? 'On' : 'Auto') + ' · ' + (this.reason || 'Active for this session.') + (this.reasonAt ? ' (' + this.reasonAt + ')' : '');
    } else {
      reason.textContent = 'Auto · Monitoring frame rate, long tasks, WebGL and battery.';
    }
  }
}

class LiquidGlassSystem {
  constructor() {
    this.surfaces = new Map();
    this.canvas = null;
    this.gl = null;
    this.program = null;
    this.uniforms = {};
    this.texture = null;
    this.bgCanvas = document.createElement('canvas');
    this.bgCtx = this.bgCanvas.getContext('2d', { alpha: false });
    this.bgDirty = true;
    this.bgNeedsUpload = true;
    this.layoutDirty = true;
    this.renderDirty = true;
    this.raf = 0;
    this.vw = 1;
    this.vh = 1;
    this.dpr = 1;
    this.bgScale = 1;
    this.theme = THEMES.midnight;
    this.themeKey = 'midnight';
    this.preset = PRESETS.crown;
    this.powerActive = false;
    this.powerDeep = false;
    this.powerDeepTimer = null;
    this.cssFallback = false;
    this.treeImage = null;
    this.treeRect = null;
    this.treeOpacity = 0.35;
    this.treeTimer = null;
    this.lastTreeSerial = '';
    this.drawCalls = 0;
    this.visibleCount = 0;
    this.lastRenderAt = 0;
    this.lastScrollAt = 0;
    this.initialised = false;
    this.scanTimer = null;
    this.pointerQueued = false;
  }

  init() {
    if (this.initialised) return;
    this.initialised = true;
    this.mountCanvas();
    this.initGL();
    this.applyTheme();
    this.power = new PowerMode(this);
    this.scan(document);
    this.initControlPhysics();
    this.observe();
    this.resize();
    this.captureTree();
    this.schedule('boot');
    window.addEventListener('resize', () => this.resize(), { passive: true });
    window.addEventListener('orientationchange', () => this.resize(), { passive: true });
    if (window.visualViewport) window.visualViewport.addEventListener('resize', () => this.resize(), { passive: true });
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) {
        this.layoutDirty = true;
        this.schedule('visible');
      }
    });
    this.bindScroll();
    window.hdsfdGlass = {
      version: VERSION,
      system: this,
      power: this.power,
      refresh: () => this.scan(document),
      metrics: () => this.metrics(),
      renderNow: () => this.render(true)
    };
    window.hdsfdGlassPower = this.power;
    console.info('[liquid-glass] v' + VERSION + ' ready; theme=' + this.themeKey + ', preset=' + this.preset.id);
  }

  mountCanvas() {
    const layer = document.getElementById('sanctuary-tree-layer');
    if (!layer) return;
    const canvas = document.createElement('canvas');
    canvas.id = 'lg3-main-canvas';
    canvas.className = 'lg3-canvas';
    canvas.setAttribute('aria-hidden', 'true');
    layer.appendChild(canvas);
    this.canvas = canvas;
  }

  initGL() {
    if (!this.canvas) return;
    const opts = {
      alpha: true, premultipliedAlpha: true, antialias: false, depth: false,
      stencil: false, preserveDrawingBuffer: false, powerPreference: 'low-power'
    };
    const gl = this.canvas.getContext('webgl2', opts)
      || this.canvas.getContext('webgl', opts)
      || this.canvas.getContext('experimental-webgl', opts);
    if (!gl) {
      this.webglFailed = true;
      glReady.value = false;
      return;
    }
    const compile = (type, source) => {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
        console.warn('[liquid-glass] shader error', gl.getShaderInfoLog(shader));
        return null;
      }
      return shader;
    };
    const vs = compile(gl.VERTEX_SHADER, VERT_SRC);
    const fs = compile(gl.FRAGMENT_SHADER, FRAG_SRC);
    if (!vs || !fs) return;
    const program = gl.createProgram();
    gl.attachShader(program, vs);
    gl.attachShader(program, fs);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      console.warn('[liquid-glass] link error', gl.getProgramInfoLog(program));
      return;
    }
    gl.useProgram(program);
    const buffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 0, 1, 1, 0, 1, 1]), gl.STATIC_DRAW);
    const pos = gl.getAttribLocation(program, 'a_pos');
    gl.enableVertexAttribArray(pos);
    gl.vertexAttribPointer(pos, 2, gl.FLOAT, false, 0, 0);
    const texture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    const names = [
      'u_bg', 'u_rect', 'u_size', 'u_pointer', 'u_tilt', 'u_hover', 'u_press',
      'u_time', 'u_type', 'u_ior', 'u_thickness', 'u_bevel', 'u_dispersion',
      'u_frost', 'u_caustic', 'u_lensZoom', 'u_tint', 'u_tintDensity',
      'u_specular', 'u_fresnel', 'u_lightDir', 'u_radiusNorm',
      'u_liquidMotion', 'u_ripple', 'u_quality', 'u_lightMode',
      'u_edgeBorder', 'u_minRim', 'u_veilAlpha', 'u_contour'
    ];
    for (const name of names) this.uniforms[name] = gl.getUniformLocation(program, name);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.clearColor(0, 0, 0, 0);
    this.gl = gl;
    this.program = program;
    this.texture = texture;
    this.webglFailed = false;
    glReady.value = true;
    this.canvas.addEventListener('webglcontextrestored', () => {
      this.initGL();
      // A restored context can leave Low Power Mode on, but it must leave the
      // dead CSS fallback; the frozen WebGL material is cheaper and clearer.
      this.cssFallback = false;
      document.body.classList.remove('lg3-css-fallback');
      if (this.power) {
        this.power.cssFallback = false;
        this.power.setMode(this.power.setting);
      }
      this.resize();
      this.schedule('context-restored');
    });
  }

  applyTheme() {
    const key = themeName();
    const theme = THEMES[key] || THEMES.midnight;
    this.themeKey = key;
    this.theme = theme;
    this.preset = PRESETS[theme.preset] || PRESETS.crown;
    const root = document.documentElement.style;
    root.setProperty('--lg3-accent', theme.accent);
    root.setProperty('--lg3-accent-rgb', rgbCsv(theme.accent));
    root.setProperty('--lg3-tint', theme.tint);
    root.setProperty('--lg3-tint-rgb', rgbCsv(theme.tint));
    root.setProperty('--lg3-surface-rgb', theme.surface);
    root.setProperty('--lg3-frost', this.preset.frost.toFixed(3));
    root.setProperty('--lg3-accent-alpha', clamp(0.10 + this.preset.specular * 0.24 + this.preset.fresnel * 0.12, 0.10, 0.32).toFixed(3));
    root.setProperty('--lg3-rim-alpha', clamp(0.15 + this.preset.fresnel * 0.26, 0.15, 0.32).toFixed(3));
    root.setProperty('--lg3-sheen-alpha', clamp(0.05 + this.preset.dispersion * 0.12, 0.05, 0.18).toFixed(3));
    root.setProperty('--lg3-base-alpha', clamp(0.46 + theme.veil, 0.55, 0.70).toFixed(3));
    root.setProperty('--lg3-veil', String(theme.veil));
    document.body.dataset.lg3Theme = key;
    document.body.dataset.lg3Preset = this.preset.id;
    this.bgDirty = true;
    this.renderDirty = true;
    this.schedule('theme');
  }

  observe() {
    const app = document.getElementById('app');
    if (app) {
      new MutationObserver(() => {
        const key = themeName();
        if (key !== this.themeKey) this.applyTheme();
        else this.schedule('class');
      }).observe(app, { attributes: true, attributeFilter: ['class'] });
    }
    const touchesEngine = node => {
      if (!node || node.nodeType !== 1) return false;
      return node.matches(SURFACE_SELECTOR) || node.matches(CONTROL_SELECTOR) ||
        !!node.querySelector(SURFACE_SELECTOR) || !!node.querySelector(CONTROL_SELECTOR);
    };
    new MutationObserver(records => {
      // The page updates clocks, petals and timers continuously. Only a subtree
      // that adds or removes glass or a control needs a full scan; the old
      // scan-on-every-mutation kept the renderer awake after scrolling stopped.
      for (const record of records) {
        for (const node of record.addedNodes) {
          if (touchesEngine(node)) { this.queueScan(); return; }
        }
        for (const node of record.removedNodes) {
          if (touchesEngine(node)) { this.queueScan(); return; }
        }
      }
    }).observe(document.body, { childList: true, subtree: true });
    document.querySelectorAll('.tab-content').forEach(tab => {
      new MutationObserver(() => {
        this.layoutDirty = true;
        this.schedule('tab');
      }).observe(tab, { attributes: true, attributeFilter: ['class'] });
    });
    const tree = document.getElementById('tree-svg-wrapper');
    if (tree) {
      new MutationObserver(() => this.queueTree()).observe(tree, { childList: true, subtree: true });
      // Responsive layouts settle after the resize event; watch the wrapper
      // itself so the refraction uses its final rectangle, not a transient one.
      if (window.ResizeObserver) {
        try { new ResizeObserver(() => this.queueTree()).observe(tree); } catch (e) { /* older engines */ }
      }
    }
  }

  bindScroll() {
    const onScroll = () => {
      this.layoutDirty = true;
      this.lastScrollAt = performance.now();
      if (this.power) this.power.scrollingUntil = performance.now() + 1500;
      this.schedule('scroll');
    };
    const content = document.getElementById('content-area');
    if (content) content.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('scroll', onScroll, { passive: true });
  }

  queueScan() {
    if (this.scanTimer) return;
    this.scanTimer = setTimeout(() => {
      this.scanTimer = null;
      this.scan(document);
    }, 180);
  }

  queueTree() {
    clearTimeout(this.treeTimer);
    this.treeTimer = setTimeout(() => this.captureTree(), 260);
  }

  captureTree() {
    const wrapper = document.getElementById('tree-svg-wrapper');
    if (!wrapper) return;
    const svg = wrapper.querySelector('svg');
    if (!svg) return;
    const rect = wrapper.getBoundingClientRect();
    if (rect.width < 10 || rect.height < 10) return;
    const serial = svg.outerHTML.length + ':' + Math.round(rect.width) + 'x' + Math.round(rect.height) +
      '@' + Math.round(rect.left) + ',' + Math.round(rect.top);
    if (serial === this.lastTreeSerial && this.treeImage) return;
    this.lastTreeSerial = serial;
    const clone = svg.cloneNode(true);
    clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    clone.setAttribute('width', String(Math.max(1, Math.round(rect.width))));
    clone.setAttribute('height', String(Math.max(1, Math.round(rect.height))));
    // The live SVG gets its glow from a Tailwind drop-shadow class. Serialized
    // SVG cannot see page CSS, so bake the computed filter into the clone.
    try { clone.style.filter = getComputedStyle(svg).filter || 'none'; } catch (e) { /* no filter */ }
    clone.querySelectorAll('[class]').forEach(node => node.removeAttribute('class'));
    let markup = '';
    try { markup = new XMLSerializer().serializeToString(clone); } catch (e) { return; }
    const blob = new Blob([markup], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const image = new Image();
    const opacity = parseFloat(getComputedStyle(wrapper).opacity);
    image.onload = () => {
      this.treeImage = image;
      this.treeRect = rect;
      this.treeOpacity = Number.isFinite(opacity) ? opacity : 0.35;
      this.bgDirty = true;
      this.schedule('tree');
      URL.revokeObjectURL(url);
    };
    image.onerror = () => URL.revokeObjectURL(url);
    image.src = url;
  }

  scan(root) {
    const scope = root && root.querySelectorAll ? root : document;
    const add = el => this.register(el);
    if (scope.nodeType === 1 && scope.matches(SURFACE_SELECTOR)) add(scope);
    scope.querySelectorAll(SURFACE_SELECTOR).forEach(add);
    this.enhanceControls(scope);
    // Some panels rebuild their controls by replacing a subtree the mutation
    // observer does not own (auth badges, shop cards, generated rows). Sweep
    // the document so every newly connected control joins the family once.
    this.enhanceControls(document);
    for (const [el, surface] of this.surfaces) {
      if (!el.isConnected) {
        this.removeSurface(surface);
      }
    }
  }

  // Buttons, switches, sliders and the dock share one pointer-driven lens. It
  // is deliberately a single fixed overlay: it follows the finger with spring
  // damping, stretches along the pointer velocity, and never changes the
  // control's own event handling or click target.
  initControlPhysics() {
    if (this.controlPhysicsBound) return;
    this.controlPhysicsBound = true;
    const lens = document.createElement('div');
    lens.id = 'lg3-control-lens';
    lens.className = 'lg3-control-lens';
    lens.setAttribute('aria-hidden', 'true');
    document.body.appendChild(lens);
    this.controlLens = lens;
    this.controlPress = null;
    this.controlSpring = null;
    this.controlRaf = 0;
    this.controlRange = null;
    this.controlRangeLastX = 0;

    document.addEventListener('pointerdown', event => {
      if (this.powerActive || this.cssFallback) return;
      if (event.pointerType === 'mouse' && event.button !== 0) return;
      const control = event.target && event.target.closest ? event.target.closest(CONTROL_SELECTOR) : null;
      if (!control || control.disabled || control.dataset.lg3Physics === 'off') return;
      if (control.matches('input[type="range"]')) {
        this.startRangePhysics(control, event);
        return;
      }
      this.startControlPhysics(control, event);
    }, { passive: true, capture: true });

    document.addEventListener('pointermove', event => {
      this.moveRangePhysics(event);
      if (!this.controlSpring || this.controlSpring.released) return;
      this.controlSpring.targetX = event.clientX;
      this.controlSpring.targetY = event.clientY;
    }, { passive: true, capture: true });

    const release = () => {
      this.endRangePhysics();
      this.endControlPhysics();
    };
    document.addEventListener('pointerup', release, { passive: true, capture: true });
    document.addEventListener('pointercancel', release, { passive: true, capture: true });
    window.addEventListener('blur', release, { passive: true });
  }

  startControlPhysics(control, event) {
    const rect = control.getBoundingClientRect();
    if (rect.width < 2 || rect.height < 2) return;
    this.endControlPhysics();
    const size = clamp(Math.min(rect.width, rect.height) * 0.72, 18, 56);
    const x = Number.isFinite(event.clientX) ? event.clientX : rect.left + rect.width / 2;
    const y = Number.isFinite(event.clientY) ? event.clientY : rect.top + rect.height / 2;
    this.controlPress = { control, releasedAt: 0 };
    this.controlLens.style.width = size + 'px';
    this.controlLens.style.height = size + 'px';
    this.controlLens.style.opacity = '1';
    control.classList.add('lg3-control-press');
    this.controlSpring = {
      x, y, vx: 0, vy: 0, targetX: x, targetY: y,
      scale: 1, targetScale: 1, released: false, releasedAt: 0
    };
    cancelAnimationFrame(this.controlRaf);
    this.runControlSpring();
  }

  runControlSpring() {
    const lens = this.controlLens;
    const spring = this.controlSpring;
    if (!lens || !spring) return;
    const step = () => {
      const s = this.controlSpring;
      if (!s) return;
      const stiffness = s.released ? 0.19 : 0.34;
      const damping = s.released ? 0.74 : 0.56;
      s.vx = (s.vx + (s.targetX - s.x) * stiffness) * damping;
      s.vy = (s.vy + (s.targetY - s.y) * stiffness) * damping;
      s.x += s.vx;
      s.y += s.vy;
      s.scale = lerp(s.scale, s.targetScale, 0.24);
      const speed = Math.hypot(s.vx, s.vy);
      const stretch = s.released ? 1 : clamp(1 + speed / 150, 1, 1.36);
      const angle = Math.atan2(s.vy, s.vx) * 180 / Math.PI;
      lens.style.transform = 'translate3d(' + s.x.toFixed(2) + 'px,' + s.y.toFixed(2) + 'px,0) ' +
        'translate(-50%,-50%) rotate(' + angle.toFixed(2) + 'deg) scale(' +
        (s.scale * stretch).toFixed(3) + ',' + (s.scale / Math.sqrt(stretch)).toFixed(3) + ')';
      if (s.released) {
        const fade = clamp((performance.now() - s.releasedAt) / 280, 0, 1);
        lens.style.opacity = String(1 - fade);
        if (fade >= 1) {
          lens.style.opacity = '0';
          this.controlSpring = null;
          return;
        }
      }
      this.controlRaf = requestAnimationFrame(step);
    };
    this.controlRaf = requestAnimationFrame(step);
  }

  endControlPhysics() {
    cancelAnimationFrame(this.controlRaf);
    if (this.controlPress) {
      const control = this.controlPress.control;
      control.classList.remove('lg3-control-press');
      this.controlPress = null;
      if (this.controlSpring && !this.controlSpring.released) {
        const rect = control.getBoundingClientRect();
        this.controlSpring.targetX = rect.left + rect.width / 2;
        this.controlSpring.targetY = rect.top + rect.height / 2;
        this.controlSpring.targetScale = 0.18;
        this.controlSpring.released = true;
        this.controlSpring.releasedAt = performance.now();
        this.runControlSpring();
      }
    }
  }

  startRangePhysics(range, event) {
    this.controlRange = range;
    this.controlRangeLastX = event.clientX;
    range.classList.add('lg3-knob-dragging');
    range.style.setProperty('--lg3-knob-x', '1.22');
    range.style.setProperty('--lg3-knob-y', '0.90');
    range.style.setProperty('--lg3-knob-angle', '0deg');
  }

  moveRangePhysics(event) {
    const range = this.controlRange;
    if (!range) return;
    const rect = range.getBoundingClientRect();
    if (rect.width < 2) return;
    const ratio = clamp((event.clientX - rect.left) / rect.width, 0, 1);
    const dx = event.clientX - this.controlRangeLastX;
    this.controlRangeLastX = event.clientX;
    range.style.setProperty('--lg3-knob-angle', ((ratio - 0.5) * 14).toFixed(2) + 'deg');
    range.style.setProperty('--lg3-knob-x', clamp(1.18 + Math.abs(dx) * 0.012, 1.10, 1.32).toFixed(3));
    range.style.setProperty('--lg3-knob-y', clamp(0.94 - Math.abs(dx) * 0.005, 0.86, 0.96).toFixed(3));
  }

  endRangePhysics() {
    const range = this.controlRange;
    if (!range) return;
    this.controlRange = null;
    range.classList.remove('lg3-knob-dragging');
    range.style.setProperty('--lg3-knob-x', '1');
    range.style.setProperty('--lg3-knob-y', '1');
    range.style.setProperty('--lg3-knob-angle', '0deg');
  }

  isFixedLayer(el) {
    let node = el;
    while (node && node !== document.body && node !== document.documentElement) {
      if (node.id === 'sanctuary-tree-layer') return false;
      if (node.classList && node.classList.contains('fixed')) return true;
      // Some overlays (toast region, picker sheets) are fixed in CSS rather
      // than with a Tailwind class. They sit above the main canvas and must use
      // the static material.
      if (node.nodeType === 1 && getComputedStyle(node).position === 'fixed') return true;
      node = node.parentElement;
    }
    return false;
  }

  wantsWebgl(el, area, height) {
    if (!this.gl || this.webglFailed) return false;
    if (el.matches('.glass-modal, .music-shell')) return false;
    if (this.isFixedLayer(el)) return false;
    if (area < 5200 || height < 44) return false;
    if (el.parentElement) {
      const parent = el.parentElement.closest(SURFACE_SELECTOR);
      if (parent && parent !== el) return false;
    }
    return true;
  }

  register(el) {
    if (!(el instanceof HTMLElement) || this.surfaces.has(el)) return;
    if (el.dataset.lg3Off === '1') return;
    const rect = el.getBoundingClientRect();
    const surface = {
      el, webgl: false, pending: false, rect: { left: 0, top: 0, width: 0, height: 0 },
      radius: 16, type: 0, visible: false, hover: 0, targetHover: 0,
      press: 0, targetPress: 0, pointer: { x: 0.5, y: 0.5 },
      tilt: { x: 0, y: 0 }, ripple: { x: 0.5, y: 0.5, radius: 0, alpha: 0, until: 0 },
      cleanup: null
    };
    el.classList.add('lg3-surface');
    if (rect.width >= 4 && rect.height >= 4) {
      surface.webgl = this.wantsWebgl(el, rect.width * rect.height, rect.height);
      el.classList.toggle('lg3-webgl', surface.webgl);
      el.classList.toggle('lg3-css', !surface.webgl);
      if (surface.webgl) this.bindSurface(surface);
    } else {
      // A surface inside a hidden tab has no measurable box yet. Wait until
      // the tab is shown before deciding between the live lens and the static
      // material; otherwise the Settings card would stay CSS forever.
      surface.pending = true;
      el.classList.add('lg3-css');
    }
    this.surfaces.set(el, surface);
    this.layoutDirty = true;
    this.renderDirty = true;
    this.schedule('register');
  }

  enhanceControls(root) {
    const scope = root && root.querySelectorAll ? root : document;
    const add = el => {
      if (el.dataset.lg3Off === '1') return;
      // Re-check the live class list: the app rewrites className on auth badges
      // and shop cards after they render, which would otherwise erase the
      // control class even though this element was already seen.
      if (!el.classList.contains('lg3-control')) el.classList.add('lg3-control');
      if (el.matches('input[type="range"]') && !el.classList.contains('lg3-control-range')) {
        el.classList.add('lg3-control-range');
      }
    };
    if (scope.nodeType === 1 && scope.matches(CONTROL_SELECTOR)) add(scope);
    scope.querySelectorAll(CONTROL_SELECTOR).forEach(add);
  }

  upgradeSurface(surface, rect) {
    const webgl = this.wantsWebgl(surface.el, rect.width * rect.height, rect.height);
    surface.webgl = webgl;
    surface.pending = false;
    surface.el.classList.toggle('lg3-webgl', webgl);
    surface.el.classList.toggle('lg3-css', !webgl);
    if (webgl && !surface.cleanup) this.bindSurface(surface);
    this.renderDirty = true;
  }

  bindSurface(surface) {
    const el = surface.el;
    const onMove = event => {
      if (this.powerActive) return;
      const r = surface.rect;
      if (r.width < 2 || r.height < 2) return;
      surface.pointer.x = clamp((event.clientX - r.left) / r.width, 0, 1);
      surface.pointer.y = clamp((event.clientY - r.top) / r.height, 0, 1);
      surface.targetHover = 1;
      this.renderDirty = true;
      this.schedule('pointer');
    };
    const onEnter = () => {
      surface.targetHover = 1;
      this.renderDirty = true;
      this.schedule('enter');
    };
    const onLeave = () => {
      surface.targetHover = 0;
      surface.targetPress = 0;
      this.schedule('leave');
    };
    const onDown = event => {
      if (this.powerActive) return;
      const r = surface.rect;
      if (r.width > 1 && r.height > 1) {
        surface.ripple.x = clamp((event.clientX - r.left) / r.width, 0, 1);
        surface.ripple.y = clamp((event.clientY - r.top) / r.height, 0, 1);
        surface.ripple.radius = 0;
        surface.ripple.alpha = 1;
        // Ripples are timed in wall-clock milliseconds, not render frames. A
        // slow software GPU then cannot keep the lens awake for seconds.
        surface.ripple.until = performance.now() + 700;
      }
      surface.targetPress = 1;
      this.schedule('down');
    };
    const onUp = () => {
      surface.targetPress = 0;
      this.schedule('up');
    };
    el.addEventListener('pointermove', onMove, { passive: true });
    el.addEventListener('pointerenter', onEnter, { passive: true });
    el.addEventListener('pointerleave', onLeave, { passive: true });
    el.addEventListener('pointerdown', onDown, { passive: true });
    window.addEventListener('pointerup', onUp, { passive: true });
    surface.cleanup = () => {
      el.removeEventListener('pointermove', onMove);
      el.removeEventListener('pointerenter', onEnter);
      el.removeEventListener('pointerleave', onLeave);
      el.removeEventListener('pointerdown', onDown);
      window.removeEventListener('pointerup', onUp);
    };
  }

  removeSurface(surface) {
    if (surface.cleanup) surface.cleanup();
    surface.el.classList.remove('lg3-surface', 'lg3-webgl', 'lg3-css');
    this.surfaces.delete(surface.el);
    this.layoutDirty = true;
    this.renderDirty = true;
  }

  resize() {
    if (!this.canvas) return;
    this.vw = Math.max(1, window.innerWidth);
    this.vh = Math.max(1, window.innerHeight);
    const raw = window.devicePixelRatio || 1;
    const economy = this.powerActive && this.powerDeep ? 0.62 : 1;
    const cap = this.powerActive && this.powerDeep ? 1.0 : 1.35;
    this.dpr = Math.max(0.62, Math.min(raw, cap) * economy);
    let width = Math.max(1, Math.floor(this.vw * this.dpr));
    let height = Math.max(1, Math.floor(this.vh * this.dpr));
    const maxPixels = 3_200_000;
    if (width * height > maxPixels) {
      const shrink = Math.sqrt(maxPixels / (width * height));
      width = Math.max(1, Math.floor(width * shrink));
      height = Math.max(1, Math.floor(height * shrink));
      this.dpr *= shrink;
    }
    this.canvas.width = width;
    this.canvas.height = height;
    this.bgScale = Math.max(0.55, Math.min(raw, 1.25));
    this.bgCanvas.width = Math.max(1, Math.floor(this.vw * this.bgScale));
    this.bgCanvas.height = Math.max(1, Math.floor(this.vh * this.bgScale));
    if (this.gl) this.gl.viewport(0, 0, width, height);
    this.layoutDirty = true;
    this.bgDirty = true;
    this.renderDirty = true;
    // A rotation or viewport resize moves the tree; recapture its wrapper so
    // the refraction does not keep drawing the old landscape geometry. The
    // delay lets responsive breakpoints and their transitions settle first.
    clearTimeout(this.treeResizeTimer);
    clearTimeout(this.treeResizeTimer2);
    this.treeResizeTimer = setTimeout(() => this.captureTree(), 400);
    // Responsive transitions (the wrapper uses duration-700) can still be
    // settling at 400ms; take a final capture once they are done.
    this.treeResizeTimer2 = setTimeout(() => this.captureTree(), 1100);
    this.schedule('resize');
  }

  createBackdrop() {
    const ctx = this.bgCtx;
    const w = this.vw;
    const h = this.vh;
    const theme = this.theme;
    ctx.setTransform(this.bgScale, 0, 0, this.bgScale, 0, 0);
    const gradient = ctx.createLinearGradient(0, h, w, 0);
    theme.bg.forEach((color, index) => gradient.addColorStop(index / (theme.bg.length - 1), color));
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, w, h);

        // Sample the actual theme scenery instead of inventing accent circles, so
    // the lens refracts the same orbs the page is showing. Fall back to the
    // theme accent only when the scenery is not mounted.
    const orbs = [];
    document.querySelectorAll('.orb').forEach(node => {
      const r = node.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) return;
      const style = getComputedStyle(node);
      const match = String(style.backgroundImage || '').match(/rgba?\(([^)]+)\)/);
      if (!match) return;
      const parts = match[1].split(',').map(Number);
      if (parts.length < 3 || parts.some(n => !Number.isFinite(n))) return;
      const alpha = (parts.length > 3 ? parts[3] : 1) * (parseFloat(style.opacity) || 1);
      orbs.push({
        x: r.left + r.width / 2, y: r.top + r.height / 2,
        r: Math.max(r.width, r.height) / 2,
        rgb: parts.slice(0, 3), a: clamp(alpha, 0.02, 0.5)
      });
    });
    if (!orbs.length) {
      const accent = hexToRgb(theme.accent).map(c => Math.round(c * 255));
      orbs.push(
        { x: w * 0.16, y: h * 0.24, r: Math.max(w, h) * 0.42, rgb: accent, a: 0.16 },
        { x: w * 0.84, y: h * 0.72, r: Math.max(w, h) * 0.38, rgb: accent, a: 0.12 },
        { x: w * 0.55, y: h * 0.50, r: Math.max(w, h) * 0.28, rgb: accent, a: 0.07 }
      );
    }
    for (const orb of orbs) {
      const radial = ctx.createRadialGradient(orb.x, orb.y, 0, orb.x, orb.y, orb.r);
      const color = orb.rgb.map(c => Math.round(c)).join(',');
      radial.addColorStop(0, 'rgba(' + color + ',' + orb.a + ')');
      radial.addColorStop(1, 'rgba(' + color + ',0)');
      ctx.fillStyle = radial;
      ctx.beginPath(); ctx.arc(orb.x, orb.y, orb.r, 0, Math.PI * 2);
      ctx.fill();
    }

    if (this.treeImage && this.treeRect) {
      ctx.save();
      ctx.globalAlpha = clamp(this.treeOpacity || 0.35, 0.1, 0.6);
      const r = this.treeRect;
      ctx.drawImage(this.treeImage, r.left, r.top, r.width, r.height);
      ctx.restore();
    }

    const vignette = ctx.createRadialGradient(w * 0.5, h * 0.42, h * 0.2, w * 0.5, h * 0.5, Math.max(w, h) * 0.8);
    vignette.addColorStop(0, 'rgba(0,0,0,0)');
    vignette.addColorStop(1, 'rgba(0,0,0,0.22)');
    ctx.fillStyle = vignette;
    ctx.fillRect(0, 0, w, h);
    this.bgDirty = false;
    this.bgNeedsUpload = true;
  }

  applyPower() {
    if (this.power && this.power.cssFallback) this.cssFallback = true;
    if (this.powerActive) {
      this.endControlPhysics();
      this.endRangePhysics();
      if (this.controlLens) this.controlLens.style.opacity = '0';
    }
    clearTimeout(this.powerDeepTimer);
    if (this.powerActive) {
      // Step 1 freezes refraction/specular at full resolution. Step 2 is deep
      // power: lower the render resolution after the freeze has settled.
      this.powerDeep = false;
      this.powerDeepTimer = setTimeout(() => {
        if (!this.powerActive) return;
        this.powerDeep = true;
        this.resize();
        this.schedule('power-deep');
      }, 1200);
    } else {
      this.powerDeep = false;
    }
    this.resize();
    this.schedule('power');
  }

  layout() {
    for (const surface of this.surfaces.values()) {
      const el = surface.el;
      const hidden = el.offsetParent === null || el.closest('[data-modal-hidden="true"]');
      if (surface.pending) {
        if (hidden) {
          surface.visible = false;
          continue;
        }
        const pendingRect = el.getBoundingClientRect();
        if (pendingRect.width > 2 && pendingRect.height > 2) {
          this.upgradeSurface(surface, pendingRect);
        }
      }
      if (!surface.webgl) continue;
      if (hidden) {
        surface.visible = false;
        continue;
      }
      const rect = el.getBoundingClientRect();
      surface.rect = { left: rect.left, top: rect.top, width: rect.width, height: rect.height };
      const visible = rect.width > 2 && rect.height > 2 &&
        rect.left < this.vw + 80 && rect.top < this.vh + 80 &&
        rect.left + rect.width > -80 && rect.top + rect.height > -80;
      surface.visible = visible;
      if (!visible) continue;
      const style = getComputedStyle(el);
      const radius = parseFloat(style.borderTopLeftRadius) || 16;
      surface.radius = clamp(radius, 4, Math.min(rect.width, rect.height) * 0.5);
      surface.type = surface.radius > Math.min(rect.width, rect.height) * 0.44 ? 1 : 0;
      surface.opacity = parseFloat(style.opacity);
    }
    this.layoutDirty = false;
  }

  schedule(reason) {
    if (this.raf) return;
    if (document.hidden) return;
    this.raf = requestAnimationFrame(() => {
      this.raf = 0;
      this.render();
    });
    void reason;
  }

  render(force) {
    if (!this.gl || !this.program) return;
    if (this.cssFallback) {
      if (this.canvas) this.canvas.style.display = 'none';
      return;
    }
    if (this.powerActive) {
      // Low power freezes refraction: one static render, no springs, no hover.
      for (const surface of this.surfaces.values()) {
        surface.hover = 0;
        surface.press = 0;
        surface.tilt.x = 0;
        surface.tilt.y = 0;
        surface.ripple.alpha = 0;
        surface.ripple.until = 0;
      }
    }
    if (this.layoutDirty) this.layout();
    if (this.bgDirty) this.createBackdrop();
    const gl = this.gl;
    const u = this.uniforms;
    const width = this.canvas.width;
    const height = this.canvas.height;
    if (!width || !height) return;

    gl.viewport(0, 0, width, height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.useProgram(this.program);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.texture);
    if (this.bgNeedsUpload) {
      gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, this.bgCanvas);
      this.bgNeedsUpload = false;
    }
    gl.uniform1i(u.u_bg, 0);

    const tint = hexToRgb(this.theme.tint);
    const az = this.preset.lightAzimuth * Math.PI / 180;
    const el = this.preset.lightElevation * Math.PI / 180;
    const lx = Math.cos(az) * Math.cos(el);
    const ly = Math.sin(az) * Math.cos(el);
    const lz = Math.max(0.15, Math.sin(el));
    gl.uniform1f(u.u_time, performance.now() * 0.001);
    gl.uniform1f(u.u_ior, this.preset.ior);
    gl.uniform1f(u.u_thickness, this.preset.thickness);
    gl.uniform1f(u.u_bevel, this.preset.bevel);
    gl.uniform1f(u.u_dispersion, this.powerActive ? 0 : this.preset.dispersion);
    gl.uniform1f(u.u_frost, Math.min(0.42, this.preset.frost + 0.04));
    gl.uniform1f(u.u_caustic, this.preset.caustic);
    gl.uniform3f(u.u_tint, tint[0], tint[1], tint[2]);
    gl.uniform1f(u.u_tintDensity, this.preset.tintDensity);
    gl.uniform1f(u.u_specular, this.preset.specular);
    gl.uniform1f(u.u_fresnel, this.preset.fresnel);
    gl.uniform1f(u.u_liquidMotion, this.powerActive ? 0 : this.preset.liquidMotion);
    gl.uniform1f(u.u_quality, this.powerActive ? 0 : 1);
    gl.uniform1f(u.u_lightMode, this.theme.polarity === 'light' ? 1 : 0);
    gl.uniform1f(u.u_edgeBorder, 0.30);
    gl.uniform1f(u.u_contour, 0.35);
    gl.uniform3f(u.u_lightDir, lx, ly, lz);

    let calls = 0;
    let visible = 0;
    let active = false;
    let hasRipple = false;
    for (const surface of this.surfaces.values()) {
      if (!surface.webgl || !surface.visible) continue;
      if (surface.el.offsetParent === null) continue;
      visible++;
      const r = surface.rect;
      if (r.width < 2 || r.height < 2) continue;
      const targetHover = this.powerActive ? 0 : surface.targetHover;
      const targetPress = this.powerActive ? 0 : surface.targetPress;
      surface.hover = lerp(surface.hover, targetHover, this.powerActive ? 1 : 0.28);
      surface.press = lerp(surface.press, targetPress, this.powerActive ? 1 : 0.36);
      const tiltX = surface.hover > 0.02 ? (surface.pointer.x - 0.5) * 0.6 : 0;
      const tiltY = surface.hover > 0.02 ? (surface.pointer.y - 0.5) * 0.6 : 0;
      surface.tilt.x = lerp(surface.tilt.x, tiltX, 0.22);
      surface.tilt.y = lerp(surface.tilt.y, tiltY, 0.22);
      if (Math.abs(surface.hover - targetHover) > 0.01 ||
          Math.abs(surface.press - targetPress) > 0.01 ||
          Math.abs(surface.tilt.x - tiltX) > 0.005 ||
          Math.abs(surface.tilt.y - tiltY) > 0.005) active = true;
      if (surface.ripple.until) {
        const life = (surface.ripple.until - performance.now()) / 700;
        if (life > 0) {
          surface.ripple.alpha = Math.min(1, life);
          surface.ripple.radius = 0.04 + (1 - life) * 0.32;
          active = true;
          hasRipple = true;
        } else {
          surface.ripple.alpha = 0;
          surface.ripple.until = 0;
        }
      }

      const minDim = Math.max(1, Math.min(r.width, r.height));
      const radNorm = clamp(surface.radius / minDim, 0.03, 0.49);
      const hoverLightX = lx + (surface.hover * (surface.pointer.x - 0.5) * 0.9);
      const hoverLightY = ly + (surface.hover * (surface.pointer.y - 0.5) * 0.9);
      gl.uniform4f(u.u_rect, r.left / this.vw, r.top / this.vh, r.width / this.vw, r.height / this.vh);
      gl.uniform2f(u.u_size, r.width, r.height);
      gl.uniform2f(u.u_pointer, surface.pointer.x, surface.pointer.y);
      gl.uniform2f(u.u_tilt, surface.tilt.x, surface.tilt.y);
      gl.uniform1f(u.u_hover, surface.hover);
      gl.uniform1f(u.u_press, surface.press);
      gl.uniform1f(u.u_type, surface.type);
      gl.uniform1f(u.u_lensZoom, 1 + (this.preset.lensZoom - 1) * 0.42);
      gl.uniform3f(u.u_lightDir, hoverLightX, hoverLightY, lz);
      gl.uniform1f(u.u_radiusNorm, radNorm);
      gl.uniform4f(u.u_ripple, surface.ripple.x, surface.ripple.y, surface.ripple.radius, surface.ripple.alpha);
      gl.uniform1f(u.u_minRim, 0.30);
      gl.uniform1f(u.u_veilAlpha, clamp(this.theme.veil + 0.035, 0.10, 0.34));
      gl.drawArrays(gl.TRIANGLES, 0, 6);
      calls++;
    }
    if (this.canvas) this.canvas.style.display = 'block';
    this.drawCalls = calls;
    this.visibleCount = visible;
    this.lastRenderAt = performance.now();
    this.renderDirty = false;
    if (active || hasRipple || this.layoutDirty) this.schedule('motion');
  }

  metrics() {
    return {
      version: VERSION,
      webgl: !!this.gl && !this.webglFailed,
      cssFallback: this.cssFallback || !this.gl,
      theme: this.themeKey,
      preset: this.preset.id,
      surfaces: this.surfaces.size,
      webglSurfaces: Array.from(this.surfaces.values()).filter(s => s.webgl).length,
      cssSurfaces: Array.from(this.surfaces.values()).filter(s => !s.webgl).length,
      visible: this.visibleCount,
      drawCalls: this.drawCalls,
      power: this.power ? this.power.setting : 'auto',
      powerActive: this.powerActive,
      reason: this.power ? this.power.reason : '',
      canvas: this.canvas ? { width: this.canvas.width, height: this.canvas.height } : null
    };
  }
}

function boot() {
  if (window.hdsfdGlass) return;
  const system = new LiquidGlassSystem();
  system.init();
  // Add the Settings control at runtime so the markup stays available even if
  // this module fails to load: the native select is the last thing that works.
  const settings = document.getElementById('tab-settings');
  if (settings) {
    const host = settings.querySelector('.glass-card');
    const privacy = Array.from(settings.querySelectorAll('.glass')).find(node => /AI Assistant Privacy/i.test(node.textContent || ''));
    const row = document.createElement('div');
    row.className = 'glass p-4 rounded-2xl border border-white/10 space-y-2 lg3-power-settings';
    row.innerHTML = '<label class="text-xs font-bold text-white/70 uppercase tracking-wider block" for="lg3-power-mode">Low Power Mode</label>' +
      '<select id="lg3-power-mode" aria-describedby="lg3-power-reason">' +
      '<option value="auto">Auto (recommended)</option><option value="on">On</option><option value="off">Off</option></select>' +
      '<p id="lg3-power-reason" class="text-[11px] text-white/50 leading-relaxed"></p>';
    if (privacy && privacy.parentNode) privacy.parentNode.insertBefore(row, privacy);
    else if (host) host.appendChild(row);
    const select = row.querySelector('#lg3-power-mode');
    select.value = system.power.setting;
    select.addEventListener('change', () => system.power.setMode(select.value));
    system.power.updateSettings();
  }
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
else boot();
