import assert from 'node:assert/strict';
import { test } from 'node:test';
import { muat } from '../../tests/muat-modul.mjs';

const s = await muat('lib/detailSrk.ts');
const bersihkan = isi => s.bersihkanDetailBerkas(new Blob([isi]), '2026-09');

// Nilai palsu; nomor tiruan berhuruf Z (nomor asli tidak memakai huruf Z).
const KEPALA = 'Jenis Pelayanan,Kode Poli Tujuan SEP,"Day, Month, Year of Tgl SEP","Day, Month, Year of Tgl Terbit Kontrol",Nama Faskes,Nomor SEP,Nomor Surat Kontrol,Status Surat Kontrol';
const BARIS = 'Rawat Jalan,INT,"November 3, 2026","November 3, 2026","MELATI LUMAJANG, RSUD",1330R0021126Z999911,1330R0021126Z999922,Tanggal Terbit Kontrol Sama Dengan Tanggal SEP';

test('nomor SEP dan nomor surat kontrol ikut dikirim di ujung baris, kode PPK dari 8 karakter awal', async () => {
  const h = await bersihkan(`${KEPALA}\r\n${BARIS}\r\n`);
  assert.equal(h.galat, null);
  assert.equal(h.baris, 1);
  assert.equal(h.csv.split('\r\n')[0], 'kode_ppk,Jenis Pelayanan,Kode Poli Tujuan SEP,"Day, Month, Year of Tgl SEP","Day, Month, Year of Tgl Terbit Kontrol",Nama Faskes,Status Surat Kontrol,Nomor SEP,Nomor Surat Kontrol');
  assert.equal(h.csv.split('\r\n')[1], '1330R002,Rawat Jalan,INT,"November 3, 2026","November 3, 2026","MELATI LUMAJANG, RSUD",Tanggal Terbit Kontrol Sama Dengan Tanggal SEP,1330R0021126Z999911,1330R0021126Z999922');
});

test('BOM dan urutan kolom berbeda tetap terbaca', async () => {
  const k = 'Nomor SEP,Nomor Surat Kontrol,Status Surat Kontrol,Nama Faskes,Jenis Pelayanan,Kode Poli Tujuan SEP,"Day, Month, Year of Tgl SEP","Day, Month, Year of Tgl Terbit Kontrol"';
  const b = '0189R0011126Z999923,0189R0011126Z999924,Tanggal Terbit Kontrol Lebih Besar Tanggal SEP,RSD Mawar,Rawat Inap,BED,"November 4, 2026","November 9, 2026"';
  const h = await bersihkan(`﻿${k}\n${b}\n`);
  assert.equal(h.galat, null);
  assert.ok(h.csv.split('\r\n')[1].startsWith('0189R001,Rawat Inap,BED,'));
});

test('kolom hilang, nomor tidak berpola, atau berkas kosong ditolak tanpa memantulkan isi', async () => {
  assert.match((await bersihkan('Jenis Pelayanan,Nama Faskes\r\nRawat Jalan,X\r\n')).galat, /Kolom/);
  const salah = BARIS.replace('1330R0021126Z999911', 'ABC123');
  const g = (await bersihkan(`${KEPALA}\r\n${salah}\r\n`)).galat;
  assert.match(g, /baris 2/); assert.ok(!g.includes('ABC123'));
  for (const srk of ['', '1330R0021126Z99992', '1330r0021126z999922']) {
    const gs = (await bersihkan(`${KEPALA}\r\n${BARIS.replace('1330R0021126Z999922', srk)}\r\n`)).galat;
    assert.match(gs ?? '', /Nomor Surat Kontrol di baris 2/, srk); assert.ok(!srk || !gs.includes(srk));
  }
  assert.match((await bersihkan(`${KEPALA}\r\n`)).galat, /tidak berisi/);
});

// --- Review Clara PR #87 (2026-11-19) butir 4 dan 6. Nilai palsu; pola nomor tiruan. ---
const VARIAN = ['0189 R001 1125 V000123', '0189.R001.1125.V000123', '0189-R001-1125-V000123', '0189_R001_1125_V000123',
  '0189/R001/1125/V000123', '0189r0011125v000123', '０１８９R0011125V000123', '٠١٨٩R0011125V000123',
  '0189R001​1125V000123', '0189R001 1125⁠V000123', '0189R0011125', '1125V000123', '\u{1D7CE}189R0011125V000123'];

