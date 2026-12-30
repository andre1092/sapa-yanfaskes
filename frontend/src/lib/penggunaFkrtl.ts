import { pencocokCari } from './cocokCari';
import { jamWib, tanggalWib } from './profilFaskesLogika';
import type { PetaRingkasProfil, StatusPin } from './profilFaskes';
// Ringkasan dan penyaring daftar akun petugas dan daftar per faskes di menu Pengguna FKRTL.
export type FaskesRef = { kode_ppk: string; nama_ppk: string; kabupaten: string; kelas_ppk?: string };
export type PenggunaFkrtl = {
  user_id: string; nama: string; email: string; username?: string; aktif: boolean; wajib_ganti_sandi: boolean; kode_ppk: string;
  faskes: { kode_ppk: string; nama_ppk: string; kabupaten: string };
  login_terakhir?: string | null; dibuat?: string | null;
};
export type StatusPengguna = 'aktif' | 'wajib_ganti' | 'nonaktif';
export type SaringanPengguna = { cari: string; kabupaten: string; status: '' | StatusPengguna };

export const statusPengguna = (p: Pick<PenggunaFkrtl, 'aktif' | 'wajib_ganti_sandi'>): StatusPengguna =>
  !p.aktif ? 'nonaktif' : p.wajib_ganti_sandi ? 'wajib_ganti' : 'aktif';

export function ringkasPengguna(pengguna: readonly PenggunaFkrtl[], faskes: readonly { kode_ppk: string }[]) {
  const dikenal = new Set(faskes.map(f => f.kode_ppk));
  const rs = new Set(pengguna.filter(p => p.aktif && dikenal.has(p.kode_ppk)).map(p => p.kode_ppk));
  return {
    rsBerakun: rs.size, totalRs: faskes.length,
    wajibGanti: pengguna.filter(p => statusPengguna(p) === 'wajib_ganti').length,
    nonaktif: pengguna.filter(p => !p.aktif).length,
  };
}

export function saringPengguna(pengguna: readonly PenggunaFkrtl[], saring: SaringanPengguna): PenggunaFkrtl[] {
  const cocok = pencocokCari(saring.cari);
  return pengguna.filter(p =>
    cocok(p.nama, p.username || '', p.email, p.faskes.nama_ppk, p.kode_ppk)
    && (!saring.kabupaten || p.faskes.kabupaten === saring.kabupaten)
    && (!saring.status || statusPengguna(p) === saring.status));
}

const FORMAT_WIB = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Jakarta', day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
});

/** Waktu login terakhir dari Auth0 (UTC) dalam WIB: "dd/mm/yyyy hh:mm". */
export function formatLoginTerakhir(iso: string | null | undefined): string {
  const waktu = iso ? new Date(iso) : null;
  if (!waktu || Number.isNaN(waktu.getTime())) return 'Belum pernah';
  return FORMAT_WIB.format(waktu).replace(',', '');
}

export type JenisFaskes = 'Rumah sakit' | 'Klinik utama' | '';
/** Sama dengan aturan server (index.py): huruf ke-5 kode PPK. */
export const jenisFaskes = (kode: string): JenisFaskes => {
  const huruf = kode.charAt(4).toUpperCase();
  return huruf === 'R' ? 'Rumah sakit' : huruf === 'S' ? 'Klinik utama' : '';
};

/** Kunci baris dan parameter URL untuk akun yang kodenya tidak ada di daftar faskes. */
export const KODE_TANPA_FASKES = 'tanpa-faskes';
const POLA_KODE = /^[0-9]{4}[A-Z][0-9]{3}$/;

export type BarisFaskes = {
  kode_ppk: string; nama_ppk: string; kabupaten: string; jenis: JenisFaskes;
  akun: PenggunaFkrtl[]; aktif: number; wajibGanti: number;
  lengkap: boolean; tanpaFaskes: boolean;
};
export type SaringanFaskes = { cari: string; kabupaten: string; jenis: '' | Exclude<JenisFaskes, ''>; profil: '' | 'lengkap' | 'belum' };

const hitung = (akun: PenggunaFkrtl[]) => ({
  akun, aktif: akun.filter(a => statusPengguna(a) === 'aktif').length, wajibGanti: akun.filter(a => statusPengguna(a) === 'wajib_ganti').length,
});

