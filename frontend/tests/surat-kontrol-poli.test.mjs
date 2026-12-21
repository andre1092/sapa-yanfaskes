import assert from 'node:assert/strict';
import { test } from 'node:test';
import { muat } from './muat-modul.mjs';

// BI kadang mengirim satu poli tanpa nama. Treemap tetap kosong seperti di BI, daftar HP dan tabel memakai "–"; angkanya dan sebutan untuk pembaca layar ada.
const { renderToString } = await import('react-dom/server');
const { createElement: h } = await import('react');
const { QueryClient, QueryClientProvider } = await import('@tanstack/react-query');
const { ThemeProvider, createTheme } = await import('@mui/material/styles');
const { MonitoringSuratKontrolDashboard, TabelStatus } = await muat('components/MonitoringSuratKontrolDashboard.tsx');

const total = { lt: 10, eq: 6, gt: 0 };
const rj = { total, faskes: [{ kode: '9999S999', nama: 'KLINIK CONTOH', ...total }], poli: [{ nama: 'ANAK', lt: 10, eq: 0, gt: 0 }, { nama: '', lt: 0, eq: 6, gt: 0 }], tren: [{ hari: 1, ...total }] };
const dasbor = hp => {
  const klien = new QueryClient();
  klien.setQueryData(['surat-kontrol', ''], { bulan_tersedia: ['2026-12'], bulan: '2026-12', data: { RJ: rj, RI: rj, sampai: '2026-12-01' }, rs: null, terkunci: false, diunggah_pada: '' });
  const tema = createTheme({ components: { MuiUseMediaQuery: { defaultProps: { ssrMatchMedia: () => ({ matches: hp }) } } } });
  return renderToString(h(ThemeProvider, { theme: tema }, h(QueryClientProvider, { client: klien }, h(MonitoringSuratKontrolDashboard)))).replaceAll('<!-- -->', '');
};

test('treemap: poli tanpa nama tampil dengan angkanya, tooltip tanpa nama buatan, dan disebut untuk pembaca layar', () => {
  const html = dasbor(false);
  assert.match(html, /title="Surkon &lt; SEP 0 · Surkon = SEP 6 · Total 6" aria-label="Poli tanpa nama · Surkon &lt; SEP 0 · Surkon = SEP 6 · Total 6"/);
  assert.match(html, /title="ANAK · Surkon &lt; SEP 10[^"]*" aria-label="ANAK · Surkon &lt; SEP 10/);
});

test('daftar HP: baris poli tanpa nama tampil dengan "–", totalnya, dan sebutan tersembunyi', () => {
  assert.match(dasbor(true), /<span class="sk-bar-nama"><span aria-hidden="true">–<\/span><span class="sr-only">Poli tanpa nama<\/span><\/span>[\s\S]*?<span class="sk-bar-total">6<\/span>/);
});

test('tabel: judul baris poli tanpa nama berisi "–" dan sebutan tersembunyi', () => {
  const html = renderToString(h(TabelStatus, { judul: 'x', kolom: 'Poli', daftar: ['lt', 'eq'], baris: rj.poli.map(p => ({ label: p.nama, j: p })) }));
  assert.match(html, /<th scope="row"><span aria-hidden="true">–<\/span><span class="sr-only">Poli tanpa nama<\/span><\/th><td>0<\/td><td>6<\/td><td>6<\/td>/);
  assert.match(html, /<th scope="row">ANAK<\/th>/);
});
