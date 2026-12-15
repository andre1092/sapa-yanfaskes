// Logika murni tampilan /antrolfkrtl yang ikut BI. Tanpa impor agar mudah dites dengan node --test.

export const NAMA_BULAN_PENDEK = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des'];

const NAMA_BULAN_PANJANG: Record<string, number> = {
  januari: 1, january: 1, februari: 2, february: 2, maret: 3, march: 3, april: 4, mei: 5, may: 5, juni: 6, june: 6,
  juli: 7, july: 7, agustus: 8, august: 8, september: 9, oktober: 10, october: 10, november: 11, desember: 12, december: 12,
};

const bagus = (n: unknown): n is number => typeof n === 'number' && Number.isFinite(n);

/** 33177 -> "33.177". Bukan angka -> "–". */
export const angkaId = (n: unknown): string => (bagus(n) ? n.toLocaleString('id-ID', { maximumFractionDigits: 0 }) : '–');

/** 72.67 -> "72,67%". Bukan angka -> "–". */
export const persenId = (n: unknown): string =>
  bagus(n) ? `${n.toLocaleString('id-ID', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%` : '–';

/** "12/14/2026 00:33:06" (MM/DD/YYYY) -> "2026-12-14 00:33:06". Teks yang tak terurai -> "–". */
export function lastUpdateIso(teks: string | null | undefined): string {
  const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$/.exec((teks ?? '').trim());
  if (!m) return '–';
  const [, bln, hr, thn, jam = '0', mnt = '00', dtk = '00'] = m;
  if (Number(bln) < 1 || Number(bln) > 12 || Number(hr) < 1 || Number(hr) > 31 || Number(jam) > 23 || Number(mnt) > 59 || Number(dtk) > 59) return '–';
  const p2 = (s: string) => s.padStart(2, '0');
  return `${thn}-${p2(bln)}-${p2(hr)} ${p2(jam)}:${mnt}:${dtk}`;
}

/** "Desember 2026" / "October 2026" -> 12 / 10. "(All)" atau tak dikenal -> null. */
export function bulanKeDariFilter(teks: string | null | undefined): number | null {
  const kata = (teks ?? '').trim().toLowerCase().split(/\s+/)[0];
  return NAMA_BULAN_PANJANG[kata] ?? null;
}

export interface TitikBulan { bulan_ke: number; tahun: string }
export interface SlotBulan<T> { bulanKe: number; label: string; item: T | null }

/** 12 slot Jan–Des untuk tahun terpilih. Tahun "(All)" memakai tahun terbaru yang ada di data. */
export function slotBulan<T extends TitikBulan>(trend: T[], tahun: string | undefined): SlotBulan<T>[] {
  const th = tahun && /^\d{4}$/.test(tahun) ? tahun : trend.reduce((m, t) => (String(t.tahun) > m ? String(t.tahun) : m), '');
  return NAMA_BULAN_PENDEK.map((nama, i) => ({
    bulanKe: i + 1,
    label: th ? `${nama} ${th.slice(-2)}` : nama,
    item: trend.find((t) => Number(t.bulan_ke) === i + 1 && String(t.tahun) === th) ?? null,
  }));
}

/** Batas atas skala Tren: 1,1 × maks(target, nilai). */
export const skalaTren = (nilai: number[], target: number): number => 1.1 * Math.max(target, ...nilai.filter(bagus));

/** Label batang pindah ke kanan bila lebar batang sebenarnya (px) kurang dari ambang. */
export const labelDiLuar = (persen: number, lebarTrekPx: number, ambangPx = 56): boolean =>
  (Math.min(Math.max(bagus(persen) ? persen : 0, 0), 100) / 100) * lebarTrekPx < ambangPx;

export interface Kotak { left: number; top: number; right: number; bottom: number }

/** Posisi tooltip berjangkar: kanan, lalu kiri, lalu bawah, lalu atas elemen; selalu di dalam layar.
 * Jarak negatif: tooltip menempel dan sedikit menumpang di jangkarnya sendiri, supaya kursor tidak melewati jangkar tetangga
 * saat berpindah ke tooltip (WCAG 1.4.13, bisa di-hover). */
