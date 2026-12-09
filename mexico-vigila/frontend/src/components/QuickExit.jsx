/** Salida rápida: reemplaza la página (sin dejarla en el historial) por un sitio neutral. */
export function quickExit() {
  window.location.replace('https://www.google.com/search?q=clima');
}

export default function QuickExit() {
  return (
    <button type="button" className="btn danger" onClick={quickExit} title="Salir rápidamente a una página neutral">
      Salida rápida
    </button>
  );
}
