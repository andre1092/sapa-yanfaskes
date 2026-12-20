import { useEffect, useRef, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, Stack, TextField, Typography,
  useMediaQuery, useTheme,
} from '@mui/material';
import { apiClient } from '../../lib/apiClient';
import { galatApi, type PermintaanEmail } from '../../lib/profilFaskes';
import { emailSah, formatWib, jamWib, normalisasiEmail } from '../../lib/profilFaskesLogika';
import type { Kabar } from './jenis';

type Props = {
  kode: string; email: string | null; permintaan: PermintaanEmail | null;
  onKabar: (kabar: Kabar) => void; onBerubah: () => void;
};

export function BagianEmail({ kode, email, permintaan, onKabar, onBerubah }: Props) {
  const layarKecil = useMediaQuery(useTheme().breakpoints.down('sm'));
  const [terbuka, setTerbuka] = useState(false);
  const [isian, setIsian] = useState('');
  const [galatField, setGalatField] = useState('');
  const [galat, setGalat] = useState('');
  const refIsian = useRef<HTMLInputElement>(null);
  const tombolGanti = useRef<HTMLButtonElement>(null);
  const kotakMenunggu = useRef<HTMLDivElement>(null);
  const fokusMenunggu = useRef(false);
  const url = `/api/v1/pengguna-fkrtl/rs/${encodeURIComponent(kode)}/email`;

  const kirim = useMutation({
    mutationFn: async (baru: string) => (await apiClient.post<{ email_baru: string }>(url, { email: baru })).data,
    onSuccess: hasil => {
      fokusMenunggu.current = true;
      setTerbuka(false);
      onKabar({ jenis: 'success', teks: `Tautan konfirmasi dikirim ke ${hasil.email_baru}.` });
      onBerubah();
    },
    onError: error => {
      const { status, pesan } = galatApi(error, 'Tautan belum dapat dikirim. Coba lagi.');
      if (status === 400) { setGalatField(pesan); refIsian.current?.focus(); return; }
      setGalat(pesan);
      // Bila email gagal terkirim, server sudah mencabut permintaan lama.
      if (status === 503) onBerubah();
    },
  });
  const batalkan = useMutation({
    mutationFn: async () => apiClient.delete(`${url}/permintaan`),
    onSuccess: () => { onKabar({ jenis: 'success', teks: 'Penggantian email faskes dibatalkan.' }); tombolGanti.current?.focus(); onBerubah(); },
    onError: error => {
      const { status, pesan } = galatApi(error, 'Penggantian email belum dapat dibatalkan. Coba lagi.');
      onKabar({ jenis: 'error', teks: pesan });
      if (status === 404) onBerubah();
    },
  });

  useEffect(() => {
    if (!permintaan || !fokusMenunggu.current) return;
    fokusMenunggu.current = false;
    kotakMenunggu.current?.focus();
  }, [permintaan]);

  const buka = () => { setIsian(permintaan?.email_baru || ''); setGalatField(''); setGalat(''); setTerbuka(true); };
  const submit = () => {
    const baru = normalisasiEmail(isian);
    setGalat('');
    const salah = !baru || !emailSah(baru) ? 'Format email belum benar.' : baru === email ? 'Ini sudah email faskes saat ini.' : '';
    setGalatField(salah);
    if (salah) refIsian.current?.focus();
    else if (baru) kirim.mutate(baru);
  };
  const judul = email ? 'Ganti email faskes' : 'Tambah email faskes';

  return <Box component="section" aria-labelledby="detail-email-judul">
    <Typography id="detail-email-judul" variant="h4" component="h3" sx={{ mb: 1 }}>Email faskes</Typography>
    {email ? <Stack direction="row" spacing={1} alignItems="center" useFlexGap flexWrap="wrap">
      <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{email}</Typography>
      <Chip size="small" variant="outlined" color="success" label="Terverifikasi" />
    </Stack> : <Typography variant="body2" color="text.secondary">Belum ada email faskes.</Typography>}
    {permintaan && <Alert ref={kotakMenunggu} tabIndex={-1} role="status" severity={permintaan.kedaluwarsa_lewat ? 'warning' : 'info'} sx={{ mt: 1.5, overflowWrap: 'anywhere' }}>
      {permintaan.kedaluwarsa_lewat
        ? `Tautan konfirmasi ke ${permintaan.email_baru} kedaluwarsa pada ${formatWib(permintaan.kedaluwarsa)} WIB. Kirim tautan baru atau batalkan penggantian.`
        : `Menunggu konfirmasi ke ${permintaan.email_baru} sejak ${formatWib(permintaan.dibuat_pada)} WIB, diminta oleh ${permintaan.oleh || 'petugas faskes'}. Berlaku sampai ${jamWib(permintaan.kedaluwarsa)} WIB.`}
    </Alert>}
    <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap" sx={{ mt: 1.5 }}>
      <Button ref={tombolGanti} variant="outlined" onClick={buka}>{email ? 'Ganti email' : 'Tambah email faskes'}</Button>
      {permintaan && <Button disabled={batalkan.isPending} onClick={() => batalkan.mutate()}>{batalkan.isPending ? 'Membatalkan…' : 'Batalkan penggantian'}</Button>}
    </Stack>

    <Dialog open={terbuka} onClose={() => !kirim.isPending && setTerbuka(false)} aria-labelledby="ganti-email-judul" maxWidth="xs" fullWidth fullScreen={layarKecil}>
      <Box component="form" noValidate onSubmit={event => { event.preventDefault(); submit(); }}>
        <DialogTitle id="ganti-email-judul">{judul}</DialogTitle>
        <DialogContent>
          <DialogContentText sx={{ mb: 2 }}>Tautan konfirmasi dikirim ke email baru dan berlaku 30 menit. {email && 'Email lama tetap berlaku sampai email baru dikonfirmasi, dan email lama menerima pemberitahuan. '}Permintaan ini dicatat di log dan diberitahukan ke faskes.</DialogContentText>
          <TextField inputRef={refIsian} autoFocus fullWidth required type="email" label="Email baru" value={isian} autoComplete="off" error={Boolean(galatField)} helperText={galatField} onChange={event => { setIsian(event.target.value); setGalatField(''); }} slotProps={{ htmlInput: { maxLength: 254 } }} />
          {permintaan && !permintaan.kedaluwarsa_lewat && <Typography variant="body2" color="text.secondary" sx={{ mt: 1.5 }}>Tautan yang sudah dikirim tidak berlaku lagi setelah tautan baru dikirim.</Typography>}
          {galat && <Alert severity="error" sx={{ mt: 2 }}>{galat}</Alert>}
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button onClick={() => setTerbuka(false)} disabled={kirim.isPending}>Batal</Button>
          <Button type="submit" variant="contained" disabled={kirim.isPending} aria-busy={kirim.isPending}>{kirim.isPending ? 'Mengirim…' : 'Kirim tautan'}</Button>
        </DialogActions>
      </Box>
    </Dialog>
  </Box>;
}
