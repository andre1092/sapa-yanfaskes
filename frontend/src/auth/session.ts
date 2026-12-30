import type { User } from '@auth0/auth0-react';
import type { AuthUser } from '../store/authStore';

export function safeReturnTo(value: unknown): string {
  if (typeof value !== 'string' || !value.startsWith('/') || value.startsWith('//') || (value.includes('\\') || [...value].some(char => char.charCodeAt(0) < 32))) return '/';
  try {
    const url = new URL(value, window.location.origin);
    return url.origin === window.location.origin ? `${url.pathname}${url.search}${url.hash}` : '/';
  } catch { return '/'; }
}

export function mapAuth0User(user: User, rolesClaim?: string): AuthUser | null {
  if (!user.sub) return null;
  const trustedClaim = rolesClaim && /^https:\/\//.test(rolesClaim) ? user[rolesClaim] : undefined;
  const roles: string[] = Array.isArray(trustedClaim) ? trustedClaim.filter((role): role is string => typeof role === 'string') : [];
  const role = roles.some(value => ['super_admin', 'Super Admin'].includes(value)) ? 'Super Admin'
    : roles.some(value => ['admin', 'Admin'].includes(value)) ? 'Admin'
    // Akun rumah sakit hanya mendapat peran Petugas RS bila tidak punya peran lain.
    : roles.some(value => ['viewer', 'Viewer'].includes(value)) ? 'viewer'
    // Staf Internal bersama Petugas RS adalah salah atur; server menolak unduhan dan FKTP, jadi tampil sebagai viewer.
    : roles.some(value => ['staf_internal', 'Staf Internal'].includes(value)) ? (roles.some(value => ['petugas_rs', 'Petugas RS'].includes(value)) ? 'viewer' : 'Staf Internal')
    : roles.some(value => ['petugas_rs', 'Petugas RS'].includes(value)) ? 'Petugas RS' : 'viewer';
  return {
    id: user.sub, sub: user.sub, username: user.nickname || user.email || user.sub,
    name: user.name || user.nickname || 'Pengguna SAPA', email: user.email || '', role,
  };
}

type TokenGetter = () => Promise<string>;
let tokenGetter: TokenGetter | null = null;
let logoutHandler: (() => void) | null = null;
/** Akun setelah login ulang harus sama dengan sebelumnya; identitas yang tidak diketahui dianggap berbeda. */
export const akunSama = (lama: string | undefined, baru: string | undefined) => Boolean(lama) && lama === baru;

/** Login ulang lewat popup menerima akun mana pun, jadi akunnya dibandingkan setelah popup selesai. Galat popup diteruskan. */
export async function masukUlangDiPopup({ subLama, buka, subBaru }: {
  subLama: string | undefined; buka: () => Promise<unknown>; subBaru: () => Promise<string | undefined>;
}): Promise<'berhasil' | 'akun_lain'> {
  await buka();
  return akunSama(subLama, await subBaru()) ? 'berhasil' : 'akun_lain';
}

/** `pemilik`: akun yang datanya sedang di layar dan cache. Sesi yang berakhir juga pergantian; login pertama bukan. */
export const akunBerganti = (pemilik: string | undefined, sekarang: string | undefined) => Boolean(pemilik) && pemilik !== sekarang;

/** Pembaruan token bisa mengembalikan akun lain (login di popup atau tab lain); permintaan akun lama tidak boleh memakainya. */
export async function tokenMilikAkun({ sub, ambilToken, subSekarang }: {
  sub: string | undefined; ambilToken: () => Promise<string>; subSekarang: () => Promise<string | undefined>;
}): Promise<string> {
  const token = await ambilToken();
  if (!akunSama(sub, await subSekarang())) throw new Error('Akun yang masuk sudah berganti. Permintaan dibatalkan.');
  return token;
}