test('pola nomor di sel mana pun (bukan hanya kolom Nomor SEP) ditolak di browser tanpa memantulkan isi', async () => {
  for (const v of VARIAN) {
    assert.ok(s.miripNomor(v), v);
    for (const [cari, ganti] of [['"MELATI LUMAJANG, RSUD"', `"${v}"`], [',INT,', `,"${v}",`]]) {
      const g = (await bersihkan(`${KEPALA}\r\n${BARIS.replace(cari, ganti)}\r\n`)).galat;
      assert.match(g ?? '', /pola nomor/, v); assert.ok(!g.includes(v));
    }
  }
});

test('sel biasa tidak dianggap nomor', () => {
  for (const v of ['November 30, 2026', 'RSD Mawar', 'MELATI LUMAJANG, RSUD', '0189R001', 'INT', 'Tanggal Terbit Kontrol Sama Dengan Tanggal SEP']) {
    assert.equal(s.miripNomor(v), false, v);
  }
});

test('baris dengan jumlah kolom bergeser ditolak', async () => {
  const g = (await bersihkan(`${KEPALA}\r\n${BARIS},tambahan\r\n`)).galat;
  assert.match(g ?? '', /Jumlah kolom di baris 2/);
  assert.match(g, /tanpa dibuka di Excel/);
});


test('hasil integrasi harus memuat bulan yang diunggah', () => {
  assert.equal(s.bulanTersimpan({ bulan: [{ bulan: '2026-11' }] }, '2026-11'), true);
  assert.equal(s.bulanTersimpan({ bulan: [{ bulan: '2026-10' }] }, '2026-11'), false);
  assert.equal(s.bulanTersimpan({}, '2026-11'), false);
});

// --- Berkas SSBI "Download > Data" (temuan Cinta 2026-11-24): UTF-16 LE ber-BOM, pemisah TAB, CRLF, urutan kolom lain. Nilai palsu.
test('berkas UTF-16LE ber-BOM dengan pemisah tab terbaca', async () => {
  const kepala = ['Nama Faskes', 'Nomor SEP', 'Day, Month, Year of Tgl Terbit Kontrol', 'Day, Month, Year of Tgl SEP', 'Jenis Pelayanan',
    'Kode Poli Tujuan SEP', 'Nomor Surat Kontrol', 'Status Surat Kontrol'].join('\t');
  const baris = ['RSD Mawar', '0189R0011126Z999923', 'November 3, 2026', 'November 3, 2026', 'Rawat Jalan', 'INT', '0189R0011126Z999924',
    'Tanggal Terbit Kontrol Sama Dengan Tanggal SEP'].join('\t');
  const isi = Buffer.concat([Buffer.from([0xff, 0xfe]), Buffer.from(`${kepala}\r\n${baris}\r\n`, 'utf16le')]);
  const h = await bersihkan(isi);
  assert.equal(h.galat, null);
  assert.equal(h.baris, 1);
  assert.equal(h.csv.split('\r\n')[1], '0189R001,Rawat Jalan,INT,"November 3, 2026","November 3, 2026",RSD Mawar,Tanggal Terbit Kontrol Sama Dengan Tanggal SEP,0189R0011126Z999923,0189R0011126Z999924');
});

test('berkas UTF-8 tanpa BOM tetap dibaca sebagai UTF-8', async () => {
  const isi = Buffer.from(`${KEPALA}\r\n${BARIS}\r\n`, 'utf8');
  assert.equal((await bersihkan(isi)).galat, null);
});

// --- Keputusan CEO 2026-11-24 "RJ saja dulu": sheet SSBI hanya berisi Rawat Jalan.
test('jenis Rawat Inap menonaktifkan Download Detail; Semua diberi catatan hanya Rawat Jalan', () => {
  const ri = s.batasJenisDetail('RI');
  assert.equal(ri.nonaktif, true); assert.match(ri.catatan, /Rawat inap belum tersedia\. Pilih Jenis Rawat jalan/);
  const semua = s.batasJenisDetail('semua');
  assert.equal(semua.nonaktif, false); assert.match(semua.catatan, /hanya berisi Rawat jalan/); assert.match(semua.catatan, /Rawat inap belum tersedia/);
  assert.deepEqual(s.batasJenisDetail('RJ'), { nonaktif: false, catatan: null });
});

