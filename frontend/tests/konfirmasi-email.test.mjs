import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

// Pemindai tautan email bisa membuka halaman dan menjalankan JavaScript-nya; hanya klik yang boleh mengirim konfirmasi.
const berkas = new URL('../src/components/KonfirmasiEmail.tsx', import.meta.url);
const pohon = ts.createSourceFile('KonfirmasiEmail.tsx', await readFile(berkas, 'utf8'), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);

function semua(syarat, simpul = pohon, hasil = []) {
  if (syarat(simpul)) hasil.push(simpul);
  ts.forEachChild(simpul, anak => { semua(syarat, anak, hasil); });
  return hasil;
}
function indukTerdekat(simpul, syarat) {
  for (let s = simpul.parent; s; s = s.parent) if (syarat(s)) return s;
  return null;
}
const panggilan = nama => semua(s => ts.isCallExpression(s) && s.expression.getText() === nama);

test('konfirmasi hanya dikirim dari satu fungsi', () => {
  const kirim = panggilan('kirimPost');
  assert.equal(kirim.length, 1);
  assert.equal(indukTerdekat(kirim[0], ts.isVariableDeclaration)?.name.getText(), 'konfirmasi');
  assert.equal(panggilan('fetch').length, 0);
});

test('fungsi konfirmasi hanya dipakai di onClick, tidak saat halaman dimuat', () => {
  const pemakaian = semua(s => ts.isIdentifier(s) && s.text === 'konfirmasi' && !ts.isVariableDeclaration(s.parent));
  assert.ok(pemakaian.length >= 1);
  for (const s of pemakaian) assert.equal(indukTerdekat(s, ts.isJsxAttribute)?.name.getText(), 'onClick');
});
