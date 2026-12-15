import React, { useEffect, useState, type ReactNode } from 'react';
import './antrolFkrtl/antrolFkrtl.css';
import { FilterSelect, FilterOption } from './ui/FilterSelect';
import { useFkrtlAntrolData, useOpsiFkrtlTerakhir } from '../hooks/useDashboardData';
import type { FkrtlAntrolStats, FkrtlFilterParams, FkrtlTren } from '../hooks/useDashboardData';
import { apiClient } from '../lib/apiClient';
import { exportToCSV, exportToExcel, exportToJPEG } from '../utils/exportUtils';
import { targetSumber } from '../lib/antrolJpeg';
import { angkaId, lastUpdateIso, nilaiKlikRs, persenId, rsTerpilih, slotBulan, statusBarisFaskes, teksStatusFilter } from '../lib/antrolBi';
import { useAuthStore } from '../store/authStore';
import { bolehMelakukan } from '../lib/izinPeran';
import { IsiTip, LapisanTooltip } from './antrolFkrtl/Tooltip';
import { useTooltip } from './antrolFkrtl/useTooltip';
import { GrafikMini } from './antrolFkrtl/GrafikMini';
import { TrenPerBulan } from './antrolFkrtl/TrenPerBulan';
import { DaftarBatang, type BarisBatang } from './antrolFkrtl/DaftarBatang';
import { UnduhData } from './antrolFkrtl/UnduhData';
import { TabelJpegAntrol, type DataJpegAntrol } from './antrolFkrtl/TabelJpegAntrol';

const FILTER_AWAL: FkrtlFilterParams = { kabupaten: '(All)', nama_rs: '(All)', bulan: '(All)', tahun: '2026', sumber: 'All Sumber' };
const LABEL_RINGKASAN: Record<string, string> = { kabupaten: 'Wilayah', nama_rs: 'Faskes', bulan: 'Bulan', tahun: 'Tahun', sumber: 'Kanal', kelas_rs: 'Kelas RS' };
const TEKS_KOSONG = 'Tidak ada data untuk filter yang dipilih.';
type KunciOpsi = 'kabupaten' | 'nama_rs' | 'bulan' | 'tahun' | 'sumber';

const mini = (t: FkrtlTren[]) => t.map((x) => ({ month: x.month, capaian: x.capaian }));

