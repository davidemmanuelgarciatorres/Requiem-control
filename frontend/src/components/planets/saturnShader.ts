/**
 * Saturno en WebGL2, sin imágenes externas.
 *
 * - `SATURN_SURFACE` pinta una sola vez (en la GPU) el mapa equirectangular de las nubes: bandas por latitud
 *   con los colores de las fotografías en color real de la sonda Cassini, turbulencia alargada en el sentido de
 *   los vientos, óvalos de tormenta (que hacen visible el giro) y el vórtice del polo sur, el que queda a la vista.
 * - `SATURN_FRAGMENT` dibuja cada fotograma: el planeta achatado (elipsoide), los anillos con sus límites
 *   reales (C, B, división de Cassini, A y división de Encke), la sombra de los anillos sobre el planeta, la del
 *   planeta sobre los anillos, qué tapa a qué, y la luz púrpura que emite.
 */
import { SATURN_FLATTENING, SATURN_RINGS } from '../../config/ambient';
import { GLSL_COMMON, GLSL_NOISE } from './glsl';

const f = (x: number) => x.toFixed(4);

export const SATURN_SURFACE = `#version 300 es
precision highp float;
uniform vec2 uSize;
out vec4 outColor;
${GLSL_COMMON}
${GLSL_NOISE}

// Bandas (de sur a norte): zonas claras y cinturones más oscuros.
const int STOPS = 14;
const float LAT[STOPS] = float[](-90.0, -74.0, -60.0, -46.0, -36.0, -26.0, -18.0, -9.0, 9.0, 17.0, 27.0, 38.0, 56.0, 90.0);
const vec3 COL[STOPS] = vec3[](
  vec3(0.46, 0.43, 0.40), vec3(0.64, 0.58, 0.48), vec3(0.77, 0.66, 0.48), vec3(0.88, 0.76, 0.55),
  vec3(0.79, 0.64, 0.43), vec3(0.93, 0.82, 0.60), vec3(0.76, 0.58, 0.37), vec3(0.96, 0.88, 0.68),
  vec3(0.97, 0.90, 0.71), vec3(0.77, 0.59, 0.38), vec3(0.93, 0.82, 0.60), vec3(0.82, 0.67, 0.45),
  vec3(0.84, 0.75, 0.57), vec3(0.58, 0.61, 0.63));

vec3 bands(float latDeg) {
  vec3 c = COL[0];
  for (int i = 1; i < STOPS; i++) {
    c = mix(c, COL[i], smoothstep(LAT[i - 1], LAT[i], latDeg));
  }
  // Estrías finas dentro de cada banda.
  return c * (1.0 + 0.02 * sin(latDeg * 1.9) + 0.012 * sin(latDeg * 4.7 + 1.0));
}

// Óvalo de tormenta: 1 en el centro, 0 lejos; a y b en radianes (este-oeste y norte-sur).
float oval(float lat, float lon, float lat0, float lon0, float a, float b) {
  float dl = mod(lon - lon0 + PI, 2.0 * PI) - PI;
  vec2 d = vec2(dl * cos(lat) / a, (lat - lat0) / b);
  return exp(-dot(d, d));
}

void main() {
  vec3 n = texelDir(gl_FragCoord.xy, uSize);
  float lat = asin(n.y);
  float lon = atan(n.x, n.z);
  float latDeg = degrees(lat);

  // Turbulencia: el ruido se estira en la dirección de los vientos (este-oeste).
  vec3 zonal = vec3(n.x * 3.0, n.y * 26.0, n.z * 3.0);
  float warp = fbm(zonal, 5) - 0.5;
  vec3 col = bands(latDeg + warp * 4.0);
  col *= 0.95 + 0.1 * fbm(vec3(n.x * 7.0, n.y * 70.0, n.z * 7.0), 4);

  // Tormentas: óvalos blancos y uno pardo.
  float white = oval(lat, lon, radians(41.0), 0.8, 0.11, 0.035)
    + 0.8 * oval(lat, lon, radians(-35.0), 2.0, 0.045, 0.02)
    + 0.7 * oval(lat, lon, radians(-35.5), -1.4, 0.04, 0.018)
    + 0.6 * oval(lat, lon, radians(-34.0), 3.0, 0.035, 0.016);
  col = mix(col, vec3(0.97, 0.95, 0.88), clamp(white, 0.0, 1.0) * 0.85);
  col = mix(col, vec3(0.55, 0.42, 0.30), oval(lat, lon, radians(-42.0), -2.4, 0.06, 0.025) * 0.6);

  // Vórtice del polo sur (un ciclón con ojo, como el que fotografió Cassini).
  if (n.y < 0.0) {
    float rp = length(n.xz);
    col *= 0.88 + 0.12 * smoothstep(0.05, 0.2, rp);
    col = mix(col, vec3(0.36, 0.31, 0.27), 1.0 - smoothstep(0.012, 0.035, rp));
  }
  outColor = vec4(clamp(col, 0.0, 1.0), 1.0);
}
`;

