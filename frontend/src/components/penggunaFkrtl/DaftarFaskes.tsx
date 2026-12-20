import { useMemo, useState } from 'react';
import {
  Avatar, Box, Button, Chip, MenuItem, Paper, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography,
  useMediaQuery, useTheme,
} from '@mui/material';
import { saringBarisFaskes, teksAkun, type BarisFaskes, type SaringanFaskes } from '../../lib/penggunaFkrtl';
import { inisial } from '../../lib/profilFaskesLogika';

type Props = {
  baris: BarisFaskes[]; kabupaten: string[];
  /** false bila ringkasan profil gagal dimuat: kelengkapan tidak ditebak. */
  profilTermuat: boolean;
  onDetail: (kode: string) => void;
};

const PILIHAN = { select: { displayEmpty: true }, inputLabel: { shrink: true } };

export function DaftarFaskes({ baris, kabupaten, profilTermuat, onDetail }: Props) {
  const layarKecil = useMediaQuery(useTheme().breakpoints.down('sm'));
  const [saring, setSaring] = useState<SaringanFaskes>({ cari: '', kabupaten: '', jenis: '', profil: '' });
  const daftar = useMemo(() => saringBarisFaskes(baris, saring), [baris, saring]);
  const jumlahFaskes = daftar.filter(b => !b.tanpaFaskes).length;

  const identitas = (b: BarisFaskes) => <Stack direction="row" spacing={1.5} alignItems="center">
    <Avatar variant="rounded" aria-hidden="true" sx={{ width: 32, height: 32, fontSize: 13, bgcolor: 'action.hover', color: 'text.primary' }}>{b.tanpaFaskes ? '–' : inisial(b.nama_ppk)}</Avatar>
    <Box sx={{ minWidth: 0 }}>
      <Typography variant="subtitle2" sx={{ overflowWrap: 'anywhere' }}>{b.nama_ppk}</Typography>
      {!b.tanpaFaskes && <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>{b.kode_ppk}</Typography>}
    </Box>
  </Stack>;
  const chipProfil = (b: BarisFaskes) => b.tanpaFaskes || !profilTermuat ? '–'
    : <Chip size="small" variant="outlined" label={b.lengkap ? 'Lengkap' : 'Belum lengkap'} color={b.lengkap ? 'success' : 'warning'} />;
  const tombolDetail = (b: BarisFaskes, penuh = false) => <Button fullWidth={penuh} variant={penuh ? 'outlined' : 'text'} onClick={() => onDetail(b.kode_ppk)} sx={{ whiteSpace: 'nowrap' }}>
    Lihat detail<span className="sr-only"> {b.nama_ppk}</span>
  </Button>;

  return <Paper elevation={0} sx={{ p: { xs: 2, md: 3 }, borderRadius: 3 }}>
    <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '2fr 1fr 1fr 1fr' }, mb: 2 }}>
      <TextField label="Cari nama atau kode faskes" type="search" value={saring.cari} onChange={event => setSaring(s => ({ ...s, cari: event.target.value }))} />
      <TextField select slotProps={PILIHAN} label="Kabupaten" value={saring.kabupaten} onChange={event => setSaring(s => ({ ...s, kabupaten: event.target.value }))}>
        <MenuItem value="">Semua kabupaten</MenuItem>{kabupaten.map(k => <MenuItem key={k} value={k}>{k}</MenuItem>)}
      </TextField>
      <TextField select slotProps={PILIHAN} label="Jenis" value={saring.jenis} onChange={event => setSaring(s => ({ ...s, jenis: event.target.value as SaringanFaskes['jenis'] }))}>
        <MenuItem value="">Semua jenis</MenuItem><MenuItem value="Rumah sakit">Rumah sakit</MenuItem><MenuItem value="Klinik utama">Klinik utama</MenuItem>
      </TextField>
      <TextField select slotProps={PILIHAN} label="Profil" disabled={!profilTermuat} value={saring.profil} onChange={event => setSaring(s => ({ ...s, profil: event.target.value as SaringanFaskes['profil'] }))}>
        <MenuItem value="">Semua</MenuItem><MenuItem value="lengkap">Lengkap</MenuItem><MenuItem value="belum">Belum lengkap</MenuItem>
      </TextField>
    </Box>
    <Typography role="status" variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>{jumlahFaskes} faskes ditampilkan</Typography>
    {daftar.length === 0 ? <Typography color="text.secondary" sx={{ py: 4, textAlign: 'center' }}>Tidak ada faskes yang cocok dengan saringan ini.</Typography>
      : layarKecil ? <Stack component="ul" spacing={1.5} aria-label="Daftar faskes dan akun petugas" sx={{ listStyle: 'none', p: 0, m: 0 }}>
        {daftar.map(b => <Paper key={b.kode_ppk} component="li" variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
          {identitas(b)}
          <Typography variant="body2" color="text.secondary" sx={{ my: 1, fontVariantNumeric: 'tabular-nums' }}>{[b.jenis, b.kabupaten, teksAkun(b)].filter(Boolean).join(' · ')}</Typography>
          {!b.tanpaFaskes && profilTermuat && <Box sx={{ mb: 1.5 }}>{chipProfil(b)}</Box>}
          {tombolDetail(b, true)}
        </Paper>)}
      </Stack>
      : <TableContainer>
        <Table size="small" aria-label="Daftar faskes dan akun petugas" sx={{ '& .MuiTableCell-root': { px: { xs: 1, md: 2 } } }}>
          <TableHead><TableRow><TableCell>Faskes</TableCell><TableCell>Jenis</TableCell><TableCell>Kabupaten</TableCell><TableCell>Akun</TableCell><TableCell>Profil</TableCell><TableCell align="right"><span className="sr-only">Aksi</span></TableCell></TableRow></TableHead>
          <TableBody>{daftar.map(b => <TableRow key={b.kode_ppk} hover>
            <TableCell>{identitas(b)}</TableCell>
            <TableCell>{b.jenis || '–'}</TableCell>
            <TableCell>{b.kabupaten || (b.tanpaFaskes ? '–' : 'Belum diisi')}</TableCell>
            <TableCell sx={{ fontVariantNumeric: 'tabular-nums', color: b.akun.length ? undefined : 'text.secondary' }}>{teksAkun(b)}</TableCell>
            <TableCell>{chipProfil(b)}</TableCell>
            <TableCell align="right">{tombolDetail(b)}</TableCell>
          </TableRow>)}</TableBody>
        </Table>
      </TableContainer>}
  </Paper>;
}