// --- Seret-lepas beberapa berkas tanpa pilih bulan (CEO 2026-11-25): satu kiriman, satu baris judul.
test('beberapa berkas bersih digabung menjadi satu CSV dengan satu baris judul', async () => {
  const a = await bersihkan(`${KEPALA}\r\n${BARIS}\r\n`);
  const b = await bersihkan(`${KEPALA}\r\n${BARIS.replace('November 3', 'October 30').replace('November 3', 'November 2')}\r\n`);
  const g = s.gabungDetailCsv([a, b]);
  const baris = g.csv.trim().split('\r\n');
  assert.equal(g.baris, 2); assert.equal(baris.length, 3);
  assert.equal(baris[0], a.csv.split('\r\n')[0]);
  assert.equal(baris[1], a.csv.split('\r\n')[1]); assert.equal(baris[2], b.csv.split('\r\n')[1]);
  assert.ok(g.csv.endsWith('\r\n'));
});

test('petugas: detail hanya faskes sendiri dan parameter faskes tidak pernah dikirim', () => {
  assert.deepEqual(s.cakupanDetail('', '9999R999'), { boleh: true, params: {} });
  assert.deepEqual(s.cakupanDetail('9999R999', '9999R999'), { boleh: true, params: {} });
  assert.deepEqual(s.cakupanDetail('8888R888', '9999R999'), { boleh: false, params: {} });
});

test('admin: faskes terpilih dikirim, semua faskes tanpa parameter', () => {
  assert.deepEqual(s.cakupanDetail('8888R888', ''), { boleh: true, params: { faskes: '8888R888' } });
  assert.deepEqual(s.cakupanDetail('', ''), { boleh: true, params: {} });
});

// --- Perintah CEO 2026-12-21 "jangan batasi file": baris yang tidak disimpan dilewati di browser, bukan menolak berkas.
const KECIL = BARIS.replace('Sama Dengan', 'Lebih Kecil');
const LAMA = BARIS.replaceAll('November 3', 'August 31');

test('baris < SEP dan bulan sebelum 3 bulan terakhir dilewati dan dihitung, sisanya dikirim', async () => {
  const h = await bersihkan([KEPALA, KECIL, LAMA, KECIL.replaceAll('November 3', 'August 31'), BARIS, BARIS.replaceAll('November 3', 'September 1'), ''].join('\r\n'));
  assert.equal(h.galat, null);
  assert.deepEqual(h.lewat, { lebihKecil: 2, bulanLama: 1 });
  assert.deepEqual(h.bulan, ['2026-11', '2026-09']);
  assert.equal(h.baris, 2);
  assert.equal(h.csv.split('\r\n').length, 4);
  assert.ok(!h.csv.includes('August') && !h.csv.includes('Lebih Kecil'));
});

test('hanya "Lebih Kecil" yang persis yang dilewati; status lain dan bulan depan diteruskan supaya server menolaknya', async () => {
  const h = await bersihkan(`${KEPALA}\r\n${BARIS.replace('Sama Dengan', 'Entah')}\r\n${BARIS.replaceAll('November 3, 2026', 'January 3, 2027')}\r\n`);
  assert.equal(h.baris, 2); assert.deepEqual(h.lewat, { lebihKecil: 0, bulanLama: 0 });
});

test('berkas yang semua barisnya dilewati bukan galat, dan gabungan menjumlahkan yang dilewati', async () => {
  const a = await bersihkan(`${KEPALA}\r\n${KECIL}\r\n`), b = await bersihkan(`${KEPALA}\r\n${LAMA}\r\n${BARIS}\r\n`);
  assert.equal(a.galat, null); assert.equal(a.baris, 0);
  const g = s.gabungDetailCsv([a, b]);
  assert.equal(g.baris, 1); assert.deepEqual(g.lewat, { lebihKecil: 1, bulanLama: 1 });
  assert.deepEqual(g.bulan, ['2026-11']);
});

