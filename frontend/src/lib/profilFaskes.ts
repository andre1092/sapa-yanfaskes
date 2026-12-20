// Bentuk jawaban API profil faskes, PIN, dan pemberitahuan (api/index.py, api/profil_fkrtl.py).
// Tanggal datang sebagai string ISO dengan zona waktu.

export type IdentitasFaskes = { kode_ppk: string; nama_ppk: string; kabupaten: string; jenis: 'Rumah sakit' | 'Klinik utama' | '' };

export type PermintaanEmail = {
  email_baru: string;
  oleh: string;
  oleh_super_admin: boolean;
  dibuat_pada: string;
  kedaluwarsa: string;
  kedaluwarsa_lewat: boolean;
};

export type ProfilFaskes = {
  faskes: IdentitasFaskes;
  logo_ada: boolean;
  pic_nama: string | null;
  pic_hp: string | null;
  pic_email: string | null;
  email_faskes: string | null;
  versi: number;
  diubah_pada: string | null;
  diubah_oleh: string;
  permintaan_email: PermintaanEmail | null;
  lengkap: boolean;
};

export type StatusPin = {
  pin_ada: boolean;
  terkunci_sampai: string | null;
  kunci_tetap: boolean;
  aktif_sejak: string | null;
  siap: boolean;
};

/** GET /api/v1/pengguna-fkrtl/rs/{kode}/profil (Super Admin). */
export type ProfilFaskesAdmin = ProfilFaskes & { pin: StatusPin };

/** GET /api/v1/pengguna-fkrtl/profil: hanya kode yang sudah punya baris profil. */
export type RingkasProfil = { logo_ada: boolean; lengkap: boolean; pin_ada: boolean; email_menunggu: boolean; diubah_pada: string | null };
export type PetaRingkasProfil = Record<string, RingkasProfil>;

export type JenisPemberitahuan =
  | 'pin_dilihat'
  | 'pin_diatur_ulang'
  | 'pin_dikunci'
  | 'sandi_diatur_ulang'
  | 'sandi_tautan_dikirim'
  | 'email_faskes_diminta'
  | 'email_faskes_diganti';

/** GET /api/v1/profil-rs/notifikasi: maksimal 50, terbaru dulu. */
export type Pemberitahuan = { id: number; at: string; jenis: JenisPemberitahuan | string; oleh: string; dibaca_pada: string | null };

/** POST /api/v1/profil-rs/email/konfirmasi (tanpa masuk). */
export type KeadaanKonfirmasi = 'berhasil' | 'tidak_dikenal' | 'dipakai' | 'dicabut' | 'kedaluwarsa' | 'galat';

/** Server menolak melihat PIN bila sesi lebih tua dari 5 menit; dikenali dari teks persisnya. */
export const PESAN_MASUK_ULANG = 'Masuk ulang diperlukan sebelum melihat PIN.';
export const PESAN_AKUN_LAIN = 'Anda masuk dengan akun lain, jadi PIN tidak dibuka. SAPA kini memakai akun tersebut. Untuk melihat PIN, masuk ulang dengan akun Super Admin.';

/** Status HTTP dan pesan `detail` dari galat axios; pesan cadangan bila server tidak mengirim teks. */
export function galatApi(error: unknown, cadangan: string): { status: number; pesan: string } {
  const res = (error as { response?: { status?: unknown; data?: { detail?: unknown } } })?.response;
  const detail = res?.data?.detail;
  return { status: typeof res?.status === 'number' ? res.status : 0, pesan: typeof detail === 'string' ? detail : cadangan };
}
