import type { ReactNode, Ref } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Avatar, Box, Button, Chip, Drawer, IconButton, Link, Stack, Typography } from '@mui/material';
import { IconDotsVertical, IconPlus, IconX } from '@tabler/icons-react';
import { apiClient } from '../../lib/apiClient';
import { statusPengguna, type BarisFaskes, type PenggunaFkrtl } from '../../lib/penggunaFkrtl';
import { galatApi, type ProfilFaskesAdmin } from '../../lib/profilFaskes';
import { formatWib, inisial } from '../../lib/profilFaskesLogika';
import { KerangkaMemuat } from '../ui/KerangkaMemuat';
import { BagianEmail } from './BagianEmail';
import { BagianPin } from './BagianPin';
import { KotakKabar } from './KotakKabar';
import { STATUS, type Kabar } from './jenis';

type Props = {
  baris: BarisFaskes | null; siap: boolean; pakaiUsername: boolean;
  tawarkanLihatPin: boolean; onTawaranSelesai: () => void;
  onTutup: () => void; onKabar: (kabar: Kabar) => void;
  /** Kabar yang ditampilkan di dalam drawer selama terbuka. */
  kabar: Kabar | null; onTutupKabar: () => void;
  /** emailFaskes undefined: akun tanpa faskes atau profil belum termuat. */
  onMenuAksi: (anchor: HTMLElement, pengguna: PenggunaFkrtl, emailFaskes: string | null | undefined) => void;
  onTambahAkun: () => void; refTambah: Ref<HTMLButtonElement>;
};

const ID_JUDUL = 'detail-faskes-judul';

/** Isi dilepas begitu `baris` kosong, sebelum animasi tutup selesai, supaya PIN dan data PIC langsung hilang. */
export function DetailFaskes(props: Props) {
  const { baris, onTutup, kabar, onTutupKabar } = props;
  return <Drawer anchor="right" open={Boolean(baris)} onClose={onTutup} slotProps={{ paper: { role: 'dialog', 'aria-modal': true, 'aria-labelledby': ID_JUDUL, sx: { width: { xs: '100vw', sm: 520 }, maxWidth: '100vw', p: { xs: 2, sm: 3 } } } }}>
    {baris && <><KotakKabar kabar={kabar} onTutup={onTutupKabar} /><IsiDetail key={baris.kode_ppk} {...props} baris={baris} /></>}
  </Drawer>;
}

