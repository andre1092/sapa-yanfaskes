import { useEffect, useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Alert, Button, Chip, Stack, TextField, Typography } from '@mui/material';
import { apiClient } from '../../lib/apiClient';
import type { ProfilFaskes, StatusPin } from '../../lib/profilFaskes';
import { emailSah, formatWib, labelKirimUlang, normalisasiEmail, sisaJedaKirim } from '../../lib/profilFaskesLogika';
import { Kartu } from './Bagian';
import { DialogPin } from './DialogPin';
import { KUNCI_PROFIL, tanpaIsi, type GalatKirim, type Kabar } from './bersama';

type Props = { profil: ProfilFaskes; pin: StatusPin; onStatusPin: () => void; onBuatPin: () => void; onKabar: (kabar: Kabar) => void };

const ID_KETERANGAN = 'email-faskes-keterangan';

function TombolKirimUlang({ dibuatPada, nonaktif, keterangan, onKirim }: { dibuatPada: string; nonaktif: boolean; keterangan?: string; onKirim: () => void }) {
  // Tenggat dihitung sekali dari jam perangkat, supaya jam yang meleset menahan tombol paling lama 60 detik.
  const [tenggat] = useState(() => Date.now() + sisaJedaKirim(dibuatPada, Date.now()) * 1000);
  const [sisa, setSisa] = useState(() => Math.ceil((tenggat - Date.now()) / 1000));
  const menunggu = sisa > 0;
  useEffect(() => {
    if (!menunggu) return;
    const jam = setInterval(() => setSisa(Math.ceil((tenggat - Date.now()) / 1000)), 1000);
    return () => clearInterval(jam);
  }, [menunggu, tenggat]);
  return <Button variant="outlined" disabled={nonaktif || menunggu} aria-describedby={keterangan} onClick={onKirim} sx={{ minHeight: 44, fontVariantNumeric: 'tabular-nums' }}>{labelKirimUlang(sisa)}</Button>;
}

