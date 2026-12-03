/**
 * Marte en WebGL2, sin imágenes externas.
 *
 * - `MARS_SURFACE` pinta una sola vez (en la GPU) el mapa equirectangular: ocres y óxidos, las regiones oscuras
 *   de albedo (una franja al sur del ecuador y las llanuras del norte), las cuencas de Hellas, Argyre e Isidis,
 *   los volcanes de Tharsis con el monte Olimpo, Valles Marineris, cráteres y los casquetes polares. En el canal
 *   alfa guarda la altura del relieve.
 * - `MARS_FRAGMENT` dibuja cada fotograma: la esfera girando, el relieve iluminado por el sol (la pendiente de la
 *   altura inclina la normal), la bruma rojiza del borde y la luz que emite.
 */
import { GLSL_COMMON, GLSL_NOISE } from './glsl';

export const MARS_SURFACE = `#version 300 es
precision highp float;
uniform vec2 uSize;
out vec4 outColor;
${GLSL_COMMON}
${GLSL_NOISE}

// Ángulo (radianes) entre dos puntos de la esfera.
float arc(vec3 a, vec3 b) { return acos(clamp(dot(a, b), -1.0, 1.0)); }
// Cuenca circular: 1 dentro, 0 fuera, con borde suave.
float basin(vec3 n, vec3 c, float radius, float soft) { return 1.0 - smoothstep(radius - soft, radius + soft, arc(n, c)); }
// Volcán: cono suave.
float cone(vec3 n, vec3 c, float radius) { return pow(max(0.0, 1.0 - arc(n, c) / radius), 1.6); }

// Campo de cráteres (uno por celda, no en todas): x = altura, y = cambio de albedo. Bordes suaves: desde lejos
// solo se distinguen los grandes.
vec2 craters(vec3 p, float density) {
  vec3 i = floor(p);
  vec3 fr = fract(p);
  vec2 acc = vec2(0.0);
  for (int z = -1; z <= 1; z++)
  for (int y = -1; y <= 1; y++)
  for (int x = -1; x <= 1; x++) {
    vec3 g = vec3(float(x), float(y), float(z));
    if (hash13(i + g + 41.0) > density) continue;
    vec3 c = g + hash33(i + g) - fr;
    float rr = 0.15 + 0.3 * hash13(i + g + 17.0);
    float d = length(c) / rr;
    if (d > 2.0) continue;
    float bowl = -(1.0 - smoothstep(0.0, 1.0, d)) ;
    float rim = exp(-pow((d - 1.0) / 0.32, 2.0));
    acc += vec2((bowl * 0.55 + rim * 0.3) * rr, rim * 0.08 - (1.0 - smoothstep(0.2, 1.0, d)) * 0.06);
  }
  return acc;
}

void main() {
  vec3 n = texelDir(gl_FragCoord.xy, uSize);
  float latDeg = degrees(asin(n.y));
  float lonDeg = degrees(atan(n.x, n.z));

  // Formas grandes de albedo (dominio deformado: bordes orgánicos). Las regiones oscuras se concentran en una
  // franja al sur del ecuador (Mare Erythraeum, Sinus Meridiani, Syrtis Major) y en las llanuras del norte.
  vec3 q = n * 1.6;
  vec3 w = vec3(fbm(q + vec3(1.3, 0.0, 0.0), 4), fbm(q + vec3(5.2, 1.3, 2.8), 4), fbm(q + vec3(2.1, 7.7, 4.4), 4));
  float big = fbm(q * 1.3 + 2.4 * w, 6);
  float belt = exp(-pow((latDeg + 14.0) / 19.0, 2.0)) + 0.6 * exp(-pow((latDeg - 50.0) / 12.0, 2.0));
  float dark = smoothstep(0.46, 0.57, big + 0.22 * belt - 0.07);
  dark *= 1.0 - 0.85 * basin(n, dirOf(5.0, -110.0), radians(30.0), radians(12.0)); // Tharsis, clara

  float mid = fbm(n * 5.0 + 3.0, 5);
  vec3 col = mix(vec3(0.84, 0.53, 0.31), vec3(0.72, 0.39, 0.21), smoothstep(0.38, 0.62, mid));
  col = mix(col, vec3(0.44, 0.25, 0.15), dark * 0.88);
  col *= 0.86 + 0.28 * fbm(n * 9.0 + 7.0, 4); // vetas y manchas de polvo

  // Cuencas de impacto cubiertas de polvo claro.
  float hellas = basin(n, dirOf(-42.0, 70.0), radians(19.0), radians(5.0));
  float argyre = basin(n, dirOf(-50.0, -43.0), radians(9.0), radians(3.0));
  float isidis = basin(n, dirOf(13.0, 88.0), radians(8.0), radians(3.0));
  col = mix(col, vec3(0.88, 0.62, 0.40), max(hellas, argyre) * 0.75);
  col = mix(col, vec3(0.80, 0.54, 0.33), isidis * 0.5);

  // Relieve: cráteres grandes (más en las tierras altas del sur), volcanes y el cañón.
  float south = 1.0 - smoothstep(-0.15, 0.25, n.y);
  vec2 c1 = craters(n * 7.0, 0.22);
  float height = 0.5 + c1.x * (0.35 + 0.65 * south);
  col *= 1.0 + c1.y * (0.4 + 0.6 * south);
  height -= 0.12 * hellas + 0.08 * argyre;
  height += 0.3 * cone(n, dirOf(18.4, -134.0), radians(5.5));
  height += 0.18 * (cone(n, dirOf(-0.8, -120.5), radians(3.0)) + cone(n, dirOf(1.6, -112.6), radians(3.0))
    + cone(n, dirOf(11.0, -104.0), radians(3.0)));
  float vm = clamp((lonDeg + 110.0) / 70.0, 0.0, 1.0);
  float canyon = exp(-pow((latDeg - (-8.0 + 4.0 * sin(vm * 3.0))) / 2.0, 2.0))
    * smoothstep(-112.0, -106.0, lonDeg) * (1.0 - smoothstep(-44.0, -38.0, lonDeg))
    * (0.45 + 0.55 * fbm(n * 18.0, 3)); // irregular a lo largo
  height -= canyon * 0.16;
  col *= 1.0 - canyon * 0.22;

  // Polvo fino.
  col *= 0.94 + 0.12 * fbm(n * 24.0, 4);

  // Casquetes polares de hielo (el del sur, más pequeño y desplazado).
  float northCap = smoothstep(77.0, 81.0, latDeg + 6.0 * (fbm(n * 6.0, 4) - 0.5));
  float southCap = basin(n, dirOf(-87.0, -40.0), radians(5.5), radians(1.5));
  col = mix(col, vec3(0.95, 0.94, 0.92), max(northCap, southCap));

  outColor = vec4(clamp(col, 0.0, 1.0), clamp(height, 0.0, 1.0));
}
`;

