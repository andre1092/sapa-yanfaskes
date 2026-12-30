import React, { Suspense, useState, useEffect, useRef } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AppBar, Avatar, Box, Button, Dialog, DialogActions, DialogTitle, Drawer, IconButton, List, ListItemButton, ListItemIcon, ListItemText, Paper, Stack, TextField, Toolbar, Typography, useMediaQuery, useTheme } from '@mui/material';
import { IconMenu2, IconSearch, IconSun, IconMoon, IconX } from '@tabler/icons-react';
import { resilientLazy } from '../lib/resilientLazy';
import { jalankanTransisi, titikDari } from '../lib/transisiTampilan';
import { KerangkaMemuat } from './ui/KerangkaMemuat';
import { AdminDialog } from './AdminDialog';
import { AnimatedButton } from './ui/AnimatedButton';
import { FloatingSidebar } from './ui/FloatingSidebar';
import { HeroUIAssistant } from './HeroUIAssistant';
import { useThemeStore } from '../store/themeStore';
import { useAuthStore } from '../store/authStore';
import { akunDikelolaSapa, menuBoleh } from '../lib/izinPeran';
import { menuTersedia, pesanMenuTidakTersedia, saringBagianMenu } from '../lib/fiturMode';
import { useSession } from '../auth/useSession';
import { namaTampilan, peranTampilan } from '../lib/namaTampilan';
import { apiClient } from '../lib/apiClient';
import { GantiSandiWajib } from './GantiSandiWajib';
import { MenuAkun } from './MenuAkun';
import { PemberitahuanKeamanan, type TautanInternal } from './PemberitahuanKeamanan';
import { belumDibaca } from '../lib/pemberitahuan';
import { adaPerubahan, tandaiPerubahan } from '../lib/perubahanBelumDisimpan';
import type { Pemberitahuan, ProfilFaskes } from '../lib/profilFaskes';

const ROUTE_MAP: Record<string, string> = {
  '/monitoring-laras': 'Monitoring LARAS',
  '/monitoring-surat-kontrol': 'Monitoring Surat Kontrol',
  '/monitoring-kessan': 'Monitoring Kessan FKRTL',
  '/laras': 'Monitoring LARAS',
  '/kepatuhanfkrtl': 'Capaian Kepatuhan FKRTL',
  '/kepatuhan-fkrtl': 'Capaian Kepatuhan FKRTL',
  '/antrolfkrtl': 'Pemanfaatan Antrol FKRTL',
  '/antrol-fkrtl': 'Pemanfaatan Antrol FKRTL',
  '/kepatuhanfktp': 'Capaian Kepatuhan FKTP',
  '/kepatuhan-fktp': 'Capaian Kepatuhan FKTP',
  '/integration': 'Integration',
  '/logs': 'Logs',
  '/validation-rules': 'Validation Rules',
  '/pengguna-fkrtl': 'Pengguna FKRTL',
  '/pengguna-internal': 'Pengguna Internal',
  '/pengaturan-akun': 'Pengaturan akun',
  '/profil-faskes': 'Profil faskes',
  '/home': 'Home',
  '/': 'Home',
};

const MENU_TO_ROUTE: Record<string, string> = {
  'Monitoring LARAS': '/monitoring-laras',
  'Monitoring Surat Kontrol': '/monitoring-surat-kontrol',
  'Monitoring Kessan FKRTL': '/monitoring-kessan',
  'Capaian Kepatuhan FKRTL': '/kepatuhanfkrtl',
  'Pemanfaatan Antrol FKRTL': '/antrolfkrtl',
  'Capaian Kepatuhan FKTP': '/kepatuhanfktp',
  'Integration': '/integration',
  'Logs': '/logs',
  'Validation Rules': '/validation-rules',
  'Pengguna FKRTL': '/pengguna-fkrtl',
  'Pengguna Internal': '/pengguna-internal',
  'Pengaturan akun': '/pengaturan-akun',
  'Profil faskes': '/profil-faskes',
  'Home': '/home',
};

const getMenuFromCurrentPath = (): string => {
  if (typeof window === 'undefined') return 'Home';
  const path = window.location.pathname.toLowerCase().replace(/\/+$/, '') || '/';
  if (path.includes('kepatuhanfkrtl') || path.includes('kepatuhan-fkrtl')) {
    return 'Capaian Kepatuhan FKRTL';
  }
  // Alamat akar dan alamat yang tidak dikenal membuka Beranda (keputusan CEO 2026-11-13).
  return ROUTE_MAP[path] || 'Home';
};


