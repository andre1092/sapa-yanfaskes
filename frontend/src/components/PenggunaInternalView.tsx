import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Drawer, IconButton, Menu, MenuItem, Paper, Snackbar, Stack,
  Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { IconCopy, IconDotsVertical, IconPlus, IconX } from '@tabler/icons-react';
import { apiClient } from '../lib/apiClient';
import { formatLoginTerakhir, statusPengguna } from '../lib/penggunaFkrtl';
import { galatApi } from '../lib/profilFaskes';
import { STATUS, type Kabar } from './penggunaFkrtl/jenis';
import { KerangkaMemuat } from './ui/KerangkaMemuat';

// Akun Staf Internal (staf BPJS Kesehatan cabang): lihat dan unduh data semua FKRTL. Hanya Super Admin (server memeriksa ulang).
type Staf = { user_id: string; nama: string; email: string; username?: string; aktif: boolean; wajib_ganti_sandi: boolean; login_terakhir?: string | null };
type Konfirmasi = { jenis: 'atur-ulang' | 'nonaktif' | 'aktif'; staf: Staf };
const pesanGalat = (error: unknown, cadangan: string) => galatApi(error, cadangan).pesan;
const alamat = (userId: string) => `/api/v1/pengguna-internal/${encodeURIComponent(userId)}`;
const KOLOM_LEBAR = { display: { xs: 'none', md: 'table-cell' } } as const;

