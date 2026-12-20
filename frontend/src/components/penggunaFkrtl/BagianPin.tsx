import { useEffect, useRef, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import {
  Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, IconButton, LinearProgress, Stack, Typography,
  useMediaQuery, useTheme,
} from '@mui/material';
import { IconEye } from '@tabler/icons-react';
import { apiClient } from '../../lib/apiClient';
import { galatApi, PESAN_MASUK_ULANG, type StatusPin } from '../../lib/profilFaskes';
import { statusPinTeks } from '../../lib/penggunaFkrtl';
import { useSession } from '../../auth/useSession';
import type { Kabar } from './jenis';

const DETIK_TAMPIL = 30;
// Lebih lama dari transisi tutup dialog: sebelum itu drawer masih aria-hidden dan dialog masih memegang fokus.
const TUNGGU_DIALOG_MS = 300;
const MONO = 'ui-monospace, SFMono-Regular, Menlo, monospace';
const TEKS_HASIL = {
  dibatalkan: 'Masuk ulang dibatalkan. PIN tidak dibuka.',
  diblokir: 'Popup masuk diblokir browser. Membuka halaman masuk Auth0…',
  gagal: 'Masuk ulang belum berhasil. Coba lagi.',
} as const;

type Props = {
  kode: string; nama: string; pin: StatusPin;
  /** Kembali dari login Auth0 (popup diblokir): tawarkan melihat PIN, tetapi tetap menunggu klik. */
  tawarkanLihat: boolean; onTawaranSelesai: () => void;
  onKabar: (kabar: Kabar) => void; onBerubah: () => void;
};

export function BagianPin({ kode, nama, pin, tawarkanLihat, onTawaranSelesai, onKabar, onBerubah }: Props) {
  const sesi = useSession();
  const layarKecil = useMediaQuery(useTheme().breakpoints.down('sm'));
  // PIN hanya di state lokal komponen ini: tidak di cache kueri, store global, atau hasil mutasi.
  const [pinTampil, setPinTampil] = useState<string | null>(null);
  const [umumkan, setUmumkan] = useState(false);
  const [sisa, setSisa] = useState(DETIK_TAMPIL);
  const [dialog, setDialog] = useState<'masuk-ulang' | 'lihat' | 'reset' | null>(tawarkanLihat && pin.siap && pin.pin_ada ? 'lihat' : null);
  const [pesanDialog, setPesanDialog] = useState('');
  const [menungguMasuk, setMenungguMasuk] = useState(false);
  const [galat, setGalat] = useState('');
  const bagian = useRef<HTMLElement>(null);
  const terpasang = useRef(false);
  const baruDireset = useRef(false);
  const tombolMata = useRef<HTMLButtonElement>(null);
  const tombolSembunyi = useRef<HTMLButtonElement>(null);
  const judul = useRef<HTMLHeadingElement>(null);
  const url = `/api/v1/pengguna-fkrtl/rs/${encodeURIComponent(kode)}/pin`;

  const lihat = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<{ pin: string }>(`${url}/lihat`, undefined, { timeout: 30000 });
      setSisa(DETIK_TAMPIL);
      setPinTampil(data.pin);
    },
  });
  const aturUlang = useMutation({
    mutationFn: async () => apiClient.post(`${url}/atur-ulang`, undefined, { timeout: 30000 }),
    onSuccess: () => {
      setPinTampil(null);
      setDialog(null);
      onKabar({ jenis: 'success', teks: `PIN ${nama} di-reset.` });
      baruDireset.current = true;
      onBerubah();
    },
    onError: error => { setDialog(null); onKabar({ jenis: 'error', teks: galatApi(error, 'PIN belum dapat di-reset. Coba lagi.').pesan }); },
  });

  const sembunyikan = (fokusKeMata = true) => {
    setPinTampil(null);
    if (fokusKeMata) requestAnimationFrame(() => tombolMata.current?.focus());
  };

  const bukaPin = (setelahMasukUlang: boolean) => {
    setGalat('');
    lihat.mutate(undefined, {
      onSuccess: () => { setDialog(null); setPesanDialog(''); },
      onError: error => {
        const { status, pesan } = galatApi(error, 'PIN belum dapat dibuka. Coba lagi.');
        if (status === 403 && pesan === PESAN_MASUK_ULANG) {
          // Sesudah masuk ulang tidak diulang otomatis, supaya tidak terjadi putaran login.
          setPesanDialog(setelahMasukUlang ? 'Masuk ulang belum dikenali. Coba sekali lagi.' : '');
          setDialog('masuk-ulang');
          return;
        }
        setDialog(null);
        // Dari dialog masuk ulang, galat menunggu dialognya selesai menutup supaya diumumkan.
        setTimeout(() => setGalat(status === 403 ? `Akses ditolak. ${pesan}` : pesan), setelahMasukUlang ? TUNGGU_DIALOG_MS : 0);
        if (status === 404) onBerubah();
      },
      onSettled: () => lihat.reset(),
    });
  };

  const masukUlang = async () => {
    if (!sesi.masukUlang) { setPesanDialog('Masuk ulang belum tersedia di sistem akun ini.'); return; }
    setPesanDialog('');
    setMenungguMasuk(true);
    const hasil = await sesi.masukUlang(`/pengguna-fkrtl?tampilan=faskes&faskes=${encodeURIComponent(kode)}&lihat-pin=1`);
    setMenungguMasuk(false);
    if (hasil === 'akun_lain') {
      setDialog(null);
      onKabar({ jenis: 'error', teks: 'Anda masuk dengan akun lain, jadi PIN tidak dibuka. SAPA kini memakai akun tersebut.' });
      return;
    }
    // Layar sudah ditinggalkan: melihat PIN hanya akan memakai kuota dan memberi tahu faskes tanpa PIN tampil.
    if (!terpasang.current) return;
    if (hasil === 'berhasil') bukaPin(true);
    else setPesanDialog(TEKS_HASIL[hasil]);
  };

  useEffect(() => {
    terpasang.current = true;
    return () => { terpasang.current = false; };
  }, []);

  useEffect(() => {
    if (tawarkanLihat) onTawaranSelesai();
  }, [tawarkanLihat, onTawaranSelesai]);

  useEffect(() => {
    if (!pinTampil) return;
    const batas = Date.now() + DETIK_TAMPIL * 1000;
    const jam = setInterval(() => {
      const s = Math.ceil((batas - Date.now()) / 1000);
      // Fokus hanya dipindah bila masih di bagian ini; Super Admin bisa sedang mengetik di tempat lain.
      if (s <= 0) sembunyikan(bagian.current?.contains(document.activeElement) ?? false); else setSisa(s);
    }, 250);
    const saatTersembunyi = () => { if (document.visibilityState === 'hidden') sembunyikan(false); };
    saatTersembunyi(); // tab bisa sudah tersembunyi saat jawaban server datang
    document.addEventListener('visibilitychange', saatTersembunyi);
    const siap = setTimeout(() => { setUmumkan(true); tombolSembunyi.current?.focus(); }, TUNGGU_DIALOG_MS);
    return () => { clearInterval(jam); clearTimeout(siap); setUmumkan(false); document.removeEventListener('visibilitychange', saatTersembunyi); };
  }, [pinTampil]);

  const nonaktif = !pin.siap;
  // Permintaan yang sudah terkirim pasti tercatat dan PIN-nya pasti tampil, jadi Batal tidak ditawarkan lagi.
  const sibuk = menungguMasuk || lihat.isPending;
  const judulDialog = dialog === 'lihat' ? `Lihat PIN ${nama}` : 'Masuk ulang untuk melihat PIN';

  return <Box ref={bagian} component="section" aria-labelledby="detail-pin-judul"
    onKeyDown={event => { if (event.key === 'Escape' && pinTampil) { event.stopPropagation(); sembunyikan(); } }}>
    <Typography ref={judul} tabIndex={-1} id="detail-pin-judul" variant="h4" component="h3" sx={{ mb: 1 }}>PIN profil</Typography>
    <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{statusPinTeks(pin)}</Typography>
    {/* Selalu terpasang: wilayah status yang muncul bersama isinya sering tidak diumumkan. */}
    <span role="status" className="sr-only">{umumkan ? `Disembunyikan dalam ${DETIK_TAMPIL} detik` : ''}</span>
    {pinTampil ? <Box>
      <Typography id="pin-tampil" component="p" sx={{ fontFamily: MONO, fontSize: 24, letterSpacing: '0.2em', fontVariantNumeric: 'tabular-nums' }}>{pinTampil}</Typography>
      <LinearProgress variant="determinate" value={(sisa / DETIK_TAMPIL) * 100} aria-hidden="true" sx={{ my: 1, height: 4, borderRadius: 2 }} />
      <Typography variant="caption" color="text.secondary" aria-hidden="true">Disembunyikan dalam {sisa} detik</Typography>
      <Box sx={{ mt: 1 }}><Button ref={tombolSembunyi} aria-describedby="pin-tampil" variant="outlined" onClick={() => sembunyikan()} sx={{ minHeight: 44 }}>Sembunyikan sekarang</Button></Box>
    </Box> : pin.pin_ada && <Stack direction="row" alignItems="center" spacing={1}>
      <Typography component="span" aria-hidden="true" sx={{ fontFamily: MONO, letterSpacing: '0.2em' }}>••••••</Typography>
      <IconButton ref={tombolMata} aria-label={`Lihat PIN ${nama}`} disabled={nonaktif} aria-busy={lihat.isPending} onClick={() => { if (!lihat.isPending) bukaPin(false); }} sx={{ width: 44, height: 44, opacity: lihat.isPending ? 0.6 : 1 }}><IconEye size={20} /></IconButton>
    </Stack>}
    {galat && <Alert severity="error" sx={{ mt: 1 }} onClose={() => setGalat('')}>{galat}</Alert>}
    {pin.pin_ada && <Button color="error" disabled={nonaktif || aturUlang.isPending} onClick={() => setDialog('reset')} sx={{ mt: 1, minHeight: 44 }}>Reset PIN</Button>}

    <Dialog open={dialog === 'masuk-ulang' || dialog === 'lihat'} onClose={() => !sibuk && setDialog(null)} aria-labelledby="masuk-ulang-judul" maxWidth="xs" fullWidth fullScreen={layarKecil}>
      <DialogTitle id="masuk-ulang-judul">{judulDialog}</DialogTitle>
      <DialogContent>
        <DialogContentText>{dialog === 'lihat'
          ? `Masuk ulang selesai. PIN tampil ${DETIK_TAMPIL} detik, dicatat di log audit, dan diberitahukan ke faskes.`
          : 'Demi keamanan, masuk ulang lewat Auth0. Melihat PIN dicatat di log audit dan diberitahukan ke faskes.'}</DialogContentText>
        <Box role="status">
          {menungguMasuk && <Typography variant="body2" sx={{ mt: 2 }}>Selesaikan login di jendela yang terbuka. Tutup jendela itu untuk membatalkan.</Typography>}
          {pesanDialog && <Alert severity="warning" role="presentation" sx={{ mt: 2 }}>{pesanDialog}</Alert>}
        </Box>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={() => setDialog(null)} disabled={sibuk} sx={{ minHeight: 44 }}>Batal</Button>
        {dialog === 'lihat'
          ? <Button variant="contained" autoFocus aria-busy={sibuk} onClick={() => { if (!sibuk) bukaPin(true); }} sx={{ minHeight: 44, opacity: sibuk ? 0.6 : 1 }}>Lihat PIN</Button>
          : <Button variant="contained" autoFocus aria-busy={sibuk} onClick={() => { if (!sibuk) void masukUlang(); }} sx={{ minHeight: 44, opacity: sibuk ? 0.6 : 1 }}>{menungguMasuk ? 'Menunggu masuk ulang…' : 'Masuk ulang'}</Button>}
      </DialogActions>
    </Dialog>

    <Dialog open={dialog === 'reset'} onClose={() => !aturUlang.isPending && setDialog(null)} aria-labelledby="reset-pin-judul" maxWidth="xs" fullWidth fullScreen={layarKecil}
      slotProps={{ transition: { onExited: () => {
        // Tombol mata dan reset hilang setelah data dimuat ulang, jadi fokus dipindah ke judul.
        if (baruDireset.current) { baruDireset.current = false; judul.current?.focus(); }
      } } }}>
      <DialogTitle id="reset-pin-judul">Reset PIN {nama}?</DialogTitle>
      <DialogContent><DialogContentText>PIN lama dihapus. Faskes harus membuat PIN baru sebelum mengubah email faskes dan data PIC. Tindakan ini dicatat di log dan diberitahukan ke faskes.</DialogContentText></DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={() => setDialog(null)} disabled={aturUlang.isPending} sx={{ minHeight: 44 }}>Batal</Button>
        <Button variant="contained" color="error" disabled={aturUlang.isPending} onClick={() => aturUlang.mutate()} sx={{ minHeight: 44 }}>{aturUlang.isPending ? 'Me-reset…' : 'Reset PIN'}</Button>
      </DialogActions>
    </Dialog>
  </Box>;
}
