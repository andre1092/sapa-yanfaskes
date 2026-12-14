import { useEffect, useRef, useState } from 'react';

type Jenis = 'faskes' | 'poli';
type Format = 'csv' | 'xlsx' | 'jpeg';

const FORMAT: Array<[Format, string]> = [['xlsx', 'Format Excel (.xlsx)'], ['jpeg', 'Format Gambar (.JPEG)'], ['csv', 'Format CSV (.csv)']];

/** Kartu "Unduh data": dua tombol pemicu, masing-masing membuka menu tombol Excel, JPEG, CSV. */
export function UnduhData({ sedangMengunduh, onUnduh }: { sedangMengunduh: Jenis | null; onUnduh: (jenis: Jenis, format: Format) => void }) {
  const [buka, setBuka] = useState<Jenis | null>(null);
  const kartu = useRef<HTMLElement>(null);
  const pemicu = useRef<Record<Jenis, HTMLButtonElement | null>>({ faskes: null, poli: null });

  useEffect(() => {
    if (!buka) return;
    const esc = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      const j = buka;
      setBuka(null);
      pemicu.current[j]?.focus();
    };
    const luar = (e: PointerEvent) => { if (!kartu.current?.contains(e.target as Node)) setBuka(null); };
    document.addEventListener('keydown', esc);
    document.addEventListener('pointerdown', luar);
    return () => { document.removeEventListener('keydown', esc); document.removeEventListener('pointerdown', luar); };
  }, [buka]);

  const item = (jenis: Jenis, teks: string) => {
    const idMenu = `af-menu-${jenis}`;
    const terbuka = buka === jenis;
    return (
      <div className="af-unduh-item">
        <button type="button" className="af-btn2 af-unduh-pemicu" ref={(el) => { pemicu.current[jenis] = el; }}
          aria-expanded={terbuka} aria-controls={idMenu} aria-disabled={sedangMengunduh === jenis || undefined}
          onClick={() => { if (sedangMengunduh !== jenis) setBuka(terbuka ? null : jenis); }}>
          {sedangMengunduh === jenis ? 'Mengunduh…' : `${teks} ▾`}
        </button>
        {terbuka && (
          <div className="af-menu" id={idMenu}>
            {FORMAT.map(([f, nama]) => <button key={f} type="button" onClick={() => { setBuka(null); pemicu.current[jenis]?.focus(); onUnduh(jenis, f); }}>{nama}</button>)}
          </div>
        )}
      </div>
    );
  };

  return (
    <section className="af-kartu af-unduh" ref={kartu} aria-labelledby="af-h-unduh">
      <h2 id="af-h-unduh">Unduh data</h2>
      {item('faskes', 'Unduh data RS')}
      {item('poli', 'Unduh data poli')}
    </section>
  );
}
