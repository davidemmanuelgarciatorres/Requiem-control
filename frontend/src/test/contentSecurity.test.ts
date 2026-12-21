import { describe, expect, it } from 'vitest';
import indexHtml from '../../index.html?raw';
import nginxConf from '../../nginx.conf?raw';

// La CSP de producción (nginx) solo permite scripts del propio sitio. Un script en línea en index.html funciona en
// desarrollo y en las pruebas e2e (vite preview no envía CSP), pero el navegador lo bloquea en producción.
describe('content security policy', () => {
  it('index.html has no inline executable scripts', () => {
    const scripts = [...indexHtml.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)];
    expect(scripts.length).toBeGreaterThan(0);
    for (const [, attrs = '', body = ''] of scripts) {
      const dataBlock = /type="application\/ld\+json"/.test(attrs);
      if (!dataBlock) expect({ attrs, body: body.trim() }).toEqual({ attrs, body: '' });
      if (!dataBlock) expect(attrs).toMatch(/\bsrc="\//);
    }
    expect(indexHtml).not.toMatch(/\son[a-z]+="/i); // sin manejadores en línea (onload=, onclick=…)
  });

  it('nginx keeps script-src self-only on every CSP header', () => {
    const csps = [...nginxConf.matchAll(/Content-Security-Policy "([^"]+)"/g)].map((m) => m[1]);
    expect(csps.length).toBeGreaterThan(0);
    for (const csp of csps) {
      expect(csp).toMatch(/script-src 'self';/);
      expect(csp).not.toMatch(/unsafe-inline[^;]*;?\s*$|script-src[^;]*unsafe/);
      expect(csp).toMatch(/frame-ancestors 'none'/);
    }
  });
});
