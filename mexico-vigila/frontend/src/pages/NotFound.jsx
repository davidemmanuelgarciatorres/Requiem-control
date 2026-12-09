import { Link } from 'react-router-dom';

export default function NotFound() {
  return (
    <section className="card">
      <h1>Página no encontrada</h1>
      <p>
        La dirección no existe. <Link to="/">Volver al inicio</Link>. Si hay una emergencia, llame al 911.
      </p>
    </section>
  );
}