export const PemanfaatanAntrolDashboard: React.FC = () => {
  const bolehEkspor = bolehMelakukan(useAuthStore((s) => s.user?.role), 'ekspor');
  const [downloadingType, setDownloadingType] = useState<'faskes' | 'poli' | null>(null);
  const [jpegData, setJpegData] = useState<DataJpegAntrol | null>(null);

  useEffect(() => {
    if (jpegData) {
      setTimeout(() => {
        exportToJPEG(`jpeg-export-${jpegData.type}`, `Export_${jpegData.type.toUpperCase()}_${new Date().getTime()}`)
          .finally(() => {
            setJpegData(null);
            setDownloadingType(null);
          });
      }, 500);
    }
  }, [jpegData]);

  // Filter: urutan Kabupaten, Nama Faskes, Bulan, Tahun, Sumber. Perilakunya tidak berubah dari halaman sebelumnya.
  const [filters, setFilters] = useState<FkrtlFilterParams>(FILTER_AWAL);
  const [poliTertinggiDulu, setPoliTertinggiDulu] = useState(true);
  const tt = useTooltip();

  const { data, isError, isFetching, isPlaceholderData, refetch } = useFkrtlAntrolData(filters, true);
  // Daftar Faskes tetap lengkap saat satu RS dipilih: query kedua dengan filter sama kecuali Nama Faskes (kunci sama dengan
  // query utama bila belum ada pilihan, jadi tidak ada permintaan tambahan).
  const { data: dataLengkap, isError: lengkapGalat, isPlaceholderData: lengkapPlaceholder, refetch: refetchLengkap } = useFkrtlAntrolData({ ...filters, nama_rs: '(All)' }, true);
  const opsiTerakhir = useOpsiFkrtlTerakhir();

  const handleDownload = async (type: 'faskes' | 'poli', format: 'csv' | 'xlsx' | 'jpeg') => {
    setDownloadingType(type);
    try {
      const params = new URLSearchParams();
      params.append('type', type);
      if (filters.kabupaten && filters.kabupaten !== '(All)') params.append('kabupaten', filters.kabupaten);
      if (filters.nama_rs && filters.nama_rs !== '(All)') params.append('nama_rs', filters.nama_rs);
      if (filters.bulan && filters.bulan !== '(All)') params.append('bulan', filters.bulan);
      if (filters.tahun && filters.tahun !== '(All)') params.append('tahun', filters.tahun);
      if (filters.sumber) params.append('sumber', filters.sumber);
      if (filters.kelas_rs && filters.kelas_rs !== '(All)') params.append('kelas_rs', filters.kelas_rs);

      // Use the shared client so export follows the same session and refresh flow as dashboard data.
      const res = await apiClient.get(`/api/v1/fkrtl-export?${params.toString()}`);
      const exportData = res.data.data || [];
      if (exportData.length === 0) {
        alert(res.data.message || 'Tidak ada data untuk filter yang dipilih.');
        setDownloadingType(null);
        return;
      }

      if (format === 'csv') {
        await exportToCSV(exportData, type);
        setDownloadingType(null);
      } else if (format === 'xlsx') {
        await exportToExcel(exportData, type);
        setDownloadingType(null);
      } else if (format === 'jpeg') {
        setJpegData({ data: exportData, type });
      }
    } catch (err) {
      console.error(err);
      alert('Gagal mendownload data');
      setDownloadingType(null);
    }
  };

  const handleFilterChange = (key: keyof FkrtlFilterParams, value: string) => {
    setFilters((prev) => {
      const next = { ...prev, [key]: value };
      // Jika kabupaten berubah, reset pilihan faskes agar tidak terjadi inkonsistensi
      if (key === 'kabupaten' && value !== prev.kabupaten) {
        next.nama_rs = '(All)';
      }
      return next;
    });
  };
  const handleResetFilter = () => setFilters(FILTER_AWAL);

  // Keadaan tampilan.
  const awal = !data && !isError; // belum pernah ada data
  const galat = !data && isError;
  const memuat = isPlaceholderData || (!data && isFetching);
  const tak: FkrtlAntrolStats | undefined = data;
  const trend = tak?.trend_per_bulan ?? [];
  const faskes = tak?.top_faskes ?? [];
  const poli = tak?.top_poli ?? [];
  const kosongSemua = !!tak && trend.length === 0 && faskes.length === 0 && poli.length === 0;
  const pilihRs = rsTerpilih(filters.nama_rs);
  // Dengan pilihan RS, daftar Faskes hanya dari query lengkap (jangan diam-diam jatuh ke daftar tersaring 1 RS).
  const daftarFaskes = dataLengkap?.top_faskes ?? (pilihRs ? [] : faskes);
  const galatFaskes = !!pilihRs && !dataLengkap && lengkapGalat;
  const muatFaskes = memuat || (!!pilihRs && (lengkapPlaceholder || (!dataLengkap && !lengkapGalat)));
  const ulangi = () => { document.getElementById('af-h-filt')?.focus(); refetch(); if (pilihRs) refetchLengkap(); };

  // Label, subjudul, dan status mengikuti filter data yang sedang tampil (bukan filter baru selama data lama masih dipajang).
  const fd = tak?.filters ?? filters;
  const sumberLabel = fd.sumber === 'Mobile JKN' ? 'Mobile JKN' : 'Semua Sumber';
  const target = tak?.target ?? targetSumber(fd.sumber);
  const slot = slotBulan(trend, fd.tahun);
  const tahunTampil = slot.find((s) => s.item)?.item?.tahun ?? (fd.tahun && fd.tahun !== '(All)' ? fd.tahun : '');
  const periodeTeks = (tak?.status !== 'no_data' && tak?.selected_period) || (fd.bulan && fd.bulan !== '(All)' ? fd.bulan : `Tahun ${fd.tahun}`);
  const kpi = tak?.kpi ?? null;

  // Opsi filter: dari respons ini; saat gagal dari respons sukses terakhir; bila belum pernah, hanya nilai terpilih.
  const sumberOpsi = tak?.filter_options ?? opsiTerakhir;
  const opsi = (k: KunciOpsi): string[] => {
    const daftar = sumberOpsi?.[k] ?? [];
    const pilih = filters[k];
    return pilih && !daftar.includes(pilih) ? [pilih, ...daftar] : daftar;
  };
  const filterMati = awal || galat;

  // #status-filter: satu-satunya pengumuman perubahan data.
  const teksStatus = galat
    ? 'Data belum tersedia.'
    : galatFaskes
      ? 'Daftar faskes belum tersedia.'
      : awal || muatFaskes
      ? 'Memuat data…'
      : kosongSemua
        ? TEKS_KOSONG
        : teksStatusFilter({ jumlahFaskes: faskes.length, periode: periodeTeks, sumber: sumberLabel, namaRs: fd.nama_rs });

  const ringkasan = Object.entries(filters)
    .filter(([, value]) => value && value !== '(All)' && value !== 'All Sumber')
    .map(([key, value]) => `${LABEL_RINGKASAN[key]}: ${value}`)
    .join(' · ') || 'Semua data';

  // Isi tooltip.
  const jumlahBaris = (j: { antrean: number; sep_rjtl: number; sep_antrol: number }): Array<[string, string]> => [
    [`Jumlah Kunjungan Yang Menggunakan Antrean (${sumberLabel})`, angkaId(j.antrean)],
    ['Jumlah SEP RJTL', angkaId(j.sep_rjtl)],
    ['Jumlah SEP dgn Antrol', angkaId(j.sep_antrol)],
  ];
  const kepala: Array<[string, string]> = [
    ...(tak?.cabang ? [['Cabang', tak.cabang] as [string, string]] : []),
    ...(tak?.kepwil ? [['Kepwil', tak.kepwil] as [string, string]] : []),
  ];

  const barisFaskes: BarisBatang[] = daftarFaskes.map((f) => ({
    kunci: f.kode || f.faskes, nama: f.faskes, capaian: f.avg_capaian, namaTip: f.faskes,
    status: statusBarisFaskes(f.nama_rs, pilihRs, daftarFaskes),
    onPilih: rsTerpilih(f.nama_rs) ? () => { const v = nilaiKlikRs(f.nama_rs, pilihRs); if (v) handleFilterChange('nama_rs', v); } : undefined,
    isiTip: () => (
      <IsiTip baris={[['Faskes', f.faskes], ...(f.kabupaten ? [['Kabupaten', f.kabupaten] as [string, string]] : []), ...kepala, ...jumlahBaris(f), ['Capaian', persenId(f.avg_capaian)]]}>
        <GrafikMini judul="Tren Capaian 6 Bulan Terakhir" titik={mini(f.tren7)} />
      </IsiTip>
    ),
  }));
  const poliUrut = [...poli].sort((a, b) => (poliTertinggiDulu ? b.avg_capaian - a.avg_capaian : a.avg_capaian - b.avg_capaian) || a.poli.localeCompare(b.poli, 'id'));
  const barisPoli: BarisBatang[] = poliUrut.map((p) => {
    const nama = p.kode_poli ? `${p.poli} (${p.kode_poli})` : p.poli;
    return {
      kunci: p.kode_poli || p.poli, nama, capaian: p.avg_capaian, namaTip: nama,
      isiTip: () => (
        <IsiTip baris={[['Poli', nama], ...kepala, ...jumlahBaris(p), ['Capaian', persenId(p.avg_capaian)]]}>
          <GrafikMini judul="Tren Capaian 6 Bulan Terakhir" titik={mini(p.tren7)} kosong="Tren poli belum cukup data" />
        </IsiTip>
      ),
    };
  });

  const Memuat = memuat ? <span className="af-memuat">Memuat…</span> : null;
  const redup = memuat ? ' af-redup' : '';
  const skel = (tinggi: number) => <div className="af-skel" style={{ height: tinggi, margin: 12 }} aria-hidden="true" />;
  const galatIsi = (dgnTombol: boolean): ReactNode => (
    <div className="af-galat">
      <b>Data belum tersedia</b>
      {dgnTombol && <button type="button" className="af-btn2" onClick={ulangi} disabled={isFetching} aria-busy={isFetching}>{isFetching ? 'Memuat…' : 'Coba lagi'}</button>}
    </div>
  );
  const kosongIsi = (teks = TEKS_KOSONG) => <p className="af-kosong">{teks}</p>;

  const isiDaftar = (adaIsi: boolean, daftar: ReactNode, teksKosong?: string) =>
    awal ? skel(260) : galat ? galatIsi(false) : !adaIsi ? kosongIsi(teksKosong) : daftar;

  return (
    <div className="sapa-page af-page">
      <div className="af-hal">
        <p className="af-ringkas">
          <span>Filter aktif: {ringkasan}</span>
          <button type="button" className="af-btn2" onClick={handleResetFilter}>Reset filter</button>
        </p>
        <div className="af-pita"><h1>Pemanfaatan Sistem Antrean Online FKRTL</h1></div>

        <div className="af-grid">
          <div className="af-kiri">
            <p className="af-kartu af-lu">Last Update : {tak ? lastUpdateIso(tak.last_update) : '–'}</p>

            <div className={`af-kartu af-kpi${redup}`} aria-busy={memuat || undefined} tabIndex={kpi ? 0 : undefined}
              {...(kpi ? tt.pasang('Pemanfaatan', () => (
                <IsiTip baris={[...jumlahBaris(kpi), ['Capaian', `${persenId(kpi.capaian)} dari target ${persenId(target)}`]]}>
                  <GrafikMini judul="Tren dalam 6 bulan terakhir" titik={mini(kpi.tren7)} />
                </IsiTip>
              )) : {})}>
              <div className="af-kpi-kepala">
                <b>Pemanfaatan</b>
                <i>{fd.bulan === '(All)' ? (fd.tahun === '(All)' ? 'Akumulasi Semua Tahun' : `Akumulasi Tahun ${fd.tahun}`) : `Periode ${periodeTeks}`}</i>
              </div>
              <div className="af-kpi-badan">{kpi ? persenId(kpi.capaian) : '–'}</div>
            </div>

            <section className="af-kartu af-filt" aria-labelledby="af-h-filt">
              <div className="af-kepala-f"><h2 id="af-h-filt" tabIndex={-1}>Filter Analitik</h2><button type="button" onClick={handleResetFilter}>Reset</button></div>
              <div className="af-fwrap">
                <div className="af-fld">
                  <label htmlFor="PemanfaatanAntrolDashboard-filter-1">1. Kabupaten</label>
                  <FilterSelect aria-label="Kabupaten" id="PemanfaatanAntrolDashboard-filter-1" disabled={filterMati}
                    value={filters.kabupaten || '(All)'} onChange={(e) => handleFilterChange('kabupaten', e.target.value)} className="sapa-control min-w-0 w-full">
                    {opsi('kabupaten').map((k) => <FilterOption key={k} value={k}>{k}</FilterOption>)}
                  </FilterSelect>
                </div>
                <div className="af-fld">
                  <label htmlFor="PemanfaatanAntrolDashboard-filter-2">2. Nama Faskes</label>
                  <FilterSelect aria-label="Fasilitas kesehatan" id="PemanfaatanAntrolDashboard-filter-2" disabled={filterMati}
                    value={filters.nama_rs || '(All)'} onChange={(e) => handleFilterChange('nama_rs', e.target.value)} className="sapa-control min-w-0 w-full">
                    {opsi('nama_rs').map((n) => <FilterOption key={n} value={n}>{n}</FilterOption>)}
                  </FilterSelect>
                </div>
                <div className="af-fld">
                  <label htmlFor="PemanfaatanAntrolDashboard-filter-3">3. Bulan</label>
                  <FilterSelect aria-label="Bulan" id="PemanfaatanAntrolDashboard-filter-3" disabled={filterMati}
                    value={filters.bulan || '(All)'} onChange={(e) => handleFilterChange('bulan', e.target.value)} className="sapa-control min-w-0 w-full">
                    {opsi('bulan').map((b) => <FilterOption key={b} value={b}>{b}</FilterOption>)}
                  </FilterSelect>
                </div>
                <div className="af-fld">
                  <label htmlFor="PemanfaatanAntrolDashboard-filter-4">4. Tahun</label>
                  <FilterSelect aria-label="Tahun" id="PemanfaatanAntrolDashboard-filter-4" disabled={filterMati}
                    value={filters.tahun || '2026'} onChange={(e) => handleFilterChange('tahun', e.target.value)} className="sapa-control min-w-0 w-full">
                    {opsi('tahun').map((y) => <FilterOption key={y} value={y}>{y}</FilterOption>)}
                  </FilterSelect>
                </div>
                <div className="af-fld">
                  <label htmlFor="PemanfaatanAntrolDashboard-filter-5">5. Sumber</label>
                  <FilterSelect aria-label="Sumber antrean" id="PemanfaatanAntrolDashboard-filter-5" disabled={filterMati}
                    value={filters.sumber || 'All Sumber'} onChange={(e) => handleFilterChange('sumber', e.target.value)} className="sapa-control min-w-0 w-full">
                    {opsi('sumber').map((s) => <FilterOption key={s} value={s}>{s}</FilterOption>)}
                  </FilterSelect>
                </div>
              </div>
              <div className="af-ket">
              <b>Keterangan :</b>
              <p>- Validasi Jumlah Kunjungan berdasarkan Nomor Kartu, Tanggal Pelayanan, Faskes Layan dan Poli sama dengan SEP Terbit.</p>
              <p>- Poli Exclude adalah HIV, HDL, INF, IGD, ICU, 043, 060, KDN, 168, RDT, NUK, KEM, RAT, UGD.</p>
            </div>
            </section>

            {bolehEkspor && <UnduhData sedangMengunduh={downloadingType} onUnduh={handleDownload} />}

          </div>

          <section className={`af-panel af-tren${redup}`} aria-labelledby="af-h-tren" aria-busy={memuat || undefined}>
            <div className="af-kepala"><h2 id="af-h-tren">Tren Perbulan</h2>{Memuat}</div>
            {awal ? skel(280) : galat ? galatIsi(true) : trend.length === 0 ? kosongIsi() : (
              <TrenPerBulan slot={slot} target={target} bulanFilter={fd.bulan ?? '(All)'} tahun={tahunTampil} sumber={sumberLabel} tt={tt} />
            )}
          </section>

          <div className="af-bawah">
            <section className={`af-panel${muatFaskes ? ' af-redup' : ''}`} aria-labelledby="af-h-fk" aria-busy={muatFaskes || undefined}
              onKeyDown={(e) => { if (e.key === 'Escape' && !e.repeat && !tt.tip && pilihRs) handleFilterChange('nama_rs', '(All)'); }}>
              <div className="af-kepala"><h2 id="af-h-fk">Faskes</h2>{muatFaskes && <span className="af-memuat">Memuat…</span>}<span id="af-petunjuk-fk" className="af-petunjuk">{pilihRs ? 'Pilih lagi untuk batal, atau RS lain untuk pindah' : 'Pilih batang untuk menyaring'}</span></div>
              <div className="af-daftar">{galatFaskes ? galatIsi(true) : pilihRs && !dataLengkap && !galat ? skel(260) : isiDaftar(daftarFaskes.length > 0, <DaftarBatang baris={barisFaskes} label="Capaian per faskes" garis tt={tt} petunjukId="af-petunjuk-fk"
                onKosong={pilihRs ? () => handleFilterChange('nama_rs', '(All)') : undefined} />)}</div>
            </section>
            <section className={`af-panel${redup}`} aria-labelledby="af-h-pl" aria-busy={memuat || undefined}>
              <div className="af-kepala">
                <h2 id="af-h-pl">Poli Tujuan</h2>{Memuat}
                <button type="button" className="af-urut" onClick={() => setPoliTertinggiDulu((v) => !v)}
                  aria-label={poliTertinggiDulu ? 'Urutkan poli: terendah dulu' : 'Urutkan poli: tertinggi dulu'}>
                  <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 4h12M2 8h8M2 12h4" stroke="currentColor" strokeWidth="1.6" fill="none" /></svg>
                </button>
              </div>
              <div className="af-daftar">{isiDaftar(poli.length > 0, <DaftarBatang baris={barisPoli} label="Capaian per poli tujuan" garis={false} tt={tt} />, tak?.status !== 'no_data' ? tak?.poli_message : undefined)}</div>
            </section>
          </div>
        </div>

        <p className="af-sr" role="status" id="status-filter">{teksStatus}</p>
      </div>

      <LapisanTooltip tt={tt} />

      {/* Tabel tersembunyi untuk gambar JPEG (jalur ekspor yang ada tidak berubah). */}
      {jpegData && <TabelJpegAntrol jpegData={jpegData} filters={filters} />}
    </div>
  );
};
