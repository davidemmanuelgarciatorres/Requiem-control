/** Insertar → Símbolo: los símbolos que ofrece el cuadro, por grupo, con su nombre en español e inglés (para buscar). */

export type SymbolGroup = 'common' | 'currency' | 'arrows' | 'math' | 'greek' | 'punctuation' | 'shapes';
export type SymbolInfo = { ch: string; es: string; en: string };

const S = (ch: string, es: string, en: string): SymbolInfo => ({ ch, es, en });

export const SYMBOLS: Record<SymbolGroup, SymbolInfo[]> = {
  common: [
    S('©', 'derechos de autor', 'copyright'), S('®', 'marca registrada', 'registered'), S('™', 'marca comercial', 'trade mark'),
    S('§', 'sección', 'section'), S('¶', 'párrafo', 'pilcrow paragraph'), S('°', 'grado', 'degree'), S('±', 'más menos', 'plus minus'),
    S('×', 'multiplicación', 'multiplication times'), S('÷', 'división', 'division'), S('‰', 'por mil', 'per mille'),
    S('µ', 'micro', 'micro'), S('•', 'viñeta', 'bullet'), S('…', 'puntos suspensivos', 'ellipsis'), S('№', 'número', 'numero sign'),
    S('℃', 'grados Celsius', 'degree celsius'), S('℉', 'grados Fahrenheit', 'degree fahrenheit'), S('ª', 'ordinal femenino', 'feminine ordinal'),
    S('º', 'ordinal masculino', 'masculine ordinal'), S('½', 'un medio', 'one half'), S('¼', 'un cuarto', 'one quarter'),
    S('¾', 'tres cuartos', 'three quarters'), S('¹', 'superíndice uno', 'superscript one'), S('²', 'superíndice dos', 'superscript two'),
    S('³', 'superíndice tres', 'superscript three'),
  ],
  currency: [
    S('$', 'peso o dólar', 'dollar peso'), S('¢', 'centavo', 'cent'), S('€', 'euro', 'euro'), S('£', 'libra', 'pound'),
    S('¥', 'yen', 'yen yuan'), S('₩', 'won', 'won'), S('₹', 'rupia india', 'indian rupee'), S('₽', 'rublo', 'ruble'),
    S('₱', 'peso filipino', 'peso philippine'), S('₡', 'colón', 'colon'), S('₲', 'guaraní', 'guarani'), S('₴', 'grivna', 'hryvnia'),
    S('₺', 'lira turca', 'turkish lira'), S('₿', 'bitcóin', 'bitcoin'), S('¤', 'moneda', 'currency sign'),
  ],
  arrows: [
    S('←', 'flecha izquierda', 'left arrow'), S('↑', 'flecha arriba', 'up arrow'), S('→', 'flecha derecha', 'right arrow'),
    S('↓', 'flecha abajo', 'down arrow'), S('↔', 'flecha izquierda derecha', 'left right arrow'), S('↕', 'flecha arriba abajo', 'up down arrow'),
    S('↖', 'flecha arriba izquierda', 'north west arrow'), S('↗', 'flecha arriba derecha', 'north east arrow'),
    S('↘', 'flecha abajo derecha', 'south east arrow'), S('↙', 'flecha abajo izquierda', 'south west arrow'),
    S('⇐', 'flecha doble izquierda', 'left double arrow'), S('⇒', 'flecha doble derecha', 'right double arrow implies'),
    S('⇔', 'flecha doble izquierda derecha', 'left right double arrow'), S('⇑', 'flecha doble arriba', 'up double arrow'),
    S('⇓', 'flecha doble abajo', 'down double arrow'), S('↻', 'flecha circular', 'clockwise arrow'), S('➜', 'flecha gruesa derecha', 'heavy right arrow'),
    S('▲', 'triángulo arriba', 'up triangle'), S('▼', 'triángulo abajo', 'down triangle'),
  ],
  math: [
    S('≠', 'distinto', 'not equal'), S('≈', 'aproximadamente', 'almost equal'), S('≡', 'idéntico', 'identical'),
    S('≤', 'menor o igual', 'less than or equal'), S('≥', 'mayor o igual', 'greater than or equal'), S('∞', 'infinito', 'infinity'),
    S('√', 'raíz cuadrada', 'square root'), S('∑', 'sumatoria', 'summation sigma'), S('∏', 'productoria', 'product'),
    S('∫', 'integral', 'integral'), S('∂', 'derivada parcial', 'partial differential'), S('∆', 'incremento', 'increment delta'),
    S('∇', 'nabla', 'nabla'), S('∈', 'pertenece', 'element of'), S('∉', 'no pertenece', 'not an element of'),
    S('∩', 'intersección', 'intersection'), S('∪', 'unión', 'union'), S('⊂', 'subconjunto', 'subset'), S('⊃', 'superconjunto', 'superset'),
    S('∀', 'para todo', 'for all'), S('∃', 'existe', 'there exists'), S('∅', 'conjunto vacío', 'empty set'), S('¬', 'negación', 'not sign'),
    S('∧', 'y lógico', 'logical and'), S('∨', 'o lógico', 'logical or'), S('∝', 'proporcional', 'proportional'), S('∠', 'ángulo', 'angle'),
    S('⊥', 'perpendicular', 'perpendicular'), S('∥', 'paralelo', 'parallel'), S('⅓', 'un tercio', 'one third'), S('⅔', 'dos tercios', 'two thirds'),
    S('ⁿ', 'superíndice n', 'superscript n'), S('∴', 'por lo tanto', 'therefore'),
  ],
  greek: [
    S('α', 'alfa', 'alpha'), S('β', 'beta', 'beta'), S('γ', 'gamma', 'gamma'), S('δ', 'delta', 'delta'), S('ε', 'épsilon', 'epsilon'),
    S('ζ', 'dseta', 'zeta'), S('η', 'eta', 'eta'), S('θ', 'theta', 'theta'), S('ι', 'iota', 'iota'), S('κ', 'kappa', 'kappa'),
    S('λ', 'lambda', 'lambda'), S('μ', 'mi', 'mu'), S('ν', 'ni', 'nu'), S('ξ', 'xi', 'xi'), S('π', 'pi', 'pi'), S('ρ', 'ro', 'rho'),
    S('σ', 'sigma', 'sigma'), S('τ', 'tau', 'tau'), S('υ', 'ípsilon', 'upsilon'), S('φ', 'fi', 'phi'), S('χ', 'ji', 'chi'),
    S('ψ', 'psi', 'psi'), S('ω', 'omega', 'omega'), S('Γ', 'gamma mayúscula', 'capital gamma'), S('Δ', 'delta mayúscula', 'capital delta'),
    S('Θ', 'theta mayúscula', 'capital theta'), S('Λ', 'lambda mayúscula', 'capital lambda'), S('Π', 'pi mayúscula', 'capital pi'),
    S('Σ', 'sigma mayúscula', 'capital sigma'), S('Φ', 'fi mayúscula', 'capital phi'), S('Ψ', 'psi mayúscula', 'capital psi'),
    S('Ω', 'omega mayúscula', 'capital omega ohm'),
  ],
  punctuation: [
    S('«', 'comillas angulares de apertura', 'left guillemet'), S('»', 'comillas angulares de cierre', 'right guillemet'),
    S('“', 'comillas dobles de apertura', 'left double quotation'), S('”', 'comillas dobles de cierre', 'right double quotation'),
    S('‘', 'comilla simple de apertura', 'left single quotation'), S('’', 'comilla simple de cierre apóstrofo', 'right single quotation apostrophe'),
    S('¡', 'exclamación de apertura', 'inverted exclamation'), S('¿', 'interrogación de apertura', 'inverted question'),
    S('–', 'raya corta', 'en dash'), S('—', 'raya', 'em dash'), S('·', 'punto medio', 'middle dot'), S('†', 'cruz daga', 'dagger'),
    S('‡', 'cruz doble', 'double dagger'), S('′', 'prima minutos', 'prime minutes'), S('″', 'doble prima segundos', 'double prime seconds'),
    S('‹', 'comilla angular simple de apertura', 'single left angle quotation'), S('›', 'comilla angular simple de cierre', 'single right angle quotation'),
  ],
  shapes: [
    S('✓', 'palomita', 'check mark'), S('✔', 'palomita gruesa', 'heavy check mark'), S('✗', 'tache', 'ballot x'),
    S('✘', 'tache grueso', 'heavy ballot x'), S('☐', 'casilla vacía', 'ballot box'), S('☑', 'casilla marcada', 'ballot box with check'),
    S('☒', 'casilla con tache', 'ballot box with x'), S('★', 'estrella', 'black star'), S('☆', 'estrella vacía', 'white star'),
    S('●', 'círculo', 'black circle'), S('○', 'círculo vacío', 'white circle'), S('■', 'cuadrado', 'black square'),
    S('□', 'cuadrado vacío', 'white square'), S('◆', 'rombo', 'black diamond'), S('◇', 'rombo vacío', 'white diamond'),
    S('△', 'triángulo vacío', 'white up triangle'), S('▽', 'triángulo vacío abajo', 'white down triangle'), S('♠', 'pica', 'spade'),
    S('♣', 'trébol', 'club'), S('♥', 'corazón', 'heart'), S('♦', 'diamante', 'diamond suit'), S('☎', 'teléfono', 'telephone'),
    S('✉', 'sobre', 'envelope'), S('☀', 'sol', 'sun'), S('☁', 'nube', 'cloud'), S('⚠', 'advertencia', 'warning'),
  ],
};

