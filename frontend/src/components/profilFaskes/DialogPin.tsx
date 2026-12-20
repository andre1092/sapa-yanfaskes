import { useRef, useState, type ReactNode } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Stack, Typography, useMediaQuery, useTheme } from '@mui/material';
import type { StatusPin } from '../../lib/profilFaskes';
import { cekPin, jenisGalatPin, pesanKunci } from '../../lib/profilFaskesLogika';
import { BidangPin, LupaPin } from './Bagian';
import type { GalatKirim } from './bersama';

type PropsIsi = {
  judul: string; teks: string; tombol: string; tombolProses: string;
  /** Data yang akan diubah, untuk pesan saat PIN belum dibuat. */
  untuk: string;
  pin: StatusPin;
  /** Mengirim permintaan dengan PIN; menolak dengan GalatKirim. */
  kirim: (pin: string) => Promise<void>;
  /** Memeriksa field tambahan dan memindahkan fokus bila salah. */
  periksa?: () => boolean;
  /** Galat di luar urusan PIN; true bila sudah ditampilkan pemanggil. */
  onGalatLain?: (galat: GalatKirim) => boolean;
  onStatusPin: () => void; onTutup: () => void; onBuatPin: () => void;
  children?: ReactNode;
};
type Props = PropsIsi & { buka: boolean; onSetelahTutup?: () => void };

/** Dialog yang meminta PIN profil. Isinya dilepas saat ditutup, jadi PIN ikut hilang dari state. */
export function DialogPin({ buka, onSetelahTutup, ...isi }: Props) {
  const layarKecil = useMediaQuery(useTheme().breakpoints.down('sm'));
  const buatPin = useRef(false);
  const sibuk = useRef(false);
  const kirim = async (pin: string) => {
    sibuk.current = true;
    try { await isi.kirim(pin); } finally { sibuk.current = false; }
  };
  return <Dialog open={buka} onClose={() => { if (!sibuk.current) isi.onTutup(); }} aria-labelledby="dialog-pin-judul" maxWidth="xs" fullWidth fullScreen={layarKecil}
    slotProps={{ transition: { onExited: () => {
      onSetelahTutup?.();
      // Dialog Buat PIN dibuka setelah dialog ini selesai menutup, supaya fokusnya tidak direbut kembali.
      if (buatPin.current) { buatPin.current = false; isi.onBuatPin(); }
    } } }}>
    <IsiDialog {...isi} kirim={kirim} onBuatPin={() => { buatPin.current = true; isi.onTutup(); }} />
  </Dialog>;
}

function IsiDialog({ judul, teks, tombol, tombolProses, untuk, pin, kirim, periksa, onGalatLain, onStatusPin, onTutup, onBuatPin, children }: PropsIsi) {
  const [nilai, setNilai] = useState('');
  const [galatPin, setGalatPin] = useState('');
  const [galat, setGalat] = useState('');
  const bidang = useRef<HTMLInputElement>(null);
  const belumAda = !pin.pin_ada;
  const terkunci = pin.kunci_tetap || Boolean(pin.terkunci_sampai);

  // PIN lewat closure, bukan variabel mutasi, supaya tidak tersimpan di cache mutasi.
  const mutasi = useMutation<void, GalatKirim, void>({
    mutationFn: () => kirim(nilai),
    gcTime: 0,
    onSuccess: onTutup,
    onError: g => {
      const jenis = jenisGalatPin(g.status, g.message);
      if (jenis === 'salah' || jenis === 'diperlukan') {
        setGalatPin(g.message);
        bidang.current?.focus();
        return;
      }
      if (jenis === 'terkunci' || jenis === 'belum_ada') onStatusPin();
      if (jenis !== 'lain' || !onGalatLain?.(g)) setGalat(g.message);
    },
    onSettled: () => setNilai(''),
  });

  const kirimForm = () => {
    if (mutasi.isPending || terkunci) return;
    setGalat('');
    const salah = cekPin(nilai);
    setGalatPin(salah);
    const lainSah = periksa?.() ?? true;
    if (salah && lainSah) bidang.current?.focus();
    if (!salah && lainSah) mutasi.mutate();
  };

  if (belumAda) return <>
    <DialogTitle id="dialog-pin-judul">{judul}</DialogTitle>
    <DialogContent><Typography variant="body2">Buat PIN profil dulu untuk mengubah {untuk}.</Typography></DialogContent>
    <DialogActions sx={{ px: 3, pb: 2 }}><Button onClick={onTutup} sx={{ minHeight: 44 }}>Batal</Button><Button variant="contained" autoFocus onClick={onBuatPin} sx={{ minHeight: 44 }}>Buat PIN</Button></DialogActions>
  </>;

  return <form noValidate onSubmit={event => { event.preventDefault(); kirimForm(); }}>
    <DialogTitle id="dialog-pin-judul">{judul}</DialogTitle>
    <DialogContent>
      <Stack spacing={2}>
        <Typography variant="body2">{teks}</Typography>
        {children}
        <BidangPin label="PIN" nilai={nilai} onUbah={v => { setNilai(v); setGalatPin(''); }} galat={galatPin} bantuan="PIN profil 6 angka." nonaktif={terkunci} autoFocus={!children} inputRef={bidang} />
        {terkunci ? <Alert severity="error">{pesanKunci(pin, galat || 'PIN terkunci.')}</Alert> : galat && <Alert severity="error">{galat}</Alert>}
        <LupaPin />
      </Stack>
    </DialogContent>
    <DialogActions sx={{ px: 3, pb: 2 }}>
      <Button onClick={onTutup} disabled={mutasi.isPending} sx={{ minHeight: 44 }}>Batal</Button>
      <Button type="submit" variant="contained" disabled={mutasi.isPending || terkunci} aria-busy={mutasi.isPending} sx={{ minHeight: 44 }}>{mutasi.isPending ? tombolProses : tombol}</Button>
    </DialogActions>
  </form>;
}
