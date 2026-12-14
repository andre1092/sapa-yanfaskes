import { useCallback, useEffect, useRef, useState, type PointerEvent as RPointerEvent, type ReactNode } from 'react';

export const ID_TIP = 'af-tip';
const JEDA_TUTUP_MS = 150;

export interface TipState { anchor: Element; isi: ReactNode; nama: string; sentuh: boolean }

/**
 * Tooltip berjangkar ke elemen (bukan kursor): hover (bisa dimasuki, jeda tutup 150 ms), fokus keyboard,
 * dan ketuk di layar sentuh (dialog non-modal). Esc menutup.
 */
export function useTooltip() {
  const [tip, setTipState] = useState<TipState | null>(null);
  const tipRef = useRef<TipState | null>(null);
  const timer = useRef<number | undefined>(undefined);

  const setTip = useCallback((t: TipState | null) => { tipRef.current = t; setTipState(t); }, []);
  const batal = useCallback(() => { window.clearTimeout(timer.current); }, []);
  const tutup = useCallback(() => { batal(); setTip(null); }, [batal, setTip]);
  const tutupTunda = useCallback(() => { batal(); timer.current = window.setTimeout(() => setTip(null), JEDA_TUTUP_MS); }, [batal, setTip]);
  const buka = useCallback((anchor: Element, isi: ReactNode, nama: string, sentuh = false) => { batal(); setTip({ anchor, isi, nama, sentuh }); }, [batal, setTip]);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  useEffect(() => {
    if (!tip) return;
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') tutup(); };
    const luar = (e: PointerEvent) => {
      const t = tipRef.current;
      if (t?.sentuh && e.target instanceof Node && !t.anchor.contains(e.target) && !document.getElementById(ID_TIP)?.contains(e.target)) tutup();
    };
    document.addEventListener('keydown', esc);
    document.addEventListener('pointerdown', luar);
    return () => { document.removeEventListener('keydown', esc); document.removeEventListener('pointerdown', luar); };
  }, [tip, tutup]);

  /** Penangan untuk satu elemen jangkar. `isi` dipanggil saat dibuka, jadi selalu memakai data terbaru. */
  const pasang = (nama: string, isi: () => ReactNode) => ({
    'aria-describedby': ID_TIP,
    onPointerEnter: (e: RPointerEvent<Element>) => { if (e.pointerType !== 'touch') buka(e.currentTarget, isi(), nama); },
    onPointerLeave: (e: RPointerEvent<Element>) => { if (e.pointerType !== 'touch') tutupTunda(); },
    onPointerDown: (e: RPointerEvent<Element>) => { if (e.pointerType === 'touch') buka(e.currentTarget, isi(), nama, true); },
    onFocus: (e: { currentTarget: Element }) => { if (!tipRef.current?.sentuh) buka(e.currentTarget, isi(), nama); },
    onBlur: () => { if (!tipRef.current?.sentuh) tutupTunda(); },
  });

  return { tip, buka, tutup, tutupTunda, batal, pasang };
}

export type Tooltip = ReturnType<typeof useTooltip>;
