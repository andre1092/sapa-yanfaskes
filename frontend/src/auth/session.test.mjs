import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('./session.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext } });
const { akunBerganti, akunSama, tokenMilikAkun, masukUlangDiPopup, tujuanMasukUlang, tujuanDiHalamanIni, safeReturnTo, mapAuth0User, registerAuthSession, getSessionToken, logoutSession, aturModeSesi, modeSesi, registerCookieSession, pastikanSesi, mapSesiBff } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);
globalThis.window = { location: { origin: 'https://sapa.example' } };

test('return path permits local routes and rejects external or ambiguous redirects', () => {
  assert.equal(safeReturnTo('/dashboard?view=rs#table'), '/dashboard?view=rs#table');
  for (const path of ['https://evil.example', '//evil.example', '/\\evil.example', '/\nevil.example', undefined]) assert.equal(safeReturnTo(path), '/');
});
test('login ulang hanya sah untuk akun yang sama; identitas yang tidak diketahui dianggap berbeda', () => {
  assert.equal(akunSama('auth0|1', 'auth0|1'), true);
  assert.equal(akunSama('auth0|1', 'auth0|2'), false);
  assert.equal(akunSama('auth0|1', undefined), false);
  assert.equal(akunSama(undefined, undefined), false);
});
test('login ulang lewat popup: akun berbeda bukan berhasil', async () => {
  const jalankan = async (subLama, subBaru) => {
    const urutan = [];
    const hasil = await masukUlangDiPopup({
      subLama, buka: async () => { urutan.push('popup'); }, subBaru: async () => { urutan.push('sub'); return subBaru; },
    });
    return { hasil, urutan };
  };
  assert.deepEqual(await jalankan('auth0|1', 'auth0|1'), { hasil: 'berhasil', urutan: ['popup', 'sub'] });
  assert.deepEqual(await jalankan('auth0|1', 'auth0|2'), { hasil: 'akun_lain', urutan: ['popup', 'sub'] });
  assert.deepEqual(await jalankan('auth0|1', undefined), { hasil: 'akun_lain', urutan: ['popup', 'sub'] });
  await assert.rejects(masukUlangDiPopup({ subLama: 'auth0|1', buka: async () => { throw new Error('dibatalkan'); }, subBaru: async () => 'auth0|1' }));
});
test('akun dianggap berganti bila pemilik layar bukan lagi akun sesi; login pertama bukan pergantian', () => {
  assert.equal(akunBerganti(undefined, 'auth0|1'), false);
  assert.equal(akunBerganti('auth0|1', 'auth0|1'), false);
  assert.equal(akunBerganti('auth0|1', 'auth0|2'), true);
  assert.equal(akunBerganti('auth0|1', undefined), true); // sesi berakhir: data akun lama juga dibuang
});
test('permintaan akun lama tidak memakai token akun baru, kapan pun akun sesi berganti', async () => {
  let sesi = 'auth0|1';
  const ambil = (subBaru) => tokenMilikAkun({ sub: 'auth0|1', ambilToken: async () => { sesi = subBaru; return `token ${subBaru}`; }, subSekarang: async () => sesi });
  assert.equal(await ambil('auth0|1'), 'token auth0|1');
  await assert.rejects(ambil('auth0|2'), /akun/i); // login popup yang terlambat baru terlihat saat token diperbarui
  await assert.rejects(ambil(undefined), /akun/i);
});
test('login ulang lewat pengalihan: akun berbeda tidak ditawari melihat PIN', () => {
  const tujuan = '/pengguna-fkrtl?tampilan=faskes&faskes=9999S999&lihat-pin=1';
  assert.equal(tujuanMasukUlang(tujuan, 'auth0|1', 'auth0|1'), tujuan);
  for (const [lama, baru] of [['auth0|1', 'auth0|2'], ['auth0|1', undefined], ['', 'auth0|1']]) {
    assert.equal(tujuanMasukUlang(tujuan, lama, baru), '/pengguna-fkrtl?tampilan=faskes&faskes=9999S999&lihat-pin=akun-lain');
  }
  assert.equal(tujuanMasukUlang('/home', undefined, 'auth0|1'), '/home'); // login biasa, bukan login ulang
});
test('roles require a configured HTTPS namespace and known role; identity requires sub', () => {
  assert.equal(mapAuth0User({ name: 'Local administrator' }), null);
  assert.equal(mapAuth0User({ sub: 'auth0|1', role: 'Super Admin', roles: ['Admin'] })?.role, 'viewer');
  assert.equal(mapAuth0User({ sub: 'auth0|1', roles: ['Admin'] }, 'roles')?.role, 'viewer');
  const key = 'https://sapa.example/roles';
  assert.equal(mapAuth0User({ sub: 'auth0|1', [key]: ['Admin'] }, key)?.role, 'Admin');
  assert.equal(mapAuth0User({ sub: 'auth0|1', [key]: ['owner'] }, key)?.role, 'viewer');
  assert.equal(mapAuth0User({ sub: 'auth0|1', [key]: 'Super Admin' }, key)?.role, 'viewer');
});
test('token getter fails closed outside active session and unregisters logout', async () => {
  await assert.rejects(getSessionToken());
  let loggedOut = false;
  const unregister = registerAuthSession(async () => 'sdk-token', () => { loggedOut = true; });
  assert.equal(await getSessionToken(), 'sdk-token');
  logoutSession();
  assert.equal(loggedOut, true);
  unregister();
  await assert.rejects(getSessionToken());
});