export const SYMBOL_GROUPS = Object.keys(SYMBOLS) as SymbolGroup[];

/** El código Unicode como lo muestra Excel (U+00A9). */
export const codeOf = (ch: string) => `U+${(ch.codePointAt(0) ?? 0).toString(16).toUpperCase().padStart(4, '0')}`;

const fold = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

/** Los símbolos que coinciden con lo buscado: el símbolo mismo, su código (U+00A9 o 00a9) o una parte de su nombre (sin
 * acentos ni mayúsculas, en los dos idiomas). Sin búsqueda, los del grupo. */
export function findSymbols(query: string, group: SymbolGroup): SymbolInfo[] {
  const q = query.trim();
  if (!q) return SYMBOLS[group];
  const all = SYMBOL_GROUPS.flatMap((g) => SYMBOLS[g]);
  const code = /^(?:u\+)?([0-9a-f]{4,5})$/i.exec(q);
  if (code) {
    const cp = parseInt(code[1]!, 16);
    const known = all.filter((x) => x.ch.codePointAt(0) === cp);
    // Un código que no está en la lista también sirve (como el cuadro «Código de carácter» de Excel).
    if (known.length) return known;
    if (cp >= 0x20 && cp <= 0x10ffff && !(cp >= 0xd800 && cp <= 0xdfff)) return [S(String.fromCodePoint(cp), codeOf(String.fromCodePoint(cp)), codeOf(String.fromCodePoint(cp)))];
    return [];
  }
  const f = fold(q);
  const seen = new Set<string>();
  return all.filter((x) => {
    if (seen.has(x.ch)) return false;
    const hit = x.ch === q || fold(x.es).includes(f) || fold(x.en).includes(f);
    if (hit) seen.add(x.ch);
    return hit;
  });
}

/** Los usados hace poco (los últimos 16, el más reciente primero). */
export const remember = (recent: string[], ch: string) => [ch, ...recent.filter((x) => x !== ch)].slice(0, 16);
