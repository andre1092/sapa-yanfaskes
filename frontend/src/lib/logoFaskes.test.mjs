import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const sumber = await readFile(new URL('./logoFaskes.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(sumber, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } });
const { potongPersegi, kodekanDiBawahBatas, GalatLogo } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

test('potongan persegi di tengah gambar', () => {
  assert.deepEqual(potongPersegi(400, 200), { sx: 100, sy: 0, sisi: 200 });
  assert.deepEqual(potongPersegi(200, 401), { sx: 0, sy: 100, sisi: 200 });
  assert.deepEqual(potongPersegi(300, 300), { sx: 0, sy: 0, sisi: 300 });
});

const blob = (type, size) => ({ type, size });

test('WebP dicoba dulu dengan mutu menurun sampai di bawah batas', async () => {
  const dicoba = [];
  const hasil = await kodekanDiBawahBatas(async (jenis, mutu) => { dicoba.push(`${jenis}@${mutu}`); return blob(jenis, mutu > 0.7 ? 200_000 : 50_000); });
  assert.equal(hasil.type, 'image/webp');
  assert.deepEqual(dicoba, ['image/webp@0.9', 'image/webp@0.8', 'image/webp@0.7']);
});

test('browser tanpa WebP (mengembalikan PNG) pindah ke JPEG', async () => {
  const hasil = await kodekanDiBawahBatas(async (jenis, mutu) => jenis === 'image/webp' ? blob('image/png', 10) : blob(jenis, mutu >= 0.9 ? 150_000 : 90_000));
  assert.equal(hasil.type, 'image/jpeg');
  assert.equal(hasil.size, 90_000);
});

test('tetap di atas 100 KB: galat "besar"', async () => {
  await assert.rejects(kodekanDiBawahBatas(async jenis => blob(jenis, 102_400)), e => e instanceof GalatLogo && e.jenis === 'besar');
});
