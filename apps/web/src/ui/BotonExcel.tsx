import { Download } from 'lucide-react';
import { useState } from 'react';
import { desenvolver, mensajeDe } from '@/lib/api';
import { Aviso } from '@/ui/Aviso';

/** Descarga un listado en .xlsx. `pedir` es la llamada a /export con `parseAs: 'blob'`. */
export function BotonExcel({
  nombre,
  pedir,
}: {
  nombre: string;
  pedir: () => Promise<{ data?: Blob; error?: unknown; response: Response }>;
}) {
  const [bajando, setBajando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const descargar = async () => {
    setError(null);
    setBajando(true);
    try {
      const url = URL.createObjectURL(desenvolver(await pedir()));
      const a = document.createElement('a');
      a.href = url;
      a.download = `${nombre}-${new Date().toLocaleDateString('sv-SE')}.xlsx`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    } catch (err) {
      setError(mensajeDe(err));
    } finally {
      setBajando(false);
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        type="button"
        className="btn btn-ghost"
        disabled={bajando}
        onClick={() => void descargar()}
      >
        <Download className="w-4 h-4" aria-hidden />
        {bajando ? 'Preparando…' : 'Descargar Excel'}
      </button>
      {error && <Aviso tono="error">{error}</Aviso>}
    </div>
  );
}
