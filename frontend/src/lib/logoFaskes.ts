// Pengecilan logo faskes di browser: potong persegi di tengah, 256 × 256, WebP lalu JPEG sampai < 100 KB.

export const BATAS_LOGO = 100 * 1024;
export const SISI_LOGO = 256;
export const JENIS_LOGO = ['image/png', 'image/jpeg', 'image/webp'];
const MUTU = [0.9, 0.8, 0.7, 0.6, 0.5, 0.4];

export const PESAN_LOGO = {
  format: 'Format gambar belum didukung. Pakai PNG, JPG, atau WebP.',
  baca: 'Gambar tidak bisa dibaca.',
  besar: 'Logo masih lebih dari 100 KB setelah dikecilkan. Pakai gambar yang lebih sederhana.',
} as const;

export class GalatLogo extends Error {
  jenis: keyof typeof PESAN_LOGO;
  constructor(jenis: keyof typeof PESAN_LOGO) {
    super(PESAN_LOGO[jenis]);
    this.jenis = jenis;
  }
}

export function potongPersegi(lebar: number, tinggi: number): { sx: number; sy: number; sisi: number } {
  const sisi = Math.min(lebar, tinggi);
  return { sx: Math.floor((lebar - sisi) / 2), sy: Math.floor((tinggi - sisi) / 2), sisi };
}

/** Coba WebP lalu JPEG dengan mutu menurun; browser tanpa WebP mengembalikan PNG, jadi jenis hasil dicek. */
export async function kodekanDiBawahBatas<T extends Pick<Blob, 'type' | 'size'>>(kodekan: (jenis: string, mutu: number) => Promise<T | null>, batas = BATAS_LOGO): Promise<T> {
  for (const jenis of ['image/webp', 'image/jpeg']) {
    for (const mutu of MUTU) {
      const hasil = await kodekan(jenis, mutu);
      if (!hasil || hasil.type !== jenis) break;
      if (hasil.size < batas) return hasil;
    }
  }
  throw new GalatLogo('besar');
}

/** Berkas pilihan petugas menjadi Blob logo siap unggah; melempar GalatLogo. */
export async function kecilkanLogo(berkas: File): Promise<Blob> {
  if (!JENIS_LOGO.includes(berkas.type)) throw new GalatLogo('format');
  let gambar: ImageBitmap;
  try { gambar = await createImageBitmap(berkas); } catch { throw new GalatLogo('baca'); }
  try {
    const kanvas = document.createElement('canvas');
    kanvas.width = SISI_LOGO;
    kanvas.height = SISI_LOGO;
    const ctx = kanvas.getContext('2d');
    if (!ctx) throw new GalatLogo('baca');
    const { sx, sy, sisi } = potongPersegi(gambar.width, gambar.height);
    // Latar putih: JPEG tidak punya transparansi, dan area bening akan menjadi hitam.
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, SISI_LOGO, SISI_LOGO);
    ctx.drawImage(gambar, sx, sy, sisi, sisi, 0, 0, SISI_LOGO, SISI_LOGO);
    return await kodekanDiBawahBatas<Blob>((jenis, mutu) => new Promise(selesai => kanvas.toBlob(selesai, jenis, mutu)));
  } finally {
    gambar.close();
  }
}
