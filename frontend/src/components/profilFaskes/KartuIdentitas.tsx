import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Avatar, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Stack, TextField, Typography } from '@mui/material';
import { apiClient } from '../../lib/apiClient';
import { penjagaAkun } from '../../store/authStore';
import { GalatLogo, JENIS_LOGO, kecilkanLogo, PESAN_LOGO } from '../../lib/logoFaskes';
import { galatApi, type ProfilFaskes } from '../../lib/profilFaskes';
import { inisial } from '../../lib/profilFaskesLogika';
import { Gembok, Kartu } from './Bagian';
import { KUNCI_LOGO, KUNCI_PROFIL, type Kabar } from './bersama';

const URL_LOGO = '/api/v1/profil-rs/logo';

function pesanGalatLogo(error: unknown): string {
  if (error instanceof GalatLogo) return error.message;
  const { status, pesan } = galatApi(error, 'Logo belum bisa disimpan. Periksa koneksi, lalu coba lagi.');
  // Batas ukuran bisa ditolak sebelum sampai ke API, tanpa teks dari server.
  return status === 413 ? PESAN_LOGO.besar : status === 415 ? PESAN_LOGO.format : pesan;
}

function useUrlObjek(blob: Blob | undefined): string | undefined {
  const [url, setUrl] = useState<string>();
  useEffect(() => {
    if (!blob) return;
    const baru = URL.createObjectURL(blob);
    setUrl(baru);
    return () => URL.revokeObjectURL(baru);
  }, [blob]);
  return blob && url;
}

export function KartuIdentitas({ profil, onKabar }: { profil: ProfilFaskes; onKabar: (kabar: Kabar) => void }) {
  const queryClient = useQueryClient();
  const { faskes } = profil;
  const pemilih = useRef<HTMLInputElement>(null);
  const tombolGanti = useRef<HTMLButtonElement>(null);
  const [tanyaHapus, setTanyaHapus] = useState(false);
  const [galat, setGalat] = useState('');
  // <img src> tidak bisa mengirim token Bearer, jadi logo diambil sebagai Blob.
  const logo = useQuery<Blob, Error>({
    queryKey: KUNCI_LOGO,
    queryFn: async ({ signal }) => (await apiClient.get<Blob>(URL_LOGO, { signal, timeout: 20000, responseType: 'blob' })).data,
    enabled: profil.logo_ada, staleTime: 5 * 60 * 1000, retry: 1,
  });
  const url = useUrlObjek(profil.logo_ada ? logo.data : undefined);

  const unggah = useMutation({
    mutationFn: async (berkas: File) => {
      const akunTetap = penjagaAkun();
      const blob = await kecilkanLogo(berkas);
      if (!akunTetap()) return; // tanpa ini logo tersimpan ke faskes akun baru
      await apiClient.put(URL_LOGO, blob, { timeout: 30000, headers: { 'Content-Type': blob.type } });
      if (!akunTetap()) return;
      queryClient.setQueryData(KUNCI_LOGO, blob);
      await queryClient.invalidateQueries({ queryKey: KUNCI_PROFIL });
    },
    onMutate: () => setGalat(''),
    onSuccess: () => onKabar({ jenis: 'success', teks: 'Logo disimpan.' }),
    onError: error => setGalat(pesanGalatLogo(error)),
  });
  const hapus = useMutation({
    mutationFn: async () => {
      const akunTetap = penjagaAkun();
      await apiClient.delete(URL_LOGO, { timeout: 30000 });
      if (!akunTetap()) return; // cache kini milik akun lain
      await queryClient.invalidateQueries({ queryKey: KUNCI_PROFIL });
      queryClient.removeQueries({ queryKey: KUNCI_LOGO });
    },
    onMutate: () => setGalat(''),
    onSuccess: () => onKabar({ jenis: 'success', teks: 'Logo dihapus.' }),
    onError: error => setGalat(galatApi(error, 'Logo belum bisa dihapus. Coba lagi.').pesan),
    onSettled: () => setTanyaHapus(false),
  });
  const sibuk = unggah.isPending || hapus.isPending;
  const nama = faskes.nama_ppk || faskes.kode_ppk;

  return <Kartu judul="Identitas faskes">
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={3}>
      <Stack spacing={1} alignItems={{ xs: 'flex-start', sm: 'center' }} sx={{ flexShrink: 0 }}>
        <Avatar variant="rounded" src={url} alt={url ? `Logo ${nama}` : undefined} sx={{ width: { xs: 72, sm: 96 }, height: { xs: 72, sm: 96 }, bgcolor: 'var(--surface-subtle)', color: 'text.primary', fontSize: 28 }}><span aria-hidden="true">{inisial(nama)}</span></Avatar>
        <input ref={pemilih} type="file" hidden accept={JENIS_LOGO.join(',')} onChange={event => {
          const berkas = event.target.files?.[0];
          event.target.value = ''; // berkas yang sama bisa dipilih lagi setelah gagal
          if (berkas) unggah.mutate(berkas);
        }} />
        <Button ref={tombolGanti} variant="outlined" aria-disabled={sibuk} aria-busy={unggah.isPending} onClick={() => { if (!sibuk) pemilih.current?.click(); }} sx={{ minHeight: 44, opacity: sibuk ? 0.6 : 1 }}>{unggah.isPending ? 'Mengunggah…' : 'Ganti logo'}</Button>
        {profil.logo_ada && <Button color="error" disabled={sibuk} onClick={() => setTanyaHapus(true)} sx={{ minHeight: 44 }}>Hapus logo</Button>}
      </Stack>
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Stack spacing={2}>
          {galat && <Alert severity="error" onClose={() => setGalat('')}>{galat}</Alert>}
          {([['Nama faskes', faskes.nama_ppk], ['Kode PPK', faskes.kode_ppk], ['Kabupaten', faskes.kabupaten], ['Jenis faskes', faskes.jenis]] as const).map(([label, isi]) =>
            <TextField key={label} label={label} value={isi || 'Belum tersedia'} fullWidth slotProps={{ htmlInput: { readOnly: true }, input: { endAdornment: <Gembok /> } }} />)}
          <Typography variant="caption" color="text.secondary">Diambil dari master BPJS dan tidak bisa diubah di sini. Bila ada yang salah, hubungi Super Admin.</Typography>
        </Stack>
      </Box>
    </Stack>

    <Dialog open={tanyaHapus} onClose={() => !hapus.isPending && setTanyaHapus(false)} aria-labelledby="hapus-logo-judul" maxWidth="xs" fullWidth
      slotProps={{ transition: { onExited: () => { if (!profil.logo_ada) tombolGanti.current?.focus(); } } }}>
      <DialogTitle id="hapus-logo-judul">Hapus logo?</DialogTitle>
      <DialogContent><Typography variant="body2">Logo faskes diganti inisial nama faskes. Anda bisa mengunggah logo baru kapan saja.</Typography></DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={() => setTanyaHapus(false)} disabled={hapus.isPending} sx={{ minHeight: 44 }}>Batal</Button>
        <Button variant="contained" color="error" disabled={hapus.isPending} aria-busy={hapus.isPending} onClick={() => hapus.mutate()} sx={{ minHeight: 44 }}>{hapus.isPending ? 'Menghapus…' : 'Hapus'}</Button>
      </DialogActions>
    </Dialog>
  </Kartu>;
}
