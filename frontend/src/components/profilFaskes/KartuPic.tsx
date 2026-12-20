import { useEffect, useRef, useState, type Ref } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Alert, Button, Stack, TextField, Typography } from '@mui/material';
import { IconLock } from '@tabler/icons-react';
import { apiClient } from '../../lib/apiClient';
import type { ProfilFaskes, StatusPin } from '../../lib/profilFaskes';
import { fieldDilindungiBerubah, gabungFrasa, normalisasiEmail, normalisasiHp, validasiPic, type GalatPic, type IsianPic } from '../../lib/profilFaskesLogika';
import { tandaiPerubahan } from '../../lib/perubahanBelumDisimpan';
import { penjagaAkun } from '../../store/authStore';
import { Gembok, Kartu } from './Bagian';
import { DialogPin } from './DialogPin';
import { KUNCI_PROFIL, tanpaIsi, type GalatKirim, type Kabar } from './bersama';

type Props = {
  profil: ProfilFaskes; pin: StatusPin;
  muatUlang: () => Promise<ProfilFaskes | undefined>;
  onStatusPin: () => void; onBuatPin: () => void; onKabar: (kabar: Kabar) => void;
};

const keIsian = (p: ProfilFaskes): IsianPic => ({ nama: p.pic_nama ?? '', hp: p.pic_hp ?? '', email: p.pic_email ?? '' });
const sama = (a: IsianPic, b: IsianPic) => a.nama === b.nama && a.hp === b.hp && a.email === b.email;

