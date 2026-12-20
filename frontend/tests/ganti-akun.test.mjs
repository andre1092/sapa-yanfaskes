import assert from 'node:assert/strict';
import { test } from 'node:test';
import { muat } from './muat-modul.mjs';

const { penjagaAkun, useAuthStore } = await muat('store/authStore.ts');
const masuk = sub => useAuthStore.getState().syncSession(sub && { id: sub, sub, username: sub, name: sub, email: '', role: 'Petugas RS' });

test('proses yang dimulai satu akun tahu bila akunnya berganti atau sesinya berakhir', () => {
  masuk('auth0|1');
  const akunTetap = penjagaAkun();
  masuk('auth0|1'); // pembaruan token akun yang sama
  assert.equal(akunTetap(), true);
  masuk('auth0|2');
  assert.equal(akunTetap(), false);
  masuk(null);
  assert.equal(akunTetap(), false);
});
