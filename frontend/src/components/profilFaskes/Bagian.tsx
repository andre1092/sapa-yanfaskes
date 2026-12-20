import { useId, useState, type ReactNode, type Ref } from 'react';
import { Box, Button, IconButton, InputAdornment, Paper, TextField, Typography } from '@mui/material';
import { IconEye, IconEyeOff, IconLock } from '@tabler/icons-react';

export function Kartu({ judul, children }: { judul: string; children: ReactNode }) {
  const id = useId();
  return <Paper component="section" elevation={0} aria-labelledby={id} sx={{ p: { xs: 2, sm: 3 }, borderRadius: 3 }}>
    <Typography id={id} variant="h3" component="h2" sx={{ mb: 2 }}>{judul}</Typography>
    {children}
  </Paper>;
}

export function Gembok() {
  return <InputAdornment position="end"><IconLock size={16} aria-hidden="true" /></InputAdornment>;
}

type PropsBidangPin = {
  label: string; nilai: string; onUbah: (nilai: string) => void; galat?: string; bantuan?: string;
  nonaktif?: boolean; autoFocus?: boolean; autoComplete?: 'off' | 'new-password'; inputRef?: Ref<HTMLInputElement>;
};

export function BidangPin({ label, nilai, onUbah, galat, bantuan, nonaktif, autoFocus, autoComplete = 'off', inputRef }: PropsBidangPin) {
  const [tampil, setTampil] = useState(false);
  return <TextField
    label={label} type={tampil ? 'text' : 'password'} required fullWidth value={nilai} onChange={event => onUbah(event.target.value)}
    error={Boolean(galat)} helperText={galat || bantuan} disabled={nonaktif} autoFocus={autoFocus} autoComplete={autoComplete} inputRef={inputRef}
    slotProps={{
      htmlInput: { inputMode: 'numeric', maxLength: 6 },
      input: { endAdornment: <InputAdornment position="end"><IconButton edge="end" aria-label={`Tampilkan ${label}`} aria-pressed={tampil} disabled={nonaktif} onClick={() => setTampil(t => !t)}>{tampil ? <IconEyeOff size={18} /> : <IconEye size={18} />}</IconButton></InputAdornment> },
    }}
  />;
}

export function LupaPin() {
  const [buka, setBuka] = useState(false);
  return <Box>
    <Button type="button" aria-expanded={buka} onClick={() => setBuka(b => !b)} sx={{ minHeight: 44, px: 1, ml: -1 }}>Lupa PIN?</Button>
    <Box role="status">{buka && <Typography variant="body2" color="text.secondary">Minta Super Admin SAPA me-reset PIN, lalu buat PIN baru.</Typography>}</Box>
  </Box>;
}