export function KartuPic({ profil, pin, muatUlang, onStatusPin, onBuatPin, onKabar }: Props) {
  const queryClient = useQueryClient();
  // Isian terikat pada versi saat dimuat: muat ulang di latar tidak boleh menaikkan versi di bawah isian yang sedang diubah.
  const [dasar, setDasar] = useState(profil);
  const [isian, setIsian] = useState(() => keIsian(profil));
  const [galat, setGalat] = useState<GalatPic>({});
  const [galatSimpan, setGalatSimpan] = useState('');
  const [bentrok, setBentrok] = useState('');
  const [dialogBuka, setDialogBuka] = useState(false);
  // Disimpan saat dialog dibuka: setelah tersimpan tidak ada lagi yang berubah, sedangkan dialog masih memudar.
  const [untuk, setUntuk] = useState('');
  const refBentrok = useRef<HTMLDivElement>(null);
  const refNama = useRef<HTMLInputElement>(null);
  const refHp = useRef<HTMLInputElement>(null);
  const refEmail = useRef<HTMLInputElement>(null);

  const pakai = (p: ProfilFaskes) => { setDasar(p); setIsian(keIsian(p)); setGalat({}); setGalatSimpan(''); setBentrok(''); };
  const kotor = !sama(isian, keIsian(dasar));
  if (!kotor && profil.versi !== dasar.versi) pakai(profil);

  useEffect(() => {
    if (!kotor) return;
    const tahan = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', tahan);
    tandaiPerubahan(true);
    return () => { window.removeEventListener('beforeunload', tahan); tandaiPerubahan(false); };
  }, [kotor]);

  const kirim = async (nilaiPin?: string) => {
    const akunTetap = penjagaAkun();
    const pic = { pic_nama: isian.nama.trim(), pic_hp: normalisasiHp(isian.hp), pic_email: normalisasiEmail(isian.email) };
    const { data } = await tanpaIsi(
      apiClient.put<Pick<ProfilFaskes, 'versi' | 'diubah_pada' | 'diubah_oleh'>>('/api/v1/profil-rs', { ...pic, versi: dasar.versi, ...(nilaiPin ? { pin: nilaiPin } : {}) }, { timeout: 30000 }),
      'Perubahan belum tersimpan. Coba lagi.',
    );
    if (!akunTetap()) return; // cache kini milik akun lain
    const baru = { ...profil, ...pic, ...data };
    queryClient.setQueryData(KUNCI_PROFIL, baru);
    pakai(baru);
    void queryClient.invalidateQueries({ queryKey: KUNCI_PROFIL });
    onKabar({ jenis: 'success', teks: 'Profil faskes disimpan.' });
  };
  const tampilBentrok = (g: GalatKirim) => {
    if (g.status !== 409) return false;
    setBentrok(g.message);
    return true;
  };
  const simpan = useMutation<void, GalatKirim, void>({
    mutationFn: () => kirim(),
    onError: g => { if (!tampilBentrok(g)) setGalatSimpan(g.message); },
  });
  const muat = useMutation({
    mutationFn: muatUlang,
    onSuccess: p => {
      if (!p) { setBentrok('Versi terbaru belum bisa dimuat. Coba lagi.'); return; }
      pakai(p);
      refNama.current?.focus(); // tombol "Muat ulang" ikut hilang bersama peringatannya
      onKabar({ jenis: 'info', teks: 'Versi terbaru dimuat. Ulangi perubahan Anda.' });
    },
  });

  const tekanSimpan = () => {
    if (simpan.isPending) return;
    const g = validasiPic(isian, pin.siap);
    setGalat(g);
    setGalatSimpan('');
    const pertama = g.nama ? refNama : g.hp ? refHp : g.email ? refEmail : null;
    if (pertama) { pertama.current?.focus(); return; }
    if (!kotor) { onKabar({ jenis: 'info', teks: 'Tidak ada perubahan untuk disimpan.' }); return; }
    const berubah = fieldDilindungiBerubah(dasar, isian);
    if (berubah.length > 0) { setUntuk(gabungFrasa(berubah)); setDialogBuka(true); }
    else simpan.mutate();
  };

  const bidang = (k: keyof IsianPic, ref: Ref<HTMLInputElement>, label: string, bantuan: string, html: { inputMode?: 'tel' | 'email'; maxLength: number }, wajib = false) => {
    const dikunci = k !== 'nama' && !pin.siap;
    return <TextField
      label={label} type={html.inputMode} required={wajib && !dikunci} fullWidth autoComplete="off" value={isian[k]} inputRef={ref} error={Boolean(galat[k])}
      helperText={dikunci ? 'Belum bisa diubah karena fitur PIN belum aktif.' : galat[k] || bantuan}
      onChange={event => { const nilai = event.target.value; setIsian(i => ({ ...i, [k]: nilai })); setGalat(g => ({ ...g, [k]: undefined })); }}
      onBlur={() => { if (kotor) setGalat(g => ({ ...g, [k]: validasiPic(isian, pin.siap)[k] })); }}
      slotProps={{ htmlInput: { ...html, readOnly: dikunci || simpan.isPending }, input: dikunci ? { endAdornment: <Gembok /> } : undefined }}
    />;
  };

  return <Kartu judul="Penanggung jawab (PIC)">
    <form noValidate onSubmit={event => { event.preventDefault(); tekanSimpan(); }}>
      <Stack spacing={2}>
        <Typography variant="caption" color="text.secondary" sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}><IconLock size={16} aria-hidden="true" style={{ flexShrink: 0 }} />Hanya terlihat oleh petugas faskes ini dan Super Admin SAPA.</Typography>
        {bidang('nama', refNama, 'Nama PIC', '3–80 karakter.', { maxLength: 80 }, true)}
        {bidang('hp', refHp, 'Nomor HP PIC', 'Contoh: 0812 3456 7890', { inputMode: 'tel', maxLength: 24 }, true)}
        {bidang('email', refEmail, 'Email PIC', 'Opsional.', { inputMode: 'email', maxLength: 254 })}
        {bentrok && <Alert ref={refBentrok} tabIndex={-1} severity="warning" action={<Button color="inherit" disabled={muat.isPending} onClick={() => muat.mutate()} sx={{ minHeight: 44, whiteSpace: 'nowrap' }}>Muat ulang</Button>}>{bentrok}</Alert>}
        {galatSimpan && <Alert severity="error">{galatSimpan}</Alert>}
        <Button type="submit" variant="contained" disabled={simpan.isPending} aria-busy={simpan.isPending} sx={{ minHeight: 44, alignSelf: { sm: 'flex-start' } }}>{simpan.isPending ? 'Menyimpan…' : 'Simpan perubahan'}</Button>
      </Stack>
    </form>

    <DialogPin buka={dialogBuka} judul="Masukkan PIN profil" untuk={untuk} teks={`Diperlukan untuk mengubah ${untuk}.`} tombol="Konfirmasi" tombolProses="Menyimpan…"
      pin={pin} kirim={kirim} onStatusPin={onStatusPin} onBuatPin={onBuatPin} onTutup={() => setDialogBuka(false)}
      onSetelahTutup={() => { if (bentrok) refBentrok.current?.focus(); }}
      onGalatLain={g => { const ya = tampilBentrok(g); if (ya) setDialogBuka(false); return ya; }} />
  </Kartu>;
}
