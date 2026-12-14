import React from 'react';
import { Table, TableHead, TableRow, TableCell, TableBody } from '@mui/material';
import type { FkrtlFilterParams } from '../../hooks/useDashboardData';
import { TARGET_MOBILE_JKN, TARGET_SEMUA_SUMBER, WARNA_SEL, targetSumber, urutkanRsAntrol, warnaAntrol } from '../../lib/antrolJpeg';
import type { WarnaCapaian } from '../../lib/kepatuhanJpeg';
import { POLI_EXPORT_COLUMNS } from '../../utils/exportUtils';

// Gaya tabel gambar JPEG (dipotret dengan html-to-image, jadi memakai gaya sebaris).
const SEL_JPEG: React.CSSProperties = { border: '1px solid #1F2937', padding: '6px', whiteSpace: 'nowrap' };
const SEL_JUDUL_JPEG: React.CSSProperties = { ...SEL_JPEG, backgroundColor: '#00529C', color: 'white', fontWeight: 700, textAlign: 'center', padding: '8px' };
const selCapaianJpeg = (nilai: unknown, target: number): React.CSSProperties => {
  const warna = WARNA_SEL[warnaAntrol(nilai, target)];
  return { ...SEL_JPEG, textAlign: 'right', backgroundColor: warna.latar, color: warna.teks, fontWeight: 700 };
};
const persenJpeg = (nilai: unknown): string => (typeof nilai === 'number' && Number.isFinite(nilai) ? `${nilai.toLocaleString('id-ID', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%` : '-');
const KETERANGAN_JPEG: { warna: WarnaCapaian; label: string }[] = [
  { warna: 'merah', label: 'Merah: capaian 0' },
  { warna: 'kuning', label: 'Kuning: di atas 0, belum mencapai target' },
  { warna: 'hijau', label: 'Hijau: mencapai target' },
];
const LABEL_FILTER_JPEG: Record<string, string> = { kabupaten: 'Wilayah', nama_rs: 'Faskes', bulan: 'Bulan', tahun: 'Tahun', sumber: 'Kanal', kelas_rs: 'Kelas RS' };

const formatPercentID = (num: number | undefined): string => {
  if (num === undefined || isNaN(num)) return '-';
  return num.toLocaleString('id-ID', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + '%';
};

export interface DataJpegAntrol { data: any[]; type: 'faskes' | 'poli' }

// Data RS selalu memuat kedua sumber, jadi filter kanal tidak dicetak di gambarnya.
const ringkasanFilterJpeg = (filters: FkrtlFilterParams, tipe: 'faskes' | 'poli'): string[] =>
  Object.entries(filters)
    .filter(([key, value]) => value && value !== '(All)' && value !== 'All Sumber' && !(tipe === 'faskes' && key === 'sumber'))
    .map(([key, value]) => `${LABEL_FILTER_JPEG[key] ?? key}: ${value}`);

/** Tabel tersembunyi untuk gambar JPEG: merah 0, kuning di bawah target, hijau mencapai target (keputusan CEO 2026-11-13). */
export function TabelJpegAntrol({ jpegData, filters }: { jpegData: DataJpegAntrol; filters: FkrtlFilterParams }) {
  return (
        <div
          id={`jpeg-export-${jpegData.type}`}
          style={{ position: 'absolute', top: '-9999px', left: '-9999px', width: 'max-content', minWidth: jpegData.type === 'faskes' ? '800px' : '1200px', backgroundColor: 'white', color: '#111827', padding: '20px', fontFamily: 'Arial, sans-serif' }}
        >
          <div style={{ fontSize: '16px', fontWeight: 700 }}>
            Pemanfaatan Antrean Online FKRTL — {jpegData.type === 'faskes' ? 'Data RS' : 'Data Poli'}
          </div>
          <div style={{ fontSize: '11px', color: '#374151', margin: '4px 0 10px' }}>
            {[...ringkasanFilterJpeg(filters, jpegData.type), `${jpegData.data.length} baris`].join(' · ')}
          </div>
          {jpegData.type === 'faskes' ? (
            <Table size="small" style={{ borderCollapse: 'collapse', fontFamily: 'Arial, sans-serif', fontSize: '12px' }}>
              <TableHead>
                <TableRow>
                  <TableCell style={SEL_JUDUL_JPEG}>No</TableCell>
                  <TableCell style={SEL_JUDUL_JPEG}>Nama FKRTL</TableCell>
                  <TableCell style={SEL_JUDUL_JPEG}>Kabupaten</TableCell>
                  <TableCell style={SEL_JUDUL_JPEG}>Semua Sumber<br/>(Target {TARGET_SEMUA_SUMBER}%)</TableCell>
                  <TableCell style={SEL_JUDUL_JPEG}>Mobile JKN<br/>(Target {TARGET_MOBILE_JKN}%)</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {urutkanRsAntrol(jpegData.data).map((row, idx) => (
                  <TableRow key={idx}>
                    <TableCell style={{ ...SEL_JPEG, textAlign: 'center' }}>{idx + 1}</TableCell>
                    <TableCell style={SEL_JPEG}>{row.Faskes}</TableCell>
                    <TableCell style={SEL_JPEG}>{row.Kabupaten || '-'}</TableCell>
                    <TableCell style={selCapaianJpeg(row.all_sumber_pct, TARGET_SEMUA_SUMBER)}>{persenJpeg(row.all_sumber_pct)}</TableCell>
                    <TableCell style={selCapaianJpeg(row.mjkn_pct, TARGET_MOBILE_JKN)}>{persenJpeg(row.mjkn_pct)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <Table size="small" style={{ borderCollapse: 'collapse', fontFamily: 'Arial, sans-serif', fontSize: '11px' }}>
              <TableHead>
                <TableRow>
                  {POLI_EXPORT_COLUMNS.map(column => (
                    <TableCell key={column.key} style={SEL_JUDUL_JPEG}>{column.header}</TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {jpegData.data.map((row, idx) => (
                  <TableRow key={idx}>
                    {POLI_EXPORT_COLUMNS.map(column => (
                      column.key === 'capaian_pct' ? (
                        <TableCell key={column.key} style={selCapaianJpeg(row.capaian_pct, targetSumber(row.Sumber))}>{formatPercentID(row.capaian_pct)}</TableCell>
                      ) : (
                        <TableCell key={column.key} style={SEL_JPEG}>{row[column.key]}</TableCell>
                      )
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
          <div style={{ marginTop: '12px', display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '16px', fontSize: '11px' }}>
            <span style={{ fontWeight: 700 }}>Keterangan:</span>
            {KETERANGAN_JPEG.map(item => (
              <span key={item.warna} style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                <span style={{ display: 'inline-block', width: '28px', height: '14px', border: '1px solid #1F2937', backgroundColor: WARNA_SEL[item.warna].latar }} />
                {item.label}
              </span>
            ))}
          </div>
          <div style={{ marginTop: '6px', fontSize: '11px', color: '#374151' }}>
            Target: Semua Sumber ≥ {TARGET_SEMUA_SUMBER}%, Mobile JKN ≥ {TARGET_MOBILE_JKN}%.
          </div>
        </div>
  );
}
