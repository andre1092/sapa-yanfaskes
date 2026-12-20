import { galatApi } from '../../lib/profilFaskes';

// Kunci ['profil-rs'] dan ['pemberitahuan'] sama dengan kueri di InsightTracerDashboard.
export const KUNCI_PROFIL = ['profil-rs'];
export const KUNCI_PIN = ['profil-rs-pin'];
export const KUNCI_LOGO = ['profil-rs-logo'];
export const KUNCI_PEMBERITAHUAN = ['pemberitahuan'];

export type Kabar = { jenis: 'success' | 'info' | 'error'; teks: string };

export class GalatKirim extends Error {
  status: number;
  constructor(status: number, pesan: string) {
    super(pesan);
    this.status = status;
  }
}

/** Galat axios memuat isi permintaan (termasuk PIN) dan disimpan cache mutasi, jadi hanya status dan pesannya yang diteruskan. */
export async function tanpaIsi<T>(janji: Promise<T>, cadangan: string): Promise<T> {
  try {
    return await janji;
  } catch (error) {
    const { status, pesan } = galatApi(error, cadangan);
    throw new GalatKirim(status, pesan);
  }
}
