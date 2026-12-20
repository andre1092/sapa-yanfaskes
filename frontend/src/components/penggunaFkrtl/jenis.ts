import type { StatusPengguna } from '../../lib/penggunaFkrtl';

export type Kabar = { jenis: 'success' | 'error'; teks: string };

export const STATUS: Record<StatusPengguna, { label: string; color: 'success' | 'warning' | 'default' }> = {
  aktif: { label: 'Aktif', color: 'success' },
  wajib_ganti: { label: 'Wajib ganti sandi', color: 'warning' },
  nonaktif: { label: 'Nonaktif', color: 'default' },
};