export function KartuEmail({ profil, pin, onStatusPin, onBuatPin, onKabar }: Props) {
  const queryClient = useQueryClient();
  const [dialogBuka, setDialogBuka] = useState(false);
  const [email, setEmail] = useState('');
  const [galatEmail, setGalatEmail] = useState('');
  const [galat, setGalat] = useState('');
  const refEmail = useRef<HTMLInputElement>(null);
  const refAlert = useRef<HTMLDivElement>(null);
  const tombolGanti = useRef<HTMLButtonElement>(null);
  const baruDikirim = useRef(false);
  const permintaan = profil.permintaan_email;
  const ada = Boolean(profil.email_faskes);
  const lewat = Boolean(permintaan?.kedaluwarsa_lewat);
  // Server juga menolak petugas menimpa atau membatalkan permintaan Super Admin yang masih berlaku.
  const ditahan = Boolean(permintaan?.oleh_super_admin) && !lewat;

  const segarkan = () => queryClient.invalidateQueries({ queryKey: KUNCI_PROFIL });
  const terkirim = (alamat: string) => onKabar({ jenis: 'success', teks: `Tautan konfirmasi dikirim ke ${alamat}.` });

  const minta = async (nilaiPin: string) => {
    try {
      const { data } = await tanpaIsi(apiClient.post<{ email_baru: string }>('/api/v1/profil-rs/email', { email: normalisasiEmail(email), pin: nilaiPin }, { timeout: 30000 }), 'Email konfirmasi belum bisa dikirim. Coba lagi nanti atau hubungi Super Admin.');
      baruDikirim.current = true;
      terkirim(data.email_baru);
    } finally {
      // Gagal kirim juga mencabut permintaan lama di server, jadi profil selalu dimuat ulang.
      await segarkan();
    }
  };
  const kirimUlang = useMutation<string, GalatKirim, void>({
    mutationFn: async () => (await tanpaIsi(apiClient.post<{ email_baru: string }>('/api/v1/profil-rs/email/kirim-ulang', undefined, { timeout: 30000 }), 'Email konfirmasi belum bisa dikirim. Coba lagi nanti atau hubungi Super Admin.')).data.email_baru,
    onMutate: () => setGalat(''),
    onSuccess: async alamat => { terkirim(alamat); await segarkan(); refAlert.current?.focus(); },
    onError: g => { setGalat(g.message); void segarkan(); },
  });
  const batalkan = useMutation<unknown, GalatKirim, void>({
    mutationFn: () => tanpaIsi(apiClient.delete('/api/v1/profil-rs/email/permintaan', { timeout: 30000 }), 'Penggantian email belum bisa dibatalkan. Coba lagi.'),
    onMutate: () => setGalat(''),
    onSuccess: async () => { onKabar({ jenis: 'success', teks: 'Penggantian email dibatalkan.' }); await segarkan(); tombolGanti.current?.focus(); },
    onError: g => { setGalat(g.message); void segarkan(); },
  });
  const sibuk = kirimUlang.isPending || batalkan.isPending;

  const tolakEmail = (pesan: string) => { setGalatEmail(pesan); refEmail.current?.focus(); };
  const periksa = () => {
    if (!emailSah(email)) { tolakEmail('Format email belum benar.'); return false; }
    if (normalisasiEmail(email) === profil.email_faskes) { tolakEmail('Ini sudah email faskes Anda.'); return false; }
    return true;
  };

  const keterangan = ditahan
    ? 'Penggantian ini dimulai Super Admin. Selama tautannya berlaku, hanya Super Admin yang dapat mengganti, mengirim ulang, atau membatalkannya.'
    : permintaan?.oleh_super_admin ? 'Penggantian ini dimulai Super Admin, jadi hanya Super Admin yang dapat mengirim ulang tautannya.'
    : !pin.siap ? 'Email faskes belum bisa diubah karena fitur PIN belum aktif.' : '';
  const idKeterangan = keterangan ? ID_KETERANGAN : undefined;
  const labelGanti = ada ? 'Ganti email' : 'Tambah email faskes';

  return <Kartu judul="Email faskes">
    <Stack spacing={2} alignItems="flex-start">
      {ada ? <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap" alignItems="center"><Typography sx={{ overflowWrap: 'anywhere' }}>{profil.email_faskes}</Typography><Chip size="small" color="success" variant="outlined" label="Terverifikasi" /></Stack>
        : <Typography>Belum ada email faskes.</Typography>}
      <Typography variant="body2" color="text.secondary">Email faskes dipakai Super Admin untuk mengirim tautan setel sandi bila akun petugas perlu dipulihkan.</Typography>
      {permintaan && <Alert ref={refAlert} tabIndex={-1} role="status" severity={lewat ? 'warning' : 'info'} sx={{ width: '100%', '& .MuiAlert-message': { overflowWrap: 'anywhere', minWidth: 0 } }}>
        {lewat ? `Tautan ke ${permintaan.email_baru} kedaluwarsa pada ${formatWib(permintaan.kedaluwarsa)} WIB. Email faskes belum berubah.`
          : `Menunggu konfirmasi: tautan dikirim ke ${permintaan.email_baru} pada ${formatWib(permintaan.dibuat_pada)} WIB. Berlaku sampai ${formatWib(permintaan.kedaluwarsa)} WIB.`}
      </Alert>}
      {keterangan && <Typography id={ID_KETERANGAN} variant="body2">{keterangan}</Typography>}
      {galat && <Alert severity="error" onClose={() => setGalat('')} sx={{ width: '100%' }}>{galat}</Alert>}
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} useFlexGap flexWrap="wrap" sx={{ width: '100%' }}>
        {permintaan && <TombolKirimUlang key={permintaan.dibuat_pada} dibuatPada={permintaan.dibuat_pada} nonaktif={sibuk || permintaan.oleh_super_admin} keterangan={idKeterangan} onKirim={() => kirimUlang.mutate()} />}
        {permintaan && <Button disabled={sibuk || ditahan} aria-describedby={idKeterangan} onClick={() => batalkan.mutate()} sx={{ minHeight: 44 }}>Batalkan penggantian</Button>}
        <Button ref={tombolGanti} variant="outlined" disabled={ditahan || !pin.siap} aria-describedby={idKeterangan} onClick={() => { setEmail(''); setGalatEmail(''); setGalat(''); setDialogBuka(true); }} sx={{ minHeight: 44 }}>{labelGanti}</Button>
      </Stack>
    </Stack>

    <DialogPin buka={dialogBuka} judul={ada ? 'Ganti email faskes' : 'Tambah email faskes'} untuk="email faskes" tombol="Kirim tautan" tombolProses="Mengirim…"
      teks={ada ? 'Kami mengirim tautan konfirmasi ke email baru. Email lama tetap berlaku sampai email baru dikonfirmasi, dan email lama menerima pemberitahuan.' : 'Kami mengirim tautan konfirmasi ke email ini. Email faskes berlaku setelah dikonfirmasi lewat tautan itu.'}
      pin={pin} kirim={minta} periksa={periksa} onStatusPin={onStatusPin} onBuatPin={onBuatPin} onTutup={() => setDialogBuka(false)}
      onGalatLain={g => { if (g.status !== 400) return false; tolakEmail(g.message); return true; }}
      onSetelahTutup={() => { if (baruDikirim.current) { baruDikirim.current = false; refAlert.current?.focus(); } }}>
      <TextField label={ada ? 'Email baru' : 'Email faskes'} type="email" required fullWidth autoFocus autoComplete="off" value={email} inputRef={refEmail}
        onChange={event => { setEmail(event.target.value); setGalatEmail(''); }} error={Boolean(galatEmail)} helperText={galatEmail || undefined} slotProps={{ htmlInput: { maxLength: 254 } }} />
    </DialogPin>
  </Kartu>;
}
