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

test('menu akun Super Admin: identitas dan Keluar saja', () => {
  const html = isi({ nama: 'Admin Uji', peran: 'Super Admin' });
  assert.deepEqual(itemMenu(html), ['Keluar']);
  assert.doesNotMatch(html, /Profil faskes/);
});

test('chip nama adalah tombol pembuka menu, dengan titik penanda bila ada pemberitahuan', () => {
  const tombol = props => renderToString(h(MenuAkun, { ...dasar, item: [], jumlahPemberitahuan: 0, ...props })).match(/<button\b[^>]*>/)?.[0] ?? '';
  const t = tombol();
  for (const atribut of ['aria-haspopup="menu"', 'aria-expanded="false"', 'aria-label="Menu akun test"']) assert.ok(t.includes(atribut), atribut);
  assert.doesNotMatch(renderToString(h(MenuAkun, { ...dasar, item: [], jumlahPemberitahuan: 0 })), /ada pemberitahuan keamanan/);
  assert.match(renderToString(h(MenuAkun, { ...dasar, item: [], jumlahPemberitahuan: 1 })), /ada pemberitahuan keamanan/);
});
