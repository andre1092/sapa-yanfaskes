import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Box, Button, Paper, Snackbar, Stack, Typography } from '@mui/material';
import { apiClient } from '../../lib/apiClient';
import type { Pemberitahuan, ProfilFaskes, StatusPin } from '../../lib/profilFaskes';
import { formatWib, pesanGalatMuat } from '../../lib/profilFaskesLogika';
import { KerangkaMemuat } from '../ui/KerangkaMemuat';
import { KUNCI_PEMBERITAHUAN, KUNCI_PIN, KUNCI_PROFIL, type Kabar } from './bersama';
import { KartuEmail } from './KartuEmail';
import { KartuIdentitas } from './KartuIdentitas';
import { KartuPic } from './KartuPic';
import { KartuPin } from './KartuPin';

export function ProfilFaskesView() {
  const queryClient = useQueryClient();
  const profil = useQuery<ProfilFaskes, Error>({
    queryKey: KUNCI_PROFIL,
    queryFn: async ({ signal }) => (await apiClient.get<ProfilFaskes>('/api/v1/profil-rs', { signal, timeout: 20000 })).data,
    staleTime: 30 * 1000, retry: 1,
    // Konfirmasi terjadi di kotak surat, dan masa berlaku tautan dihitung server: cek berkala hanya selama menunggu.
    refetchInterval: q => { const p = q.state.data?.permintaan_email; return p && !p.kedaluwarsa_lewat ? 60 * 1000 : false; },
  });
  const pin = useQuery<StatusPin, Error>({
    queryKey: KUNCI_PIN,
    queryFn: async ({ signal }) => (await apiClient.get<StatusPin>('/api/v1/profil-rs/pin', { signal, timeout: 20000 })).data,
    staleTime: 30 * 1000, retry: 1,
    refetchInterval: q => (q.state.data?.terkunci_sampai ? 30 * 1000 : false),
  });
  // Hanya untuk membedakan PIN yang di-reset dari PIN yang belum pernah dibuat; galatnya boleh diam.
  const pemberitahuan = useQuery<Pemberitahuan[], Error>({
    queryKey: KUNCI_PEMBERITAHUAN,
    queryFn: async ({ signal }) => (await apiClient.get<Pemberitahuan[]>('/api/v1/profil-rs/notifikasi', { signal, timeout: 20000 })).data,
    staleTime: 60 * 1000, retry: 1,
  });
  const [dialogPin, setDialogPin] = useState(false);
  const [kabar, setKabar] = useState<Kabar | null>(null);

  if (!profil.data || !pin.data) {
    const galat = profil.error ?? pin.error;
    if (!galat) return <KerangkaMemuat label="Memuat profil faskes" />;
    return <Paper elevation={0} sx={{ p: 4, borderRadius: 3 }} role="alert">
      <Typography variant="h3" component="h1" sx={{ mb: 1 }}>Profil faskes belum dapat dimuat</Typography>
      <Typography color="text.secondary" sx={{ mb: 2 }}>{pesanGalatMuat(galat)}</Typography>
      <Button variant="contained" disabled={profil.isFetching || pin.isFetching} onClick={() => { void profil.refetch(); void pin.refetch(); }} sx={{ minHeight: 44 }}>Coba lagi</Button>
    </Paper>;
  }

  const data = profil.data;
  const segarkanPin = () => void queryClient.invalidateQueries({ queryKey: KUNCI_PIN });
  // Ditunda sampai dialog PIN selesai menutup; sebelum itu Snackbar masih aria-hidden dan tidak diumumkan.
  const umum = { pin: pin.data, onStatusPin: segarkanPin, onKabar: (k: Kabar) => { setTimeout(() => setKabar(k), 300); } };
  const bukaDialogPin = () => setDialogPin(true);

  return <Box className="sapa-page">
    <Box sx={{ maxWidth: 760 }}>
      <Typography variant="h2" component="h1" sx={{ mb: 1 }}>Profil faskes</Typography>
      <Typography color="text.secondary" sx={{ mb: 3 }}>Data ini berlaku untuk semua akun petugas di faskes Anda.</Typography>
      <Stack spacing={3}>
        <KartuIdentitas profil={data} onKabar={setKabar} />
        {!data.lengkap && <Alert severity="info" role="note">Lengkapi nama dan nomor HP PIC serta email faskes. Data ini dipakai bila akun petugas perlu dipulihkan.</Alert>}
        <KartuPic {...umum} profil={data} muatUlang={async () => { const hasil = await profil.refetch(); return hasil.isError ? undefined : hasil.data; }} onBuatPin={bukaDialogPin} />
        <KartuEmail {...umum} profil={data} onBuatPin={bukaDialogPin} />
        <KartuPin {...umum} pemberitahuan={pemberitahuan.data} dialogBuka={dialogPin} onBukaDialog={bukaDialogPin} onTutupDialog={() => setDialogPin(false)} />
        {data.diubah_pada && <Typography variant="caption" color="text.secondary">Terakhir diubah{data.diubah_oleh ? ` oleh ${data.diubah_oleh}` : ''}, {formatWib(data.diubah_pada)} WIB.</Typography>}
      </Stack>
    </Box>

    <Snackbar open={Boolean(kabar)} autoHideDuration={kabar?.jenis === 'error' ? null : 6000} onClose={(_, alasan) => { if (alasan !== 'clickaway') setKabar(null); }} anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}>
      {kabar ? <Alert severity={kabar.jenis} variant="filled" onClose={() => setKabar(null)} sx={{ width: '100%' }}>{kabar.teks}</Alert> : undefined}
    </Snackbar>
  </Box>;
}
