import { useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, Stack, Typography } from '@mui/material';
import { kirimPost } from '../auth/bff';
import { bacaJawabanKonfirmasi, tokenDariHash, type KeadaanKonfirmasiEmail } from '../lib/halamanAwal';
import { Kartu, Menunggu } from './LoginPage';
import { ALERT_GALAT, TOMBOL, WARNA } from './gayaMasuk';

// Halaman /konfirmasi-email, dibuka tanpa sesi: apiClient tidak dipakai karena selalu meminta token sesi.

const JUDUL = { color: WARNA.judul, textAlign: 'center', outline: 'none' } as const;
// Kartu masuk selalu putih, jadi warna Alert tidak boleh mengikuti tema gelap.
const ALERT_BERHASIL = { bgcolor: WARNA.hijauLatar, color: WARNA.hijauTua, '& .MuiAlert-icon': { color: WARNA.hijauTua } } as const;
const RUTE_PROFIL = '/profil-faskes';

const TEKS: Record<Exclude<KeadaanKonfirmasiEmail, 'berhasil'> | 'tanpa_token', string> = {
  tidak_dikenal: 'Tautan ini tidak dikenal. Pastikan tautan dibuka utuh dari email konfirmasi.',
  dipakai: 'Tautan ini sudah dipakai.',
  dicabut: 'Penggantian ini sudah dibatalkan atau diganti tautan baru.',
  kedaluwarsa: 'Tautan sudah kedaluwarsa. Minta tautan baru dari halaman profil faskes.',
  galat: 'Email belum bisa diganti. Coba lagi beberapa saat lagi.',
  tanpa_token: 'Tautan tidak terbaca. Bila tadi sudah muncul pesan berhasil, email faskes sudah diganti; bila belum, buka lagi tautan dari email konfirmasi.',
};

type Hasil = { keadaan: KeadaanKonfirmasiEmail | 'tanpa_token'; emailBaru: string };

export function KonfirmasiEmail() {
  // Dibaca saat render pertama; hash dihapus di efek supaya token tidak tertinggal di riwayat browser.
  const [token] = useState(() => tokenDariHash(window.location.hash));
  const [hasil, setHasil] = useState<Hasil | null>(token ? null : { keadaan: 'tanpa_token', emailBaru: '' });
  const [mengirim, setMengirim] = useState(false);
  const judul = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (window.location.hash) window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search);
    // Tautan lain yang dibuka di tab yang sama hanya mengganti hash, tanpa memuat ulang halaman.
    const muatUlang = () => window.location.reload();
    window.addEventListener('hashchange', muatUlang);
    return () => window.removeEventListener('hashchange', muatUlang);
  }, []);
  // Hanya lewat klik: pemindai tautan email yang membuka halaman ini tidak boleh ikut mengonfirmasi.
  const konfirmasi = async () => {
    if (!token) return;
    setHasil(null);
    setMengirim(true);
    setHasil(bacaJawabanKonfirmasi(await kirimPost('/api/v1/profil-rs/email/konfirmasi', { token })));
    setMengirim(false);
  };
  useEffect(() => { if (hasil) judul.current?.focus(); }, [hasil]);

  if (mengirim) return <Kartu><Menunggu teks="Mengganti email faskes…" /></Kartu>;
  if (!hasil) return <Kartu>
    <Stack spacing={2.5} sx={{ width: '100%' }}>
      <Typography component="h1" variant="h2" sx={JUDUL}>Konfirmasi email faskes</Typography>
      <Typography sx={{ color: WARNA.teks, textAlign: 'center' }}>Tekan tombol di bawah untuk memakai alamat ini sebagai email faskes di SAPA. Bila Anda tidak memintanya, tutup halaman ini.</Typography>
      <Button fullWidth size="large" variant="contained" onClick={() => void konfirmasi()} sx={TOMBOL}>Konfirmasi email</Button>
    </Stack>
  </Kartu>;
  const { keadaan } = hasil;
  return <Kartu>
    <Stack spacing={2.5} sx={{ width: '100%' }}>
      <Typography ref={judul} tabIndex={-1} aria-describedby="hasil-konfirmasi" component="h1" variant="h2" sx={JUDUL}>{keadaan === 'berhasil' ? 'Email faskes diganti' : 'Konfirmasi email faskes'}</Typography>
      {keadaan === 'berhasil'
        ? <Box id="hasil-konfirmasi" role="status"><Alert role="presentation" severity="success" sx={ALERT_BERHASIL}>Email faskes sudah diganti ke <Box component="strong" sx={{ overflowWrap: 'anywhere' }}>{hasil.emailBaru}</Box>.</Alert></Box>
        : keadaan === 'galat'
          ? <Box id="hasil-konfirmasi" role="alert"><Alert role="presentation" severity="error" sx={ALERT_GALAT}>{TEKS.galat}</Alert></Box>
          : <Typography id="hasil-konfirmasi" role="status" sx={{ color: WARNA.teks, textAlign: 'center' }}>{TEKS[keadaan]}</Typography>}
      {keadaan === 'galat'
        ? <Button fullWidth size="large" variant="contained" onClick={() => void konfirmasi()} sx={TOMBOL}>Coba lagi</Button>
        : <Button fullWidth size="large" variant="contained" href={RUTE_PROFIL} sx={TOMBOL}>Ke profil faskes</Button>}
    </Stack>
  </Kartu>;
}
