import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../lib/apiClient';

export interface FkrtlFilterParams {
  tahun?: string;
  bulan?: string;
  kabupaten?: string;
  nama_rs?: string;
  kelas_rs?: string;
  sumber?: string;
  refresh?: boolean;
}

export interface FkrtlTren { month: string; month_full: string; capaian: number }
export interface FkrtlJumlah { antrean: number; sep_rjtl: number; sep_antrol: number }

export interface FkrtlFilterOptions {
  tahun: string[];
  bulan: string[];
  kabupaten: string[];
  nama_rs: string[];
  kelas_rs: string[];
  sumber: string[];
}

// Respons /api/v1/fkrtl-antrol-stats untuk tampilan ikut BI. Semua tambahan bersifat aditif.
export interface FkrtlAntrolStats {
  status: 'success' | 'no_data' | 'empty' | string;
  message?: string;
  last_update?: string;
  selected_period?: string;
  kpi_capaian: number;
  total_records?: number;
  cabang: string | null;
  kepwil: string | null;
  target: number;
  kpi: ({ capaian: number; tren7: FkrtlTren[] } & FkrtlJumlah) | null;
  // Hanya bulan yang punya data; tampilan yang menata 12 slot Jan–Des.
  trend_per_bulan: Array<{
    month: string;
    month_full?: string;
    bulan_ke: number;
    tahun: string;
    avg_capaian: number;
    latest_timestamp?: string;
  } & FkrtlJumlah>;
  top_faskes: Array<{ faskes: string; kode: string; kabupaten: string; nama_rs?: string | null; avg_capaian: number; tren7: FkrtlTren[] } & FkrtlJumlah>;
  top_poli: Array<{ poli: string; kode_poli?: string; avg_capaian: number; tren7: FkrtlTren[] } & FkrtlJumlah>;
  poli_message?: string;
  poli_sources?: string[];
  filter_options: FkrtlFilterOptions;
  // Diisi di sisi klien: filter yang menghasilkan respons ini (label tetap cocok dengan data selama keepPreviousData).
  filters: FkrtlFilterParams;
}

export interface DashboardStats {
  status: string;
  total_records: number;
  overall_avg_capaian: number;
  avg_per_sumber: Array<{ Sumber: string; AvgCapaian: number }>;
  trend_per_bulan: Array<{ BulanTahun: string; Sumber: string; AvgCapaian: number }>;
  top_faskes: Array<{ Faskes: string; AvgCapaian: number }>;
}

const jumlahKosong = (x: Partial<FkrtlJumlah>) => ({ antrean: x.antrean ?? 0, sep_rjtl: x.sep_rjtl ?? 0, sep_antrol: x.sep_antrol ?? 0 });
const arr = <T,>(v: T[] | undefined): T[] => (Array.isArray(v) ? v : []);

export const useFkrtlAntrolData = (filters: FkrtlFilterParams = {}, enabled: boolean = true) => {
  return useQuery<FkrtlAntrolStats, Error>({
    queryKey: ['fkrtl-antrol-stats', filters],
    queryFn: async () => {
      // Gagal berarti galat nyata: tidak ada angka atau opsi cadangan.
      const response = await apiClient.get<FkrtlAntrolStats>('/api/v1/fkrtl-antrol-stats', {
        params: {
          tahun: filters.tahun,
          bulan: filters.bulan,
          kabupaten: filters.kabupaten,
          nama_rs: filters.nama_rs,
          kelas_rs: filters.kelas_rs,
          sumber: filters.sumber,
          refresh: filters.refresh,
        },
        timeout: 15000,
      });
      const d = response.data;
      if (!d || (d.status !== 'success' && d.status !== 'no_data')) throw new Error(d?.message || 'Sumber data antrean online FKRTL tidak tersedia.');
      return {
        ...d,
        cabang: d.cabang ?? null,
        kepwil: d.kepwil ?? null,
        kpi: d.kpi ? { ...d.kpi, ...jumlahKosong(d.kpi), tren7: arr(d.kpi.tren7) } : null,
        trend_per_bulan: arr(d.trend_per_bulan),
        top_faskes: arr(d.top_faskes).map((f) => ({ ...f, tren7: arr(f.tren7) })),
        top_poli: arr(d.top_poli).map((p) => ({ ...p, tren7: arr(p.tren7) })),
        poli_sources: arr(d.poli_sources),
        filters,
      };
    },
    enabled: enabled,
    staleTime: 3 * 60 * 1000,
    gcTime: 10 * 60 * 1000,
    retry: 1,
    // Filter diganti: data lama tetap tampil (diredupkan) sampai data baru tiba.
    placeholderData: keepPreviousData,
  });
};