export const SATURN_FRAGMENT = `#version 300 es
precision highp float;

uniform sampler2D uSurface; // nubes (mapa equirectangular generado al iniciar)
uniform vec2  uResolution;
uniform float uRadius;      // radio ecuatorial en píxeles
uniform float uRotation;    // radianes
uniform float uTilt;        // inclinación axial
uniform float uPitch;       // polo hacia el observador
uniform vec3  uSun;         // dirección al sol (espacio de vista)

out vec4 outColor;
${GLSL_COMMON}

const float FLAT = ${f(SATURN_FLATTENING)};
const float C_IN = ${f(SATURN_RINGS.cInner)};
const float B_IN = ${f(SATURN_RINGS.bInner)};
const float CAS_IN = ${f(SATURN_RINGS.cassiniInner)};
const float CAS_OUT = ${f(SATURN_RINGS.cassiniOuter)};
const float ENCKE = ${f(SATURN_RINGS.encke)};
const float A_OUT = ${f(SATURN_RINGS.aOuter)};
const vec3 GLOW = vec3(0.66, 0.42, 1.0); // la luz púrpura que emite

float bandMask(float x, float lo, float hi, float aa) {
  return smoothstep(lo - aa, lo + aa, x) * (1.0 - smoothstep(hi - aa, hi + aa, x));
}

// Estructura fina de los anillos (cientos de anillos estrechos): ruido 1D por octavas que se apaga cuando un
// píxel abarca varias celdas (sin efecto moiré). Resultado aproximado en [-1, 1].
float hash11(float x) {
  x = fract(x * 0.1031);
  x *= x + 33.33;
  x *= x + x;
  return fract(x);
}
float noise1(float x) {
  float i = floor(x);
  float t = fract(x);
  return mix(hash11(i), hash11(i + 1.0), t * t * (3.0 - 2.0 * t));
}
float ringlets(float rho, float aa) {
  float s = 0.0;
  float freq = 38.0;
  float amp = 0.55;
  for (int i = 0; i < 5; i++) {
    float fade = 1.0 - smoothstep(0.2, 0.7, aa * freq);
    s += amp * fade * (noise1(rho * freq + float(i) * 17.3) * 2.0 - 1.0);
    freq *= 2.3;
    amp *= 0.72;
  }
  return s;
}

// Color (rgb) y opacidad (a) de los anillos a la distancia rho del centro, en radios ecuatoriales.
vec4 ringAt(float rho, float aa) {
  float c = bandMask(rho, C_IN, B_IN, aa);
  float b = bandMask(rho, B_IN, CAS_IN, aa);
  float cas = bandMask(rho, CAS_IN, CAS_OUT, aa);
  float a = bandMask(rho, CAS_OUT, A_OUT, aa);
  float m = c + b + cas + a;
  if (m <= 0.0) return vec4(0.0);
  float tB = clamp((rho - B_IN) / (CAS_IN - B_IN), 0.0, 1.0);
  float detail = ringlets(rho, aa);
  float opacity = c * (0.10 + 0.08 * smoothstep(C_IN, B_IN, rho))
    + b * mix(0.55, 0.95, smoothstep(0.0, 0.35, tB))
    + cas * 0.05
    + a * 0.6;
  opacity *= 1.0 + 0.3 * detail;
  opacity *= 1.0 - 0.85 * (1.0 - smoothstep(0.0, 0.0027 + aa, abs(rho - ENCKE))); // división de Encke
  vec3 col = (c * vec3(0.52, 0.47, 0.41)
    + b * mix(vec3(0.82, 0.73, 0.58), vec3(0.96, 0.88, 0.73), tB)
    + cas * vec3(0.42, 0.39, 0.35)
    + a * vec3(0.82, 0.76, 0.65)) / m;
  return vec4(col * (1.0 + 0.12 * detail), clamp(opacity, 0.0, 0.97));
}

void main() {
  vec2 p = (gl_FragCoord.xy - 0.5 * uResolution) / uRadius;
  mat3 toPlanet = rotZ(uTilt) * rotX(uPitch); // vista → planeta (sin el giro diario)
  vec3 ro = toPlanet * vec3(p, 4.0);           // rayo paralelo desde delante de todo
  vec3 rd = toPlanet * vec3(0.0, 0.0, -1.0);
  vec3 sun = toPlanet * normalize(uSun);
  vec3 toViewer = -rd;
  float k = 1.0 / (1.0 - FLAT);

  // Planeta achatado: se escala el eje polar para intersecar una esfera unitaria.
  vec3 so = vec3(ro.x, ro.y * k, ro.z);
  vec3 sd = vec3(rd.x, rd.y * k, rd.z);
  float qa = dot(sd, sd);
  float qb = dot(so, sd);
  float qc = dot(so, so) - 1.0;
  float disc = qb * qb - qa * qc;
  float m = length(so - (qb / qa) * sd);        // distancia mínima del rayo al centro (1 = silueta)
  float tP = (-qb - sqrt(max(disc, 0.0))) / qa;
  float cover = 1.0 - smoothstep(1.0 - 0.75 / uRadius, 1.0 + 0.75 / uRadius, m);

  // Plano de los anillos (el ecuador).
  float tR = abs(rd.y) > 1e-4 ? -ro.y / rd.y : -1.0;
  vec3 hr = ro + tR * rd;
  float rho = length(hr.xz);
  float aa = max(fwidth(rho), 1e-4);

  // Superficie: se muestrea en todos los píxeles (las derivadas necesitan flujo uniforme).
  vec3 ps = so + tP * sd;
  vec3 pos = vec3(ps.x, ps.y / k, ps.z);
  vec3 nrm = normalize(vec3(ps.x, ps.y * k, ps.z));
  vec3 surf = sampleEq(uSurface, rotY(-uRotation) * normalize(pos)).rgb;

  // Planeta: luz del sol, oscurecimiento del borde y sombra de los anillos.
  float diffuse = max(dot(nrm, sun), 0.0);
  float mu = max(dot(nrm, toViewer), 0.0);
  float ringShadow = 0.0;
  if (abs(sun.y) > 1e-3) {
    float s = -pos.y / sun.y;
    if (s > 0.0) ringShadow = ringAt(length((pos + s * sun).xz), 0.004).a;
  }
  float light = pow(diffuse, 0.85) * (0.55 + 0.45 * pow(mu, 0.35)) * (1.0 - 0.88 * ringShadow);
  vec3 planet = surf * (0.03 + 1.1 * light) + GLOW * pow(1.0 - mu, 3.0) * 0.35;

  // Anillos: lado iluminado o a contraluz, y la sombra del planeta.
  vec4 ring = vec4(0.0);
  if (tR > 0.0 && rho > C_IN - 2.0 * aa && rho < A_OUT + 2.0 * aa) {
    vec4 rc = ringAt(rho, aa);
    vec3 so2 = vec3(hr.x, hr.y * k, hr.z);
    vec3 sd2 = vec3(sun.x, sun.y * k, sun.z);
    float t2 = -dot(so2, sd2) / dot(sd2, sd2);
    float m2 = length(so2 + max(t2, 0.0) * sd2);
    float shadow = t2 > 0.0 ? 1.0 - smoothstep(0.99, 1.01, m2) : 0.0;
    float elev = sqrt(abs(sun.y));
    float bright = sign(sun.y) == sign(toViewer.y) ? 0.35 + 0.85 * elev : (0.15 + 0.9 * (1.0 - rc.a)) * elev;
    ring = vec4(rc.rgb * bright * (1.0 - 0.94 * shadow) * rc.a, rc.a);
  }

  // Lo que está delante tapa a lo de atrás (colores premultiplicados).
  vec4 body = vec4(planet, 1.0) * cover;
  vec4 col = (tR > 0.0 && tR < tP) || cover <= 0.0 ? ring + body * (1.0 - ring.a) : body + ring * (1.0 - body.a);

  // Halo púrpura alrededor del planeta, por debajo de todo; se apaga antes del borde del lienzo.
  float edgeFade = 1.0 - smoothstep(0.85, 1.0, length((gl_FragCoord.xy - 0.5 * uResolution) / (0.5 * uResolution)));
  float d = max(m - 1.0, 0.0);
  float halo = (exp(-d * 7.0) * 0.38 + exp(-d * 2.2) * 0.1) * (1.0 - cover) * edgeFade;
  col += vec4(GLOW * halo, halo) * (1.0 - col.a);
  outColor = col;
}
`;
