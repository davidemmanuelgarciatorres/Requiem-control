import { useMeta } from '../lib/meta';

export default function MethodologyPage() {
  const meta = useMeta();
  const levels = meta.data?.risk_levels;
  return (
    <div className="stack" style={{ maxWidth: 900 }}>
      <h1>Metodología, privacidad y limitaciones</h1>

      <section className="card">
        <h2>Misión</h2>
        <p>
          MÉXICO VIGILA es una plataforma ciudadana independiente, gratuita, sin fines de lucro y de código abierto. Su propósito
          es que la ciudadanía acceda a información confiable, comunique señales de peligro y encuentre mecanismos de protección
          antes de que una situación termine en tragedia. La vida humana es la prioridad.
        </p>
        <p>
          <strong>No somos una autoridad.</strong> No investigamos delitos, no acusamos a personas y no sustituimos a fiscalías,
          policías ni comisiones de búsqueda. No tenemos afiliación partidista.
        </p>
      </section>

      <section className="card">
        <h2>Reportes ciudadanos</h2>
        <ul>
          <li>No se exige prueba: se aceptan señales iniciales y se distinguen de hechos comprobados.</li>
          <li>
            Estados posibles: información inicial → pendiente de verificación → información corroborada → canalizado a una
            autoridad → cerrado. Ninguno equivale a una acusación ni a una declaración de culpabilidad.
          </li>
          <li>Nada se publica automáticamente. Solo se muestran conteos agregados, y se ocultan cuando son menores a 5.</li>
          <li>Un registro aquí no es una denuncia formal. Canalizar significa que el equipo hizo llegar la información a una institución.</li>
        </ul>
      </section>

      <section className="card">
        <h2>Privacidad y seguridad</h2>
        <ul>
          <li>No pedimos nombre, teléfono ni correo. No guardamos direcciones IP ni usamos cookies de rastreo o analítica.</li>
          <li>Descripción, municipio, localidad, notas y evidencias se guardan cifrados. Solo el equipo de moderación, con cuenta y bitácora de auditoría, puede leerlos.</li>
          <li>A fotos y PDF se les eliminan los metadatos (como la ubicación GPS). Los videos no se pueden limpiar automáticamente: se advierte antes de enviarlos.</li>
          <li>Su código de seguimiento no se guarda: solo una huella irreversible.</li>
          <li>Los registros cerrados se eliminan tras el plazo de retención configurado (365 días por omisión) y los inactivos tras el doble.</li>
          <li>El mapa nunca muestra ubicaciones de víctimas ni de denunciantes.</li>
        </ul>
      </section>

      <section className="card">
        <h2>Evaluación territorial</h2>
        <p>
          Para cada estado se calcula la tasa de registros oficiales por cada 100 mil habitantes en la ventana elegida (12 meses
          por omisión) y se compara con la tasa nacional del mismo periodo. Con varias capas se usa la media geométrica de esas
          razones. Se informa un intervalo de confianza del 95 % (aproximación de Poisson) y la tendencia mensual (regresión
          lineal; «sin tendencia clara» si no es distinguible de cero).
        </p>
        {levels && (
          <dl>
            {Object.values(levels).map((l) => (
              <div key={l.label} style={{ marginBottom: '0.6rem' }}>
                <dt>
                  <strong>{l.label}</strong>
                </dt>
                <dd className="muted" style={{ margin: 0 }}>
                  {l.meaning}
                </dd>
              </div>
            ))}
          </dl>
        )}
        <p>
          Se clasifica como «información insuficiente» cuando falta la población, faltan más del 25 % de los meses o hay menos de
          5 registros. Los registros oficiales no incluyen los delitos que no se denuncian (cifra negra), por lo que{' '}
          <strong>ningún territorio se presenta como seguro</strong> y no se ofrecen rutas libres de violencia. El color verde se
          reserva para la identidad visual y no se usa en el mapa para no sugerir seguridad.
        </p>
      </section>

      <section className="card">
        <h2>Análisis automatizado («inteligencia artificial»)</h2>
        <p>
          El análisis se ejecuta en nuestro propio servidor con reglas y estadística (sin servicios de pago ni envío de datos a
          terceros). Clasifica documentos, extrae fechas y cifras, resume con citas textuales, compara estadísticas y sugiere
          categorías a moderación. Cada resultado indica su nivel de confianza y la página de origen.
        </p>
        <p>
          Está prohibido en el código, y se verifica en las pruebas automáticas: declarar culpables, inferir criminalidad por
          apariencia, empleo o estado civil, reconocimiento facial, perfiles criminales individuales, acusaciones automáticas y
          cualquier ayuda para seguir o confrontar personas.
        </p>
      </section>

      <section className="card">
        <h2>Verificación de declaraciones</h2>
        <p>
          Se verifican afirmaciones factuales con documentos oficiales del mismo periodo. Las opiniones y promesas no se
          califican. Cada verificación publica sus fuentes con página o apartado, y toda corrección queda en un historial público.
        </p>
      </section>

      <section className="card">
        <h2>Fuentes y limitaciones</h2>
        <ul>
          <li>
            No existen conexiones en tiempo real con el gobierno. Los datos se cargan desde publicaciones oficiales (por ejemplo,
            datos abiertos del SESNSP) con su fecha de corte.
          </li>
          <li>
            Mientras no se carguen datos oficiales, la plataforma funciona con datos de <strong>demostración ficticios</strong>,
            siempre señalados.
          </li>
          <li>Los PDF escaneados sin capa de texto requieren reconocimiento óptico (OCR), que no se incluye por omisión.</li>
          <li>Los contactos del directorio se publican solo después de verificarlos manualmente contra el sitio oficial.</li>
        </ul>
      </section>
    </div>
  );
}
