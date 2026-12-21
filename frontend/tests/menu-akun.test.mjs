import assert from 'node:assert/strict';
import { test } from 'node:test';
import { muat } from './muat-modul.mjs';

// Menu akun di chip nama kanan atas (revisi 21 Des): profil pindah dari sidebar ke sini.
const { renderToString } = await import('react-dom/server');
const { createElement: h } = await import('react');
const { MenuList } = await import('@mui/material');
const { MenuAkun, IsiMenuAkun } = await muat('components/MenuAkun.tsx');

const dasar = { nama: 'test', email: 'petugas@contoh.invalid', peran: 'Petugas RS', href: key => `/${key.toLowerCase().replace(/ /g, '-')}`, onPilih() {}, onKeluar() {} };
// Gaya sisipan dan penanda teks React dibuang supaya yang tersisa hanya struktur dan teks yang dibaca pengguna.
const bersih = html => html.replace(/<style[^>]*>[\s\S]*?<\/style>/g, '').replaceAll('<!-- -->', '');
const isi = props => bersih(renderToString(h(MenuList, null, IsiMenuAkun({ ...dasar, item: [], jumlahPemberitahuan: 0, ...props }))));
const itemMenu = html => [...html.matchAll(/<(?:li|a)\b[^>]*role="menuitem"[^>]*>([\s\S]*?)<\/(?:li|a)>/g)].map(m => m[1].replace(/<[^>]+>/g, '').trim());

test('menu akun petugas RS: identitas dengan nama faskes, lalu Profil faskes dan Keluar', () => {
  const html = isi({ namaFaskes: 'KLINIK CONTOH', item: [['Profil faskes', 'Profil faskes']] });
  for (const teks of ['test', 'petugas@contoh.invalid', 'Petugas RS', 'KLINIK CONTOH']) assert.ok(html.includes(teks), teks);
  assert.deepEqual(itemMenu(html), ['Profil faskes', 'Keluar'], 'identitas bukan item menu');
  assert.match(html, /<a\b[^>]*role="menuitem"[^>]*href="\/profil-faskes"/);
});

test('menu akun: jumlah pemberitahuan keamanan tampil di item Profil faskes dengan teks untuk pembaca layar', () => {
  const html = isi({ item: [['Profil faskes', 'Profil faskes']], jumlahPemberitahuan: 2 });
  assert.match(html, /2 pemberitahuan keamanan/);
  assert.doesNotMatch(isi({ item: [['Profil faskes', 'Profil faskes']] }), /pemberitahuan keamanan/);
});

test('menu akun Super Admin: Profil saya dan Keluar; tanpa profil tersimpan hanya Keluar', () => {
  const html = isi({ nama: 'Admin Uji', peran: 'Super Admin', onProfilSaya() {} });
  assert.deepEqual(itemMenu(html), ['Profil saya', 'Keluar']);
  assert.doesNotMatch(html, /Profil faskes/);
  assert.deepEqual(itemMenu(isi({ nama: 'Admin Uji', peran: 'Super Admin' })), ['Keluar']);
});

test('menu akun Super Admin: Profil saya sudah tampil saat profil masih dimuat, nonaktif dengan teks memuat', () => {
  const html = isi({ nama: 'Admin Uji', peran: 'Super Admin', onProfilSaya() {}, profilSaya: { kunci: [], namaTersimpan: null, namaAkun: 'Admin Uji', memuat: true } });
  const profil = html.match(/<li\b[^>]*role="menuitem"[^>]*>(?:(?!<\/li>)[\s\S])*Profil saya[\s\S]*?<\/li>/)?.[0] ?? '';
  assert.match(profil, /aria-disabled="true"/);
  assert.match(profil, /memuat/);
  const siap = isi({ nama: 'Admin Uji', peran: 'Super Admin', onProfilSaya() {}, profilSaya: { kunci: [], namaTersimpan: null, namaAkun: 'Admin Uji' } });
  assert.doesNotMatch(siap, /aria-disabled="true"|memuat/);
});

