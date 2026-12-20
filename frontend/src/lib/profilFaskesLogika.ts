// Logika murni halaman Profil faskes (petugas): validasi PIC, aturan PIN di sisi klien, dan format waktu WIB.
import type { StatusPin } from './profilFaskes';

export type IsianPic = { nama: string; hp: string; email: string };
export type GalatPic = Partial<Record<keyof IsianPic, string>>;
export type KeadaanPin = 'mati' | 'terkunci_tetap' | 'terkunci' | 'aktif' | 'direset' | 'belum';

export const PESAN_PIN_6 = 'PIN harus 6 angka.';
export const PESAN_PIN_LEMAH = 'PIN terlalu mudah ditebak. Hindari angka berurutan atau sama semua.';
export const PESAN_PIN_ULANG = 'PIN baru belum sama dengan ulangannya.';

/** Sama dengan normalisasi_hp server (api/profil_fkrtl.py): 08xx / 62xx / +62xx menjadi +628xx, atau null. */
export function normalisasiHp(teks: string): string | null {
  const angka = teks.replace(/[\s().-]/g, '');
  const awalan = ['+62', '62', '0'].find(a => angka.startsWith(a));
  if (awalan === undefined) return null;
  const sisa = angka.slice(awalan.length);
  return /^8[0-9]{8,11}$/.test(sisa) ? `+62${sisa}` : null;
}

/** Server menyimpan email dipangkas dan huruf kecil; kosong berarti tidak diisi. */
export const normalisasiEmail = (teks: string): string | null => teks.trim().toLowerCase() || null;

const RE_EMAIL = /^[^\s@]+@[^\s@]+\.[A-Za-z]{2,63}$/;
export const emailSah = (teks: string) => teks.trim().length <= 254 && RE_EMAIL.test(teks.trim());

/** `pinSiap` false: nomor HP dan email PIC hanya-baca, jadi tidak boleh menghalangi penyimpanan nama. */
export function validasiPic(isian: IsianPic, pinSiap = true): GalatPic {
  const galat: GalatPic = {};
  const nama = isian.nama.trim();
  if (nama.length < 3 || nama.length > 80) galat.nama = 'Nama PIC wajib diisi, 3–80 karakter.';
  if (!pinSiap) return galat;
  if (!normalisasiHp(isian.hp)) galat.hp = 'Nomor HP belum lengkap. Pakai 10–13 digit, diawali 08 atau +62.';
  if (isian.email.trim() && !emailSah(isian.email)) galat.email = 'Format email belum benar.';
  return galat;
}

/** Label field yang dilindungi PIN dan berubah dibanding data tersimpan. */
export function fieldDilindungiBerubah(awal: { pic_hp: string | null; pic_email: string | null }, isian: Pick<IsianPic, 'hp' | 'email'>): string[] {
  const berubah: string[] = [];
  if (normalisasiHp(isian.hp) !== (awal.pic_hp ?? null)) berubah.push('nomor HP PIC');
  if (normalisasiEmail(isian.email) !== (awal.pic_email ?? null)) berubah.push('email PIC');
  return berubah;
}

export function gabungFrasa(frasa: readonly string[]): string {
  if (frasa.length <= 1) return frasa[0] ?? '';
  if (frasa.length === 2) return `${frasa[0]} dan ${frasa[1]}`;
  return `${frasa.slice(0, -1).join(', ')}, dan ${frasa[frasa.length - 1]}`;
}

export const cekPin = (pin: string) => (/^[0-9]{6}$/.test(pin) ? '' : PESAN_PIN_6);

function pinLemah(pin: string): boolean {
  const d = [...pin].map(Number);
  const langkah = d.slice(1).map((x, i) => x - d[i]);
  return langkah.every(l => l === 0) || langkah.every(l => l === 1) || langkah.every(l => l === -1);
}

/** Galat untuk PIN baru dan ulangannya; server tetap memeriksa aturan lengkap (termasuk digit kode PPK). */
export function cekPinBaru(baru: string, ulang: string): { baru?: string; ulang?: string } {
  const galat: { baru?: string; ulang?: string } = {};
  const format = cekPin(baru);
  if (format) galat.baru = format;
  else if (pinLemah(baru)) galat.baru = PESAN_PIN_LEMAH;
  if (ulang !== baru) galat.ulang = PESAN_PIN_ULANG;
  return galat;
}