const sections = [
  { label: 'Pemantauan', items: [['Home', 'Beranda'], ['Pemanfaatan Antrol FKRTL', 'Antrean online FKRTL'], ['Capaian Kepatuhan FKTP', 'Antrean online FKTP'], ['Monitoring LARAS', 'Monitoring LARAS'], ['Monitoring Surat Kontrol', 'Monitoring Surat Kontrol'], ['Monitoring Kessan FKRTL', 'Monitoring Kessan FKRTL']] },
  { label: 'Laporan', items: [['Capaian Kepatuhan FKRTL', 'Kepatuhan FKRTL']] },
  { label: 'Administrasi', items: [['Integration', 'Integrasi data'], ['Logs', 'Log aktivitas'], ['Pengguna FKRTL', 'Pengguna FKRTL'], ['Pengguna Internal', 'Pengguna Internal'], ['Validation Rules', 'Pengaturan']] },
  // Tampil di menu chip nama, bukan di sidebar. Pengaturan akun hanya di mode bff, Profil faskes hanya untuk Petugas RS
  // di mode lama; lihat lib/fiturMode.ts dan lib/izinPeran.ts.
  { label: 'Akun', items: [['Profil faskes', 'Profil faskes'], ['Pengaturan akun', 'Pengaturan akun']] },
];
const labelFor = (menu: string) => sections.flatMap(section => section.items).find(([key]) => key === menu)?.[1] || menu;

const navPaths: Record<string, string> = {
  'Monitoring LARAS': 'M12 8v4l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0',
  'Monitoring Surat Kontrol': 'M8 2v4m8-4v4M3 10h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm4 11 2 2 4-4',
  Home: 'M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1Z',
  'Pemanfaatan Antrol FKRTL': 'M4 6h16M4 12h10M4 18h6m7-4 4 4-4 4',
  'Capaian Kepatuhan FKRTL': 'M4 21V7h16v14M9 7V3h6v4M9 12h6m-3-3v6M8 21v-3h8v3',
  'Capaian Kepatuhan FKTP': 'M4 20h16M7 16v-5m5 5V4m5 12V8',
  User: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m14-17a4 4 0 0 1 0 8m6 9v-2a4 4 0 0 0-3-3.87M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  'Pengguna FKRTL': 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m14-17a4 4 0 0 1 0 8m6 9v-2a4 4 0 0 0-3-3.87M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  'Pengguna Internal': 'M12 3 4 6v5c0 5 3.5 8.5 8 10 4.5-1.5 8-5 8-10V6Zm0 6a2 2 0 1 0 0 4 2 2 0 0 0 0-4Zm-3.5 8a3.5 3.5 0 0 1 7 0',
  Logs: 'M12 8v4l3 2M3 12a9 9 0 1 0 3-6.7M3 3v5h5',
  Integration: 'M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-2 2m3 6a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l2-2',
  'Validation Rules': 'M12 3 3 7v5c0 5 9 9 9 9s9-4 9-9V7Zm-4 9 3 3 5-6',
  'Pengaturan akun': 'M7 11V7a5 5 0 0 1 10 0v4M5 11h14v10H5Zm7 4v2',
  'Profil faskes': 'M4 21V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16m0-10h2a2 2 0 0 1 2 2v8M2 21h20M8 7h4m-4 4h4m-4 4h4',
};
// Halaman dimuat saat dibuka, bukan semuanya di muatan pertama (audit UI/UX 2026-11-12, temuan 13).
const LaporanKepatuhanDashboard = resilientLazy(() => import('./LaporanKepatuhanDashboard').then(m => ({ default: m.LaporanKepatuhanDashboard })));
const PemanfaatanAntrolDashboard = resilientLazy(() => import('./PemanfaatanAntrolDashboard').then(m => ({ default: m.PemanfaatanAntrolDashboard })));
const FktpAntrolDashboard = resilientLazy(() => import('./FktpAntrolDashboard').then(m => ({ default: m.FktpAntrolDashboard })));
const MonitoringLarasDashboard = resilientLazy(() => import('./MonitoringLarasDashboard').then(m => ({ default: m.MonitoringLarasDashboard })));
const MonitoringSuratKontrolDashboard = resilientLazy(() => import('./MonitoringSuratKontrolDashboard').then(m => ({ default: m.MonitoringSuratKontrolDashboard })));
const MonitoringKessanDashboard = resilientLazy(() => import('./MonitoringKessanDashboard').then(m => ({ default: m.MonitoringKessanDashboard })));
const AuditLogView = resilientLazy(() => import('./AuditLogView').then(m => ({ default: m.AuditLogView })));
const DataIntegrationView = resilientLazy(() => import('./DataIntegrationView').then(m => ({ default: m.DataIntegrationView })));
const AdminSettings = resilientLazy(() => import('./AdminSettings').then(m => ({ default: m.AdminSettings })));
const PenggunaFkrtlView = resilientLazy(() => import('./PenggunaFkrtlView').then(m => ({ default: m.PenggunaFkrtlView })));
const PenggunaInternalView = resilientLazy(() => import('./PenggunaInternalView').then(m => ({ default: m.PenggunaInternalView })));
const PengaturanAkun = resilientLazy(() => import('./PengaturanAkun').then(m => ({ default: m.PengaturanAkun })));
const ProfilFaskesView = resilientLazy(() => import('./profilFaskes/ProfilFaskesView').then(m => ({ default: m.ProfilFaskesView })));