test('kutip ganda, huruf multibita, dan CRLF tetap benar walau berkas terpotong di mana pun', async () => {
  const isi = Buffer.from(`${KEPALA}\r\n${BARIS.replace('MELATI LUMAJANG, RSUD', 'RS ""É"", MAWAR')}\r\n${BARIS}`, 'utf8');
  const utuh = await bersihkan(isi);
  assert.equal(utuh.baris, 2); assert.ok(utuh.csv.includes('"RS ""É"", MAWAR"'));
  for (let i = 1; i < isi.length; i++) {
    const potong = new Blob([isi]);
    potong.stream = () => new ReadableStream({ start(c) { c.enqueue(new Uint8Array(isi.subarray(0, i))); c.enqueue(new Uint8Array(isi.subarray(i))); c.close(); } });
    assert.deepEqual(await s.bersihkanDetailBerkas(potong, '2026-09'), utuh, `potongan di byte ${i}`);
  }
});

test('teks baris yang dilewati hanya menyebut yang ada', () => {
  assert.equal(s.teksLewat({ lebihKecil: 741089, bulanLama: 1751 }), 'Dilewati: 741.089 baris < SEP dan 1.751 baris di luar 3 bulan terakhir.');
  assert.equal(s.teksLewat({ lebihKecil: 2, bulanLama: 0 }), 'Dilewati: 2 baris < SEP.');
  assert.equal(s.teksLewat({ lebihKecil: 0, bulanLama: 0 }), '');
});

test('kutip nyasar yang menelan baris sah ditolak, juga bila baris gabungannya akan dilewati', async () => {
  const tab = b => b.replace('"MELATI LUMAJANG, RSUD"', 'RSD Mawar').replaceAll('"November 3, 2026"', 'November 3, 2026').replace(/,(?! 2026)/g, '\t');
  const kepala = KEPALA.replace(/"([^"]*)"/g, (_, t) => t.replaceAll(',', ';')).replaceAll(',', '\t').replaceAll(';', ',');
  const sah = tab(BARIS), lama = sah.replaceAll('November', 'August'), kecil = sah.replace('Sama Dengan', 'Lebih Kecil');
  const uji = (awal, akhir) => bersihkan([kepala, sah, awal, sah, sah, akhir, ''].join('\r\n'));
  assert.equal((await uji(lama, lama)).baris, 3);
  for (const [baris, cari] of [[lama, 'RSD Mawar'], [kecil, 'RSD Mawar'], [sah, '1330R0021126Z999922'], [lama, 'Tanggal SEP']]) {
    const h = await uji(baris.replace(cari, `"${cari}`), baris.replace(cari, `${cari}"`));
    assert.match(h.galat ?? '', /baris 3/, cari); assert.equal(h.baris, 0); assert.ok(!h.galat.includes('Mawar'));
  }
});

test('bulan tanpa baris tersimpan dan bulan yang jauh lebih sedikit dijelaskan', () => {
  const bulan = ['2026-12', '2026-10', '2026-11'];
  assert.deepEqual(s.catatanBulan(bulan, { '2026-11': 49 }, { '2026-10': 15, '2026-11': 99 }), [
    { teks: 'Oktober 2026: tidak ada baris = SEP atau > SEP di berkas ini, jadi data yang tersimpan tidak berubah.', waspada: true },
    { teks: 'Data November 2026 di berkas (49 baris) jauh lebih sedikit daripada yang tersimpan (99 baris). Pastikan semua berkas bulan itu sudah dipilih.', waspada: true },
    { teks: 'Desember 2026: tidak ada baris = SEP atau > SEP di berkas ini; belum ada data untuk bulan ini.', waspada: false },
  ]);
  assert.deepEqual(s.catatanBulan(['2026-11'], { '2026-11': 50 }, { '2026-11': 100 }), []);
});

test('daftar bulan tersimpan yang gagal dimuat tidak disebut "belum ada data"', () => {
  assert.deepEqual(s.catatanBulan(['2026-10', '2026-11'], { '2026-11': 1 }, null), [
    { teks: 'Oktober 2026: tidak ada baris = SEP atau > SEP di berkas ini.', waspada: false }]);
});

test('bulan minimum mengikuti tanggal WIB dan melewati pergantian tahun', () => {
  assert.equal(s.bulanMinimum(new Date('2026-12-21T05:00:00Z')), '2026-10');
  assert.equal(s.bulanMinimum(new Date('2026-12-31T17:00:00Z')), '2026-11');
  assert.equal(s.bulanMinimum(new Date('2026-02-10T05:00:00Z')), '2025-12');
});
