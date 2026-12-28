// Download Detail SRK. Perintah CEO 2026-12-28: Nomor SEP dan Nomor Surat Kontrol ikut dikirim di ujung baris (dulu dibuang di browser).
// Kode PPK diambil dari 8 karakter awal Nomor SEP. Nomor hanya boleh ada di kolomnya sendiri dengan pola persis.

import { angka, labelBulan } from './suratKontrol';

const SUMBER = ['Jenis Pelayanan', 'Kode Poli Tujuan SEP', 'Day, Month, Year of Tgl SEP', 'Day, Month, Year of Tgl Terbit Kontrol',
  'Nama Faskes', 'Nomor SEP', 'Nomor Surat Kontrol', 'Status Surat Kontrol'] as const;
const KIRIM = ['kode_ppk', 'Jenis Pelayanan', 'Kode Poli Tujuan SEP', 'Day, Month, Year of Tgl SEP', 'Day, Month, Year of Tgl Terbit Kontrol',
  'Nama Faskes', 'Status Surat Kontrol', 'Nomor SEP', 'Nomor Surat Kontrol'] as const;
const RE_NOMOR = /^[0-9]{4}[A-Z][0-9]{7}[A-Z][0-9]{6}$/;
// Review Clara PR #87 butir 4: sama dengan server (surat_kontrol_detail_service.mirip_nomor), pola utuh atau potongan
// dicek pada sel yang sudah dinormalisasi.
const RE_NOMOR_DI_SEL = /[0-9]{4}[A-Z][0-9]{7}[A-Z][0-9]{6}|[0-9]{4}[A-Z][0-9]{7}|[0-9]{4}[A-Z][0-9]{6}|[0-9]{11}/;
const RE_ND = /\p{Nd}/u;

/** Digit desimal Unicode apa pun -> ASCII: blok digit Unicode berurutan 0–9, jadi nilainya jarak dari awal deret. */
function digitAscii(ch: string): string {
  const cp = ch.codePointAt(0)!;
  let awal = cp;
  while (awal > 0 && RE_ND.test(String.fromCodePoint(awal - 1))) awal--;
  return String((cp - awal) % 10);
}

/** NFKC, digit Unicode -> ASCII, huruf besar, buang kategori Cf/Z dan pemisah spasi . - _ /. */
export function normalkanSel(nilai: string): string {
  let hasil = '';
  for (const ch of (nilai ?? '').normalize('NFKC')) {
    if (/[\p{Cf}\p{Z}\s._\-/]/u.test(ch)) continue;
    hasil += RE_ND.test(ch) ? digitAscii(ch) : ch;
  }
  return hasil.toUpperCase();
}

export const miripNomor = (nilai: string) => RE_NOMOR_DI_SEL.test(normalkanSel(nilai));

/** Jawaban Integrasikan dianggap berhasil hanya bila daftar bulan tersimpan memuat bulan yang diunggah. */
export const bulanTersimpan = (data: { bulan?: { bulan: string }[] } | null | undefined, bulan: string) =>
  Array.isArray(data?.bulan) && data.bulan.some(b => b?.bulan === bulan);

/** Pembaca CSV RFC 4180 sederhana (kutip ganda, CRLF/LF) yang menerima teks sepotong-sepotong; baris kosong dilewati. */
function pembacaCsv(pemisah: string, padaBaris: (baris: string[]) => void) {
  let sel = '', kini: string[] = [], kutip = false, baruTutup = false;
  const akhiri = () => {
    kini.push(sel); sel = '';
    if (kini.some(x => x.trim())) padaBaris(kini);
    kini = [];
  };
  return {
    tulis(teks: string) {
      for (const c of teks) {
        if (kutip) { if (c === '"') { kutip = false; baruTutup = true; } else sel += c; continue; }
        if (c === '"') { if (baruTutup) sel += '"'; kutip = true; }  // "" di dalam kutip = satu tanda kutip
        else if (c === pemisah) { kini.push(sel); sel = ''; }
        else if (c === '\n' || c === '\r') akhiri();
        else sel += c;
        baruTutup = false;
      }
    },
    tutup: akhiri,
  };
}

