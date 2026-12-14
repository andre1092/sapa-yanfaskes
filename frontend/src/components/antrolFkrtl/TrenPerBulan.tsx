import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { angkaId, cocokBulanTahun, persenId, skalaTren, type SlotBulan } from '../../lib/antrolBi';
import { IsiTip } from './Tooltip';
import type { Tooltip } from './useTooltip';

export interface ItemTren { avg_capaian: number; antrean: number; sep_rjtl: number; sep_antrol: number }

const H = 280, M = { l: 8, r: 8, t: 28, b: 26 };

/** Lebar elemen dalam px (ResizeObserver). */
function useLebar(el: HTMLElement | null) {
  const [w, setW] = useState(0);
  useEffect(() => {
    if (!el) return;
    const ro = new ResizeObserver(() => setW(el.clientWidth));
    ro.observe(el);
    return () => ro.disconnect();
  }, [el]);
  return w;
}

const barisTren = (periode: string, it: ItemTren, target: number): Array<[string, string]> => [
  ['Periode', periode],
  ['Jumlah Antrean by Sumber', angkaId(it.antrean)],
  ['Jumlah SEP RJTL', angkaId(it.sep_rjtl)],
  ['Jumlah SEP dgn Antrol', angkaId(it.sep_antrol)],
  ['Capaian', `${persenId(it.avg_capaian)} dari target ${persenId(target)}`],
];

interface Props {
  slot: SlotBulan<ItemTren>[];
  target: number;
  bulanFilter: string;
  tahun: string;
  sumber: string;
  tt: Tooltip;
}

/** Batang tegak 12 bulan (Jan–Des) dengan segmen target per bulan. Satu tab stop; panah/Home/End membaca tiap bulan. */
export function TrenPerBulan({ slot, target, bulanFilter, tahun, sumber, tt }: Props) {
  const terpilih = (bulanKe: number) => cocokBulanTahun(bulanFilter, bulanKe, tahun);
  const [kotak, setKotak] = useState<HTMLDivElement | null>(null);
  const [gulir, setGulir] = useState<HTMLDivElement | null>(null);
  const [bisaGulir, setBisaGulir] = useState(false);
  useEffect(() => {
    if (!gulir) return;
    const ro = new ResizeObserver(() => setBisaGulir(gulir.scrollWidth > gulir.clientWidth + 1));
    ro.observe(gulir);
    return () => ro.disconnect();
  }, [gulir]);
  const W = Math.max(useLebar(kotak) - 24, 300); // 24 = padding kiri-kanan wadah
  const [aktif, setAktif] = useState<number | null>(null);
  const [status, setStatus] = useState('');
  const hitRef = useRef<Array<SVGRectElement | null>>([]);

  const n = 12;
  const cw = (W - M.l - M.r) / n;
  const nilai = slot.map((s) => s.item?.avg_capaian).filter((v): v is number => typeof v === 'number');
  const top = skalaTren(nilai, target);
  const y = (v: number) => M.t + (H - M.t - M.b) * (1 - v / top);

  const isiTip = (i: number) => {
    const s = slot[i];
    return s.item
      ? <IsiTip baris={barisTren(s.label, s.item, target)} />
      : <IsiTip baris={[['Periode', s.label], ['Capaian', 'Belum ada data']]} />;
  };
  const teksSlot = (i: number) => {
    const s = slot[i];
    return (s.item ? barisTren(s.label, s.item, target) : [['Periode', s.label], ['Capaian', 'Belum ada data']] as Array<[string, string]>)
      .map(([k, v]) => `${k}: ${v}`).join('. ') + '.';
  };
  const pilihAktif = (i: number) => {
    setAktif(i);
    setStatus(teksSlot(i));
    const el = hitRef.current[i];
    if (el) {
      tt.buka(el, isiTip(i), `tren ${slot[i].label}`);
      // Di layar sempit grafik digulir mendatar: batang aktif dibawa ke dalam pandangan.
      if (bisaGulir) el.scrollIntoView({ block: 'nearest', inline: 'center' });
    }
  };
  const awal = () => {
    const bulanIni = slot.findIndex((s) => terpilih(s.bulanKe));
    if (bulanIni >= 0) return bulanIni;
    for (let i = n - 1; i >= 0; i--) if (slot[i].item) return i;
    return 0;
  };
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const arah = e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0;
    if (!arah && e.key !== 'Home' && e.key !== 'End') return;
    e.preventDefault();
    const i = aktif ?? awal();
    pilihAktif(e.key === 'Home' ? 0 : e.key === 'End' ? n - 1 : Math.max(0, Math.min(n - 1, i + arah)));
  };

  return (
    <>
      <p className="af-geser">Geser grafik ke samping untuk melihat semua bulan.</p>
      <div ref={setGulir} className="af-tren-gulir" role={bisaGulir ? 'region' : undefined} tabIndex={bisaGulir ? 0 : undefined}
        aria-label={bisaGulir ? 'Grafik tren perbulan, geser mendatar untuk melihat semua bulan' : undefined}>
        <div ref={setKotak} className="af-tren-isi" tabIndex={0} role="group"
          aria-label={`Tren capaian per bulan ${tahun}, ${sumber}. Panah kiri dan kanan, Home, End untuk membaca tiap bulan.`}
          onKeyDown={onKey}
          // Fokus dari klik atau ketuk tidak boleh menimpa tooltip batang yang dituju: hanya fokus keyboard membuka bulan awal.
          onFocus={(e) => { if (e.target === e.currentTarget && e.currentTarget.matches(':focus-visible')) pilihAktif(aktif ?? awal()); }}
          onBlur={(e) => { if (e.target === e.currentTarget) { setAktif(null); setStatus(''); if (!tt.tip?.sentuh) tt.tutupTunda(); } }}>
          <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} aria-hidden="true" fontFamily="inherit">
            {slot.map((s, i) => {
              const x0 = M.l + i * cw;
              const bx = x0 + cw * 0.15, bw = cw * 0.7;
              const v = s.item?.avg_capaian;
              return (
                <g key={s.bulanKe}>
                  {aktif === i && <rect className="af-aktif" x={x0} y={M.t - 20} width={cw} height={H - M.t - M.b + 20} />}
                  {typeof v === 'number' && (
                    <rect className={`af-bar${terpilih(s.bulanKe) ? ' af-bar-pilih' : ''}`} x={bx} y={y(v)} width={bw} height={Math.max(y(0) - y(v), 0)} />
                  )}
                  <line className="af-seg" x1={x0 + 2} x2={x0 + cw - 2} y1={y(target)} y2={y(target)} />
                  {typeof v === 'number' && <text className="af-lbl-tren" x={bx + bw / 2} y={y(v) - 6} textAnchor="middle">{persenId(v)}</text>}
                  <text className="af-sb" x={x0 + cw / 2} y={H - 8} textAnchor="middle">{s.label}</text>
                  <rect ref={(el) => { hitRef.current[i] = el; }} x={x0} y={M.t - 20} width={cw} height={H - M.t - M.b + 20} fill="transparent"
                    {...tt.pasang(`tren ${s.label}`, () => isiTip(i))} />
                </g>
              );
            })}
          </svg>
        </div>
      </div>
      <p className="af-sr" role="status" id="status-tren">{status}</p>
    </>
  );
}