/** Opsi filter dari respons sukses terakhir di sesi ini (dipakai saat permintaan gagal). */
export const useOpsiFkrtlTerakhir = (): FkrtlFilterOptions | undefined => {
  const qc = useQueryClient();
  const terbaru = qc
    .getQueryCache()
    .findAll({ queryKey: ['fkrtl-antrol-stats'] })
    .filter((q) => q.state.data)
    .sort((a, b) => b.state.dataUpdatedAt - a.state.dataUpdatedAt)[0];
  return (terbaru?.state.data as FkrtlAntrolStats | undefined)?.filter_options;
};

export interface FktpFilterParams {
  bulan?: string;
  kabupaten?: string;
  jenis_fktp?: string;
  sumber_antrean?: string;
  refresh?: boolean;
}

export interface FktpTableRow {
  kode_fktp: string;
  nama_fktp: string;
  kabupaten: string;
  jenis_fktp: string;
  sumber_antrean_cf: number;
  sumber_antrean_total_transaksi: number;
  total_transaksi: number;
  persentase_capaian: number;
  persentase_capaian_str: string;
  sumber_antrean: string;
}

export interface FktpMonthlyTrend {
  month: string;
  month_full: string;
  avg_capaian: number;
  total_cf: number;
  total_transaksi_sumber: number;
  total_transaksi: number;
  latest_timestamp: string;
}

export interface FktpAntrolStats {
  status: string;
  last_update: string;
  selected_period: string;
  kpi: {
    avg_capaian: number;
    total_cf: number;
    total_transaksi_sumber: number;
    total_transaksi_all: number;
    total_fktp: number;
  };
  trend_per_bulan: FktpMonthlyTrend[];
  table_data: FktpTableRow[];
  filter_options: {
    bulan: string[];
    kabupaten: string[];
    jenis_fktp: string[];
    sumber_antrean: string[];
  };
  active_filters?: {
    bulan: string;
    kabupaten: string;
    jenis_fktp: string;
    sumber_antrean: string;
  };
}

export const useFktpAntrolData = (filters: FktpFilterParams = {}, enabled: boolean = true) => {
  return useQuery<FktpAntrolStats, Error>({
    queryKey: ['fktp-antrol-stats', filters],
    queryFn: async () => {
      const response = await apiClient.get<FktpAntrolStats>('/api/v1/fktp-antrol-stats', {
        params: {
          bulan: filters.bulan,
          kabupaten: filters.kabupaten,
          jenis_fktp: filters.jenis_fktp,
          sumber_antrean: filters.sumber_antrean,
          refresh: filters.refresh,
        },
        timeout: 15000,
      });
      return response.data;
    },
    enabled: enabled,
    staleTime: 3 * 60 * 1000,
    gcTime: 10 * 60 * 1000,
    retry: 1,
  });
};

export const useDashboardData = (enabled: boolean = true) => {
  return useQuery<DashboardStats, Error>({
    queryKey: ['dashboard-stats'],
    queryFn: async () => {
      const response = await apiClient.get<DashboardStats>('/api/v1/dashboard-stats');
      return response.data;
    },
    enabled: enabled,
    staleTime: 5 * 60 * 1000,
    gcTime: 15 * 60 * 1000,
  });
};


