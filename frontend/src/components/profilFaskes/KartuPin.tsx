import { useRef, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Alert, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Stack, Typography, useMediaQuery, useTheme } from '@mui/material';
import { apiClient } from '../../lib/apiClient';
import type { Pemberitahuan, StatusPin } from '../../lib/profilFaskes';
import { cekPin, cekPinBaru, formatWib, jamWib, jenisGalatPin, keadaanPin, pesanKunci, tanggalWib } from '../../lib/profilFaskesLogika';
import { BidangPin, Kartu, LupaPin } from './Bagian';
import { tanpaIsi, type GalatKirim, type Kabar } from './bersama';

type Props = {
  pin: StatusPin; pemberitahuan: Pemberitahuan[] | undefined;
  dialogBuka: boolean; onBukaDialog: () => void; onTutupDialog: () => void;
  onStatusPin: () => void; onKabar: (kabar: Kabar) => void;
};

export function KartuPin({ pin, pemberitahuan, dialogBuka, onBukaDialog, onTutupDialog, onStatusPin, onKabar }: Props) {
  // Server mengirim pemberitahuan terbaru dulu, jadi yang pertama cocok adalah reset terakhir.
  const reset = pemberitahuan?.find(p => p.jenis === 'pin_diatur_ulang');
  const keadaan = keadaanPin(pin, Boolean(reset));
  const layarKecil = useMediaQuery(useTheme().breakpoints.down('sm'));
  const sibuk = useRef(false);

  return <Kartu judul="PIN profil">
    <Stack spacing={2} alignItems="flex-start">
      {keadaan === 'mati' && <Alert severity="info" role="note" sx={{ width: '100%' }}>Fitur PIN belum aktif. Email faskes, nomor HP PIC, dan email PIC belum bisa diubah untuk sementara.</Alert>}
      {keadaan === 'belum' && <Alert severity="warning" role="note" sx={{ width: '100%' }}>Buat PIN profil untuk melindungi perubahan email faskes, nomor HP PIC, dan email PIC.</Alert>}
      {keadaan === 'direset' && <Alert severity="warning" role="note" sx={{ width: '100%' }}>PIN profil di-reset oleh {reset?.oleh || 'Super Admin'} pada {formatWib(reset?.at)} WIB. Buat PIN baru sebelum mengubah data yang dilindungi.</Alert>}
      {keadaan === 'aktif' && <Typography variant="body2">PIN profil aktif sejak {tanggalWib(pin.aktif_sejak)}. Diminta saat mengubah email faskes, nomor HP PIC, dan email PIC.</Typography>}
      {(keadaan === 'terkunci' || keadaan === 'terkunci_tetap') && <>
        <Chip color={keadaan === 'terkunci' ? 'warning' : 'error'} label={keadaan === 'terkunci' ? `Terkunci sampai ${jamWib(pin.terkunci_sampai)} WIB` : 'Terkunci'} />
        <Typography variant="body2">{pesanKunci(pin, 'PIN terkunci.')}</Typography>
      </>}
      {['belum', 'direset', 'aktif'].includes(keadaan) && <Button variant={keadaan === 'aktif' ? 'outlined' : 'contained'} onClick={onBukaDialog} sx={{ minHeight: 44, width: { xs: '100%', sm: 'auto' } }}>{keadaan === 'aktif' ? 'Ganti PIN' : 'Buat PIN'}</Button>}
      {keadaan !== 'mati' && pin.pin_ada && <LupaPin />}
    </Stack>

    {/* Status PIN dimuat ulang setelah dialog tertutup, supaya isinya tidak berganti dari "Buat" ke "Ganti" saat memudar. */}
    <Dialog open={dialogBuka} onClose={() => { if (!sibuk.current) onTutupDialog(); }} aria-labelledby="atur-pin-judul" maxWidth="xs" fullWidth fullScreen={layarKecil} slotProps={{ transition: { onExited: onStatusPin } }}>
      <IsiAturPin pin={pin} onSibuk={s => { sibuk.current = s; }} onTutup={onTutupDialog} onStatusPin={onStatusPin} onKabar={onKabar} />
    </Dialog>
  </Kartu>;
}

type PropsIsi = Pick<Props, 'pin' | 'onStatusPin' | 'onKabar'> & { onSibuk: (sibuk: boolean) => void; onTutup: () => void };

