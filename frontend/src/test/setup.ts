import '@testing-library/jest-dom/vitest';
import { cleanup, configure } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

// Las secciones se cargan al abrirlas (React.lazy): con todos los archivos de prueba en paralelo, la primera vez que
// se abre una sección grande (la hoja de cálculo) Vitest todavía la está compilando. Se espera hasta 3 s.
configure({ asyncUtilTimeout: 3000 });

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

// jsdom no implementa scrollTo; el shell lo usa al cambiar de ruta.
window.scrollTo = (() => undefined) as typeof window.scrollTo;

afterEach(() => {
  vi.unstubAllGlobals();
});

// jsdom no implementa WebGL: el globo usa su respaldo estático en las pruebas unitarias.
HTMLCanvasElement.prototype.getContext = (() => null) as typeof HTMLCanvasElement.prototype.getContext;
