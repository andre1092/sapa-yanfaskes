import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const sumber = await readFile(new URL('./profilFaskesLogika.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(sumber, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } });
const mod = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);
const {
  normalisasiHp, normalisasiEmail, validasiPic, fieldDilindungiBerubah, gabungFrasa, cekPin, cekPinBaru,
  formatWib, tanggalWib, jamWib, sisaJedaKirim, labelKirimUlang, keadaanPin, inisial, pesanGalatMuat, jenisGalatPin, pesanKunci,
} = mod;

test('nomor HP dinormalkan seperti server: 08 / 62 / +62 menjadi +62', () => {
  assert.equal(normalisasiHp('0812 3456 7890'), '+6281234567890');
  assert.equal(normalisasiHp('+62 812-3456-789'), '+628123456789');
  assert.equal(normalisasiHp('62812345678'), '+62812345678');
  assert.equal(normalisasiHp('081234'), null);
  assert.equal(normalisasiHp('0212345678'), null);
  assert.equal(normalisasiHp('08123456789012'), null);
  assert.equal(normalisasiHp(''), null);
});

test('email dinormalkan: dipangkas, huruf kecil, kosong menjadi null', () => {
  assert.equal(normalisasiEmail('  Pic@Contoh.Go.Id '), 'pic@contoh.go.id');
  assert.equal(normalisasiEmail('   '), null);
});

test('validasi PIC mengembalikan semua galat sekaligus, urut nama-HP-email', () => {
  assert.deepEqual(validasiPic({ nama: 'Al', hp: '0812', email: 'bukan-email' }), {
    nama: 'Nama PIC wajib diisi, 3–80 karakter.',
    hp: 'Nomor HP belum lengkap. Pakai 10–13 digit, diawali 08 atau +62.',
    email: 'Format email belum benar.',
  });
  assert.deepEqual(validasiPic({ nama: ' Ani Contoh ', hp: '081234567890', email: '' }), {});
  assert.deepEqual(Object.keys(validasiPic({ nama: 'x'.repeat(81), hp: '081234567890', email: 'a@b.id' })), ['nama']);
});

test('selama fitur PIN mati hanya nama PIC yang diperiksa, karena nomor HP dan email tidak bisa diisi', () => {
  assert.deepEqual(validasiPic({ nama: 'Ani Contoh', hp: '', email: '' }, false), {});
  assert.deepEqual(Object.keys(validasiPic({ nama: 'Al', hp: '', email: '' }, false)), ['nama']);
  assert.deepEqual(Object.keys(validasiPic({ nama: 'Ani Contoh', hp: '', email: '' })), ['hp']);
});

test('field yang dilindungi PIN dibandingkan setelah dinormalkan', () => {
  const awal = { pic_hp: '+6281234567890', pic_email: 'pic@contoh.id' };
  assert.deepEqual(fieldDilindungiBerubah(awal, { hp: '0812 3456 7890', email: ' PIC@contoh.id' }), []);
  assert.deepEqual(fieldDilindungiBerubah(awal, { hp: '081234567891', email: 'pic@contoh.id' }), ['nomor HP PIC']);
  assert.deepEqual(fieldDilindungiBerubah(awal, { hp: '081234567890', email: '' }), ['email PIC']);
  assert.deepEqual(fieldDilindungiBerubah({ pic_hp: null, pic_email: null }, { hp: '081234567890', email: 'a@b.id' }), ['nomor HP PIC', 'email PIC']);
});

test('gabung frasa memakai "dan"', () => {
  assert.equal(gabungFrasa(['nomor HP PIC']), 'nomor HP PIC');
  assert.equal(gabungFrasa(['nomor HP PIC', 'email PIC']), 'nomor HP PIC dan email PIC');
  assert.equal(gabungFrasa(['a', 'b', 'c']), 'a, b, dan c');
});

test('cek PIN: 6 angka, tidak berurutan, tidak sama semua, ulangan sama', () => {
  assert.equal(cekPin('12345'), 'PIN harus 6 angka.');
  assert.equal(cekPin('12a456'), 'PIN harus 6 angka.');
  assert.equal(cekPin('480215'), '');
  assert.deepEqual(cekPinBaru('123456', '123456'), { baru: 'PIN terlalu mudah ditebak. Hindari angka berurutan atau sama semua.' });
  assert.deepEqual(cekPinBaru('654321', '654321'), { baru: 'PIN terlalu mudah ditebak. Hindari angka berurutan atau sama semua.' });
  assert.deepEqual(cekPinBaru('777777', '777777'), { baru: 'PIN terlalu mudah ditebak. Hindari angka berurutan atau sama semua.' });
  assert.deepEqual(cekPinBaru('480215', '480216'), { ulang: 'PIN baru belum sama dengan ulangannya.' });
  assert.deepEqual(cekPinBaru('48021', ''), { baru: 'PIN harus 6 angka.', ulang: 'PIN baru belum sama dengan ulangannya.' });
  assert.deepEqual(cekPinBaru('480215', '480215'), {});
});

test('waktu tampil dalam WIB', () => {
  assert.equal(formatWib('2026-12-16T07:05:00Z'), '16/12/2026 14:05');
  assert.equal(tanggalWib('2026-12-16T18:30:00+00:00'), '17/12/2026');
  assert.equal(jamWib('2026-12-16T07:05:00Z'), '14:05');
  assert.equal(formatWib(null), '');
  assert.equal(formatWib('bukan tanggal'), '');
});

test('jeda kirim ulang 60 detik dihitung dari waktu permintaan dibuat', () => {
  const dibuat = '2026-12-16T07:00:00Z';
  const t = Date.parse(dibuat);
  assert.equal(sisaJedaKirim(dibuat, t + 15_000), 45);
  assert.equal(sisaJedaKirim(dibuat, t + 60_000), 0);
  assert.equal(sisaJedaKirim(dibuat, t - 5_000), 60);
  assert.equal(sisaJedaKirim(null, t), 0);
  assert.equal(labelKirimUlang(45), 'Kirim ulang (0:45)');
  assert.equal(labelKirimUlang(5), 'Kirim ulang (0:05)');
  assert.equal(labelKirimUlang(0), 'Kirim ulang');
});

test('keadaan PIN: mati, terkunci tetap, terkunci sementara, aktif, di-reset, belum', () => {
  const s = (x = {}) => ({ pin_ada: false, terkunci_sampai: null, kunci_tetap: false, aktif_sejak: null, siap: true, ...x });
  assert.equal(keadaanPin(s({ siap: false, pin_ada: true }), false), 'mati');
  assert.equal(keadaanPin(s({ pin_ada: true, kunci_tetap: true }), false), 'terkunci_tetap');
  assert.equal(keadaanPin(s({ pin_ada: true, terkunci_sampai: '2026-12-16T08:00:00Z' }), false), 'terkunci');
  assert.equal(keadaanPin(s({ pin_ada: true }), true), 'aktif');
  assert.equal(keadaanPin(s(), true), 'direset');
  assert.equal(keadaanPin(s(), false), 'belum');
});

test('inisial dua huruf dari nama faskes', () => {
  assert.equal(inisial('RS CONTOH SEHAT'), 'RC');
  assert.equal(inisial('klinik'), 'KL');
  assert.equal(inisial(''), '?');
});

test('pesan galat memuat: akun belum terhubung memakai teks faskes', () => {
  const galat = (status, detail) => ({ response: { status, data: { detail } } });
  assert.equal(pesanGalatMuat(galat(403, 'Akun Anda belum terhubung ke kode PPK rumah sakit. Hubungi admin SAPA.')), 'Akun Anda belum terhubung ke faskes. Hubungi Super Admin.');
  assert.equal(pesanGalatMuat(galat(403, 'Akun Anda dinonaktifkan. Hubungi Super Admin.')), 'Akun Anda dinonaktifkan. Hubungi Super Admin.');
  assert.equal(pesanGalatMuat(new Error('jaringan')), 'Coba muat kembali sebentar lagi.');
});

test('jenis galat PIN dari status dan teks server', () => {
  assert.equal(jenisGalatPin(423, 'PIN terkunci karena terlalu banyak percobaan salah.'), 'terkunci');
  assert.equal(jenisGalatPin(404, 'PIN belum dibuat.'), 'belum_ada');
  assert.equal(jenisGalatPin(404, 'Tidak ada penggantian email yang menunggu.'), 'lain');
  assert.equal(jenisGalatPin(403, 'PIN profil diperlukan untuk mengubah data ini.'), 'diperlukan');
  assert.equal(jenisGalatPin(403, 'PIN salah. Sisa 3 percobaan sebelum PIN terkunci 15 menit.'), 'salah');
  assert.equal(jenisGalatPin(403, 'PIN lama salah.'), 'salah');
  assert.equal(jenisGalatPin(403, 'Penggantian email ini dimulai Super Admin. Hanya Super Admin yang dapat mengganti atau membatalkannya.'), 'lain');
  assert.equal(jenisGalatPin(503, 'Fitur PIN belum siap.'), 'lain');
});

test('pesan PIN terkunci memakai jam WIB atau meminta reset Super Admin', () => {
  const s = (x = {}) => ({ pin_ada: true, terkunci_sampai: null, kunci_tetap: false, aktif_sejak: null, siap: true, ...x });
  assert.equal(pesanKunci(s({ terkunci_sampai: '2026-12-16T07:20:00Z' }), 'x'), 'PIN terkunci karena 5 kali salah. Coba lagi pukul 14:20 WIB.');
  assert.equal(pesanKunci(s({ kunci_tetap: true }), 'x'), 'PIN terkunci karena terlalu sering salah. Minta Super Admin me-reset PIN, lalu buat PIN baru.');
  assert.equal(pesanKunci(undefined, 'cadangan'), 'cadangan');
  assert.equal(pesanKunci(s(), 'cadangan'), 'cadangan');
});
