import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import '@fontsource/poppins/400.css'
import '@fontsource/poppins/500.css'
import '@fontsource/poppins/600.css'
import '@fontsource/poppins/700.css'
import './index.css'
import { BerryThemeProvider } from './berry/BerryThemeProvider'
import App from './App.tsx'
import { AuthSessionProvider } from './auth/AuthSessionProvider'
import { useThemeStore } from './store/themeStore.ts'
import { VerifikasiManusia } from './components/VerifikasiManusia'
import { HalamanSiapkanAkun } from './components/HalamanSiapkanAkun'
import { KonfirmasiEmail } from './components/KonfirmasiEmail'
import { diHalamanKonfirmasiEmail, diHalamanSiapkanAkun } from './lib/halamanAwal'

// Log aktivitas contoh dari versi lama dibuang dari penyimpanan browser.
try {
  localStorage.removeItem('sapa-audit-logs');
} catch {
  // Penyimpanan browser tidak tersedia.
}

// Inisialisasi preferensi tema (Light/Dark/System)
useThemeStore.getState().initTheme()

// Bawaan react-query menahan mutasi saat luring lalu mengirimnya sendiri ketika daring (misalnya melihat atau me-reset PIN).
const queryClient = new QueryClient({ defaultOptions: { mutations: { networkMode: 'always' } } })

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      {/* /verifikasi dibuka di tengah login Auth0, sebelum ada sesi SAPA: tanpa AuthSessionProvider,
          supaya tidak memicu silent auth yang akan ditolak Action. /siapkan-akun (akun lokal) juga dibuka
          tanpa sesi; halaman itu sendiri menanyakan ke server apakah penyiapan tersedia. /konfirmasi-email
          dibuka dari email oleh pemilik kotak surat yang belum tentu punya akun SAPA. */}
      <BerryThemeProvider>{window.location.pathname === '/verifikasi' ? <VerifikasiManusia />
        : diHalamanSiapkanAkun(window.location.pathname) ? <HalamanSiapkanAkun />
        : diHalamanKonfirmasiEmail(window.location.pathname) ? <KonfirmasiEmail />
        : <AuthSessionProvider><App /></AuthSessionProvider>}</BerryThemeProvider>
    </QueryClientProvider>
  </StrictMode>,
)