// Ikon berisi (bukan garis) dari MUI: RateReviewOutlined untuk Monitoring Kessan FKRTL (SPEK Kim).
const navIsi: Record<string, string> = {
  'Monitoring Kessan FKRTL': 'M20 2H4c-1.1 0-1.99.9-1.99 2L2 22l4-4h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2m0 14H5.17l-.59.59-.58.58V4h16zm-9.5-2H18v-2h-5.5zm3.86-5.87c.2-.2.2-.51 0-.71l-1.77-1.77c-.2-.2-.51-.2-.71 0L6 11.53V14h2.47z',
};

const NavIcon = ({ name }: { name: string }) => navIsi[name] ? <svg className="sapa-nav-icon" width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d={navIsi[name]} /></svg> : <svg className="sapa-nav-icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={navPaths[name] || navPaths.Home} /></svg>;

export const InsightTracerDashboard: React.FC = () => {
  const { user, logoutUser } = useAuthStore();
  const queryClient = useQueryClient();
  // Mode login menentukan menu yang tersedia: mode bff menyembunyikan menu yang memakai layanan akun lama.
  const { mode } = useSession();
  // Petugas RS dan Staf Internal yang masih memakai sandi awal harus menggantinya sebelum menu SAPA tampil. Status ini
  // dibaca dari layanan akun lama, jadi pemeriksaan hanya berjalan di mode lama (mode bff belum punya akun ini).
  const petugasRs = user?.role === 'Petugas RS' && mode !== 'bff';
  const akunDikelola = akunDikelolaSapa(user?.role) && mode !== 'bff';
  const statusAkun = useQuery<{ wajib_ganti_sandi: boolean; nonaktif?: boolean }, Error>({
    queryKey: ['akun-status', user?.id],
    queryFn: async ({ signal }) => (await apiClient.get('/api/v1/akun/status', { signal, timeout: 20000 })).data,
    enabled: akunDikelola, staleTime: Infinity, retry: 1,
  });
  // Pemberitahuan dan profil faskes baru dibaca setelah gerbang status akun lolos (server menolak sebelum itu).
  const petugasSiap = petugasRs && statusAkun.isSuccess && !statusAkun.data.nonaktif && !statusAkun.data.wajib_ganti_sandi;
  const pemberitahuan = useQuery<Pemberitahuan[], Error>({
    queryKey: ['pemberitahuan'],
    queryFn: async ({ signal }) => (await apiClient.get<Pemberitahuan[]>('/api/v1/profil-rs/notifikasi', { signal, timeout: 20000 })).data,
    enabled: petugasSiap, staleTime: 60 * 1000, retry: 1,
  });
  const jumlahPemberitahuan = belumDibaca(pemberitahuan.data).length;
  const sectionsBoleh = saringBagianMenu(sections, user?.role, mode);
  const itemAkun = sectionsBoleh.find(b => b.label === 'Akun')?.items ?? [];
  const { effectiveTheme, setTheme } = useThemeStore();
  // Super Admin (mode lama): nama tampilan dari Profil saya menggantikan nama akun login di chip.
  const superAdminAuth0 = user?.role === 'Super Admin' && mode !== 'bff';
  const kunciProfilAdmin = ['profil-admin', user?.id];
  const profilAdmin = useQuery<{ nama: string | null }, Error>({
    queryKey: kunciProfilAdmin,
    queryFn: async ({ signal }) => (await apiClient.get('/api/v1/profil-admin', { signal, timeout: 20000 })).data,
    enabled: superAdminAuth0, staleTime: Infinity, retry: 1, refetchOnWindowFocus: false,
  });
  const namaAkun = namaTampilan(user);
  const nama = profilAdmin.data?.nama || namaAkun;
  const peran = peranTampilan(user?.role);
  const [activeMenu, setActiveMenu] = useState(getMenuFromCurrentPath);
  // Kunci sama dengan halaman Profil faskes; galat sengaja diam (kartu pengingat saja yang tidak tampil).
  const profilRs = useQuery<ProfilFaskes, Error>({
    queryKey: ['profil-rs'],
    queryFn: async ({ signal }) => (await apiClient.get<ProfilFaskes>('/api/v1/profil-rs', { signal, timeout: 20000 })).data,
    // Semua halaman: nama faskes tampil di menu chip nama. Tanpa muat ulang saat jendela kembali fokus: 403 tercatat di audit.
    enabled: petugasSiap, staleTime: 30 * 1000, retry: 1, refetchOnWindowFocus: false,
  });
  useEffect(() => {
    // Alamat di bilah browser ikut menjadi /home saat yang tampil Beranda.
    if (activeMenu === 'Home' && window.location.pathname !== MENU_TO_ROUTE.Home) window.history.replaceState(window.history.state, '', MENU_TO_ROUTE.Home);
  }, [activeMenu]);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [showLogoutModal, setShowLogoutModal] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [menuTertunda, setMenuTertunda] = useState<string | null>(null);
  const [menuQuery, setMenuQuery] = useState('');
  const menuResults = sectionsBoleh.flatMap(section => section.items.map(([key, label]) => ({ key, label, group: section.label }))).filter(item => `${item.label} ${item.group}`.toLocaleLowerCase('id').includes(menuQuery.trim().toLocaleLowerCase('id')));
  const theme = useTheme();
  const desktop = useMediaQuery(theme.breakpoints.up('lg'));
  const [sidebarPinned, setSidebarPinned] = useState(false);
  const mainRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const handlePopState = () => {
      const tujuan = getMenuFromCurrentPath();
      setMobileMenuOpen(false);
      if (adaPerubahan() && tujuan !== 'Profil faskes') {
        // Tombol kembali sudah mengubah alamat: kembalikan dulu, pindah setelah dikonfirmasi.
        window.history.pushState({ menu: 'Profil faskes' }, '', MENU_TO_ROUTE['Profil faskes']);
        setMenuTertunda(tujuan);
        return;
      }
      setActiveMenu(tujuan);
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);
  useEffect(() => {
    const query = window.matchMedia(theme.breakpoints.up('lg').replace('@media ', ''));
    const closeMobileDrawer = () => { if (query.matches) setMobileMenuOpen(false); };
    query.addEventListener('change', closeMobileDrawer);
    return () => query.removeEventListener('change', closeMobileDrawer);
  }, [theme]);
  useEffect(() => {
    const onShortcut = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k' && !mobileMenuOpen && !showLogoutModal) { event.preventDefault(); setSearchOpen(open => !open); }
    };
    document.addEventListener('keydown', onShortcut);
    return () => document.removeEventListener('keydown', onShortcut);
  }, [mobileMenuOpen, showLogoutModal]);
  useEffect(() => {
    if (!searchOpen) return;
    const frame = requestAnimationFrame(() => document.getElementById('menu-search')?.focus());
    return () => cancelAnimationFrame(frame);
  }, [searchOpen]);
  const previousMenu = useRef(activeMenu);
  useEffect(() => {
    if (previousMenu.current === activeMenu) return;
    previousMenu.current = activeMenu;
    const frame = requestAnimationFrame(() => document.getElementById('workspace-content')?.focus());
    return () => cancelAnimationFrame(frame);
  }, [activeMenu]);
  // Ganti tema dengan mask lingkaran dari tombol yang diklik (View Transitions bawaan browser).
  const gantiTema = (event?: React.MouseEvent<HTMLElement>) => jalankanTransisi(
    () => setTheme(effectiveTheme === 'dark' ? 'light' : 'dark'), { jenis: 'tema', asal: titikDari(event) });
  const handleMenuSelect = (menuName: string) => {
    if (menuName !== activeMenu && adaPerubahan()) {
      setSearchOpen(false);
      setMobileMenuOpen(false);
      setMenuTertunda(menuName);
      return;
    }
    const ubah = () => {
      setActiveMenu(menuName);
      setSearchOpen(false);
      setMenuQuery('');
      setMobileMenuOpen(false);
    };
    // Objek bersama: sorotan menu aktif meluncur dari menu lama ke menu baru (View Transitions).
    if (menuName === activeMenu) ubah();
    else jalankanTransisi(ubah, { jenis: 'halaman' });
    if (typeof window !== 'undefined') {
      const targetPath = MENU_TO_ROUTE[menuName] || `/${menuName.toLowerCase().replace(/\s+/g, '-')}`;
      if (window.location.pathname !== targetPath) {
        window.history.pushState({ menu: menuName }, '', targetPath);
      }
    }
  };
  // Tautan internal: klik biasa pindah menu di tempat, klik tengah atau dengan tombol pengubah membuka tab baru.
  const tautanInternal = (key: string): TautanInternal => ({ href: MENU_TO_ROUTE[key], onClick: event => { if (event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) { event.preventDefault(); handleMenuSelect(key); } } });

  const navigation = <FloatingSidebar
    sections={sectionsBoleh.filter(b => b.label !== 'Akun')} routes={MENU_TO_ROUTE}
    activeMenu={activeMenu} onNavigate={handleMenuSelect}
    userName={nama} userRole={peran}
    dark={effectiveTheme === 'dark'} onToggleTheme={gantiTema}
    onSearch={() => { setMobileMenuOpen(false); setSearchOpen(true); }}
    mobile={!desktop} onClose={() => setMobileMenuOpen(false)}
    pinned={sidebarPinned} onTogglePin={() => setSidebarPinned(value => !value)} renderIcon={name => <NavIcon name={name} />}
  />;

  if (akunDikelola && statusAkun.isPending) return <KerangkaMemuat label="Memeriksa akun" />;
  if (akunDikelola && statusAkun.isError) return <Box component="main" sx={{ minHeight: '100dvh', display: 'grid', placeItems: 'center', p: 2 }}><Paper elevation={0} role="alert" sx={{ p: 4, borderRadius: 3, maxWidth: 440 }}><Typography variant="h3" component="h1" sx={{ mb: 1 }}>Akun belum dapat dicek</Typography><Typography color="text.secondary" sx={{ mb: 2 }}>Status akun Anda belum bisa dibaca. Coba lagi sebentar, atau hubungi Super Admin bila terus terjadi.</Typography><Stack direction="row" spacing={1.5}><Button variant="contained" onClick={() => void statusAkun.refetch()}>Coba lagi</Button><Button onClick={logoutUser}>Keluar</Button></Stack></Paper></Box>;
  if (akunDikelola && statusAkun.data?.nonaktif) return <Box component="main" sx={{ minHeight: '100dvh', display: 'grid', placeItems: 'center', p: 2 }}><Paper elevation={0} role="alert" sx={{ p: 4, borderRadius: 3, maxWidth: 440 }}><Typography variant="h3" component="h1" sx={{ mb: 1 }}>Akun dinonaktifkan</Typography><Typography color="text.secondary" sx={{ mb: 2 }}>Akun Anda tidak bisa membuka SAPA. Hubungi Super Admin bila akun ini masih diperlukan.</Typography><Button variant="contained" onClick={logoutUser}>Keluar</Button></Paper></Box>;
  if (akunDikelola && statusAkun.data?.wajib_ganti_sandi) return <GantiSandiWajib nama={nama} onKeluar={logoutUser} onSelesai={() => {
    queryClient.setQueryData(['akun-status', user?.id], { wajib_ganti_sandi: false });
    void queryClient.invalidateQueries({ predicate: q => q.queryKey[0] !== 'akun-status' });
    handleMenuSelect('Home');
  }} />;

  return <Box className="berry-shell sapa-reference-shell" data-sidebar-pinned={sidebarPinned} sx={{ display: 'flex', minHeight: '100dvh', bgcolor: 'background.paper' }}>
    <a href="#workspace-content" className="skip-link">Langsung ke konten</a>
    <AppBar enableColorOnDark position="fixed" color="inherit" elevation={0} sx={{ bgcolor: 'background.paper', zIndex: theme.zIndex.appBar, left: { xs: 0, lg: sidebarPinned ? 312 : 132 }, width: { xs: '100%', lg: `calc(100% - ${sidebarPinned ? 312 : 132}px)` }, transition: 'left 220ms ease, width 220ms ease' }}>
      <Toolbar sx={{ minHeight: { xs: 72, lg: 88 }, gap: 2, px: { xs: 2, lg: 3 } }}>
        <Box sx={{ display: { xs: 'none', lg: 'flex' }, alignItems: 'center', gap: 1.5, flexShrink: 0 }}><Box component="img" className="sapa-logo sapa-logo--header" src="/logo-sapa-yanfaskes-v2-128.png" alt="" sx={{ width: 42, height: 42 }} /><Box><Typography variant="h4" component="p">SAPA Yanfaskes</Typography><Typography variant="caption" color="text.secondary">BPJS Kesehatan</Typography></Box></Box>
        <IconButton aria-label="Buka navigasi" aria-expanded={mobileMenuOpen} aria-controls="workspace-navigation" onClick={() => setMobileMenuOpen(true)} sx={{ display: { lg: 'none' }, bgcolor: 'secondary.light', color: 'secondary.main', borderRadius: 2 }}><IconMenu2 size={20} /></IconButton>
        <Button aria-label="Cari menu" onClick={() => setSearchOpen(true)} startIcon={<IconSearch size={20} />} color="inherit" sx={{ bgcolor: 'background.default', color: 'text.secondary', border: 1, borderColor: 'divider', minWidth: { xs: 0, sm: 200 }, justifyContent: 'flex-start', display: { xs: 'none', sm: 'inline-flex' } }}>Cari menu<Typography component="kbd" variant="caption" sx={{ ml: 'auto' }}>⌘ K</Typography></Button>
        <Box sx={{ flexGrow: 1 }} />
        <IconButton aria-label="Cari menu" onClick={() => setSearchOpen(true)} sx={{ display: { sm: 'none' } }}><IconSearch size={20} /></IconButton>
        <IconButton aria-label={effectiveTheme === 'dark' ? 'Aktifkan tema terang' : 'Aktifkan tema gelap'} onClick={gantiTema} className="sapa-ikon-tukar" sx={{ color: 'secondary.main', bgcolor: 'secondary.light', borderRadius: 2 }}>{effectiveTheme === 'dark' ? <IconSun size={20} /> : <IconMoon size={20} />}</IconButton>
        <MenuAkun nama={nama} email={user?.email ?? ''} peran={peran} namaFaskes={profilRs.data?.faskes.nama_ppk} item={itemAkun} jumlahPemberitahuan={jumlahPemberitahuan}
          href={key => MENU_TO_ROUTE[key]} onPilih={handleMenuSelect}
          profilSaya={superAdminAuth0 && !profilAdmin.isError ? { kunci: kunciProfilAdmin, namaTersimpan: profilAdmin.data?.nama ?? null, namaAkun, memuat: !profilAdmin.isSuccess } : undefined} onKeluar={() => setShowLogoutModal(true)} />
      </Toolbar>
    </AppBar>
    {desktop ? navigation : <Drawer variant="temporary" open={mobileMenuOpen} onClose={() => setMobileMenuOpen(false)} slotProps={{ paper: { sx: { width: 'min(264px, 100vw)', border: 0, bgcolor: 'transparent', backgroundImage: 'none', boxShadow: 'none' } } }}>{navigation}</Drawer>}
    <Box ref={mainRef} className="berry-workspace" sx={{ flex: 1, minWidth: 0, mt: { xs: 9, lg: 11 }, mr: { xs: 1, sm: 2.5 }, ml: { xs: 1, lg: sidebarPinned ? '312px' : '132px' }, transition: 'margin-left 220ms ease', mb: 0, bgcolor: 'background.default', borderRadius: 'var(--radius-panel, 12px) var(--radius-panel, 12px) 0 0', p: { xs: 2, sm: 2.5 } }}>
      <Box sx={{ mb: 2.5 }}><Typography variant="caption" component="p" color="text.secondary">Ruang kerja / {sections.find(section => section.items.some(([key]) => key === activeMenu))?.label || 'Modul'} / {labelFor(activeMenu)}</Typography></Box>
      <main id="workspace-content" tabIndex={-1} className="berry-canvas">
        {petugasSiap && <PemberitahuanKeamanan daftar={pemberitahuan.data} tautanProfil={activeMenu === 'Profil faskes' ? undefined : tautanInternal('Profil faskes')} />}
        {/* Kunci di sini, bukan di <main>, supaya banner tidak dipasang dan diumumkan ulang tiap pindah menu. */}
        <Box key={activeMenu}><Suspense fallback={<KerangkaMemuat label={`Memuat ${labelFor(activeMenu)}`} />}>
        {!menuTersedia(activeMenu, mode) ? <Paper component="section" elevation={0} sx={{ p: 4, borderRadius: 3 }}><Typography variant="h2" component="h1" sx={{ mb: 2 }}>{labelFor(activeMenu)}</Typography><Typography color="text.secondary">{pesanMenuTidakTersedia(activeMenu, mode)}</Typography></Paper> : !menuBoleh(activeMenu, user?.role) ? <Paper component="section" elevation={0} sx={{ p: 4, borderRadius: 3 }}><Typography variant="h2" component="h1" sx={{ mb: 2 }}>{labelFor(activeMenu)}</Typography><Typography color="text.secondary">Akun Anda tidak memiliki izin untuk membuka menu ini.</Typography></Paper> : activeMenu === 'Monitoring LARAS' ? <MonitoringLarasDashboard /> : activeMenu === 'Monitoring Surat Kontrol' ? <MonitoringSuratKontrolDashboard /> : activeMenu === 'Monitoring Kessan FKRTL' ? <MonitoringKessanDashboard /> : activeMenu === 'Capaian Kepatuhan FKRTL' ? <LaporanKepatuhanDashboard /> : activeMenu === 'Pemanfaatan Antrol FKRTL' ? <PemanfaatanAntrolDashboard /> : activeMenu === 'Capaian Kepatuhan FKTP' ? <FktpAntrolDashboard /> : activeMenu === 'Logs' ? <AuditLogView /> : activeMenu === 'Integration' ? <DataIntegrationView /> : activeMenu === 'Validation Rules' ? <AdminSettings /> : activeMenu === 'Pengguna FKRTL' ? <PenggunaFkrtlView /> : activeMenu === 'Pengguna Internal' ? <PenggunaInternalView /> : activeMenu === 'Pengaturan akun' ? <PengaturanAkun /> : activeMenu === 'Profil faskes' ? <ProfilFaskesView /> : activeMenu === 'Home' ? <Box className="sapa-page berry-home">
          <Paper elevation={0} sx={{ p: { xs: 3, md: 4 }, mb: 3, borderRadius: 3, bgcolor: 'secondary.dark', color: 'common.white' }}>
            <Typography variant="overline" sx={{ color: 'inherit', opacity: 0.85 }}>Ruang kendali layanan</Typography>
            <Typography variant="h1" component="h1" sx={{ color: 'inherit', my: 2, maxWidth: '24ch', overflowWrap: 'anywhere' }}>Selamat datang, {nama.split(' ')[0]}</Typography>
            <Typography sx={{ maxWidth: '65ch', mb: 3 }}>Telusuri capaian fasilitas kesehatan dan temukan hal yang perlu mendapat perhatian.</Typography>
            <Button variant="contained" color="inherit" href="/kepatuhanfkrtl" onClick={event => { if (event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) { event.preventDefault(); handleMenuSelect('Capaian Kepatuhan FKRTL'); } }} sx={{ bgcolor: 'background.paper', color: 'text.primary', boxShadow: 'none', '&:hover': { bgcolor: 'background.default' } }}>Buka kepatuhan FKRTL</Button>
          </Paper>
          {petugasSiap && (profilRs.data?.lengkap === false || jumlahPemberitahuan > 0) && <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, gap: 3, mb: 3 }}>
            {profilRs.data?.lengkap === false && <Paper component="section" elevation={0} aria-labelledby="pengingat-profil" sx={{ p: 3, borderRadius: 3 }}><Typography id="pengingat-profil" variant="h3" component="h2" sx={{ mb: 1 }}>Profil faskes belum lengkap</Typography><Typography color="text.secondary" sx={{ mb: 2 }}>Lengkapi nama dan nomor HP PIC serta email faskes. Data ini dipakai bila akun petugas perlu dipulihkan.</Typography><Button variant="contained" {...tautanInternal('Profil faskes')}>Lengkapi profil</Button></Paper>}
            {jumlahPemberitahuan > 0 && <Paper component="section" elevation={0} aria-labelledby="pengingat-pemberitahuan" sx={{ p: 3, borderRadius: 3 }}><Typography id="pengingat-pemberitahuan" variant="h3" component="h2" sx={{ mb: 1 }}>Ada {jumlahPemberitahuan} pemberitahuan keamanan</Typography><Typography color="text.secondary" sx={{ mb: 2 }}>Periksa apakah kejadian pada profil faskes ini memang permintaan faskes Anda.</Typography><Button {...tautanInternal('Profil faskes')}>Lihat</Button></Paper>}
          </Box>}
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, gap: 3, mb: 3 }}>
            {[['Pemanfaatan Antrol FKRTL','Antrean online FKRTL','Pahami pemanfaatan antrean rumah sakit, dari fasilitas hingga poliklinik.'],['Capaian Kepatuhan FKTP','Antrean online FKTP','Tinjau pemanfaatan antrean online fasilitas kesehatan tingkat pertama.']].filter(([key]) => menuBoleh(key, user?.role)).map(([key,label,description]) => <Paper key={key} elevation={0} sx={{ p: 3, borderRadius: 3 }}><Avatar variant="rounded" sx={{ bgcolor: 'primary.light', color: 'primary.dark', mb: 2 }}><NavIcon name={key} /></Avatar><Typography variant="h3" component="h2" sx={{ mb: 1 }}>{label}</Typography><Typography color="text.secondary" sx={{ mb: 2 }}>{description}</Typography><Button href={MENU_TO_ROUTE[key]} onClick={event => { if (event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) { event.preventDefault(); handleMenuSelect(key); } }}>Buka laporan</Button></Paper>)}
          </Box>
          <Paper component="section" elevation={0} aria-label="Panduan membaca laporan" sx={{ p: 3, borderRadius: 3 }}><Typography variant="h3" component="h2" sx={{ mb: 3 }}>Alur pemantauan</Typography><Stack spacing={3} direction={{ xs: 'column', md: 'row' }}>{[['Pilih konteks','Tentukan periode dan fasilitas melalui filter laporan.'],['Telusuri capaian','Baca indikator bersama grafik dan rincian sumbernya.'],['Siapkan tindak lanjut','Gunakan hasil ekspor yang tersedia untuk pembahasan berikutnya.']].map(([title,description],index) => <Box key={title} sx={{ flex: 1 }}><Avatar sx={{ bgcolor: 'secondary.light', color: 'secondary.main', mb: 1.5 }}>{index + 1}</Avatar><Typography component="h3" variant="h4" sx={{ mb: 1 }}>{title}</Typography><Typography color="text.secondary" variant="body2">{description}</Typography></Box>)}</Stack></Paper>
        </Box> : <Paper component="section" elevation={0} sx={{ p: 4, borderRadius: 3 }}><Typography variant="h2" component="h1" sx={{ mb: 2 }}>{labelFor(activeMenu)}</Typography><Typography variant="h4" component="h2" sx={{ mb: 1 }}>Modul belum tersedia</Typography><Typography color="text.secondary" sx={{ mb: 3 }}>Modul ini belum memiliki data atau fungsi yang dapat digunakan.</Typography><Button variant="contained" onClick={() => handleMenuSelect('Home')}>Kembali ke beranda</Button></Paper>}

        </Suspense></Box>
      </main>
    </Box>
    {searchOpen && <AdminDialog label="Cari menu" onClose={() => { setSearchOpen(false); setMenuQuery(''); }}><Box sx={{ p: { xs: 2, sm: 3 } }}><Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 2 }}><Typography component="h2" variant="h3">Cari menu</Typography><IconButton aria-label="Tutup pencarian" onClick={() => setSearchOpen(false)}><IconX size={20} /></IconButton></Stack><TextField fullWidth id="menu-search" label="Nama menu" type="search" value={menuQuery} onChange={event => setMenuQuery(event.target.value)} placeholder="Kepatuhan, antrean, integrasi…" autoComplete="off" /><Typography role="status" variant="caption" color="text.secondary" sx={{ display: 'block', my: 2 }}>{menuResults.length} menu ditemukan</Typography><List component="nav" aria-label="Hasil pencarian menu">{menuResults.map(item => <ListItemButton component="a" key={item.key} href={MENU_TO_ROUTE[item.key]} onClick={event => { if (event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) { event.preventDefault(); handleMenuSelect(item.key); } }} sx={{ borderRadius: 2 }}><ListItemIcon><NavIcon name={item.key} /></ListItemIcon><ListItemText primary={item.label} secondary={item.group} /></ListItemButton>)}</List>{menuResults.length === 0 && <Typography color="text.secondary">Tidak ada menu yang cocok. Coba kata lain, seperti “kepatuhan”.</Typography>}</Box></AdminDialog>}
    <Dialog open={menuTertunda !== null} onClose={() => setMenuTertunda(null)} aria-labelledby="buang-perubahan-judul" maxWidth="xs" fullWidth>
      <DialogTitle id="buang-perubahan-judul">Buang perubahan yang belum disimpan?</DialogTitle>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button autoFocus onClick={() => setMenuTertunda(null)} sx={{ minHeight: 44 }}>Tetap di sini</Button>
        <Button color="error" variant="contained" onClick={() => { tandaiPerubahan(false); setMenuTertunda(null); if (menuTertunda) handleMenuSelect(menuTertunda); }} sx={{ minHeight: 44 }}>Buang</Button>
      </DialogActions>
    </Dialog>
    {showLogoutModal && <AdminDialog label="Keluar dari SAPA?" deskripsiId="logout-description" onClose={() => setShowLogoutModal(false)}><div className="sapa-dialog"><p className="sapa-eyebrow">AKUN PENGGUNA</p><h2 id="logout-title">Keluar dari SAPA?</h2><p id="logout-description" className="sapa-description">{adaPerubahan() && 'Perubahan profil faskes yang belum disimpan akan hilang. '}Sesi kerja Anda akan berakhir. Masuk kembali untuk melanjutkan pemantauan layanan.</p><div className="sapa-dialog-actions"><AnimatedButton className="sapa-button sapa-button-secondary" onClick={() => setShowLogoutModal(false)}>Batal</AnimatedButton><AnimatedButton className="sapa-button sapa-button-danger" onClick={() => {
                  logoutUser();
                  setShowLogoutModal(false);
}}>Keluar dari akun</AnimatedButton></div></div></AdminDialog>}
    <HeroUIAssistant onNavigate={handleMenuSelect} />
  </Box>;
};