test('chip nama adalah tombol pembuka menu, dengan titik penanda bila ada pemberitahuan', () => {
  const tombol = props => renderToString(h(MenuAkun, { ...dasar, item: [], jumlahPemberitahuan: 0, ...props })).match(/<button\b[^>]*>/)?.[0] ?? '';
  const t = tombol();
  for (const atribut of ['aria-haspopup="menu"', 'aria-expanded="false"', 'aria-label="Menu akun test"']) assert.ok(t.includes(atribut), atribut);
  // Penanda masuk ke aria-label; teks anak tombol tidak dibaca karena aria-label menimpanya.
  assert.ok(tombol({ jumlahPemberitahuan: 1 }).includes('aria-label="Menu akun test, ada pemberitahuan keamanan"'));
});

const { DialogProfilSaya } = await muat('components/DialogProfilSaya.tsx');
const { periksaNamaTampilan } = await muat('lib/namaTampilan.ts');

test('nama tampilan: 3–60 karakter dan bukan alamat email, sama dengan pemeriksaan server', () => {
  assert.equal(periksaNamaTampilan('Ab'), 'Nama tampilan perlu 3–60 karakter.');
  assert.equal(periksaNamaTampilan('A'.repeat(61)), 'Nama tampilan perlu 3–60 karakter.');
  assert.equal(periksaNamaTampilan('admin@contoh.invalid'), 'Jangan pakai alamat email sebagai nama tampilan.');
  assert.equal(periksaNamaTampilan('Andi <b>'), "Nama tampilan hanya boleh berisi huruf, angka, spasi, dan tanda . , ' ( ) -.");
  assert.equal(periksaNamaTampilan('((( 123'), 'Nama tampilan perlu memuat huruf.');
  assert.equal(periksaNamaTampilan('\u3164\u3164\u3164'), 'Nama tampilan perlu memuat huruf.');
  assert.equal(periksaNamaTampilan('Super Admin Budi'), 'Tidak perlu menulis "Super Admin"; awalan itu ditambahkan otomatis.');
  for (const sah of ['Andi Admin', "dr. Siti Nur'aini (Admin-2)", 'Ádám Ñoño']) assert.equal(periksaNamaTampilan(sah), null, sah);
});

test('dialog Profil saya: nama tampilan bisa diubah, email dan peran hanya dibaca', async () => {
  const { QueryClient, QueryClientProvider } = await import('@tanstack/react-query');
  const { ThemeProvider, createTheme } = await import('@mui/material/styles');
  // Tanpa portal supaya isi dialog ikut dirender di server.
  const tema = createTheme({ components: { MuiDialog: { defaultProps: { disablePortal: true } } } });
  const dialog = namaTersimpan => bersih(renderToString(h(ThemeProvider, { theme: tema }, h(QueryClientProvider, { client: new QueryClient() },
    h(DialogProfilSaya, { open: true, kunci: ['profil-admin', 'u1'], namaTersimpan, namaAkun: 'Admin Uji', email: 'admin@contoh.invalid', peran: 'Super Admin', onClose() {}, onExited() {} })))));
  const awal = dialog(null);
  for (const teks of ['Profil saya', 'Nama tampilan', 'value="Admin Uji"', 'sebagai &quot;Super Admin Admin Uji&quot;', 'Saat ini memakai nama dari akun login.', 'admin@contoh.invalid', 'Super Admin',
    'Email dan peran diatur lewat akun login.']) assert.ok(awal.includes(teks), teks);
  assert.equal((awal.match(/<input\b/g) ?? []).length, 1, 'hanya nama tampilan yang bisa diisi');
  const tersimpan = dialog('Andi Admin');
  assert.ok(tersimpan.includes('value="Andi Admin"'));
  assert.ok(!tersimpan.includes('Saat ini memakai nama dari akun login.'));
});