export function posisiTooltip(a: Kotak, t: { w: number; h: number }, vp: { w: number; h: number }, jarak = -4, tepi = 8) {
  const jepit = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(v, Math.max(lo, hi)));
  const y0 = jepit(a.top, tepi, vp.h - t.h - tepi);
  if (a.right + jarak + t.w <= vp.w - tepi) return { left: a.right + jarak, top: y0, sisi: 'kanan' as const };
  if (a.left - jarak - t.w >= tepi) return { left: a.left - jarak - t.w, top: y0, sisi: 'kiri' as const };
  const x0 = jepit(a.left, tepi, vp.w - t.w - tepi);
  if (a.bottom + jarak + t.h <= vp.h - tepi) return { left: x0, top: a.bottom + jarak, sisi: 'bawah' as const };
  if (a.top - jarak - t.h >= tepi) return { left: x0, top: a.top - jarak - t.h, sisi: 'atas' as const };
  // Tak ada sisi yang muat: pakai sisi atas atau bawah yang ruangnya lebih besar, dengan tinggi dibatasi ruang itu
  // (tooltip digulir sendiri) supaya baris jangkar tidak tertutup.
  const ruangBawah = vp.h - tepi - (a.bottom + jarak);
  const ruangAtas = a.top - jarak - tepi;
  // Ruang terlalu sempit (mis. HP mendatar): lebih baik utuh menutup jangkar daripada kotak gulir beberapa piksel.
  if (Math.max(ruangAtas, ruangBawah) < Math.min(t.h, 160)) return { left: x0, top: jepit(a.bottom + jarak, tepi, vp.h - t.h - tepi), sisi: 'bawah' as const };
  if (ruangBawah >= ruangAtas) return { left: x0, top: a.bottom + jarak, sisi: 'bawah' as const, maxH: ruangBawah };
  return { left: x0, top: a.top - jarak - Math.min(t.h, ruangAtas), sisi: 'atas' as const, maxH: ruangAtas };
}

/** Koordinat Y grafik mini: nilai terkecil..terbesar dengan ruang 15% di atas dan bawah; semua sama -> tengah. */
export function yMini(nilai: number[], yAtas: number, yBawah: number): number[] {
  const mn = Math.min(...nilai), mx = Math.max(...nilai);
  if (!nilai.length) return [];
  if (mx === mn) return nilai.map(() => (yAtas + yBawah) / 2);
  const pad = (mx - mn) * 0.15, lo = mn - pad, hi = mx + pad;
  return nilai.map((v) => yBawah - ((v - lo) / (hi - lo)) * (yBawah - yAtas));
}

/** Bulan (dan tahun, bila filter memuatnya) dari teks filter Bulan cocok dengan slot bulan ke-`bulanKe` di tahun `tahun`. */
export function cocokBulanTahun(teksFilter: string | null | undefined, bulanKe: number, tahun: string): boolean {
  if (bulanKeDariFilter(teksFilter) !== bulanKe) return false;
  const th = /\b(\d{4})\b/.exec(teksFilter ?? '')?.[1];
  return !th || th === tahun;
}

/** Teks #status-filter setelah data tiba. */
export function teksStatusFilter(p: { jumlahFaskes: number; periode: string; sumber: string; namaRs?: string }): string {
  return `Menampilkan ${p.jumlahFaskes} faskes, ${p.periode}, ${p.sumber}${p.namaRs && p.namaRs !== '(All)' ? `, ${p.namaRs}` : ''}.`;
}

export type StatusBaris = 'normal' | 'terpilih' | 'abu';

/** Nama RS terpilih di filter, atau null bila (All)/kosong. */
export const rsTerpilih = (namaRs: string | null | undefined): string | null => (namaRs && namaRs !== '(All)' ? namaRs : null);

/**
 * Status baris Faskes. Tanpa pilihan semua normal; RS terpilih bertanda terpilih, RS lain abu.
 * Bila RS terpilih tidak ada di daftar lengkap, tidak ada yang diabukan.
 */
export function statusBarisFaskes(namaRsBaris: string | null | undefined, terpilih: string | null | undefined, daftar: Array<{ nama_rs?: string | null }>): StatusBaris {
  const t = rsTerpilih(terpilih);
  if (!t || !daftar.some((d) => d.nama_rs === t)) return 'normal';
  return namaRsBaris === t ? 'terpilih' : 'abu';
}

/** Nilai baru filter Nama Faskes setelah baris diklik: klik lagi membatalkan; baris tanpa nama_rs tidak bisa dipilih (null = abaikan). */
export function nilaiKlikRs(namaRsBaris: string | null | undefined, terpilih: string | null | undefined): string | null {
  if (!rsTerpilih(namaRsBaris)) return null;
  return namaRsBaris === rsTerpilih(terpilih) ? '(All)' : namaRsBaris;
}

/**
 * Klik di area kosong daftar hanya sah bila tombol ditekan dan dilepas di area kosong itu sendiri (bukan seret dari baris)
 * dan bukan di jalur scrollbar (offset di luar area isi).
 */
export function klikKosongSah(p: { turunDiKosong: boolean; klikDiKosong: boolean; offsetX: number; offsetY: number; clientWidth: number; clientHeight: number }): boolean {
  return p.turunDiKosong && p.klikDiKosong && p.offsetX <= p.clientWidth && p.offsetY <= p.clientHeight;
}