const BAGIAN_WIB = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Jakarta', day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
});

function bagianWib(iso: string | null | undefined): { tanggal: string; jam: string } | null {
  const waktu = iso ? new Date(iso) : null;
  if (!waktu || Number.isNaN(waktu.getTime())) return null;
  const [tanggal, jam] = BAGIAN_WIB.format(waktu).split(', ');
  return { tanggal, jam };
}

/** "dd/mm/yyyy hh:mm" dalam WIB; teks kosong bila waktu tidak sah. */
export const formatWib = (iso: string | null | undefined) => { const b = bagianWib(iso); return b ? `${b.tanggal} ${b.jam}` : ''; };
export const tanggalWib = (iso: string | null | undefined) => bagianWib(iso)?.tanggal ?? '';
export const jamWib = (iso: string | null | undefined) => bagianWib(iso)?.jam ?? '';

export const JEDA_KIRIM_DETIK = 60;

/** Sisa detik sebelum "Kirim ulang" boleh ditekan; server tetap menjaga batasnya sendiri. */
export function sisaJedaKirim(dibuatPada: string | null | undefined, sekarangMs: number): number {
  const mulai = dibuatPada ? Date.parse(dibuatPada) : NaN;
  if (Number.isNaN(mulai)) return 0;
  return Math.min(JEDA_KIRIM_DETIK, Math.max(0, Math.ceil(JEDA_KIRIM_DETIK - (sekarangMs - mulai) / 1000)));
}

export function labelKirimUlang(sisa: number): string {
  if (sisa <= 0) return 'Kirim ulang';
  return `Kirim ulang (${Math.floor(sisa / 60)}:${String(sisa % 60).padStart(2, '0')})`;
}

/** `adaReset`: ada pemberitahuan PIN di-reset Super Admin, membedakan "belum pernah" dari "di-reset". */
export function keadaanPin(status: StatusPin, adaReset: boolean): KeadaanPin {
  if (!status.siap) return 'mati';
  if (status.kunci_tetap) return 'terkunci_tetap';
  if (status.terkunci_sampai) return 'terkunci';
  if (status.pin_ada) return 'aktif';
  return adaReset ? 'direset' : 'belum';
}

export function inisial(nama: string): string {
  const kata = nama.trim().split(/\s+/).filter(Boolean);
  if (kata.length === 0) return '?';
  const huruf = kata.length === 1 ? kata[0].slice(0, 2) : kata[0][0] + kata[1][0];
  return huruf.toUpperCase();
}

/** Pesan Paper galat saat profil gagal dimuat. */
export function pesanGalatMuat(error: unknown): string {
  const res = (error as { response?: { status?: number; data?: { detail?: unknown } } })?.response;
  const detail = typeof res?.data?.detail === 'string' ? res.data.detail : '';
  if (res?.status === 403 && /belum terhubung/i.test(detail)) return 'Akun Anda belum terhubung ke faskes. Hubungi Super Admin.';
  return detail || 'Coba muat kembali sebentar lagi.';
}

export type JenisGalatPin = 'salah' | 'diperlukan' | 'terkunci' | 'belum_ada' | 'lain';

/** Server tidak mengirim kode galat PIN, jadi dikenali dari status dan awal teksnya (api/index.py _galat_pin, _galat_profil). */
export function jenisGalatPin(status: number, pesan: string): JenisGalatPin {
  if (status === 423) return 'terkunci';
  if (status === 404 && pesan.startsWith('PIN belum dibuat')) return 'belum_ada';
  if (status === 403 && pesan.startsWith('PIN profil diperlukan')) return 'diperlukan';
  if (status === 403 && /^PIN (lama )?salah/.test(pesan)) return 'salah';
  return 'lain';
}

/** Server tidak menyebut jam di galat 423; jamnya dibaca dari status PIN. */
export function pesanKunci(status: StatusPin | undefined, cadangan: string): string {
  if (status?.kunci_tetap) return 'PIN terkunci karena terlalu sering salah. Minta Super Admin me-reset PIN, lalu buat PIN baru.';
  const jam = jamWib(status?.terkunci_sampai);
  return jam ? `PIN terkunci karena 5 kali salah. Coba lagi pukul ${jam} WIB.` : cadangan;
}