export const MARS_FRAGMENT = `#version 300 es
precision highp float;

uniform sampler2D uSurface; // rgb = superficie, a = altura (mapa generado al iniciar)
uniform vec2  uResolution;
uniform float uRadius;      // radio en píxeles
uniform float uRotation;    // radianes
uniform float uTilt;        // inclinación axial
uniform float uPitch;       // polo hacia el observador
uniform vec3  uSun;         // dirección al sol (espacio de vista)

out vec4 outColor;
${GLSL_COMMON}

const vec3 DUST = vec3(1.0, 0.52, 0.27); // polvo en suspensión: la luz rojiza que emite
const float BUMP = 0.05;

void main() {
  vec2 p = (gl_FragCoord.xy - 0.5 * uResolution) / uRadius;
  float r = length(p);
  vec3 sun = normalize(uSun);

  // Se evalúa en todos los píxeles: las derivadas necesitan flujo uniforme.
  vec3 n = vec3(p, sqrt(max(1.0 - r * r, 0.0)));
  mat3 toPlanet = rotY(-uRotation) * rotZ(uTilt) * rotX(uPitch);
  vec3 e = toPlanet * normalize(n);
  vec2 uv, dx, dy;
  eqCoords(e, uv, dx, dy);
  vec4 s = textureGrad(uSurface, uv, dx, dy);

  // Relieve: pendiente de la altura en el mapa (diferencias centradas, al tamaño del píxel) → normal inclinada.
  vec2 du = max(1.0 / vec2(textureSize(uSurface, 0)), vec2(max(abs(dx.x), abs(dy.x)), max(abs(dx.y), abs(dy.y))));
  float dhdu = (textureGrad(uSurface, uv + vec2(du.x, 0.0), dx, dy).a - textureGrad(uSurface, uv - vec2(du.x, 0.0), dx, dy).a) / (2.0 * du.x);
  float dhdv = (textureGrad(uSurface, uv + vec2(0.0, du.y), dx, dy).a - textureGrad(uSurface, uv - vec2(0.0, du.y), dx, dy).a) / (2.0 * du.y);
  float lat = asin(clamp(e.y, -1.0, 1.0));
  float lon = atan(e.x, e.z);
  vec3 east = vec3(cos(lon), 0.0, -sin(lon));
  vec3 north = vec3(-sin(lat) * sin(lon), cos(lat), -sin(lat) * cos(lon));
  vec3 grad = east * (dhdu / (2.0 * PI)) / max(cos(lat), 0.08) - north * (dhdv / PI);
  vec3 nb = transpose(toPlanet) * normalize(e - BUMP * grad); // de vuelta al espacio de la vista

  // Halo de polvo (también da el color del borde antialias); se apaga antes del borde del lienzo.
  float lit = clamp(dot(normalize(vec3(p, 0.0)), sun) * 0.5 + 0.55, 0.0, 1.0);
  float rim = 0.5 * min(uResolution.x, uResolution.y) / uRadius;
  float halo = exp(-max(r - 1.0, 0.0) * 16.0) * (0.3 + 0.7 * lit) * 0.6 * (1.0 - smoothstep(1.0 + 0.7 * (rim - 1.0), rim, r));
  vec4 haloC = vec4(DUST * halo, halo);
  if (r > 1.0) {
    outColor = haloC;
    return;
  }

  float diffuse = max(dot(nb, sun), 0.0);
  vec3 col = s.rgb * (0.025 + 1.2 * pow(diffuse, 0.9));
  // Atmósfera delgada: bruma rojiza en el borde iluminado.
  float mu = max(n.z, 0.0);
  col += DUST * pow(1.0 - mu, 3.0) * 0.45 * smoothstep(-0.2, 0.6, dot(n, sun));

  float edge = 1.0 - smoothstep(1.0 - 2.0 / uRadius, 1.0, r);
  outColor = vec4(col, 1.0) * edge + haloC * (1.0 - edge);
}
`;
