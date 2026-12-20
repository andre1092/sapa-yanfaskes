import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const keDataUrl = kode => `data:text/javascript;base64,${Buffer.from(kode).toString('base64')}`;
const terjemah = async nama => ts.transpileModule(await readFile(new URL(nama, import.meta.url), 'utf8'), { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const outputText = (await terjemah('./penggunaFkrtl.ts')).replace("'./cocokCari'", `'${keDataUrl(await terjemah('./cocokCari.ts'))}'`)
  .replace("'./profilFaskesLogika'", `'${keDataUrl(await terjemah('./profilFaskesLogika.ts'))}'`);
const mod = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);
const { ringkasPengguna, saringPengguna, statusPengguna } = mod;

const p = (nama, kode, kab, extra = {}) => ({ user_id: `auth0|${nama}`, nama, email: `${nama.toLowerCase()}@rs.test`, aktif: true, wajib_ganti_sandi: false, kode_ppk: kode, faskes: { kode_ppk: kode, nama_ppk: `RS ${kode}`, kabupaten: kab }, ...extra });
const PENGGUNA = [p('Ani', 'A1', 'Jember'), p('Budi', 'A1', 'Jember', { wajib_ganti_sandi: true }), p('Citra', 'B2', 'Bondowoso', { aktif: false })];
const FASKES = [{ kode_ppk: 'A1' }, { kode_ppk: 'B2' }, { kode_ppk: 'C3' }];

test('status: nonaktif mengalahkan wajib ganti sandi', () => {
  assert.deepEqual(PENGGUNA.map(statusPengguna), ['aktif', 'wajib_ganti', 'nonaktif']);
});

test('ringkasan: RS yang punya akun aktif, dari seluruh RS referensi', () => {
  assert.deepEqual(ringkasPengguna(PENGGUNA, FASKES), { rsBerakun: 1, totalRs: 3, wajibGanti: 1, nonaktif: 1 });
  assert.equal(ringkasPengguna([...PENGGUNA, p('Fani', '', '')], FASKES).rsBerakun, 1, 'akun tanpa faskes tidak dihitung sebagai faskes');
});

test('saring menurut kata kunci (nama, email, faskes, kode), kabupaten, dan status', () => {
  const nama = list => list.map(x => x.nama);
  assert.deepEqual(nama(saringPengguna(PENGGUNA, { cari: 'budi', kabupaten: '', status: '' })), ['Budi']);
  assert.deepEqual(nama(saringPengguna(PENGGUNA, { cari: 'rs b2', kabupaten: '', status: '' })), ['Citra']);
  assert.deepEqual(nama(saringPengguna(PENGGUNA, { cari: '', kabupaten: 'Jember', status: '' })), ['Ani', 'Budi']);
  assert.deepEqual(nama(saringPengguna(PENGGUNA, { cari: '', kabupaten: '', status: 'wajib_ganti' })), ['Budi']);
});

test('login terakhir memakai waktu WIB dengan jam', () => {
  const { formatLoginTerakhir } = mod;
  assert.equal(formatLoginTerakhir('2026-11-12T18:30:00.000Z'), '13/11/2026 01:30');
  assert.equal(formatLoginTerakhir('2026-11-12T08:05:00Z'), '12/11/2026 15:05');
  assert.equal(formatLoginTerakhir(null), 'Belum pernah');
  assert.equal(formatLoginTerakhir('bukan tanggal'), 'Belum pernah');
});

test('saring juga mencari username', () => {
  const daftar = [p('Dewi', 'A1', 'Jember', { username: '0114r001-rsd-dr-soebandi-01' }), p('Eka', 'B2', 'Bondowoso')];
  assert.deepEqual(saringPengguna(daftar, { cari: 'soebandi-01', kabupaten: '', status: '' }).map(x => x.nama), ['Dewi']);
});

const RS = (kode, nama, kab) => ({ kode_ppk: kode, nama_ppk: nama, kabupaten: kab });
const REF = [RS('9999R001', 'RS CONTOH BARU', 'Jember'), RS('9999S002', 'KLINIK CONTOH', 'Lumajang'), RS('9999R003', 'RS ANTAR', 'Jember')];
const AKUN = [
  p('Ani', '9999R001', 'Jember'), p('Budi', '9999R001', 'Jember', { wajib_ganti_sandi: true }), p('Citra', '9999R001', 'Jember', { aktif: false }),
  p('Dodi', '9999S002', 'Lumajang'), p('Eko', '9999X999', ''),
];
const PROFIL = { '9999S002': { logo_ada: false, lengkap: true, pin_ada: true, email_menunggu: false, diubah_pada: null } };

test('jenis faskes dari huruf ke-5 kode PPK', () => {
  const { jenisFaskes } = mod;
  assert.equal(jenisFaskes('9999R001'), 'Rumah sakit');
  assert.equal(jenisFaskes('9999s002'), 'Klinik utama');
  assert.equal(jenisFaskes('9999X001'), '');
});

test('baris per faskes: gabung akun dan profil, belum lengkap dulu lalu nama, akun tanpa faskes di akhir', () => {
  const { susunBarisFaskes, KODE_TANPA_FASKES } = mod;
  const baris = susunBarisFaskes(REF, AKUN, PROFIL);
  assert.deepEqual(baris.map(b => b.kode_ppk), ['9999R003', '9999R001', '9999S002', KODE_TANPA_FASKES]);
  const contoh = baris[1];
  assert.equal(contoh.jenis, 'Rumah sakit');
  assert.equal(contoh.lengkap, false);
  assert.deepEqual([contoh.akun.length, contoh.aktif, contoh.wajibGanti], [3, 1, 1]);
  assert.equal(baris[2].lengkap, true);
  const tanpa = baris[3];
  assert.equal(tanpa.tanpaFaskes, true);
  assert.deepEqual(tanpa.akun.map(a => a.nama), ['Eko']);
});

test('tanpa akun yatim: tidak ada baris akun tanpa faskes', () => {
  const { susunBarisFaskes } = mod;
  assert.equal(susunBarisFaskes(REF, AKUN.slice(0, 4), {}).length, 3);
});

test('teks kolom akun', () => {
  const { susunBarisFaskes, teksAkun } = mod;
  const [kosong, contoh, klinik] = susunBarisFaskes(REF, AKUN, PROFIL);
  assert.equal(teksAkun(kosong), 'Belum ada akun');
  assert.equal(teksAkun(contoh), '1 aktif dari 3 · 1 wajib ganti sandi');
  assert.equal(teksAkun(klinik), '1 aktif dari 1');
});

test('saring baris faskes menurut cari, kabupaten, jenis, dan profil', () => {
  const { susunBarisFaskes, saringBarisFaskes, KODE_TANPA_FASKES } = mod;
  const baris = susunBarisFaskes(REF, AKUN, PROFIL);
  const kode = s => saringBarisFaskes(baris, { cari: '', kabupaten: '', jenis: '', profil: '', ...s }).map(b => b.kode_ppk);
  assert.deepEqual(kode({}), ['9999R003', '9999R001', '9999S002', KODE_TANPA_FASKES]);
  assert.deepEqual(kode({ cari: 'contoh' }), ['9999R001', '9999S002']);
  assert.deepEqual(kode({ cari: '9999r003' }), ['9999R003']);
  assert.deepEqual(kode({ kabupaten: 'Jember' }), ['9999R003', '9999R001']);
  assert.deepEqual(kode({ jenis: 'Klinik utama' }), ['9999S002']);
  assert.deepEqual(kode({ profil: 'lengkap' }), ['9999S002']);
  assert.deepEqual(kode({ profil: 'belum' }), ['9999R003', '9999R001']);
  assert.deepEqual(kode({ cari: 'tanpa faskes' }), [KODE_TANPA_FASKES]);
});

test('parameter URL: tampilan, kode faskes sah, dan lihat-pin', () => {
  const { bacaParamUrl, KODE_TANPA_FASKES } = mod;
  assert.deepEqual(bacaParamUrl(''), { tampilan: 'faskes', faskes: null, lihatPin: false, akunLain: false });
  assert.deepEqual(bacaParamUrl('?tampilan=akun'), { tampilan: 'akun', faskes: null, lihatPin: false, akunLain: false });
  assert.deepEqual(bacaParamUrl('?tampilan=faskes&faskes=9999r001&lihat-pin=1'), { tampilan: 'faskes', faskes: '9999R001', lihatPin: true, akunLain: false });
  assert.deepEqual(bacaParamUrl(`?faskes=${KODE_TANPA_FASKES}`), { tampilan: 'faskes', faskes: KODE_TANPA_FASKES, lihatPin: false, akunLain: false });
  assert.equal(bacaParamUrl('?faskes=../admin').faskes, null);
  assert.equal(bacaParamUrl('?tampilan=lain').tampilan, 'faskes');
  assert.deepEqual(bacaParamUrl('?faskes=9999R001&lihat-pin=akun-lain'), { tampilan: 'faskes', faskes: '9999R001', lihatPin: false, akunLain: true });
});

test('baris status PIN', () => {
  const { statusPinTeks } = mod;
  const dasar = { pin_ada: true, terkunci_sampai: null, kunci_tetap: false, aktif_sejak: '2026-12-01T03:00:00Z', siap: true };
  const sekarang = Date.parse('2026-12-16T05:00:00Z');
  assert.equal(statusPinTeks({ ...dasar, pin_ada: false, aktif_sejak: null }, sekarang), 'Belum dibuat');
  assert.equal(statusPinTeks(dasar, sekarang), 'Aktif sejak 01/12/2026');
  assert.equal(statusPinTeks({ ...dasar, terkunci_sampai: '2026-12-16T05:15:00Z' }, sekarang), 'Terkunci sampai 12:15 WIB (5 kali salah)');
  assert.equal(statusPinTeks({ ...dasar, terkunci_sampai: '2026-12-16T04:15:00Z' }, sekarang), 'Aktif sejak 01/12/2026');
  assert.equal(statusPinTeks({ ...dasar, kunci_tetap: true }, sekarang), 'Terkunci, perlu diatur ulang');
  assert.equal(statusPinTeks({ ...dasar, siap: false }, sekarang), 'Fitur PIN belum aktif.');
});

test('menulis parameter URL: lihat-pin hanya sekali pakai, parameter lain tetap', () => {
  const { tulisParamUrl } = mod;
  assert.equal(tulisParamUrl('', { tampilan: 'akun', faskes: null, lihatPin: false }), '?tampilan=akun');
  assert.equal(tulisParamUrl('?x=1&tampilan=akun', { tampilan: 'faskes', faskes: '9999R001', lihatPin: false }), '?x=1&tampilan=faskes&faskes=9999R001');
  assert.equal(tulisParamUrl('?tampilan=faskes&faskes=9999R001&lihat-pin=1', { tampilan: 'faskes', faskes: '9999R001', lihatPin: false }), '?tampilan=faskes&faskes=9999R001');
  assert.equal(tulisParamUrl('?tampilan=faskes&faskes=9999R001', { tampilan: 'faskes', faskes: null, lihatPin: false }), '?tampilan=faskes');
});
