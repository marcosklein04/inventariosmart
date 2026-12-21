import { Link } from 'react-router';

/** Dirección que no existe. */
export function NoEncontrada() {
  return (
    <div className="grid place-items-center p-6 min-h-[60vh] text-center">
      <div className="space-y-4 max-w-sm">
        <h1 className="text-2xl font-extrabold tracking-tight">No encontramos esa página</h1>
        <p className="text-t2 text-sm">
          Puede que la dirección esté mal escrita o que ya no exista.
        </p>
        <Link to="/" className="btn btn-primary">
          Ir al inicio
        </Link>
      </div>
    </div>
  );
}
