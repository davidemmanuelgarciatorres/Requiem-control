import { usePreferences } from '../../app/preferences';
import { AMBIENT_CYCLE_SECONDS } from '../../config/ambient';
import { PlanetGlobe } from '../planets/PlanetGlobe';

/**
 * Fondo ambiental: campo estelar estático + un planeta girando al centro (la Tierra, Saturno o Marte, según la
 * preferencia de cada persona) + una viñeta para la legibilidad. Saturno y Marte emiten además una luz tenue
 * (púrpura y rojo óxido) que tiñe toda la pantalla sin restar contraste al contenido.
 */
export function AmbientBackground() {
  const { planet } = usePreferences();
  return (
    <div className="rc-ambient" aria-hidden="true" data-testid="ambient" data-cycle-seconds={AMBIENT_CYCLE_SECONDS} data-planet={planet}>
      <div className="rc-ambient__stars" />
      <div className="rc-ambient__stars rc-ambient__stars--far" />
      <PlanetGlobe key={planet} planet={planet} />
      <div className="rc-ambient__veil" />
      <div className="rc-ambient__glow" data-testid="ambient-glow" />
    </div>
  );
}
