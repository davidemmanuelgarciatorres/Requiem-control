import { useEffect, useRef, useState } from 'react';
import { AMBIENT_CYCLE_MS, EARTH_MAX_FPS, SUN_DIRECTION, type Planet } from '../../config/ambient';
import { VERTEX_SHADER } from './glsl';
import { rotationAt } from './planetMath';
import { PLANET_SPECS } from './specs';

const MAX_DPR = 1.5;

type Status = 'loading' | 'ready' | 'fallback';

function prefersReducedMotion(): boolean {
  if (document.documentElement.dataset.motion === 'reduced') return true;
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.decoding = 'async';
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`texture ${src}`));
    img.src = src;
  });
}

function compile(gl: WebGL2RenderingContext, type: number, source: string): WebGLShader {
  const shader = gl.createShader(type)!;
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader) ?? 'shader');
  return shader;
}

function link(gl: WebGL2RenderingContext, fragment: string): WebGLProgram {
  const program = gl.createProgram()!;
  const vs = compile(gl, gl.VERTEX_SHADER, VERTEX_SHADER);
  const fs = compile(gl, gl.FRAGMENT_SHADER, fragment);
  gl.attachShader(program, vs);
  gl.attachShader(program, fs);
  gl.linkProgram(program);
  gl.deleteShader(vs);
  gl.deleteShader(fs);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) ?? 'link');
  return program;
}

function setSampling(gl: WebGL2RenderingContext) {
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
}

/** Genera una vez, en la GPU, el mapa equirectangular de la superficie (Saturno y Marte) en la unidad `unit`. */
function bakeSurface(gl: WebGL2RenderingContext, unit: number, bake: { fragment: string; width: number; height: number }): WebGLTexture {
  const program = link(gl, bake.fragment);
  const tex = gl.createTexture()!;
  gl.activeTexture(gl.TEXTURE0 + unit);
  gl.bindTexture(gl.TEXTURE_2D, tex);
  const levels = Math.floor(Math.log2(Math.max(bake.width, bake.height))) + 1;
  gl.texStorage2D(gl.TEXTURE_2D, levels, gl.RGBA8, bake.width, bake.height);
  const fb = gl.createFramebuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
  try {
    if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) throw new Error('framebuffer');
    gl.viewport(0, 0, bake.width, bake.height);
    gl.useProgram(program);
    gl.uniform2f(gl.getUniformLocation(program, 'uSize'), bake.width, bake.height);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  } finally {
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.deleteFramebuffer(fb);
    gl.deleteProgram(program);
  }
  gl.generateMipmap(gl.TEXTURE_2D);
  setSampling(gl);
  return tex;
}

/**
 * Planeta del fondo en WebGL2 (la Tierra, Saturno o Marte). Gira una vez cada 120 s (fase derivada del reloj de
 * pared), dibuja como máximo a 30 fps, se pausa con la pestaña oculta y respeta el movimiento reducido (un único
 * fotograma fijo). Si WebGL2, las texturas o los shaders fallan, muestra un respaldo estático en CSS.
 * Al cambiar de planeta se monta de nuevo (`key`), con su propio lienzo.
 */
