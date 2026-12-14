import { useEffect, useState, type ReactNode } from 'react';
import { labelDiLuar, persenId } from '../../lib/antrolBi';
import type { Tooltip } from './useTooltip';

export interface BarisBatang { kunci: string; nama: string; capaian: number; isiTip: () => ReactNode; namaTip: string }

/** Batang mendatar 0–100% per baris. Label putih di dalam; pindah ke kanan bila batang < 56 px (diukur dalam px). */
export function DaftarBatang({ baris, label, garis, tt }: { baris: BarisBatang[]; label: string; garis: boolean; tt: Tooltip }) {
  const [trek, setTrek] = useState<HTMLElement | null>(null);
  const [lebar, setLebar] = useState(0);
  useEffect(() => {
    if (!trek) return;
    const ro = new ResizeObserver(() => setLebar(trek.clientWidth));
    ro.observe(trek);
    return () => ro.disconnect();
  }, [trek]);

  return (
    <div className="af-daftar-in" role="list" aria-label={label} data-garis={garis ? '1' : undefined}>
      {baris.map((b, i) => {
        const pct = Number.isFinite(b.capaian) ? Math.min(Math.max(b.capaian, 0), 100) : 0;
        const luar = labelDiLuar(pct, lebar);
        return (
          <div key={b.kunci} className="af-baris" role="listitem" tabIndex={0} {...tt.pasang(b.namaTip, b.isiTip)}>
            <span className="af-nm" title={b.nama}>{b.nama}</span>
            <span className="af-trek" ref={i === 0 ? setTrek : undefined}>
              <span className={`af-isi${luar ? ' af-luar' : ''}`} style={{ width: `${pct}%` }}><span>{persenId(b.capaian)}</span></span>
            </span>
          </div>
        );
      })}
    </div>
  );
}
