/** Nama dan peran untuk ditampilkan saja; data sesi dan log tidak diubah. */
export function namaTampilan(user: { name?: string; username?: string } | null | undefined): string {
  const mentah = (user?.name || user?.username || '').trim();
  if (!mentah) return 'Pengguna';
  if (!mentah.includes('@')) return mentah;
  const kata = mentah.split('@')[0].split(/[._-]+/).filter(Boolean);
  return kata.map(k => k[0].toUpperCase() + k.slice(1)).join(' ') || 'Pengguna';
}

const LABEL_PERAN: Record<string, string> = {
  viewer: 'Pengguna',
  User: 'Pengguna',
  Admin: 'Admin',
  'Super Admin': 'Super Admin',
  'Petugas RS': 'Petugas RS',
  'Staf Internal': 'Staf Internal',
};

export function peranTampilan(role: string | null | undefined): string {
  return LABEL_PERAN[role || ''] || role || 'Pengguna';
}

/** Sama dengan pemeriksaan PUT /api/v1/profil-admin; server tetap memeriksa ulang (termasuk karakter yang boleh). */
export function periksaNamaTampilan(nama: string): string | null {
  if (nama.length < 3 || nama.length > 60) return 'Nama tampilan perlu 3–60 karakter.';
  if (nama.includes('@')) return 'Jangan pakai alamat email sebagai nama tampilan.';
  // Padanan [\w .,'()-] Python (huruf dan angka Unicode).
  if (!/^[\p{L}\p{N}_ .,'()-]+$/u.test(nama)) return "Nama tampilan hanya boleh berisi huruf, angka, spasi, dan tanda . , ' ( ) -.";
  if (!/[A-Za-z]/.test(nama)) return 'Nama tampilan perlu memuat huruf.';
  if (nama.toLowerCase().startsWith('super admin')) return 'Tidak perlu menulis "Super Admin"; awalan itu ditambahkan otomatis.';
  return null;
}
