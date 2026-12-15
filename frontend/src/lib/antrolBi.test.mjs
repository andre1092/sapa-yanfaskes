import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('./antrolBi.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext } });
const L = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

test('angka dan persen berformat Indonesia', () => {
  assert.equal(L.persenId(72.67), '72,67%');
  assert.equal(L.persenId(80), '80,00%');
  assert.equal(L.angkaId(33177), '33.177');
  assert.equal(L.persenId(undefined), '–');
  assert.equal(L.angkaId(NaN), '–');
});

test('Last Update diubah dari MM/DD/YYYY ke ISO, teks aneh jadi tanda hubung', () => {
  assert.equal(L.lastUpdateIso('12/14/2026 00:33:06'), '2026-12-14 00:33:06');
  assert.equal(L.lastUpdateIso('9/8/2026 1:02:03'), '2026-09-08 01:02:03');
  assert.equal(L.lastUpdateIso('Belum tersedia'), '–');
  assert.equal(L.lastUpdateIso('13/40/2026 00:00:00'), '–');
  assert.equal(L.lastUpdateIso(undefined), '–');
});

test('bulan filter dikenali dalam bahasa Indonesia dan Inggris', () => {
  assert.equal(L.bulanKeDariFilter('Desember 2026'), 12);
  assert.equal(L.bulanKeDariFilter('October 2026'), 10);
  assert.equal(L.bulanKeDariFilter('(All)'), null);
});

test('12 slot Jan–Des memakai bulan_ke dan tahun terpilih', () => {
  const tren = [
    { bulan_ke: 11, tahun: '2026', v: 'nov' },
    { bulan_ke: 12, tahun: '2026', v: 'des' },
    { bulan_ke: 12, tahun: '2025', v: 'lama' },
  ];
  const s = L.slotBulan(tren, '2026');
  assert.equal(s.length, 12);
  assert.equal(s[0].label, 'Jan 26');
  assert.equal(s[0].item, null);
  assert.equal(s[11].item.v, 'des');
  assert.equal(L.slotBulan(tren, '(All)')[10].item.v, 'nov');
});

test('skala Tren 1,1 x maks(target, nilai)', () => {
  assert.equal(L.skalaTren([56.65, 72.67], 80), 88);
  assert.ok(Math.abs(L.skalaTren([93.44], 95) - 104.5) < 1e-9);
  assert.ok(Math.abs(L.skalaTren([100], 95) - 110) < 1e-9);
});

test('label batang pindah ke kanan bila lebar batang di bawah 56 px', () => {
  assert.equal(L.labelDiLuar(0, 400), true);
  assert.equal(L.labelDiLuar(10, 400), true); // 40 px
  assert.equal(L.labelDiLuar(14, 400), false); // 56 px
  assert.equal(L.labelDiLuar(95, 200), false);
  assert.equal(L.labelDiLuar(20, 200), true); // 40 px
});

test('posisi tooltip: kanan, kiri, bawah, atas, tidak keluar layar', () => {
  const vp = { w: 1000, h: 800 }, t = { w: 300, h: 200 };
  assert.deepEqual(L.posisiTooltip({ left: 100, top: 100, right: 200, bottom: 130 }, t, vp), { left: 196, top: 100, sisi: 'kanan' });
  const kiri = L.posisiTooltip({ left: 800, top: 700, right: 900, bottom: 730 }, t, vp);
  assert.equal(kiri.sisi, 'kiri'); assert.equal(kiri.left, 504); assert.equal(kiri.top, 592);
  const lebar = { left: 20, top: 100, right: 990, bottom: 128 };
  assert.equal(L.posisiTooltip(lebar, t, vp).sisi, 'bawah');
  const bawah = L.posisiTooltip({ left: 20, top: 700, right: 990, bottom: 728 }, t, vp);
  assert.equal(bawah.sisi, 'atas'); assert.equal(bawah.top, 504);
  assert.equal(L.posisiTooltip(lebar, t, vp).top, 124); // menempel di bawah jangkar, tumpang 4 px
  const sempit = L.posisiTooltip({ left: 0, top: 0, right: 990, bottom: 20 }, { w: 2000, h: 200 }, vp);
  assert.ok(sempit.left >= 8);
});

test('posisi cadangan memilih sisi atas atau bawah yang lebih lega dan membatasi tinggi', () => {
  const vp = { w: 1000, h: 650 }, t = { w: 300, h: 400 };
  const bawah = L.posisiTooltip({ left: 0, top: 300, right: 990, bottom: 328 }, t, vp);
  assert.equal(bawah.sisi, 'bawah'); assert.equal(bawah.top, 324); assert.equal(bawah.maxH, 318);
  const atas = L.posisiTooltip({ left: 0, top: 330, right: 990, bottom: 358 }, t, vp);
  assert.equal(atas.sisi, 'atas'); assert.equal(atas.maxH, 326); assert.equal(atas.top, 334 - 326);
  assert.ok(atas.top + atas.maxH <= 330 + 4); // tidak menutup baris jangkar
});

test('sorotan bulan mencocokkan bulan dan tahun', () => {
  assert.equal(L.cocokBulanTahun('Desember 2026', 12, '2026'), true);
  assert.equal(L.cocokBulanTahun('Desember 2025', 12, '2026'), false);
  assert.equal(L.cocokBulanTahun('Desember 2026', 11, '2026'), false);
  assert.equal(L.cocokBulanTahun('(All)', 12, '2026'), false);
  assert.equal(L.cocokBulanTahun('Desember', 12, '2026'), true);
});

test('sumbu Y grafik mini: ruang 15 persen, semua sama di tengah', () => {
  const y = L.yMini([0, 100], 0, 100); // pad 15 -> lo -15, hi 115
  assert.ok(Math.abs(y[0] - (100 - (15 / 130) * 100)) < 1e-9);
  assert.ok(y[1] < y[0]);
  assert.deepEqual(L.yMini([50, 50, 50], 20, 80), [50, 50, 50]);
  assert.deepEqual(L.yMini([], 0, 10), []);
});

test('teks status filter', () => {
  assert.equal(L.teksStatusFilter({ jumlahFaskes: 27, periode: 'Desember 2026', sumber: 'Mobile JKN' }), 'Menampilkan 27 faskes, Desember 2026, Mobile JKN.');
  assert.equal(L.teksStatusFilter({ jumlahFaskes: 1, periode: 'Desember 2026', sumber: 'Semua Sumber', namaRs: 'RS X' }), 'Menampilkan 1 faskes, Desember 2026, Semua Sumber, RS X.');
});

test('posisi cadangan: ruang terlalu sempit (HP mendatar) kembali dijepit utuh di layar tanpa maxH', () => {
  const p = L.posisiTooltip({ left: 321, top: 40, right: 378, bottom: 286 }, { w: 480, h: 110 }, { w: 844, h: 340 });
  assert.equal(p.maxH, undefined);
  assert.ok(p.top >= 8 && p.top + 110 <= 340 - 8);
});

test('status baris Faskes dan keputusan klik RS', () => {
  const daftar = [{ nama_rs: 'RS A' }, { nama_rs: 'RS B' }, { nama_rs: null }];
  assert.equal(L.statusBarisFaskes('RS A', '(All)', daftar), 'normal');
  assert.equal(L.statusBarisFaskes('RS B', undefined, daftar), 'normal');
  assert.equal(L.statusBarisFaskes('RS A', 'RS A', daftar), 'terpilih');
  assert.equal(L.statusBarisFaskes('RS B', 'RS A', daftar), 'abu');
  assert.equal(L.statusBarisFaskes(null, 'RS A', daftar), 'abu');
  assert.equal(L.statusBarisFaskes('RS B', 'RS Z', daftar), 'normal'); // terpilih tak ada di daftar: tak ada yang diabukan
  assert.equal(L.nilaiKlikRs('RS A', '(All)'), 'RS A');
  assert.equal(L.nilaiKlikRs('RS A', 'RS A'), '(All)');
  assert.equal(L.nilaiKlikRs('RS B', 'RS A'), 'RS B');
  assert.equal(L.nilaiKlikRs(null, 'RS A'), null);
});

test('klik area kosong: bukan seret dari baris dan bukan scrollbar', () => {
  const dasar = { turunDiKosong: true, klikDiKosong: true, offsetX: 100, offsetY: 50, clientWidth: 400, clientHeight: 300 };
  assert.equal(L.klikKosongSah(dasar), true);
  assert.equal(L.klikKosongSah({ ...dasar, turunDiKosong: false }), false);
  assert.equal(L.klikKosongSah({ ...dasar, klikDiKosong: false }), false);
  assert.equal(L.klikKosongSah({ ...dasar, offsetX: 410 }), false);
  assert.equal(L.klikKosongSah({ ...dasar, offsetY: 305 }), false);
});

test('nilaiKlikRs: baris bernama "(All)" (cadangan tanpa kolom nama RS) tidak bisa dipilih', () => {
  assert.equal(L.nilaiKlikRs('(All)', null), null);
  assert.equal(L.nilaiKlikRs('(All)', 'RS A'), null);
});