function IsiAturPin({ pin, onSibuk, onTutup, onStatusPin, onKabar }: PropsIsi) {
  const [lama, setLama] = useState('');
  const [baru, setBaru] = useState('');
  const [ulang, setUlang] = useState('');
  const [galatField, setGalatField] = useState<{ lama?: string; baru?: string; ulang?: string }>({});
  const [galat, setGalat] = useState('');
  const refLama = useRef<HTMLInputElement>(null);
  const refBaru = useRef<HTMLInputElement>(null);
  const refUlang = useRef<HTMLInputElement>(null);
  const ganti = pin.pin_ada;
  const terkunci = pin.kunci_tetap || Boolean(pin.terkunci_sampai);

  // PIN lewat closure, bukan variabel mutasi, supaya tidak tersimpan di cache mutasi.
  const mutasi = useMutation<unknown, GalatKirim, void>({
    mutationFn: () => tanpaIsi(apiClient.put('/api/v1/profil-rs/pin', ganti ? { pin_baru: baru, pin_lama: lama } : { pin_baru: baru }, { timeout: 30000 }), 'PIN belum tersimpan. Coba lagi.'),
    gcTime: 0,
    onMutate: () => onSibuk(true),
    onSuccess: () => { onKabar({ jenis: 'success', teks: ganti ? 'PIN profil diganti.' : 'PIN profil dibuat.' }); onTutup(); },
    onError: g => {
      const jenis = jenisGalatPin(g.status, g.message);
      if (jenis === 'salah' && ganti) {
        setGalatField({ lama: g.message.replace('PIN lama', 'PIN saat ini') });
        refLama.current?.focus();
      } else if (jenis === 'salah') {
        setGalat('PIN sudah dibuat petugas lain. Isi PIN saat ini untuk menggantinya.');
        onStatusPin();
      } else if (g.status === 400) {
        setGalatField({ baru: g.message });
        refBaru.current?.focus();
      } else {
        setGalat(g.message);
        if (jenis === 'terkunci') onStatusPin();
      }
    },
    onSettled: () => { onSibuk(false); setLama(''); setBaru(''); setUlang(''); },
  });

  const kirim = () => {
    if (mutasi.isPending || terkunci) return;
    const g = { ...(ganti && cekPin(lama) ? { lama: cekPin(lama) } : {}), ...cekPinBaru(baru, ulang) };
    setGalat('');
    setGalatField(g);
    const pertama = g.lama ? refLama : g.baru ? refBaru : g.ulang ? refUlang : null;
    if (pertama) pertama.current?.focus();
    else mutasi.mutate();
  };

  return <form noValidate onSubmit={event => { event.preventDefault(); kirim(); }}>
    <DialogTitle id="atur-pin-judul">{ganti ? 'Ganti PIN profil' : 'Buat PIN profil'}</DialogTitle>
    <DialogContent>
      <Stack spacing={2} sx={{ pt: 1 }}>
        {ganti && <BidangPin label="PIN saat ini" nilai={lama} onUbah={v => { setLama(v); setGalatField(g => ({ ...g, lama: undefined })); }} galat={galatField.lama} nonaktif={terkunci} autoFocus inputRef={refLama} />}
        <BidangPin label="PIN baru" nilai={baru} onUbah={v => { setBaru(v); setGalatField(g => ({ ...g, baru: undefined })); }} galat={galatField.baru} bantuan="6 angka. Hindari angka berurutan (123456) atau sama semua (111111)." nonaktif={terkunci} autoFocus={!ganti} autoComplete="new-password" inputRef={refBaru} />
        <BidangPin label="Ulangi PIN baru" nilai={ulang} onUbah={v => { setUlang(v); setGalatField(g => ({ ...g, ulang: undefined })); }} galat={galatField.ulang} nonaktif={terkunci} autoComplete="new-password" inputRef={refUlang} />
        {terkunci ? <Alert severity="error">{pesanKunci(pin, galat || 'PIN terkunci.')}</Alert> : galat && <Alert severity="error">{galat}</Alert>}
        {ganti && <LupaPin />}
      </Stack>
    </DialogContent>
    <DialogActions sx={{ px: 3, pb: 2 }}>
      <Button onClick={onTutup} disabled={mutasi.isPending} sx={{ minHeight: 44 }}>Batal</Button>
      <Button type="submit" variant="contained" disabled={mutasi.isPending || terkunci} aria-busy={mutasi.isPending} sx={{ minHeight: 44 }}>{mutasi.isPending ? 'Menyimpan…' : ganti ? 'Ganti PIN' : 'Buat PIN'}</Button>
    </DialogActions>
  </form>;
}
