import { useRef, useState, type FormEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, TextField, Typography, useMediaQuery, useTheme } from '@mui/material';
import { apiClient } from '../lib/apiClient';
import { periksaNamaTampilan } from '../lib/namaTampilan';

type Props = {
  open: boolean;
  /** Kunci query profil-admin akun ini; diisi hasil simpan supaya nama di chip langsung berganti. */
  kunci: unknown[];
  namaTersimpan: string | null;
  namaAkun: string; email: string; peran: string;
  onClose: () => void;
  onExited: (tersimpan: boolean) => void;
};

// Profil saya (Super Admin): hanya nama tampilan, yang dilihat faskes sebagai "Super Admin {nama}".
export function DialogProfilSaya({ open, kunci, namaTersimpan, namaAkun, email, peran, onClose, onExited }: Props) {
  const queryClient = useQueryClient();
  const layarKecil = useMediaQuery(useTheme().breakpoints.down('sm'));
  const [nama, setNama] = useState(namaTersimpan ?? namaAkun);
  const [galat, setGalat] = useState<string | null>(null);
  const tersimpan = useRef(false);
  const isian = useRef<HTMLInputElement>(null);
  const tolak = (pesan: string) => { setGalat(pesan); isian.current?.focus(); };
  const simpan = useMutation({
    mutationFn: async (baru: string) => (await apiClient.put<{ nama: string }>('/api/v1/profil-admin', { nama: baru }, { timeout: 20000 })).data,
    onSuccess: data => { queryClient.setQueryData(kunci, data); tersimpan.current = true; onClose(); },
    onError: error => {
      const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
      tolak(typeof detail === 'string' ? detail : 'Profil belum bisa disimpan. Coba lagi.');
    },
  });
  const kirim = (event: FormEvent) => {
    event.preventDefault();
    if (simpan.isPending) return;
    const baru = nama.split(/\s+/).filter(Boolean).join(' ');
    const salah = periksaNamaTampilan(baru);
    if (salah) return tolak(salah);
    setGalat(null);
    simpan.mutate(baru);
  };
  // Selama menyimpan dialog tidak bisa ditutup, supaya hasil dan galatnya tetap terlihat.
  const tutup = () => { if (!simpan.isPending) onClose(); };
  const mulai = () => { setNama(namaTersimpan ?? namaAkun); setGalat(null); tersimpan.current = false; };
  return <Dialog open={open} onClose={tutup} fullScreen={layarKecil} fullWidth maxWidth="xs" disableRestoreFocus aria-labelledby="judul-profil-saya"
    slotProps={{ paper: { component: 'form', onSubmit: kirim }, transition: { onEnter: mulai, onExited: () => onExited(tersimpan.current) } }}>
    <DialogTitle id="judul-profil-saya">Profil saya</DialogTitle>
    <DialogContent>
      <TextField label="Nama tampilan" value={nama} onChange={event => setNama(event.target.value)} inputRef={isian} autoFocus fullWidth margin="dense"
        error={Boolean(galat)} slotProps={{ htmlInput: { maxLength: 80 } }}
        helperText={galat ? <span role="alert">{galat}</span> : `Tampil di menu akun dan di pemberitahuan ke faskes sebagai "Super Admin ${nama.trim() || '…'}".${namaTersimpan ? '' : ' Saat ini memakai nama dari akun login.'}`} />
      <Box component="dl" sx={{ display: 'grid', gridTemplateColumns: 'auto 1fr', columnGap: 2, rowGap: 0.5, mt: 2, mb: 1, '& dd': { m: 0, overflowWrap: 'anywhere' } }}>
        <Typography component="dt" color="text.secondary">Email</Typography><Typography component="dd">{email || '-'}</Typography>
        <Typography component="dt" color="text.secondary">Peran</Typography><Typography component="dd">{peran}</Typography>
      </Box>
      <Typography variant="body2" color="text.secondary">Email dan peran diatur lewat akun login.</Typography>
    </DialogContent>
    <DialogActions>
      <Button onClick={tutup} disabled={simpan.isPending}>Batal</Button>
      <Button type="submit" variant="contained" aria-busy={simpan.isPending}>{simpan.isPending ? 'Menyimpan…' : 'Simpan'}</Button>
    </DialogActions>
  </Dialog>;
}
