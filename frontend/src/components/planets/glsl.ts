/**
 * Piezas GLSL (WebGL2) compartidas por los planetas del fondo: el triángulo que cubre el lienzo, las rotaciones,
 * el muestreo de mapas equirectangulares y el ruido con el que se generan las superficies de Saturno y Marte.
 */
export const VERTEX_SHADER = `#version 300 es
layout(location = 0) in vec2 aPos;
void main() { gl_Position = vec4(aPos, 0.0, 1.0); }
`;

export const GLSL_COMMON = `
const float PI = 3.14159265359;

mat3 rotX(float a) { float c = cos(a), s = sin(a); return mat3(1.0, 0.0, 0.0, 0.0, c, s, 0.0, -s, c); }
mat3 rotY(float a) { float c = cos(a), s = sin(a); return mat3(c, 0.0, -s, 0.0, 1.0, 0.0, s, 0.0, c); }
mat3 rotZ(float a) { float c = cos(a), s = sin(a); return mat3(c, s, 0.0, -s, c, 0.0, 0.0, 0.0, 1.0); }

// Coordenadas del mapa equirectangular y sus derivadas en pantalla, sin costura en el antimeridiano
// (gradientes elegidos a mano).
void eqCoords(vec3 n, out vec2 uv, out vec2 dx, out vec2 dy) {
  float u = atan(n.x, n.z) / (2.0 * PI) + 0.5;
  float v = 0.5 - asin(clamp(n.y, -1.0, 1.0)) / PI;
  float u2 = fract(u + 0.5) - 0.5;
  dx = vec2(dFdx(u), dFdx(v));
  dy = vec2(dFdy(u), dFdy(v));
  vec2 dx2 = vec2(dFdx(u2), dx.y);
  vec2 dy2 = vec2(dFdy(u2), dy.y);
  if (dot(dx2, dx2) + dot(dy2, dy2) < dot(dx, dx) + dot(dy, dy)) { dx = dx2; dy = dy2; }
  uv = vec2(u, v);
}

vec4 sampleEq(sampler2D tex, vec3 n) {
  vec2 uv, dx, dy;
  eqCoords(n, uv, dx, dy);
  return textureGrad(tex, uv, dx, dy);
}
`;

/**
 * Ruido de gradiente 3D y fbm. Se evalúa sobre la esfera (no sobre el mapa), así que la superficie no tiene
 * costuras ni se deforma en los polos.
 */
export const GLSL_NOISE = `
vec3 hash33(vec3 p) {
  p = fract(p * vec3(0.1031, 0.1030, 0.0973));
  p += dot(p, p.yxz + 33.33);
  return fract((p.xxy + p.yxx) * p.zyx);
}
float hash13(vec3 p) {
  p = fract(p * 0.1031);
  p += dot(p, p.zyx + 31.32);
  return fract((p.x + p.y) * p.z);
}
float gnoise(vec3 p) {
  vec3 i = floor(p);
  vec3 f = fract(p);
  vec3 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  #define G(o) dot(hash33(i + o) * 2.0 - 1.0, f - o)
  float n = mix(
    mix(mix(G(vec3(0, 0, 0)), G(vec3(1, 0, 0)), u.x), mix(G(vec3(0, 1, 0)), G(vec3(1, 1, 0)), u.x), u.y),
    mix(mix(G(vec3(0, 0, 1)), G(vec3(1, 0, 1)), u.x), mix(G(vec3(0, 1, 1)), G(vec3(1, 1, 1)), u.x), u.y),
    u.z);
  #undef G
  return n;
}
// fbm en [0, 1] aproximadamente.
float fbm(vec3 p, int octaves) {
  float sum = 0.0, amp = 0.5, norm = 0.0;
  for (int i = 0; i < 8; i++) {
    if (i >= octaves) break;
    sum += amp * gnoise(p);
    norm += amp;
    p = p * 2.03 + vec3(1.7, 9.2, 3.1);
    amp *= 0.5;
  }
  return 0.5 + 0.75 * sum / norm;
}
// Punto de la esfera unitaria para una latitud y longitud en grados (mismo mapa que sampleEq).
vec3 dirOf(float latDeg, float lonDeg) {
  float la = radians(latDeg), lo = radians(lonDeg);
  return vec3(cos(la) * sin(lo), sin(la), cos(la) * cos(lo));
}
// Punto de la esfera que corresponde a un texel del mapa equirectangular (fila 0 = polo norte).
vec3 texelDir(vec2 fragCoord, vec2 size) {
  vec2 uv = fragCoord / size;
  float lat = (0.5 - uv.y) * PI;
  float lon = (uv.x - 0.5) * 2.0 * PI;
  return vec3(cos(lat) * sin(lon), sin(lat), cos(lat) * cos(lon));
}
`;
