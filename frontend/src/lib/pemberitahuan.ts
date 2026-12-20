import type { Pemberitahuan } from './profilFaskes';

// Teks pemberitahuan keamanan profil faskes untuk Petugas RS (desain akun faskes v1.3, bagian 7A).

/** Banner menampilkan paling banyak sekian pemberitahuan terbaru; sisanya ditautkan ke Profil faskes. */
export const MAKS_TAMPIL = 3;

export const saranPemberitahuan = (jenis: string) => (jenis === 'pin_dikunci'
  ? 'Bila bukan petugas faskes Anda yang mencoba PIN, beri tahu Super Admin.'
  : 'Bila tidak ada permintaan dari faskes Anda, hubungi Super Admin.');

const fWaktu = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Jakarta', day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });

/** ISO dari server menjadi "16/12/2026 14:05 WIB", sama dengan kartu profil; tanggal rusak menjadi string kosong. */
export function waktuWib(iso: string | null | undefined): string {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime()) ? `${fWaktu.format(d).replace(',', '')} WIB` : '';
}

const AWAL: Record<string, string> = {
  pin_dilihat: 'PIN profil dilihat',
  pin_diatur_ulang: 'PIN profil di-reset',
  sandi_diatur_ulang: 'Sandi akun petugas diatur ulang',
  sandi_tautan_dikirim: 'Tautan setel sandi akun petugas dikirim ke email faskes',
  email_faskes_diminta: 'Penggantian email faskes diminta',
  email_faskes_diganti: 'Email faskes diganti',
};

export function teksPemberitahuan(p: Pemberitahuan): string {
  const waktu = waktuWib(p.at);
  const pada = waktu ? ` pada ${waktu}` : '';
  if (p.jenis === 'pin_dikunci') return `PIN profil terkunci${pada} karena berulang kali salah. Bila PIN masih terkunci, minta Super Admin me-reset PIN, lalu buat PIN baru.`;
  const oleh = p.oleh?.trim() ? ` oleh ${p.oleh.trim()}` : '';
  return `${AWAL[p.jenis] ?? 'Ada kejadian keamanan pada profil faskes'}${oleh}${pada}.`;
}

export function belumDibaca(daftar: Pemberitahuan[] | null | undefined): Pemberitahuan[] {
  return (daftar ?? []).filter(p => !p.dibaca_pada);
}

/** Server sudah mengurutkan terbaru dulu. */
export function ringkasBanner(daftar: Pemberitahuan[]): { tampil: Pemberitahuan[]; lainnya: number } {
  return { tampil: daftar.slice(0, MAKS_TAMPIL), lainnya: Math.max(0, daftar.length - MAKS_TAMPIL) };
}