test('sesi cookie dipetakan dari label peran server; peran tak dikenal menjadi viewer', () => {
  assert.equal(mapSesiBff({ masuk: false }), null);
  assert.equal(mapSesiBff({ masuk: 'true', peran: 'admin' }), null);
  assert.equal(mapSesiBff(null), null);
  const roles = { super_admin: 'Super Admin', admin: 'Admin', viewer: 'viewer', petugas_rs: 'Petugas RS', '': 'viewer', owner: 'viewer', 'Super Admin': 'viewer' };
  for (const [peran, label] of Object.entries(roles)) assert.equal(mapSesiBff({ masuk: true, peran })?.role, label, peran);
  const user = mapSesiBff({ masuk: true, peran: 'petugas_rs', nama: '  Petugas Uji  ' });
  assert.equal(user.name, 'Petugas Uji');
  assert.equal(user.email, '');
  assert.ok(user.id && user.sub);
  assert.equal(mapSesiBff({ masuk: true, peran: 'admin' }).name, 'Pengguna SAPA');
});
test('mode bff: getSessionToken tetap gagal tertutup, keluar lewat pengendali cookie', async () => {
  aturModeSesi('bff');
  assert.equal(modeSesi(), 'bff');
  await assert.rejects(pastikanSesi());
  let keluar = 0;
  const lepas = registerCookieSession(() => { keluar += 1; });
  await pastikanSesi();
  await assert.rejects(getSessionToken(), 'tidak ada token di browser');
  logoutSession();
  assert.equal(keluar, 1);
  lepas();
  await assert.rejects(pastikanSesi());
  aturModeSesi('auth0');
  await assert.rejects(pastikanSesi());
  const lepasAuth0 = registerAuthSession(async () => 'sdk-token', () => {});
  await pastikanSesi();
  lepasAuth0();
  aturModeSesi(null);
});

test('tujuan login ulang dikenali di halaman yang sama, meski alamatnya berakhir garis miring atau berhuruf besar', () => {
  const tujuan = '/pengguna-fkrtl?tampilan=faskes&faskes=9999S999&lihat-pin=1';
  for (const jalur of ['/pengguna-fkrtl', '/pengguna-fkrtl/', '/pengguna-fkrtl//', '/Pengguna-FKRTL/']) assert.equal(tujuanDiHalamanIni(tujuan, jalur), true, jalur);
  for (const jalur of ['/home', '/', '/pengguna-fkrtl-lain']) assert.equal(tujuanDiHalamanIni(tujuan, jalur), false, jalur);
  assert.equal(tujuanDiHalamanIni(null, '/pengguna-fkrtl'), false);
});

test('peran Staf Internal dari token dan sesi cookie', () => {
  const klaim = 'https://sapa.example/roles';
  const peran = roles => mapAuth0User({ sub: 'auth0|x', [klaim]: roles }, klaim).role;
  assert.equal(peran(['Staf Internal']), 'Staf Internal');
  assert.equal(peran(['staf_internal']), 'Staf Internal');
  // Sama dengan server: peran lain yang lebih luas menang, dan Staf Internal bersama viewer menjadi viewer.
  assert.equal(peran(['Staf Internal', 'Admin']), 'Admin');
  assert.equal(peran(['Staf Internal', 'viewer']), 'viewer');
  assert.equal(peran(['Staf Internal', 'Petugas RS']), 'Staf Internal');  // salah atur: gerbang akun tetap tampil
  assert.equal(mapSesiBff({ masuk: true, peran: 'staf_internal', nama: 'Staf' }).role, 'Staf Internal');
});