export function PlanetGlobe({ planet }: { planet: Planet }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [status, setStatus] = useState<Status>('loading');

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const spec = PLANET_SPECS[planet];
    const gl = canvas.getContext('webgl2', {
      alpha: true,
      premultipliedAlpha: true,
      antialias: false,
      // Solo en navegadores automatizados (pruebas e2e) para poder leer los píxeles.
      preserveDrawingBuffer: typeof navigator !== 'undefined' && navigator.webdriver === true,
      powerPreference: 'low-power',
    });
    if (!gl) {
      setStatus('fallback');
      return;
    }

    let disposed = false;
    let raf = 0;
    let lastDraw = 0;
    let program: WebGLProgram | null = null;
    let buffer: WebGLBuffer | null = null;
    const textures: WebGLTexture[] = [];
    let uniforms: Record<string, WebGLUniformLocation | null> = {};

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, MAX_DPR);
      const w = Math.round(canvas.clientWidth * dpr);
      const h = Math.round(canvas.clientHeight * dpr);
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }
    };

    const draw = (now: number) => {
      if (!program) return;
      resize();
      gl.useProgram(program);
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniform2f(uniforms.uResolution ?? null, canvas.width, canvas.height);
      gl.uniform1f(uniforms.uRadius ?? null, spec.radius(canvas.width, canvas.height));
      gl.uniform1f(uniforms.uRotation ?? null, rotationAt(now, AMBIENT_CYCLE_MS));
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    };

    const loop = () => {
      raf = requestAnimationFrame(loop);
      const now = Date.now();
      // abs(): si el reloj del sistema retrocede, se vuelve a dibujar igualmente.
      if (Math.abs(now - lastDraw) < 1000 / EARTH_MAX_FPS) return;
      lastDraw = now;
      draw(now);
    };

    const start = () => {
      cancelAnimationFrame(raf);
      if (disposed || document.hidden) return;
      if (prefersReducedMotion()) draw(Date.now());
      else loop();
    };

    const init = async () => {
      try {
        const images = await Promise.all(spec.images.map((t) => loadImage(t.url)));
        if (disposed) return;
        // Un triángulo que cubre el lienzo (atributo 0 en todos los programas).
        buffer = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
        gl.enableVertexAttribArray(0);
        gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);

        const samplers: [string, number][] = [];
        images.forEach((img, i) => {
          const tex = gl.createTexture()!;
          textures.push(tex);
          gl.activeTexture(gl.TEXTURE0 + i);
          gl.bindTexture(gl.TEXTURE_2D, tex);
          gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
          gl.generateMipmap(gl.TEXTURE_2D);
          setSampling(gl);
          samplers.push([spec.images[i]!.sampler, i]);
        });
        if (spec.bake) {
          textures.push(bakeSurface(gl, images.length, spec.bake));
          samplers.push(['uSurface', images.length]);
        }

        program = link(gl, spec.fragment);
        gl.useProgram(program);
        const names = ['uResolution', 'uRadius', 'uRotation', 'uTilt', 'uPitch', 'uSun'];
        uniforms = Object.fromEntries(names.map((n) => [n, gl.getUniformLocation(program!, n)]));
        for (const [name, unit] of samplers) gl.uniform1i(gl.getUniformLocation(program, name), unit);
        gl.uniform1f(uniforms.uTilt ?? null, spec.tilt);
        gl.uniform1f(uniforms.uPitch ?? null, spec.pitch);
        gl.uniform3f(uniforms.uSun ?? null, ...SUN_DIRECTION);

        setStatus('ready');
        start();
      } catch (e) {
        console.warn('Planet background disabled:', e);
        if (!disposed) setStatus('fallback');
      }
    };

    const onVisibility = () => start();
    const motionQuery = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
    const motionObserver = new MutationObserver(() => start());
    document.addEventListener('visibilitychange', onVisibility);
    motionQuery?.addEventListener?.('change', start);
    motionObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-motion'] });
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => program && prefersReducedMotion() && draw(Date.now())) : null;
    ro?.observe(canvas);
    void init();

    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      document.removeEventListener('visibilitychange', onVisibility);
      motionQuery?.removeEventListener?.('change', start);
      motionObserver.disconnect();
      ro?.disconnect();
      textures.forEach((t) => gl.deleteTexture(t));
      if (buffer) gl.deleteBuffer(buffer);
      if (program) gl.deleteProgram(program);
    };
  }, [planet]);

  return (
    <div className="rc-planet" data-planet={planet} data-status={status}>
      <canvas ref={canvasRef} className="rc-planet__canvas" data-testid="planet-canvas" data-cycle-ms={AMBIENT_CYCLE_MS} />
      {status !== 'ready' && <div className="rc-planet__fallback" />}
      <div className="rc-planet__sun" />
    </div>
  );
}
