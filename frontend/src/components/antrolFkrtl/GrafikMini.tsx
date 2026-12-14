import { useEffect, useState } from 'react';
import { persenId, yMini } from '../../lib/antrolBi';

interface Titik { month: string; capaian: number }

const W_MAKS = 420, M = { l: 28, r: 28, t: 26, b: 24 };

/** Grafik garis mini tren (tooltip Pemanfaatan, Faskes, Poli). Aria-hidden; angkanya dibacakan lewat teks tersembunyi.
 * Digambar dengan lebar wadah terukur (maks 420 px) agar teks tetap 10/11 px; tinggi 180 px, 150 px di layar sempit. */
export function GrafikMini({ judul, titik, kosong }: { judul: string; titik: Titik[]; kosong?: string }) {
  const [wadah, setWadah] = useState<HTMLDivElement | null>(null);
  const [lebar, setLebar] = useState(W_MAKS);
  useEffect(() => {
    if (!wadah) return;
    const ro = new ResizeObserver(() => setLebar(Math.min(W_MAKS, wadah.clientWidth) || W_MAKS));
    ro.observe(wadah);
    return () => ro.disconnect();
  }, [wadah]);

  const ada = titik.filter((t) => Number.isFinite(t.capaian));
  if (ada.length < 2) return <p className="af-jdl">{kosong ?? `${judul}: belum cukup data`}</p>;
  const H = window.matchMedia('(max-width: 639px)').matches ? 150 : 180;
  const n = ada.length;
  const x = (i: number) => M.l + (i * (lebar - M.l - M.r)) / (n - 1);
  const ys = yMini(ada.map((t) => t.capaian), M.t, H - M.b);
  return (
    <>
      <p className="af-jdl">{judul}</p>
      <div ref={setWadah} style={{ width: '100%', maxWidth: W_MAKS }}>
        <svg className="af-mini" width={lebar} height={H} aria-hidden="true">
          {ada.map((t, i) => <line key={`g${t.month}`} className="af-mgaris" x1={x(i)} x2={x(i)} y1={M.t - 6} y2={H - M.b} />)}
          <polyline className="af-mline" points={ada.map((_, i) => `${x(i)},${ys[i]}`).join(' ')} />
          {ada.map((t, i) => (
            <g key={t.month}>
              <circle className="af-mdot" cx={x(i)} cy={ys[i]} r={3} />
              <text className="af-mlbl" x={x(i)} y={ys[i] - 8} textAnchor="middle">{persenId(t.capaian)}</text>
              <text className="af-msb" x={x(i)} y={H - 6} textAnchor="middle">{t.month}</text>
            </g>
          ))}
        </svg>
      </div>
      <span className="af-sr">Tren: {ada.map((t) => `${t.month} ${persenId(t.capaian)}`).join(', ')}</span>
    </>
  );
}
