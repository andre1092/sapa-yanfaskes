import { useId, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react';
import { IconLogout } from '@tabler/icons-react';
import { Avatar, Badge, Box, ButtonBase, Chip, Divider, Menu, MenuItem, Snackbar, Typography } from '@mui/material';
import { DialogProfilSaya } from './DialogProfilSaya';

// Menu akun di chip nama kanan atas (revisi 21 Des): berisi identitas, menu bagian Akun, dan Keluar. Keluar hanya ada
// di sini, jadi chip (di HP: avatar) selalu tampil di header.
type Props = {
  nama: string; email: string; peran: string; namaFaskes?: string;
  /** Item bagian Akun yang boleh untuk peran dan mode ini, [kunci, label]. */
  item: string[][];
  jumlahPemberitahuan: number;
  href: (kunci: string) => string;
  onPilih: (kunci: string) => void;
  onKeluar: () => void;
  /** Super Admin: item Profil saya membuka dialog nama tampilan. */
  onProfilSaya?: () => void;
  /** memuat: profil belum terbaca; item tampil nonaktif supaya fiturnya tidak terlihat hilang. */
  profilSaya?: { kunci: unknown[]; namaTersimpan: string | null; namaAkun: string; memuat?: boolean };
};

const tersembunyi = { position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)', whiteSpace: 'nowrap' } as const;

// Kepala identitas bukan item menu: MenuList melewatinya saat memilih fokus pertama.
function KepalaAkun({ nama, email, peran, namaFaskes }: Pick<Props, 'nama' | 'email' | 'peran' | 'namaFaskes'>) {
  return <Box component="li" role="presentation" sx={{ px: 2, pt: 1, pb: 1.5, maxWidth: 280 }}>
    <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>{nama}</Typography>
    {email && <Typography variant="body2" color="text.secondary" noWrap title={email}>{email}</Typography>}
    {namaFaskes && <Typography variant="body2" color="text.secondary">{namaFaskes}</Typography>}
    <Chip size="small" label={peran} sx={{ mt: 1 }} />
  </Box>;
}
KepalaAkun.muiSkipListHighlight = true;

export function IsiMenuAkun({ item, jumlahPemberitahuan, href, onPilih, onKeluar, onProfilSaya, profilSaya, ...identitas }: Props) {
  const pilih = (kunci: string) => (event: MouseEvent) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault(); onPilih(kunci);
  };
  return [
    <KepalaAkun key="kepala" {...identitas} />,
    <Divider key="pisah-1" />,
    ...item.map(([kunci, label]) => <MenuItem key={kunci} component="a" href={href(kunci)} onClick={pilih(kunci)} sx={{ minHeight: { xs: 48, sm: 44 }, gap: 2 }}>
      <Box component="span" sx={{ flexGrow: 1 }}>{label}</Box>
      {kunci === 'Profil faskes' && jumlahPemberitahuan > 0 && <Chip size="small" color="error" label={<><span aria-hidden="true">{jumlahPemberitahuan}</span><Box component="span" sx={tersembunyi}>{jumlahPemberitahuan} pemberitahuan keamanan</Box></>} />}
    </MenuItem>),
    ...(onProfilSaya ? [<MenuItem key="profil-saya" onClick={onProfilSaya} disabled={profilSaya?.memuat} sx={{ minHeight: { xs: 48, sm: 44 } }}>
      Profil saya{profilSaya?.memuat && <Box component="span" sx={tersembunyi}>, memuat</Box>}
    </MenuItem>] : []),
    ...(item.length || onProfilSaya ? [<Divider key="pisah-2" />] : []),
    <MenuItem key="keluar" onClick={onKeluar} sx={{ minHeight: { xs: 48, sm: 44 }, gap: 1.5, color: 'error.main' }}><IconLogout size={20} aria-hidden="true" />Keluar</MenuItem>,
  ];
}

export function MenuAkun(props: Props) {
  const [jangkar, setJangkar] = useState<HTMLElement | null>(null);
  const idMenu = useId();
  const tutup = () => setJangkar(null);
  const bukaDenganPanah = (event: KeyboardEvent<HTMLElement>) => { if (event.key === 'ArrowDown') { event.preventDefault(); setJangkar(event.currentTarget); } };
  const tutupLalu = (aksi: () => void) => () => { tutup(); aksi(); };
  const chip = useRef<HTMLButtonElement>(null);
  const [dialogBuka, setDialogBuka] = useState(false);
  const [disimpan, setDisimpan] = useState(false);
  const { profilSaya } = props;
  return <>
    <ButtonBase ref={chip} aria-haspopup="menu" aria-expanded={Boolean(jangkar)} aria-controls={jangkar ? idMenu : undefined} aria-label={`Menu akun ${props.nama}${props.jumlahPemberitahuan > 0 ? ', ada pemberitahuan keamanan' : ''}`}
      onClick={event => setJangkar(event.currentTarget)} onKeyDown={bukaDenganPanah}
      sx={{ display: 'flex', alignItems: 'center', gap: 1.5, minHeight: 44, bgcolor: 'background.default', borderRadius: 6, py: 0.5, pl: 0.5, pr: { xs: 0.5, sm: 2 }, textAlign: 'left', '&.Mui-focusVisible': { outline: 2, outlineColor: 'primary.main', outlineOffset: 2 } }}>
      <Badge variant="dot" color="error" overlap="circular" invisible={props.jumlahPemberitahuan === 0}>
        <Avatar sx={{ bgcolor: 'secondary.light', color: 'secondary.main' }}>{props.nama.slice(0, 1).toUpperCase()}</Avatar>
      </Badge>
      <Box sx={{ display: { xs: 'none', md: 'block' } }} aria-hidden="true"><Typography variant="subtitle2">{props.nama}</Typography><Typography variant="caption" color="text.secondary">{props.peran}</Typography></Box>
    </ButtonBase>
    <Menu id={idMenu} anchorEl={jangkar} open={Boolean(jangkar)} onClose={tutup}
      anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }} slotProps={{ paper: { sx: { minWidth: 240 } } }}>
      {IsiMenuAkun({ ...props, onPilih: kunci => { tutup(); props.onPilih(kunci); }, onKeluar: tutupLalu(props.onKeluar),
        onProfilSaya: profilSaya && tutupLalu(() => setDialogBuka(true)) })}
    </Menu>
    {profilSaya && <DialogProfilSaya open={dialogBuka} {...profilSaya} email={props.email} peran={props.peran} onClose={() => setDialogBuka(false)}
      onExited={tersimpan => { chip.current?.focus(); setDisimpan(tersimpan); }} />}
    <Snackbar open={disimpan} autoHideDuration={4000} onClose={() => setDisimpan(false)} message="Profil disimpan." anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }} />
  </>;
}