const kutipCsv = (v: string) => (/[",\r\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);

/** Baris yang tidak disimpan SAPA: status < SEP, dan bulan sebelum 3 bulan terakhir. */
export type Lewat = { lebihKecil: number; bulanLama: number };
/** `bulan`: bulan Tgl SEP dalam 3 bulan terakhir yang ada di berkas, termasuk yang semua barisnya dilewati. */
export type HasilBersih = { csv: string; baris: number; bulan: string[]; lewat: Lewat; galat: string | null };

const LEBIH_KECIL = 'Tanggal Terbit Kontrol Lebih Kecil Tanggal SEP';
const BULAN_EN = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

/** "November 3, 2026" -> "2026-11"; kosong bila tidak terbaca (server yang menolaknya). */
function bulanSep(tanggal: string): string {
  const m = /^([A-Z][a-z]+) [0-9]{1,2}, ([0-9]{4})$/.exec(tanggal);
  const b = m ? BULAN_EN.indexOf(m[1]) + 1 : 0;
  return b ? `${m![2]}-${String(b).padStart(2, '0')}` : '';
}

/** Bulan tertua yang disimpan (WIB): bulan berjalan dan dua sebelumnya, sama dengan RETENSI_BULAN di server. */
export function bulanMinimum(kini: Date): string {
  const [t, b] = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Jakarta' }).format(kini).split('-').map(Number);
  return new Date(Date.UTC(t, b - 3, 1)).toISOString().slice(0, 7);
}

/**
 * Berkas dibaca bertahap, jadi ukurannya tidak dibatasi (perintah CEO 2026-12-21). Baris yang tidak disimpan SAPA dilewati di sini.
 * SSBI "Download > Data" memberi UTF-16 ber-BOM; selain itu dibaca UTF-8. TextDecoder membuang BOM.
 */
export async function bersihkanDetailBerkas(berkas: Blob, minimum: string): Promise<HasilBersih> {
  const awal = new Uint8Array(await berkas.slice(0, 4096).arrayBuffer());
  const kode = awal[0] === 0xff && awal[1] === 0xfe ? 'utf-16le' : awal[0] === 0xfe && awal[1] === 0xff ? 'utf-16be' : 'utf-8';
  // Judul SSBI memuat koma ("Day, Month, Year of ..."), jadi tab di baris judul berarti berkas TSV.
  const pemisah = /^[^\r\n]*\t/.test(new TextDecoder(kode).decode(awal)) ? '\t' : ',';
  const keluar = [KIRIM.map(kutipCsv).join(',')];
  const lewat: Lewat = { lebihKecil: 0, bulanLama: 0 }, dilihat = new Set<string>();
  let kepala: string[] | null = null, posisi = {} as Record<(typeof SUMBER)[number], number>, nomor = 0, galat: string | null = null;
  const csv = pembacaCsv(pemisah, mentah => {
    if (galat) return;
    nomor++;
    const r = mentah.map(x => x.trim());
    if (!kepala) {
      kepala = r;
      posisi = Object.fromEntries(SUMBER.map(n => [n, r.indexOf(n)])) as typeof posisi;
      if (SUMBER.some(n => posisi[n] < 0)) galat = 'Kolom berkas tidak sesuai view SSBI Surat Kontrol = SEP. Unduh ulang berkas CSV dari SSBI.';
      return;
    }
    if (r.length !== kepala.length) { galat = `Jumlah kolom di baris ${nomor} tidak sama dengan baris judul. Unduh ulang berkas dari SSBI, lalu pilih tanpa dibuka di Excel.`; return; }
    // Kutip nyasar melebur beberapa baris menjadi satu; dicek sebelum ada baris yang dilewati supaya tidak hilang diam-diam.
    if (mentah.some(x => /[\r\n]/.test(x))) { galat = `Tanda kutip di baris ${nomor} tidak berpasangan, sehingga beberapa baris terbaca sebagai satu. Unduh ulang berkas dari SSBI, lalu pilih tanpa dibuka di Excel.`; return; }
    const tglSep = r[posisi['Day, Month, Year of Tgl SEP']], bulan = bulanSep(tglSep);
    if (bulan >= minimum) dilihat.add(bulan);
    if (r[posisi['Status Surat Kontrol']] === LEBIH_KECIL) { lewat.lebihKecil++; return; }
    if (bulan && bulan < minimum) { lewat.bulanLama++; return; }
    const sep = r[posisi['Nomor SEP']], srk = r[posisi['Nomor Surat Kontrol']];
    if (!RE_NOMOR.test(sep)) { galat = `Nomor SEP di baris ${nomor} tidak sesuai pola. Unduh ulang berkas dari SSBI.`; return; }
    if (!RE_NOMOR.test(srk)) { galat = `Nomor Surat Kontrol di baris ${nomor} tidak sesuai pola. Unduh ulang berkas dari SSBI.`; return; }
    const nilai = [sep.slice(0, 8), r[posisi['Jenis Pelayanan']], r[posisi['Kode Poli Tujuan SEP']], tglSep,
      r[posisi['Day, Month, Year of Tgl Terbit Kontrol']], r[posisi['Nama Faskes']], r[posisi['Status Surat Kontrol']], sep, srk];
    // Sel di luar kedua kolom nomor dicek pola nomor (nomor yang bergeser kolom tidak boleh sampai ke server).
    if (nilai.slice(1, 7).some(miripNomor)) {
      galat = `Baris ${nomor} memuat pola nomor SEP atau nomor surat kontrol di luar kolom nomor. Berkas tidak dikirim. Unduh ulang berkas dari SSBI, lalu pilih tanpa dibuka di Excel.`; return;
    }
    keluar.push(nilai.map(kutipCsv).join(','));
  });
  const aliran = berkas.stream().getReader(), dekoder = new TextDecoder(kode);
  while (!galat) {
    const { done, value } = await aliran.read();
    csv.tulis(dekoder.decode(value, { stream: !done }));
    if (done) { csv.tutup(); break; }
  }
  if (galat) void aliran.cancel().catch(() => undefined);
  else if (nomor < 2) galat = 'Berkas tidak berisi baris data.';
  const bulan = [...dilihat];
  return galat ? { csv: '', baris: 0, bulan, lewat, galat } : { csv: `${keluar.join('\r\n')}\r\n`, baris: keluar.length - 1, bulan, lewat, galat };
}

/** Keputusan CEO 2026-11-24 "RJ saja dulu": sheet SSBI hanya memuat Rawat Jalan, jadi detail RI belum ada. */
export function batasJenisDetail(jenis: string): { nonaktif: boolean; catatan: string | null } {
  if (jenis === 'RI') return { nonaktif: true, catatan: 'Detail Rawat inap belum tersedia. Pilih Jenis Rawat jalan untuk mengunduh detail.' };
  if (jenis === 'semua') return { nonaktif: false, catatan: 'Berkas hanya berisi Rawat jalan; detail Rawat inap belum tersedia.' };
  return { nonaktif: false, catatan: null };
}

export function teksLewat({ lebihKecil, bulanLama }: Lewat): string {
  const isi = [lebihKecil && `${angka(lebihKecil)} baris < SEP`, bulanLama && `${angka(bulanLama)} baris di luar 3 bulan terakhir`].filter(Boolean);
  return isi.length ? `Dilewati: ${isi.join(' dan ')}.` : '';
}

/** Bulan yang tidak akan berubah, atau yang isinya jauh lebih sedikit daripada yang tersimpan (null = belum diketahui). */
export function catatanBulan(bulan: string[], baris: Record<string, number>, tersimpan: Record<string, number> | null): { teks: string; waspada: boolean }[] {
  return [...bulan].sort().flatMap(b => {
    const n = baris[b] ?? 0, m = tersimpan?.[b] ?? 0;
    if (!n) return [{ teks: `${labelBulan(b)}: tidak ada baris = SEP atau > SEP di berkas ini${
      m ? ', jadi data yang tersimpan tidak berubah' : tersimpan ? '; belum ada data untuk bulan ini' : ''}.`, waspada: m > 0 }];
    return n < m / 2 ? [{ teks: `Data ${labelBulan(b)} di berkas (${angka(n)} baris) jauh lebih sedikit daripada yang tersimpan (${angka(m)} baris). Pastikan semua berkas bulan itu sudah dipilih.`, waspada: true }] : [];
  });
}

/** Beberapa berkas bersih (judul sama, KIRIM) menjadi satu kiriman: judul sekali, baris semua berkas berurutan. */
export function gabungDetailCsv(daftar: HasilBersih[]): HasilBersih {
  const baris = daftar.flatMap(h => h.csv.split('\r\n').slice(1).filter(Boolean));
  const jumlah = (k: keyof Lewat) => daftar.reduce((n, h) => n + h.lewat[k], 0);
  return { csv: `${[KIRIM.map(kutipCsv).join(','), ...baris].join('\r\n')}\r\n`, baris: baris.length,
    bulan: [...new Set(daftar.flatMap(h => h.bulan))],
    lewat: { lebihKecil: jumlah('lebihKecil'), bulanLama: jumlah('bulanLama') }, galat: null };
}

/** kodeAkun terisi untuk Petugas RS (dari respons `rs`): unduhan detail tetap terkunci ke faskes sendiri. */
export function cakupanDetail(kodeRs: string, kodeAkun: string): { boleh: boolean; params: { faskes?: string } } {
  // Server memaksa kode akun petugas, jadi parameter faskes tidak dikirim agar berkas tidak tampak milik faskes lain.
  if (kodeAkun) return { boleh: !kodeRs || kodeRs === kodeAkun, params: {} };
  return { boleh: true, params: kodeRs ? { faskes: kodeRs } : {} };
}
