import { flushSync } from 'react-dom';
import { createLiquid, liquidFrames, type Point } from './liquid';

/**
 * Cambio de tema animado: el color del tema nuevo se esparce como un líquido desde el botón que se tocó y deja gotas
 * al pasar (la forma la calcula lib/liquid). Del negro al blanco se esparce el blanco; del blanco al negro, el negro.
 *
 * - Con la API View Transitions (Chrome, Edge, Safari 18+, Firefox 144+): el navegador fotografía la página con el
 *   tema anterior y muestra la página con el tema nuevo recortada por la figura líquida, cuadro a cuadro.
 * - Sin ella: una capa de lienzo pinta el fondo del tema nuevo con la misma figura; al cubrir la pantalla cambia el
 *   tema debajo y la capa se desvanece.
 * - Con el movimiento reducido (preferencia de la app o del sistema): cambio inmediato, sin animación.
 */

/** Duración del líquido, de la primera gota a la pantalla cubierta. */
export const LIQUID_MS = 1200;
/** Fondo de cada tema (como --rc-bg), para el lienzo de respaldo. */
export const THEME_BG = { dark: '#030407', light: '#f4f5f7' } as const;

export type ThemeSwitchMode = 'instant' | 'view-transition' | 'canvas';

type ViewTransitionLike = { ready: Promise<void>; finished: Promise<void>; skipTransition: () => void };
/** La API puede faltar (navegadores anteriores): se comprueba antes de usarla. */
type DocumentWithViewTransition = { startViewTransition?: (update: () => void) => ViewTransitionLike };

export function prefersReducedMotion(): boolean {
  if (document.documentElement.dataset.motion === 'reduced') return true;
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/** El centro de un elemento (de donde nace el líquido); el centro de la ventana si no hay elemento. */
export function originOf(el: Element | null | undefined): Point {
  if (el) {
    const r = el.getBoundingClientRect();
    if (r.width || r.height) return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
  }
  return { x: window.innerWidth / 2, y: window.innerHeight / 2 };
}

/** El cambio en curso (para terminarlo de golpe si se vuelve a tocar el botón mientras corre). */
let running: (() => void) | null = null;

/**
 * Cambia el tema. `apply` lo cambia de verdad (setTheme de las preferencias); se llama exactamente una vez.
 * `next` es el tema que se pone (decide el color del lienzo de respaldo). Devuelve cómo se hizo el cambio.
 */
export function switchTheme(apply: () => void, next: keyof typeof THEME_BG, origin: Point): ThemeSwitchMode {
  if (running) {
    running();
    running = null;
    apply();
    return 'instant';
  }
  if (prefersReducedMotion()) {
    apply();
    return 'instant';
  }
  const width = window.innerWidth;
  const height = window.innerHeight;
  const seed = Math.floor(Math.random() * 2 ** 31);
  const doc = document as unknown as DocumentWithViewTransition;
  const root = document.documentElement;

  if (typeof doc.startViewTransition === 'function' && typeof root.animate === 'function') {
    root.classList.add('rc-theme-vt');
    let transition: ViewTransitionLike;
    try {
      // flushSync: React pinta el tema nuevo dentro de la transición (la «foto» nueva ya lo trae).
      transition = doc.startViewTransition.call(doc, () => flushSync(apply));
    } catch {
      root.classList.remove('rc-theme-vt');
      apply();
      return 'instant';
    }
    const frames = liquidFrames({ origin, width, height, seed });
    running = () => transition.skipTransition();
    transition.ready
      .then(() => {
        root.animate(
          { clipPath: frames.map((f) => `path('${f}')`) },
          { duration: LIQUID_MS, easing: 'linear', fill: 'both', pseudoElement: '::view-transition-new(root)' },
        );
      })
      .catch(() => undefined);
    transition.finished
      .catch(() => undefined)
      .finally(() => {
        root.classList.remove('rc-theme-vt');
        running = null;
      });
    return 'view-transition';
  }

  // Respaldo: lienzo encima de todo, sin capturar el puntero.
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext?.('2d');
  if (!ctx || typeof Path2D === 'undefined' || typeof requestAnimationFrame !== 'function') {
    apply();
    return 'instant';
  }
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  canvas.className = 'rc-theme-splash';
  canvas.setAttribute('aria-hidden', 'true');
  canvas.width = Math.round(width * dpr);
  canvas.height = Math.round(height * dpr);
  document.body.appendChild(canvas);
  const liquid = createLiquid({ origin, width, height, seed });
  const start = performance.now();
  let done = false;
  const finish = () => {
    if (done) return;
    done = true;
    running = null;
    apply();
    canvas.classList.add('is-fading');
    window.setTimeout(() => canvas.remove(), 360);
  };
  running = finish;
  const step = (now: number) => {
    if (done) return;
    const t = Math.min(1, (now - start) / LIQUID_MS);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = THEME_BG[next];
    ctx.fill(new Path2D(liquid.path(t)), 'nonzero');
    if (t < 1) requestAnimationFrame(step);
    else finish();
  };
  requestAnimationFrame(step);
  return 'canvas';
}
