import { useCallback, useEffect, useLayoutEffect, useRef, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { posisiTooltip } from '../../lib/antrolBi';
import { ID_TIP, type Tooltip } from './useTooltip';

export function LapisanTooltip({ tt }: { tt: Tooltip }) {
  const { tip, tutup, tutupTunda, batal } = tt;
  const ref = useRef<HTMLDivElement>(null);

  const tempatkan = useCallback(() => {
    const el = ref.current;
    if (!el || !tip) return;
    // Jangkar yang hilang dari DOM (data diganti) menyembunyikan tooltip.
    el.style.visibility = tip.anchor.isConnected ? 'visible' : 'hidden';
    const r = tip.anchor.getBoundingClientRect();
    const p = posisiTooltip(r, { w: el.offsetWidth, h: el.offsetHeight }, { w: window.innerWidth, h: window.innerHeight });
    el.style.left = `${p.left}px`;
    el.style.top = `${p.top}px`;
  }, [tip]);

  useLayoutEffect(() => { tempatkan(); });
  useEffect(() => {
    if (!tip) return;
    const f = () => tempatkan();
    window.addEventListener('scroll', f, true);
    window.addEventListener('resize', f);
    return () => { window.removeEventListener('scroll', f, true); window.removeEventListener('resize', f); };
  }, [tip, tempatkan]);

  if (!tip) return null;
  const dialog = tip.sentuh;
  return createPortal(
    <div ref={ref} id={ID_TIP} className="af-tip" role={dialog ? 'dialog' : 'tooltip'} aria-label={dialog ? `Rincian ${tip.nama}` : undefined}
      onPointerEnter={batal} onPointerLeave={(e) => { if (e.pointerType !== 'touch' && !dialog) tutupTunda(); }}>
      {tip.isi}
      {dialog && <button type="button" className="af-x" aria-label="Tutup rincian" onClick={tutup}>✕</button>}
    </div>,
    document.body,
  );
}

/** Isi tooltip: tabel label/nilai, lalu (opsional) judul dan grafik mini. */
export function IsiTip({ baris, children }: { baris: Array<[string, string]>; children?: ReactNode }) {
  return (
    <>
      <table><tbody>{baris.map(([k, v]) => <tr key={k}><td>{k}</td><td>{v}</td></tr>)}</tbody></table>
      {children}
    </>
  );
}