function IsiDetail({ baris, siap, pakaiUsername, tawarkanLihatPin, onTawaranSelesai, onTutup, onKabar, onMenuAksi, onTambahAkun, refTambah }: Props & { baris: BarisFaskes }) {
  const queryClient = useQueryClient();
  const kode = baris.kode_ppk;
  // Setiap pembacaan detail dicatat di audit dan memuat data PIC: tidak dibaca ulang sendiri, tidak disimpan setelah ditutup.
  const query = useQuery<ProfilFaskesAdmin, Error>({
    queryKey: ['profil-fkrtl-detail', kode],
    queryFn: async ({ signal }) => (await apiClient.get<ProfilFaskesAdmin>(`/api/v1/pengguna-fkrtl/rs/${encodeURIComponent(kode)}/profil`, { signal, timeout: 20000 })).data,
    enabled: !baris.tanpaFaskes, staleTime: Infinity, gcTime: 0, retry: 1, refetchOnWindowFocus: false, refetchOnReconnect: false,
  });
  const muatUlangProfil = () => {
    void query.refetch();
    void queryClient.invalidateQueries({ queryKey: ['profil-fkrtl-ringkas'] });
  };
  const profil = query.data;

  return <Stack spacing={3}>
    <Stack direction="row" spacing={2} alignItems="center">
      {!baris.tanpaFaskes && <LogoFaskes kode={kode} nama={baris.nama_ppk} ada={profil?.logo_ada === true} />}
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Typography id={ID_JUDUL} variant="h3" component="h2" sx={{ overflowWrap: 'anywhere' }}>{baris.nama_ppk}</Typography>
        {!baris.tanpaFaskes && <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>{kode}</Typography>}
      </Box>
      <IconButton aria-label="Tutup detail" onClick={onTutup} sx={{ alignSelf: 'flex-start' }}><IconX size={20} /></IconButton>
    </Stack>

    {!baris.tanpaFaskes && <>
      <Bagian id="detail-identitas" judul="Identitas">
        <DaftarIsi>
          <Isi label="Nama faskes">{baris.nama_ppk}</Isi>
          <Isi label="Kode PPK">{kode}</Isi>
          <Isi label="Kabupaten">{baris.kabupaten || 'Belum diisi'}</Isi>
          <Isi label="Jenis faskes">{baris.jenis || '–'}</Isi>
        </DaftarIsi>
      </Bagian>
      {query.isPending ? <KerangkaMemuat label="Memuat profil faskes" />
        : !profil ? <Alert severity="error" action={<Button color="inherit" onClick={() => void query.refetch()} disabled={query.isFetching}>Coba lagi</Button>}>Profil faskes belum dapat dimuat. {galatApi(query.error, '').pesan}</Alert>
        : <>
          <Bagian id="detail-pic" judul="Penanggung jawab (PIC)">
            <Typography variant="caption" component="p" color="text.secondary" sx={{ mb: 1 }}>Data pribadi (UU PDP). Gunakan hanya untuk urusan layanan; jangan disalin ke luar SAPA.</Typography>
            {profil.pic_nama || profil.pic_hp || profil.pic_email ? <DaftarIsi>
              <Isi label="Nama">{profil.pic_nama || 'Belum diisi'}</Isi>
              <Isi label="Nomor HP">{profil.pic_hp ? <Link href={`tel:${profil.pic_hp}`}>{profil.pic_hp}</Link> : 'Belum diisi'}</Isi>
              <Isi label="Email">{profil.pic_email ? <Link href={`mailto:${profil.pic_email}`}>{profil.pic_email}</Link> : 'Belum diisi'}</Isi>
            </DaftarIsi> : <Typography variant="body2" color="text.secondary">Belum diisi oleh faskes.</Typography>}
          </Bagian>
          <BagianEmail kode={kode} email={profil.email_faskes} permintaan={profil.permintaan_email} onKabar={onKabar} onBerubah={muatUlangProfil} />
          <BagianPin kode={kode} nama={baris.nama_ppk} pin={profil.pin} tawarkanLihat={tawarkanLihatPin} onTawaranSelesai={onTawaranSelesai} onKabar={onKabar} onBerubah={muatUlangProfil} />
        </>}
    </>}

    <Bagian id="detail-akun" judul={`Akun petugas (${baris.akun.length})`}>
      {baris.akun.length === 0 ? <Typography variant="body2" color="text.secondary">Belum ada akun petugas untuk faskes ini.</Typography>
        : <Stack component="ul" spacing={1} sx={{ listStyle: 'none', p: 0, m: 0 }}>{baris.akun.map(p => {
          const status = STATUS[statusPengguna(p)];
          return <Stack key={p.user_id} component="li" direction="row" spacing={1} alignItems="flex-start" sx={{ p: 1.5, border: 1, borderColor: 'divider', borderRadius: 2 }}>
            <Box sx={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}>
              <Typography variant="subtitle2">{p.nama}</Typography>
              {p.username ? <Typography variant="caption" component="p" sx={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace' }}>{p.username}</Typography>
                : pakaiUsername && <Typography variant="caption" component="p" color="warning.main">Belum punya nama pengguna</Typography>}
              <Typography variant="caption" component="p" color="text.secondary">{p.email}</Typography>
              {baris.tanpaFaskes && <Typography variant="caption" component="p" color="text.secondary">Kode PPK: {p.kode_ppk || 'belum diisi'}</Typography>}
              <Chip size="small" label={status.label} color={status.color} variant={status.color === 'default' ? 'outlined' : 'filled'} sx={{ mt: 0.5 }} />
            </Box>
            <IconButton aria-label={`Aksi untuk ${p.nama}`} onClick={event => onMenuAksi(event.currentTarget, p, profil?.email_faskes)}><IconDotsVertical size={18} /></IconButton>
          </Stack>;
        })}</Stack>}
      {!baris.tanpaFaskes && <Button ref={refTambah} variant="outlined" startIcon={<IconPlus size={18} />} disabled={!siap} onClick={onTambahAkun} sx={{ mt: 1.5 }}>Tambah akun untuk faskes ini</Button>}
    </Bagian>

    {profil?.diubah_pada && <Typography variant="caption" color="text.secondary">Profil terakhir diubah oleh {profil.diubah_oleh || 'petugas faskes'}, {formatWib(profil.diubah_pada)} WIB.</Typography>}
  </Stack>;
}

function Bagian({ id, judul, children }: { id: string; judul: string; children: ReactNode }) {
  return <Box component="section" aria-labelledby={id}><Typography id={id} variant="h4" component="h3" sx={{ mb: 1 }}>{judul}</Typography>{children}</Box>;
}

const DaftarIsi = ({ children }: { children: ReactNode }) => <Box component="dl" sx={{ m: 0, display: 'grid', gridTemplateColumns: '130px 1fr', gap: 1 }}>{children}</Box>;

const Isi = ({ label, children }: { label: string; children: ReactNode }) => <Box sx={{ display: 'contents' }}>
  <Typography component="dt" variant="body2" color="text.secondary">{label}</Typography>
  <Typography component="dd" variant="body2" sx={{ m: 0, overflowWrap: 'anywhere' }}>{children}</Typography>
</Box>;

const keDataUrl = (blob: Blob) => new Promise<string>((selesai, gagal) => {
  const pembaca = new FileReader();
  pembaca.onload = () => selesai(String(pembaca.result));
  pembaca.onerror = () => gagal(pembaca.error);
  pembaca.readAsDataURL(blob);
});

// Logo butuh header Authorization, jadi diambil lewat apiClient (paling besar 100 KB), bukan lewat src langsung.
function LogoFaskes({ kode, nama, ada }: { kode: string; nama: string; ada: boolean }) {
  const { data: src } = useQuery<string, Error>({
    queryKey: ['profil-fkrtl-logo', kode],
    queryFn: async ({ signal }) => keDataUrl((await apiClient.get<Blob>(`/api/v1/pengguna-fkrtl/rs/${encodeURIComponent(kode)}/logo`, { signal, responseType: 'blob', timeout: 20000 })).data),
    enabled: ada, staleTime: 5 * 60 * 1000, retry: 1,
  });
  return <Avatar variant="rounded" src={ada ? src : undefined} alt={`Logo ${nama}`} sx={{ width: 56, height: 56, bgcolor: 'action.hover', color: 'text.primary' }}>{inisial(nama)}</Avatar>;
}
