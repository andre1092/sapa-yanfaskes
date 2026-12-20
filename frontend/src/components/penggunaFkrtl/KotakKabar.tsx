import { useEffect, useRef, useState } from 'react';
import { Alert, Box } from '@mui/material';
import type { Kabar } from './jenis';

// Dialog di atasnya baru selesai menutup setelah sekitar 200 ms; sebelum itu wilayah ini masih aria-hidden.
const TUNGGU_DIALOG_MS = 300;
const LAMA_TAMPIL_MS = 6000;

/** Kabar di dalam drawer atau dialog. Snackbar di luar modal disembunyikan dari pembaca layar dan keyboard. */
export function KotakKabar({ kabar, onTutup }: { kabar: Kabar | null; onTutup: () => void }) {
  const wilayah = useRef<HTMLDivElement>(null);
  const [tampil, setTampil] = useState<Kabar | null>(null);
  useEffect(() => {
    if (!kabar) return;
    const muncul = setTimeout(() => setTampil(kabar), TUNGGU_DIALOG_MS);
    const hilang = kabar.jenis === 'success' ? setTimeout(onTutup, TUNGGU_DIALOG_MS + LAMA_TAMPIL_MS) : undefined;
    return () => { clearTimeout(muncul); clearTimeout(hilang); };
  }, [kabar, onTutup]);
  return <Box ref={wilayah} role="status" tabIndex={-1} sx={{ position: 'sticky', top: 0, zIndex: 2, outline: 'none' }}>
    {kabar && tampil === kabar && <Alert role="presentation" severity={kabar.jenis} variant="filled" sx={{ mb: 2, overflowWrap: 'anywhere' }}
      onClose={() => { wilayah.current?.focus(); onTutup(); }}>{kabar.teks}</Alert>}
  </Box>;
}
