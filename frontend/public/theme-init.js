// Aplica el tema claro antes de pintar (evita un destello oscuro). Archivo aparte, no en línea:
// la política de seguridad de contenido (script-src 'self') bloquea los scripts en línea.
try {
  if (localStorage.getItem('rc.theme') === 'light') {
    document.documentElement.dataset.theme = 'light';
    document.querySelector('meta[name="color-scheme"]').setAttribute('content', 'light');
    document.querySelector('meta[name="theme-color"]').setAttribute('content', '#f4f5f7');
  }
} catch (e) {
  // Sin almacenamiento local: se queda el tema oscuro.
}
