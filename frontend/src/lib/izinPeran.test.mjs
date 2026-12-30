import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('./izinPeran.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext } });
const { bolehMelakukan, menuBoleh, unduhSemuaRs, akunDikelolaSapa } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

test('matriks peran yang disetujui CEO', () => {
  const harapan = {
    viewer: { lihat: true, ekspor: false, sinkron: false, pengaturan: false },
    Admin: { lihat: true, ekspor: true, sinkron: true, pengaturan: false },
    'Super Admin': { lihat: true, ekspor: true, sinkron: true, pengaturan: true },
  };
  for (const [peran, aksi] of Object.entries(harapan)) {
    for (const [nama, boleh] of Object.entries(aksi)) assert.equal(bolehMelakukan(peran, nama), boleh, `${peran} ${nama}`);
  }
});

test('peran tidak dikenal atau kosong tidak mendapat izin tambahan', () => {
  for (const peran of [undefined, null, '', 'owner']) {
    assert.equal(bolehMelakukan(peran, 'sinkron'), false);
    assert.equal(bolehMelakukan(peran, 'pengaturan'), false);
  }
});

test('menu Administrasi mengikuti izin', () => {
  assert.equal(menuBoleh('Integration', 'viewer'), false);
  assert.equal(menuBoleh('Integration', 'Admin'), true);
  assert.equal(menuBoleh('Validation Rules', 'Admin'), false);
  assert.equal(menuBoleh('Validation Rules', 'Super Admin'), true);
  assert.equal(menuBoleh('Logs', 'Admin'), false);
  assert.equal(menuBoleh('Logs', 'Super Admin'), true);
  for (const menu of ['Home', 'Pemanfaatan Antrol FKRTL', 'Capaian Kepatuhan FKTP', 'Monitoring LARAS', 'Capaian Kepatuhan FKRTL']) {
    assert.equal(menuBoleh(menu, 'viewer'), true, menu);
  }
});

test('Petugas RS: lihat dan unduh FKRTL, tanpa FKTP dan Administrasi', () => {
  assert.equal(bolehMelakukan('Petugas RS', 'lihat'), true);
  assert.equal(bolehMelakukan('Petugas RS', 'ekspor'), true);
  assert.equal(bolehMelakukan('Petugas RS', 'sinkron'), false);
  assert.equal(bolehMelakukan('Petugas RS', 'pengaturan'), false);
  for (const menu of ['Home', 'Pemanfaatan Antrol FKRTL', 'Monitoring LARAS', 'Capaian Kepatuhan FKRTL']) {
    assert.equal(menuBoleh(menu, 'Petugas RS'), true, menu);
  }
  for (const menu of ['Capaian Kepatuhan FKTP', 'Integration', 'Logs', 'Validation Rules', 'Pengguna FKRTL']) {
    assert.equal(menuBoleh(menu, 'Petugas RS'), false, menu);
  }
});

test('menu Profil faskes hanya untuk Petugas RS', () => {
  assert.equal(menuBoleh('Profil faskes', 'Petugas RS'), true);
  for (const peran of ['viewer', 'Admin', 'Super Admin', undefined, null, '']) {
    assert.equal(menuBoleh('Profil faskes', peran), false, String(peran));
  }
});

test('menu Pengguna FKRTL hanya untuk Super Admin', () => {
  assert.equal(menuBoleh('Pengguna FKRTL', 'viewer'), false);
  assert.equal(menuBoleh('Pengguna FKRTL', 'Admin'), false);
  assert.equal(menuBoleh('Pengguna FKRTL', 'Super Admin'), true);
});

test('Staf Internal: lihat FKTP dan FKRTL, unduh FKRTL semua RS, tanpa sinkron dan Administrasi', () => {
  assert.equal(bolehMelakukan('Staf Internal', 'lihat'), true);
  assert.equal(bolehMelakukan('Staf Internal', 'ekspor'), true);
  assert.equal(bolehMelakukan('Staf Internal', 'sinkron'), false);
  assert.equal(bolehMelakukan('Staf Internal', 'pengaturan'), false);
  for (const menu of ['Integration', 'Logs', 'Pengguna FKRTL', 'Pengguna Internal', 'Validation Rules', 'Profil faskes']) {
    assert.equal(menuBoleh(menu, 'Staf Internal'), false, menu);
  }
  for (const menu of ['Home', 'Capaian Kepatuhan FKTP', 'Pemanfaatan Antrol FKRTL', 'Monitoring LARAS', 'Monitoring Surat Kontrol', 'Capaian Kepatuhan FKRTL']) {
    assert.equal(menuBoleh(menu, 'Staf Internal'), true, menu);
  }
});

test('menu Pengguna Internal hanya untuk Super Admin', () => {
  assert.equal(menuBoleh('Pengguna Internal', 'Super Admin'), true);
  for (const peran of ['Admin', 'viewer', 'Petugas RS', 'Staf Internal']) assert.equal(menuBoleh('Pengguna Internal', peran), false, peran);
});

test('unduhan tanpa kunci RS dan gerbang akun dikelola SAPA', () => {
  const semua = { 'Super Admin': true, Admin: true, 'Staf Internal': true, 'Petugas RS': false, viewer: false, '': false };
  for (const [peran, boleh] of Object.entries(semua)) assert.equal(unduhSemuaRs(peran), boleh, peran);
  const dikelola = { 'Petugas RS': true, 'Staf Internal': true, viewer: false, Admin: false, 'Super Admin': false, '': false };
  for (const [peran, boleh] of Object.entries(dikelola)) assert.equal(akunDikelolaSapa(peran), boleh, peran);
});
