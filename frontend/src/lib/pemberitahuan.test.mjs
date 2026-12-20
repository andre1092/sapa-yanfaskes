import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('./pemberitahuan.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } });
const { waktuWib, teksPemberitahuan, saranPemberitahuan, belumDibaca, ringkasBanner, MAKS_TAMPIL } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

const AT = '2026-12-16T07:05:00+00:00';
const p = (id, jenis, oleh = 'Super Admin', dibaca_pada = null) => ({ id, at: AT, jenis, oleh, dibaca_pada });

test('waktu ditulis dalam WIB; tanggal rusak menjadi kosong', () => {
  assert.equal(waktuWib(AT), '16/12/2026 14:05 WIB');
  assert.equal(waktuWib('bukan tanggal'), '');
  assert.equal(waktuWib(''), '');
});

test('teks per jenis memuat pelaku dan waktu WIB', () => {
  assert.equal(teksPemberitahuan(p(1, 'pin_dilihat')), 'PIN profil dilihat oleh Super Admin pada 16/12/2026 14:05 WIB.');
  assert.equal(teksPemberitahuan(p(2, 'pin_diatur_ulang')), 'PIN profil di-reset oleh Super Admin pada 16/12/2026 14:05 WIB.');
  assert.equal(teksPemberitahuan(p(3, 'sandi_diatur_ulang')), 'Sandi akun petugas diatur ulang oleh Super Admin pada 16/12/2026 14:05 WIB.');
  assert.equal(teksPemberitahuan(p(9, 'sandi_tautan_dikirim')), 'Tautan setel sandi akun petugas dikirim ke email faskes oleh Super Admin pada 16/12/2026 14:05 WIB.');
  assert.equal(teksPemberitahuan(p(4, 'email_faskes_diminta')), 'Penggantian email faskes diminta oleh Super Admin pada 16/12/2026 14:05 WIB.');
  assert.equal(teksPemberitahuan(p(5, 'email_faskes_diganti', 'Petugas Contoh')), 'Email faskes diganti oleh Petugas Contoh pada 16/12/2026 14:05 WIB.');
});

test('PIN terkunci tanpa pelaku menjelaskan cara memulihkan', () => {
  assert.equal(teksPemberitahuan(p(6, 'pin_dikunci', '')), 'PIN profil terkunci pada 16/12/2026 14:05 WIB karena berulang kali salah. Bila PIN masih terkunci, minta Super Admin me-reset PIN, lalu buat PIN baru.');
});

test('saran PIN terkunci berbeda: penguncian bukan permintaan siapa pun', () => {
  assert.equal(saranPemberitahuan('pin_dikunci'), 'Bila bukan petugas faskes Anda yang mencoba PIN, beri tahu Super Admin.');
  assert.equal(saranPemberitahuan('pin_dilihat'), 'Bila tidak ada permintaan dari faskes Anda, hubungi Super Admin.');
});

test('jenis tidak dikenal memakai teks umum; pelaku kosong dan waktu rusak dilewati', () => {
  assert.equal(teksPemberitahuan(p(7, 'jenis_baru')), 'Ada kejadian keamanan pada profil faskes oleh Super Admin pada 16/12/2026 14:05 WIB.');
  assert.equal(teksPemberitahuan({ ...p(8, 'jenis_baru', ''), at: 'rusak' }), 'Ada kejadian keamanan pada profil faskes.');
});

test('hanya yang belum dibaca; daftar kosong atau belum ada aman', () => {
  const daftar = [p(3, 'pin_dilihat'), p(2, 'pin_dilihat', 'Super Admin', AT), p(1, 'pin_diatur_ulang')];
  assert.deepEqual(belumDibaca(daftar).map(x => x.id), [3, 1]);
  assert.deepEqual(belumDibaca(undefined), []);
  assert.deepEqual(belumDibaca(null), []);
});

test('banner: paling banyak 3 terbaru, sisanya dihitung', () => {
  assert.equal(MAKS_TAMPIL, 3);
  const daftar = [5, 4, 3, 2, 1].map(id => p(id, 'pin_dilihat'));
  const { tampil, lainnya } = ringkasBanner(daftar);
  assert.deepEqual(tampil.map(x => x.id), [5, 4, 3]);
  assert.equal(lainnya, 2);
  assert.deepEqual(ringkasBanner(daftar.slice(0, 2)), { tampil: daftar.slice(0, 2), lainnya: 0 });
});