export function PenggunaInternalView() {
  const queryClient = useQueryClient();
  const query = useQuery<{ siap: boolean; pengguna: Staf[] }, Error>({
    queryKey: ['pengguna-internal'],
    queryFn: async ({ signal }) => (await apiClient.get('/api/v1/pengguna-internal', { signal, timeout: 30000 })).data,
    staleTime: 30 * 1000,
  });
  const [formTerbuka, setFormTerbuka] = useState(false);
  const [form, setForm] = useState({ nama: '', email: '' });
  const [galatForm, setGalatForm] = useState('');
  const [sandi, setSandi] = useState<{ judul: string; staf: Staf; sandi: string; sesiLamaTerbuka?: boolean } | null>(null);
  const [disalin, setDisalin] = useState(false);
  const [menuAksi, setMenuAksi] = useState<{ anchor: HTMLElement; staf: Staf } | null>(null);
  const [konfirmasi, setKonfirmasi] = useState<Konfirmasi | null>(null);
  const [kabar, setKabar] = useState<Kabar | null>(null);
  const muatUlang = () => queryClient.invalidateQueries({ queryKey: ['pengguna-internal'] });

  const buat = useMutation({
    mutationFn: async () => (await apiClient.post<{ pengguna: Staf; sandi_awal: string }>('/api/v1/pengguna-internal', form)).data,
    onSuccess: hasil => { setFormTerbuka(false); setForm({ nama: '', email: '' }); setKabar(null); setSandi({ judul: 'Akun dibuat', staf: hasil.pengguna, sandi: hasil.sandi_awal }); void muatUlang(); },
    onError: error => setGalatForm(pesanGalat(error, 'Akun gagal dibuat. Coba lagi.')),
  });
  const aturUlang = useMutation({
    mutationFn: async (staf: Staf) => (await apiClient.post<{ sandi_awal: string; sesi_dihapus?: boolean }>(`${alamat(staf.user_id)}/atur-ulang-sandi`)).data,
    onSuccess: (hasil, staf) => { setKabar(null); setSandi({ judul: 'Sandi diatur ulang', staf, sandi: hasil.sandi_awal, sesiLamaTerbuka: hasil.sesi_dihapus === false }); void muatUlang(); },
    onError: error => setKabar({ jenis: 'error', teks: pesanGalat(error, 'Sandi gagal diatur ulang.') }),
  });
  const ubahAktif = useMutation({
    mutationFn: async ({ staf, aktif }: { staf: Staf; aktif: boolean }) => apiClient.patch(alamat(staf.user_id), { aktif }),
    onSuccess: (_, { staf, aktif }) => { setKabar({ jenis: 'success', teks: `${staf.nama} ${aktif ? 'diaktifkan kembali' : 'dinonaktifkan'}.` }); void muatUlang(); },
    onError: error => setKabar({ jenis: 'error', teks: pesanGalat(error, 'Status akun gagal diubah.') }),
  });
  const jalankanKonfirmasi = () => {
    if (!konfirmasi) return;
    if (konfirmasi.jenis === 'atur-ulang') aturUlang.mutate(konfirmasi.staf);
    else ubahAktif.mutate({ staf: konfirmasi.staf, aktif: konfirmasi.jenis === 'aktif' });
    setKonfirmasi(null);
  };
  const salin = async () => {
    if (!sandi) return;
    try { await navigator.clipboard.writeText(sandi.sandi); setDisalin(true); } catch { setDisalin(false); }
  };

  if (query.isPending) return <KerangkaMemuat label="Memuat pengguna internal" />;
  const data = query.data;
  if (!data) {
    return <Paper elevation={0} sx={{ p: 4, borderRadius: 3 }} role="alert"><Typography variant="h3" component="h1" sx={{ mb: 1 }}>Pengguna internal belum dapat dimuat</Typography><Typography color="text.secondary" sx={{ mb: 2 }}>{pesanGalat(query.error, 'Coba muat kembali sebentar lagi.')}</Typography><Button variant="contained" onClick={() => void query.refetch()}>Coba lagi</Button></Paper>;
  }

  return <Box className="sapa-page">
    <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} alignItems={{ md: 'flex-end' }} justifyContent="space-between" sx={{ mb: 3 }}>
      <Box>
        <Typography variant="h2" component="h1" sx={{ mb: 1 }}>Pengguna Internal</Typography>
        <Typography color="text.secondary" sx={{ maxWidth: '65ch' }}>Akun staf BPJS Kesehatan cabang. Staf bisa melihat dan mengunduh capaian serta detail semua FKRTL, tanpa unggah, sinkron, atau menu Administrasi. Kata sandi dikelola Auth0; SAPA tidak menyimpannya.</Typography>
      </Box>
      <Button variant="contained" startIcon={<IconPlus size={18} />} disabled={!data.siap} onClick={() => { setGalatForm(''); setFormTerbuka(true); }}>Tambah staf</Button>
    </Stack>

    {!data.siap && <Alert severity="warning" sx={{ mb: 3 }}>Pengelolaan akun belum dikonfigurasi. Super Admin perlu mengisi aplikasi Management API Auth0 di pengaturan Vercel, lalu memuat ulang halaman ini.</Alert>}
    {query.isError && <Alert severity="error" sx={{ mb: 2 }} action={<Button color="inherit" disabled={query.isFetching} onClick={() => void query.refetch()}>Coba lagi</Button>}>Daftar akun belum dapat diperbarui. {pesanGalat(query.error, '')}</Alert>}

    <Paper elevation={0} sx={{ p: { xs: 2, md: 3 }, borderRadius: 3 }}>
      {data.pengguna.length === 0 ? <Box sx={{ py: 6, textAlign: 'center' }}><Typography variant="h4" component="h2" sx={{ mb: 1 }}>Belum ada akun staf</Typography><Typography color="text.secondary">Tambahkan akun pertama, lalu serahkan sandi awalnya ke staf.</Typography></Box>
        : <TableContainer>
          <Table size="small" aria-label="Daftar akun staf internal" sx={{ '& .MuiTableCell-root': { px: { xs: 1, md: 2 } } }}>
            <TableHead><TableRow><TableCell>Staf</TableCell><TableCell sx={KOLOM_LEBAR}>Status</TableCell><TableCell sx={KOLOM_LEBAR}>Login terakhir</TableCell><TableCell align="right"><Box component="span" sx={{ position: 'absolute', width: '1px', height: '1px', overflow: 'hidden', clip: 'rect(0 0 0 0)', whiteSpace: 'nowrap' }}>Aksi</Box></TableCell></TableRow></TableHead>
            <TableBody>{data.pengguna.map(p => {
              const status = STATUS[statusPengguna(p)];
              const chip = <Chip size="small" label={status.label} color={status.color} variant={status.color === 'default' ? 'outlined' : 'filled'} />;
              return <TableRow key={p.user_id} hover>
                <TableCell><Typography variant="subtitle2">{p.nama}</Typography>{p.username && <Typography variant="caption" component="p" sx={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', overflowWrap: 'anywhere' }}>{p.username}</Typography>}<Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>{p.email}</Typography><Box sx={{ display: { md: 'none' }, mt: 0.5 }}>{chip}<Typography variant="caption" color="text.secondary" component="p">Login terakhir: {formatLoginTerakhir(p.login_terakhir)}</Typography></Box></TableCell>
                <TableCell sx={KOLOM_LEBAR}>{chip}</TableCell>
                <TableCell sx={{ ...KOLOM_LEBAR, whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>{formatLoginTerakhir(p.login_terakhir)}</TableCell>
                <TableCell align="right"><IconButton aria-label={`Aksi untuk ${p.nama}`} onClick={event => setMenuAksi({ anchor: event.currentTarget, staf: p })}><IconDotsVertical size={18} /></IconButton></TableCell>
              </TableRow>;
            })}</TableBody>
          </Table>
        </TableContainer>}
    </Paper>

    <Snackbar open={Boolean(kabar) && !sandi} autoHideDuration={kabar?.jenis === 'error' ? null : 6000} onClose={(_, alasan) => { if (alasan !== 'clickaway') setKabar(null); }} anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}>
      {kabar ? <Alert severity={kabar.jenis} variant="filled" onClose={() => setKabar(null)} sx={{ width: '100%' }}>{kabar.teks}</Alert> : undefined}
    </Snackbar>

    <Menu anchorEl={menuAksi?.anchor} open={Boolean(menuAksi)} onClose={() => setMenuAksi(null)}>
      {menuAksi && [
        <MenuItem key="atur" onClick={() => { setKonfirmasi({ jenis: 'atur-ulang', staf: menuAksi.staf }); setMenuAksi(null); }}>Atur ulang sandi awal</MenuItem>,
        menuAksi.staf.aktif
          ? <MenuItem key="nonaktif" sx={{ color: 'error.main' }} onClick={() => { setKonfirmasi({ jenis: 'nonaktif', staf: menuAksi.staf }); setMenuAksi(null); }}>Nonaktifkan akun</MenuItem>
          : <MenuItem key="aktif" onClick={() => { setKonfirmasi({ jenis: 'aktif', staf: menuAksi.staf }); setMenuAksi(null); }}>Aktifkan kembali</MenuItem>,
      ]}
    </Menu>

    <Drawer anchor="right" open={formTerbuka} onClose={() => !buat.isPending && setFormTerbuka(false)} slotProps={{ paper: { sx: { width: 'min(440px, 100vw)', p: 3 } } }}>
      <Box component="form" noValidate onSubmit={event => { event.preventDefault(); setGalatForm(''); buat.mutate(); }} sx={{ display: 'flex', flexDirection: 'column', gap: 2.5, height: '100%' }}>
        <Stack direction="row" alignItems="center" justifyContent="space-between"><Typography variant="h3" component="h2">Tambah staf</Typography><IconButton aria-label="Tutup" onClick={() => setFormTerbuka(false)} disabled={buat.isPending}><IconX size={20} /></IconButton></Stack>
        <Typography variant="body2" color="text.secondary">Staf mendapat peran Staf Internal: melihat dan mengunduh data semua FKRTL. Sandi awal dibuat otomatis dan wajib diganti saat masuk pertama.</Typography>
        <TextField label="Nama staf" required value={form.nama} onChange={event => setForm(f => ({ ...f, nama: event.target.value }))} autoComplete="off" slotProps={{ htmlInput: { maxLength: 100 } }} />
        <TextField label="Email" type="email" required value={form.email} onChange={event => setForm(f => ({ ...f, email: event.target.value }))} autoComplete="off" helperText="Dipakai untuk masuk SAPA dan lupa kata sandi" />
        {galatForm && <Alert severity="error">{galatForm}</Alert>}
        <Box sx={{ flexGrow: 1 }} />
        <Stack direction="row" spacing={1.5} justifyContent="flex-end">
          <Button onClick={() => setFormTerbuka(false)} disabled={buat.isPending}>Batal</Button>
          <Button type="submit" variant="contained" disabled={buat.isPending || !form.nama.trim() || !form.email.trim()}>{buat.isPending ? 'Membuat akun…' : 'Buat akun'}</Button>
        </Stack>
      </Box>
    </Drawer>

    <Dialog open={Boolean(sandi)} onClose={() => { /* Hanya lewat tombol Selesai, supaya sandi tidak hilang sebelum disalin. */ }} disableEscapeKeyDown aria-labelledby="sandi-staf-judul" maxWidth="xs" fullWidth>
      {sandi && <>
        <DialogTitle id="sandi-staf-judul">{sandi.judul}</DialogTitle>
        <DialogContent>
          {sandi.staf.username && <Typography variant="body2" sx={{ mb: 1.5 }}>Nama pengguna: <Box component="strong" sx={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', overflowWrap: 'anywhere' }}>{sandi.staf.username}</Box></Typography>}
          <Typography variant="body2" sx={{ mb: 2 }}>Sandi awal untuk <strong>{sandi.staf.nama}</strong> ({sandi.staf.email}):</Typography>
          <Stack direction="row" alignItems="center" spacing={1} sx={{ p: 1.5, borderRadius: 2, bgcolor: 'background.default', border: 1, borderColor: 'divider' }}>
            <Typography component="code" sx={{ flex: 1, fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', fontSize: 18, letterSpacing: '0.04em', wordBreak: 'break-all' }}>{sandi.sandi}</Typography>
            <Button size="small" startIcon={<IconCopy size={16} />} onClick={() => void salin()}>{disalin ? 'Tersalin' : 'Salin'}</Button>
          </Stack>
          {sandi.sesiLamaTerbuka && <Alert severity="warning" sx={{ mt: 2 }}>Sesi lama di browser staf belum bisa diakhiri otomatis. Bila akun diduga dibobol, nonaktifkan akun lalu aktifkan lagi.</Alert>}
          <Alert severity="info" sx={{ mt: 2 }}>Sandi ini hanya tampil sekali. Serahkan ke staf lewat jalur yang aman. Staf wajib mengganti sandi saat masuk pertama.</Alert>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}><Button variant="contained" onClick={() => { setSandi(null); setDisalin(false); }}>Selesai</Button></DialogActions>
      </>}
    </Dialog>

    <Dialog open={Boolean(konfirmasi)} onClose={() => setKonfirmasi(null)} aria-labelledby="konfirmasi-staf-judul" maxWidth="xs" fullWidth>
      {konfirmasi && <>
        <DialogTitle id="konfirmasi-staf-judul">{konfirmasi.jenis === 'atur-ulang' ? 'Atur ulang sandi awal?' : konfirmasi.jenis === 'nonaktif' ? 'Nonaktifkan akun?' : 'Aktifkan kembali akun?'}</DialogTitle>
        <DialogContent><Typography variant="body2">{konfirmasi.jenis === 'atur-ulang'
          ? `Sandi ${konfirmasi.staf.nama} saat ini tidak berlaku lagi dan SAPA mencoba mengakhiri sesi yang masih terbuka. Sandi awal baru akan tampil sekali, dan staf wajib menggantinya saat masuk.`
          : konfirmasi.jenis === 'nonaktif' ? `${konfirmasi.staf.nama} tidak bisa masuk SAPA sampai akunnya diaktifkan kembali.`
          : `${konfirmasi.staf.nama} bisa masuk SAPA lagi dengan sandinya.`}</Typography></DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}><Button onClick={() => setKonfirmasi(null)}>Batal</Button><Button variant="contained" color={konfirmasi.jenis === 'nonaktif' ? 'error' : 'primary'} onClick={jalankanKonfirmasi}>{konfirmasi.jenis === 'atur-ulang' ? 'Atur ulang' : konfirmasi.jenis === 'nonaktif' ? 'Nonaktifkan' : 'Aktifkan'}</Button></DialogActions>
      </>}
    </Dialog>
  </Box>;
}