/** Tujuan setelah login ulang lewat pengalihan; `subLama` bukan teks berarti login biasa. Akun lain tidak ditawari melihat PIN. */
export function tujuanMasukUlang(tujuan: string, subLama: unknown, subBaru: string | undefined): string {
  return typeof subLama !== 'string' || akunSama(subLama, subBaru) ? tujuan : tujuan.replace('lihat-pin=1', 'lihat-pin=akun-lain');
}

/** Router menerima alamat berhuruf besar atau berakhir garis miring; tujuan login ulang selalu huruf kecil tanpa garis miring. */
export const tujuanDiHalamanIni = (tujuan: string | null, jalur: string): tujuan is string =>
  Boolean(tujuan?.startsWith(`${jalur.toLowerCase().replace(/\/+$/, '') || '/'}?`));

export function registerAuthSession(getToken: TokenGetter, logout: () => void): () => void {
  tokenGetter = getToken;
  logoutHandler = logout;
  return () => { if (tokenGetter === getToken) { tokenGetter = null; logoutHandler = null; } };
}
export async function getSessionToken(): Promise<string> {
  if (!tokenGetter) throw new Error('Sesi Auth0 belum siap. Silakan masuk kembali.');
  return tokenGetter();
}
export function logoutSession(): void { logoutHandler?.(); }

/**
 * Mode login dari GET /api/v1/auth/mode: 'auth0' (SPA lama, token Bearer di memori) atau 'bff'
 * (cookie sesi HttpOnly; browser tidak memegang token). null selama mode belum diketahui.
 */
export type ModeSesi = 'auth0' | 'bff';
let modeAktif: ModeSesi | null = null;
export function aturModeSesi(mode: ModeSesi | null): void { modeAktif = mode; }
export function modeSesi(): ModeSesi | null { return modeAktif; }

/** Penanda permintaan aplikasi SAPA; server BFF menolak POST bercookie tanpa header ini. */
export const HEADER_SAPA = { 'X-SAPA': '1' } as const;

/**
 * Sesi cookie (mode bff): hanya pengendali keluar yang didaftarkan, karena tidak ada token di browser.
 * getSessionToken tetap gagal tertutup di mode ini.
 */
let sesiCookieAktif = false;
export function registerCookieSession(logout: () => void): () => void {
  sesiCookieAktif = true;
  logoutHandler = logout;
  return () => { if (logoutHandler === logout) { sesiCookieAktif = false; logoutHandler = null; } };
}

/** Gagal bila tidak ada sesi aktif, di mode apa pun. */
export async function pastikanSesi(): Promise<void> {
  if (modeAktif === 'bff') {
    if (!sesiCookieAktif) throw new Error('Sesi berakhir. Silakan masuk kembali.');
    return;
  }
  await getSessionToken();
}

/** Isi GET /api/v1/auth/sesi. */
export type IsiSesi = { masuk?: unknown; peran?: unknown; nama?: unknown; kode?: unknown };

// label_peran server (api/index.py role_label) -> label peran di antarmuka (sama dengan mapAuth0User).
const PERAN_SESI: Record<string, string> = { super_admin: 'Super Admin', admin: 'Admin', viewer: 'viewer', petugas_rs: 'Petugas RS', staf_internal: 'Staf Internal' };

/** Proyeksi sesi cookie ke AuthUser. Peran tak dikenal menjadi 'viewer'; server tetap penentu hak. */
export function mapSesiBff(isi: IsiSesi | null | undefined): AuthUser | null {
  if (!isi || isi.masuk !== true) return null;
  const peran = typeof isi.peran === 'string' && Object.hasOwn(PERAN_SESI, isi.peran) ? PERAN_SESI[isi.peran] : 'viewer';
  const nama = typeof isi.nama === 'string' && isi.nama.trim() ? isi.nama.trim().slice(0, 100) : 'Pengguna SAPA';
  // Sesi tidak mengirim sub atau email, jadi id sama untuk semua sesi. Karena itu penyedia sesi cookie
  // mengosongkan cache kueri setiap kali pengguna berganti, dan keluar yang berhasil memuat ulang halaman.
  return { id: 'sesi', sub: 'sesi', username: nama, name: nama, email: '', role: peran };
}
