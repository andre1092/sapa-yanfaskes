import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Auth0Provider, PopupCancelledError, PopupOpenError, PopupTimeoutError, useAuth0 } from '@auth0/auth0-react';
import { useAuthStore } from '../store/authStore';
import { akunBerganti, mapAuth0User, masukUlangDiPopup, registerAuthSession, safeReturnTo, tokenMilikAkun, tujuanMasukUlang } from './session';
import { alamatSetelahMasuk, tujuanSetelahMasuk } from '../lib/halamanAwal';

import { Context, type HasilMasukUlang } from './useSession';

// Mode login lama (SPA Auth0). Modul ini hanya dimuat lewat import() dinamis saat
// GET /api/v1/auth/mode menjawab bff=false, sehingga SDK Auth0 tidak ikut di mode bff.

function SessionBridge({ children }: { children: ReactNode }) {
  const { isLoading, isAuthenticated, user, error, loginWithRedirect, getAccessTokenSilently, getAccessTokenWithPopup, getIdTokenClaims, logout } = useAuth0();
  const queryClient = useQueryClient();
  const [loginError, setLoginError] = useState<string | null>(null);
  // Layout effect: pelanggan authStore di children (asisten) harus sempat mengakhiri sesi akun lama sebelum dilepas.
  useLayoutEffect(() => {
    const mappedUser = !isLoading && isAuthenticated && user ? mapAuth0User(user, import.meta.env.VITE_AUTH0_ROLES_CLAIM || 'https://sapa-yanfaskes.com/roles') : null;
    useAuthStore.getState().syncSession(mappedUser);
    if (!mappedUser) return;
    return registerAuthSession(() => tokenMilikAkun({
      sub: user?.sub, ambilToken: () => getAccessTokenSilently(), subSekarang: async () => (await getIdTokenClaims())?.sub,
    }), () => {
      void logout({ logoutParams: { returnTo: window.location.origin } }).catch(() => {
        setLoginError('Gagal mengakhiri sesi. Coba masuk lalu keluar kembali.');
      });
    });
  }, [isLoading, isAuthenticated, user, getAccessTokenSilently, getIdTokenClaims, logout]);
  // Akun bisa berganti kapan saja, juga tanpa lewat masukUlang di bawah (popup terlambat, login di tab lain). Satu render
  // tanpa children melepas semua isi layar akun lama (PIN, dialog, draf); cache dikosongkan sebelum layar akun baru dipasang.
  const sub = isAuthenticated ? user?.sub : undefined;
  const [pemilik, setPemilik] = useState(sub);
  const berganti = !isLoading && akunBerganti(pemilik, sub);
  const tujuanUlang = useRef<string | null>(null);
  useEffect(() => {
    if (isLoading) return;
    if (berganti) {
      queryClient.clear();
      const tujuan = tujuanUlang.current;
      tujuanUlang.current = null;
      // Login ulang yang sedang berjalan dipakai akun lain: layar berikutnya membaca penanda ini lalu menampilkan pesannya.
      if (sub && tujuan?.startsWith(`${window.location.pathname}?`)) window.history.replaceState(window.history.state, '', tujuanMasukUlang(tujuan, pemilik, sub));
    }
    setPemilik(sub);
  }, [isLoading, berganti, pemilik, sub, queryClient]);
  const login = async () => {
    setLoginError(null);
    try {
      await loginWithRedirect({ appState: { returnTo: safeReturnTo(tujuanSetelahMasuk(`${window.location.pathname}${window.location.search}${window.location.hash}`)) } });
    } catch { setLoginError('Tidak dapat membuka layanan masuk. Periksa koneksi lalu coba kembali.'); }
  };
  // Popup lewat getAccessTokenWithPopup, bukan loginWithPopup: yang terakhir menelan galat dan membuat sesi tampak memuat.
  const masukUlang = async (kembaliKe: string): Promise<HasilMasukUlang> => {
    const authorizationParams = { prompt: 'login' as const, max_age: 0 };
    tujuanUlang.current = safeReturnTo(kembaliKe);
    try {
      const hasil = await masukUlangDiPopup({
        subLama: user?.sub,
        buka: () => getAccessTokenWithPopup({ authorizationParams }, { timeoutInSeconds: 300 }),
        subBaru: async () => (await getIdTokenClaims())?.sub,
      });
      if (hasil === 'berhasil') tujuanUlang.current = null;
      return hasil;
    } catch (galat) {
      tujuanUlang.current = null;
      // Popup yang dibiarkan terbuka masih bisa dipakai masuk, padahal hasilnya sudah tidak ditunggu.
      if (galat instanceof PopupTimeoutError) galat.popup.close();
      if (galat instanceof PopupCancelledError) return 'dibatalkan';
      if (!(galat instanceof PopupOpenError)) return 'gagal';
    }
    try {
      await loginWithRedirect({ appState: { returnTo: safeReturnTo(kembaliKe), subLama: user?.sub ?? '' }, authorizationParams });
      return 'diblokir';
    } catch { return 'gagal'; }
  };
  const authenticated = isAuthenticated && Boolean(user?.sub);
  const profil = authenticated && user ? { nama: user.name || user.nickname, email: user.email, foto: user.picture } : null;
  return <Context.Provider value={{
    ready: !isLoading, authenticated, configured: true,
    error: loginError || (error ? 'Sesi masuk tidak dapat diverifikasi. Silakan coba masuk kembali.' : null), login,
    mode: 'auth0', muatUlang: async () => authenticated, profil, masukUlang,
  }}>{berganti ? null : children}</Context.Provider>;
}

export default function SesiAuth0({ children }: { children: ReactNode }) {
  const domain = import.meta.env.VITE_AUTH0_DOMAIN?.trim();
  const clientId = import.meta.env.VITE_AUTH0_CLIENT_ID?.trim();
  const audience = import.meta.env.VITE_AUTH0_AUDIENCE?.trim();
  if (!domain || !clientId || !audience) return <Context.Provider value={{ ready: true, authenticated: false, configured: false, error: 'Layanan masuk belum dikonfigurasi. Hubungi administrator SAPA.', login: async () => {}, mode: 'auth0', muatUlang: async () => false, profil: null }}>{children}</Context.Provider>;
  return <Auth0Provider domain={domain} clientId={clientId} cacheLocation="memory" authorizationParams={{ redirect_uri: window.location.origin, audience, scope: 'openid profile email' }} onRedirectCallback={(state, user) => {
    window.history.replaceState({}, document.title, tujuanMasukUlang(alamatSetelahMasuk(safeReturnTo(state?.returnTo)), state?.subLama, user?.sub));
  }}><SessionBridge>{children}</SessionBridge></Auth0Provider>;
}