/** Satu baris per faskes referensi; belum lengkap dulu, lalu nama. Akun yang kodenya tidak dikenal masuk baris terakhir. */
export function susunBarisFaskes(faskes: readonly FaskesRef[], pengguna: readonly PenggunaFkrtl[], profil: PetaRingkasProfil): BarisFaskes[] {
  const perKode = new Map<string, PenggunaFkrtl[]>();
  for (const p of pengguna) {
    const kode = (p.kode_ppk || '').toUpperCase();
    perKode.set(kode, [...(perKode.get(kode) || []), p]);
  }
  const baris = faskes.map(f => {
    const kode = f.kode_ppk.toUpperCase();
    const akun = perKode.get(kode) || [];
    perKode.delete(kode);
    return { kode_ppk: kode, nama_ppk: f.nama_ppk, kabupaten: f.kabupaten, jenis: jenisFaskes(kode), ...hitung(akun), lengkap: profil[kode]?.lengkap === true, tanpaFaskes: false };
  });
  baris.sort((a, b) => Number(a.lengkap) - Number(b.lengkap) || a.nama_ppk.localeCompare(b.nama_ppk, 'id'));
  const yatim = [...perKode.values()].flat();
  if (yatim.length) baris.push({ kode_ppk: KODE_TANPA_FASKES, nama_ppk: 'Akun tanpa faskes', kabupaten: '', jenis: '', ...hitung(yatim), lengkap: false, tanpaFaskes: true });
  return baris;
}

export function saringBarisFaskes(baris: readonly BarisFaskes[], saring: SaringanFaskes): BarisFaskes[] {
  const cocok = pencocokCari(saring.cari);
  return baris.filter(b => b.tanpaFaskes
    ? !saring.kabupaten && !saring.jenis && !saring.profil && cocok(b.nama_ppk)
    : cocok(b.nama_ppk, b.kode_ppk)
      && (!saring.kabupaten || b.kabupaten === saring.kabupaten)
      && (!saring.jenis || b.jenis === saring.jenis)
      && (!saring.profil || b.lengkap === (saring.profil === 'lengkap')));
}

export const teksAkun = (b: BarisFaskes) => b.akun.length === 0 ? 'Belum ada akun'
  : `${b.aktif} aktif dari ${b.akun.length}${b.wajibGanti ? ` · ${b.wajibGanti} wajib ganti sandi` : ''}`;

export type ParamUrl = { tampilan: 'faskes' | 'akun'; faskes: string | null; lihatPin: boolean; /** Login ulang lewat pengalihan memakai akun lain. */ akunLain: boolean };
/** Kode dari URL masuk ke alamat API, jadi hanya bentuk kode PPK yang sah yang diterima. */
export function bacaParamUrl(search: string): ParamUrl {
  const q = new URLSearchParams(search);
  const kode = (q.get('faskes') || '').toUpperCase();
  return {
    tampilan: q.get('tampilan') === 'akun' ? 'akun' : 'faskes',
    faskes: POLA_KODE.test(kode) ? kode : q.get('faskes') === KODE_TANPA_FASKES ? KODE_TANPA_FASKES : null,
    lihatPin: q.get('lihat-pin') === '1',
    akunLain: q.get('lihat-pin') === 'akun-lain',
  };
}

/** Query baru untuk replaceState; lihat-pin selalu dibuang karena hanya sekali pakai. */
export function tulisParamUrl(search: string, param: ParamUrl): string {
  const q = new URLSearchParams(search);
  q.set('tampilan', param.tampilan);
  if (param.faskes) q.set('faskes', param.faskes); else q.delete('faskes');
  q.delete('lihat-pin');
  return `?${q}`;
}

export function statusPinTeks(pin: StatusPin, sekarang = Date.now()): string {
  if (!pin.siap) return 'Fitur PIN belum aktif.';
  if (!pin.pin_ada) return 'Belum dibuat';
  if (pin.kunci_tetap) return 'Terkunci, perlu diatur ulang';
  if (pin.terkunci_sampai && Date.parse(pin.terkunci_sampai) > sekarang) return `Terkunci sampai ${jamWib(pin.terkunci_sampai)} WIB (5 kali salah)`;
  return pin.aktif_sejak ? `Aktif sejak ${tanggalWib(pin.aktif_sejak)}` : 'Aktif';
}
