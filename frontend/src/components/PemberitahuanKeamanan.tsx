import { useRef, useState, type MouseEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Alert, Box, Button, Snackbar, Stack, Typography } from '@mui/material';
import { apiClient } from '../lib/apiClient';
import { galatApi, type Pemberitahuan } from '../lib/profilFaskes';
import { belumDibaca, ringkasBanner, saranPemberitahuan, teksPemberitahuan } from '../lib/pemberitahuan';

// Kunci cache sama dengan kueri di InsightTracerDashboard (titik menu dan kartu beranda memakai data yang sama).
const KUNCI_PEMBERITAHUAN = ['pemberitahuan'];

// Di ponsel tombol turun ke bawah teks; sebaris, teksnya hanya kebagian sekitar 90 px.
const TATA_PONSEL = {
  flexWrap: { xs: 'wrap', sm: 'nowrap' },
  '& .MuiAlert-message': { flex: 1, minWidth: 0 },
  '& .MuiAlert-action': { width: { xs: '100%', sm: 'auto' }, justifyContent: { xs: 'flex-end', sm: 'flex-start' }, ml: { xs: 0, sm: 'auto' }, mr: { xs: 0, sm: -1 }, pl: { xs: 0, sm: 2 } },
} as const;

export type TautanInternal = { href: string; onClick: (event: MouseEvent<HTMLElement>) => void };

/** Banner di puncak setiap halaman Petugas RS; tanpa tautanProfil (sudah di Profil faskes) sisa pemberitahuan ditulis sebagai teks. */
export function PemberitahuanKeamanan({ daftar, tautanProfil }: { daftar: Pemberitahuan[] | undefined; tautanProfil?: TautanInternal }) {
  const queryClient = useQueryClient();
  const [galat, setGalat] = useState<string | null>(null);
  const wilayah = useRef<HTMLDivElement>(null);
  const segarkan = () => {
    // Tombol yang baru ditekan akan hilang; fokus dipindah dulu supaya tidak jatuh ke awal dokumen.
    wilayah.current?.focus();
    void queryClient.invalidateQueries({ queryKey: KUNCI_PEMBERITAHUAN });
  };
  const tandai = useMutation({
    mutationFn: async (id: number) => { await apiClient.post(`/api/v1/profil-rs/notifikasi/${id}/dibaca`); },
    onSuccess: segarkan,
    onError: e => {
      const { status } = galatApi(e, '');
      // 404: sudah ditandai petugas lain di faskes yang sama; cukup segarkan daftar.
      if (status === 404) segarkan();
      else setGalat('Pemberitahuan belum bisa ditandai sudah dibaca. Coba lagi.');
    },
  });
  const { tampil, lainnya } = ringkasBanner(belumDibaca(daftar));
  return <>
    {/* Satu wilayah status: isi yang sudah ada saat halaman dibuka tidak diumumkan ulang tiap pindah menu. */}
    <Box ref={wilayah} role="status" tabIndex={-1} sx={{ mb: tampil.length ? 2.5 : 0, outline: 'none' }}>
      {tampil.length > 0 && <Stack spacing={1.5}>
        {tampil.map(p => <Alert key={p.id} role="presentation" severity="warning" sx={TATA_PONSEL} action={<Button color="inherit" disabled={tandai.isPending && tandai.variables === p.id} onClick={() => tandai.mutate(p.id)} sx={{ minHeight: 44, whiteSpace: 'nowrap' }}>Tandai sudah dibaca</Button>}>
          <Typography variant="body2">{teksPemberitahuan(p)}</Typography>
          <Typography variant="body2">{saranPemberitahuan(p.jenis)}</Typography>
        </Alert>)}
        {lainnya > 0 && (tautanProfil ? <Box><Button {...tautanProfil} sx={{ minHeight: 44 }}>dan {lainnya} lainnya</Button></Box> : <Typography variant="body2" color="text.secondary">dan {lainnya} lainnya</Typography>)}
      </Stack>}
    </Box>
    <Snackbar open={Boolean(galat)} autoHideDuration={null} onClose={(_, alasan) => { if (alasan !== 'clickaway') setGalat(null); }} anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}>
      {galat ? <Alert severity="error" variant="filled" onClose={() => setGalat(null)} sx={{ width: '100%' }}>{galat}</Alert> : undefined}
    </Snackbar>
  </>;
}
