import { useEffect, useRef, useState, type ReactNode } from 'react';
import { klikKosongSah, labelDiLuar, persenId, type StatusBaris } from '../../lib/antrolBi';
import type { Tooltip } from './useTooltip';

export interface BarisBatang { kunci: string; nama: string; capaian: number; isiTip: () => ReactNode; namaTip: string; status?: StatusBaris; onPilih?: () => void }

/** Batang mendatar 0–100% per baris. Label putih di dalam; pindah ke kanan bila batang < 56 px (diukur dalam px). */
export function DaftarBatang({ baris, label, garis, tt, onKosong, petunjukId }: { baris: BarisBatang[]; label: string; garis: boolean; tt: Tooltip; onKosong?: () => void; petunjukId?: string }) {
  const [trek, setTrek] = useState<HTMLElement | null>(null);
  const [lebar, setLebar] = useState(0);
  const turunDiKosong = useRef(false);
  useEffect(() => {
    if (!trek) return;
    const ro = new ResizeObserver(() => setLebar(trek.clientWidth));
    ro.observe(trek);
    return () => ro.disconnect();
  }, [trek]);

  return (
    <div className="af-daftar-in" role="list" aria-label={label} data-garis={garis ? '1' : undefined}
      onPointerDown={onKosong ? (e) => { turunDiKosong.current = e.target === e.currentTarget && !tt.tip?.sentuh; } : undefined /* ketukan yang menutup dialog sentuh tidak ikut membatalkan */}
      onClick={onKosong ? (e) => {
        const ok = klikKosongSah({ turunDiKosong: turunDiKosong.current, klikDiKosong: e.target === e.currentTarget, offsetX: e.nativeEvent.offsetX, offsetY: e.nativeEvent.offsetY, clientWidth: e.currentTarget.clientWidth, clientHeight: e.currentTarget.clientHeight });
        turunDiKosong.current = false;
        if (ok) onKosong();
      } : undefined}>
      {baris.map((b, i) => {
        const pct = Number.isFinite(b.capaian) ? Math.min(Math.max(b.capaian, 0), 100) : 0;
        const luar = labelDiLuar(pct, lebar);
        const p = tt.pasang(b.namaTip, b.isiTip);
        const isi = (
          <>
            <span className="af-nm">{b.nama}</span>
            <span className="af-trek" ref={i === 0 ? setTrek : undefined}>
              <span className={`af-isi${luar ? ' af-luar' : ''}`} style={{ width: `${pct}%` }}><span>{persenId(b.capaian)}</span></span>
            </span>
          </>
        );
        // Baris yang bisa dipilih: listitem sebagai pembungkus, tombol (aria-pressed) di dalamnya. Baris hanya-tooltip tetap listitem fokus.
        if (!b.onPilih) return <div key={b.kunci} className="af-baris" role="listitem" tabIndex={0} {...p} data-status={b.status ?? 'normal'}>{isi}</div>;
        const terpilih = b.status === 'terpilih';
        return (
          <div key={b.kunci} role="listitem">
            <div className="af-baris" role="button" tabIndex={0} aria-pressed={terpilih} {...p}
              aria-describedby={[petunjukId, p['aria-describedby']].filter(Boolean).join(' ') || undefined}
              data-status={b.status ?? 'normal'} data-bisa="1"
              onClick={(e) => { p.onClick(e); b.onPilih?.(); }}
              onKeyDown={(e) => { if ((e.key === 'Enter' || e.key === ' ') && !e.repeat) { e.preventDefault(); b.onPilih?.(); } else if (e.key === ' ') e.preventDefault(); }}>
              {isi}
            </div>
          </div>
        );
      })}
    </div>
  );
}
