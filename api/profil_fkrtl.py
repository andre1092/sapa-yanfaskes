"""PIN profil RS (FKRTL): disimpan terenkripsi AES-256-GCM, bisa dilihat Super Admin dengan audit dan notifikasi.

Tabel berada di Postgres audit log (AUDIT_DB_DATABASE_URL), sehingga melihat PIN menulis baris audit, notifikasi
untuk RS, dan kuota dalam satu transaksi: bila salah satunya gagal, PIN tidak keluar.

Kunci di env SAPA_PIN_KEY (base64, tepat 32 byte), dipasang pemilik di Vercel Production, dengan nomor versi
di SAPA_PIN_KEY_VERSI (bawaan 1; masuk ke AAD dan kolom pin_versi). Rotasi: kunci baru dengan versi lebih tinggi,
kunci lama di SAPA_PIN_KEY_LAMA (hanya untuk dekripsi). PIN dienkripsi ulang saat dilihat atau diverifikasi, dan
enkripsi_ulang_semua() menuntaskan sisanya; setelah sisa 0, SAPA_PIN_KEY_LAMA boleh dicabut.
Tanpa kunci sah atau tanpa DSN fitur ini menolak (PinTidakSiap, 503).
"""
import base64
import hashlib
import hmac
import os
import re
import secrets

try:
    from . import audit_log
except ImportError:
    import audit_log

KUNCI_ENV = "SAPA_PIN_KEY"
KUNCI_LAMA_ENV = "SAPA_PIN_KEY_LAMA"
VERSI_ENV = "SAPA_PIN_KEY_VERSI"
BATAS_SALAH = 5
LAMA_KUNCI = "15 minutes"
KUNCI_PER_HARI_TETAP = 3
BATAS_LIHAT_PER_JAM = 10
BATAS_NOTIFIKASI = 50
LOGO_MAKS = 100 * 1024
TOKEN_BERLAKU = "30 minutes"
JEDA_KIRIM_DETIK = 60
BATAS_KIRIM_PER_JAM = 5

SKEMA_SQL = """
CREATE TABLE IF NOT EXISTS profil_fkrtl (
    kode_ppk TEXT PRIMARY KEY,
    pin_enc BYTEA,
    pin_nonce BYTEA,
    pin_versi INTEGER,
    pin_gagal INTEGER NOT NULL DEFAULT 0,
    pin_kunci_sampai TIMESTAMPTZ,
    pin_riwayat_kunci TIMESTAMPTZ[] NOT NULL DEFAULT '{}',
    pin_kunci_tetap BOOLEAN NOT NULL DEFAULT false,
    diubah_pada TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Kolom profil diubah SEBELUM DDL notifikasi: urutan kunci skema (profil_fkrtl lalu notifikasi_fkrtl) sama dengan
-- transaksi biasa (baris profil lalu INSERT notifikasi), sehingga cold start tidak deadlock dengan permintaan berjalan.
-- ALTER hanya bila ada kolom yang belum ada: ALTER selalu mengambil ACCESS EXCLUSIVE, walau IF NOT EXISTS.
DO $$ BEGIN
    IF (SELECT count(*) FROM information_schema.columns WHERE table_schema = current_schema()
        AND table_name = 'profil_fkrtl' AND column_name IN ('logo', 'logo_tipe', 'pic_nama', 'pic_hp', 'pic_email', 'email_faskes', 'profil_versi', 'profil_diubah_pada', 'profil_diubah_oleh', 'pic_diubah_oleh')) < 10 THEN
        ALTER TABLE profil_fkrtl ADD COLUMN IF NOT EXISTS logo BYTEA;
        ALTER TABLE profil_fkrtl ADD COLUMN IF NOT EXISTS logo_tipe TEXT;
        ALTER TABLE profil_fkrtl ADD COLUMN IF NOT EXISTS pic_nama TEXT;
        ALTER TABLE profil_fkrtl ADD COLUMN IF NOT EXISTS pic_hp TEXT;
        ALTER TABLE profil_fkrtl ADD COLUMN IF NOT EXISTS pic_email TEXT;
        ALTER TABLE profil_fkrtl ADD COLUMN IF NOT EXISTS email_faskes TEXT;
        ALTER TABLE profil_fkrtl ADD COLUMN IF NOT EXISTS profil_versi INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE profil_fkrtl ADD COLUMN IF NOT EXISTS profil_diubah_pada TIMESTAMPTZ;
        ALTER TABLE profil_fkrtl ADD COLUMN IF NOT EXISTS profil_diubah_oleh TEXT NOT NULL DEFAULT '';
        ALTER TABLE profil_fkrtl ADD COLUMN IF NOT EXISTS pic_diubah_oleh TEXT NOT NULL DEFAULT '';
    END IF;
END $$;
CREATE TABLE IF NOT EXISTS notifikasi_fkrtl (
    id BIGSERIAL PRIMARY KEY,
    kode_ppk TEXT NOT NULL,
    at TIMESTAMPTZ NOT NULL DEFAULT now(),
    jenis TEXT NOT NULL,
    oleh TEXT NOT NULL DEFAULT '',
    dibaca_pada TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS notifikasi_fkrtl_kode_idx ON notifikasi_fkrtl (kode_ppk, id DESC);
CREATE OR REPLACE FUNCTION notifikasi_fkrtl_jaga() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.dibaca_pada IS NULL AND NEW.dibaca_pada IS NOT NULL AND NEW.id = OLD.id
       AND NEW.kode_ppk = OLD.kode_ppk AND NEW.at = OLD.at AND NEW.jenis = OLD.jenis AND NEW.oleh = OLD.oleh THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'notifikasi_fkrtl hanya bisa ditambah dan ditandai dibaca sekali';
END
$$ LANGUAGE plpgsql;
CREATE OR REPLACE FUNCTION notifikasi_fkrtl_tolak() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'notifikasi_fkrtl tidak bisa dikosongkan';
END
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS notifikasi_fkrtl_jaga ON notifikasi_fkrtl;
CREATE TRIGGER notifikasi_fkrtl_jaga BEFORE UPDATE OR DELETE ON notifikasi_fkrtl
    FOR EACH ROW EXECUTE FUNCTION notifikasi_fkrtl_jaga();
DROP TRIGGER IF EXISTS notifikasi_fkrtl_tolak ON notifikasi_fkrtl;
CREATE TRIGGER notifikasi_fkrtl_tolak BEFORE TRUNCATE ON notifikasi_fkrtl
    FOR EACH STATEMENT EXECUTE FUNCTION notifikasi_fkrtl_tolak();
CREATE TABLE IF NOT EXISTS token_email_fkrtl (
    token_hash BYTEA PRIMARY KEY,
    kode_ppk TEXT NOT NULL,
    email_baru TEXT NOT NULL,
    oleh TEXT NOT NULL DEFAULT '',
    oleh_super_admin BOOLEAN NOT NULL DEFAULT false,
    dibuat_pada TIMESTAMPTZ NOT NULL DEFAULT now(),
    kedaluwarsa TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'aktif',
    selesai_pada TIMESTAMPTZ
);
-- Tabel ini sudah bisa ada tanpa kolom oleh_super_admin (dibuat versi sebelumnya): tambahkan bila belum ada.
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema()
        AND table_name = 'token_email_fkrtl' AND column_name = 'oleh_super_admin') THEN
        ALTER TABLE token_email_fkrtl ADD COLUMN IF NOT EXISTS oleh_super_admin BOOLEAN NOT NULL DEFAULT false;
    END IF;
END $$;
CREATE UNIQUE INDEX IF NOT EXISTS token_email_fkrtl_aktif ON token_email_fkrtl (kode_ppk) WHERE status = 'aktif';
CREATE INDEX IF NOT EXISTS token_email_fkrtl_kode_idx ON token_email_fkrtl (kode_ppk, dibuat_pada DESC);
CREATE TABLE IF NOT EXISTS kuota_lihat_pin (
    aktor TEXT NOT NULL,
    jam TIMESTAMPTZ NOT NULL,
    jumlah INTEGER NOT NULL,
    PRIMARY KEY (aktor, jam)
);
-- Nama tampilan Super Admin (Profil saya), per sub akun login; bila kosong, nama dari akun login dipakai.
CREATE TABLE IF NOT EXISTS profil_admin (
    sub TEXT PRIMARY KEY,
    nama TEXT NOT NULL,
    diubah_pada TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

_skema_siap = False


class PinTidakSiap(Exception):
    """Kunci enkripsi atau database belum dipasang."""


class PinRusak(Exception):
    """PIN tersimpan tidak bisa didekripsi dengan kunci yang ada."""


class PinBelumAda(Exception):
    pass


class PinSalah(Exception):
    def __init__(self, sisa: int = 0):
        super().__init__("PIN salah")
        self.sisa = sisa


class PinLemah(Exception):
    pass


class KuotaHabis(Exception):
    pass


class PinDiperlukan(Exception):
    """Perubahan menyentuh data yang dilindungi PIN, tetapi PIN tidak dikirim."""


class VersiLama(Exception):
    def __init__(self, oleh: str = ""):
        super().__init__("versi profil lama")
        self.oleh = oleh


class EmailSama(Exception):
    pass


class TanpaPermintaan(Exception):
    pass


class PermintaanSuperAdmin(Exception):
    """Permintaan ganti email dari Super Admin tidak bisa dibatalkan atau dikirim ulang oleh petugas."""


class KirimTerlaluCepat(Exception):
    def __init__(self, tunggu: int = 0):
        super().__init__("kirim terlalu cepat")
        self.tunggu = tunggu  # detik; 0 = batas per jam


class TokenTidakSah(Exception):
    def __init__(self, keadaan: str):
        super().__init__(keadaan)
        self.keadaan = keadaan  # tidak_dikenal | dipakai | dicabut | kedaluwarsa


class PinTerkunci(Exception):
    def __init__(self, sampai=None, baru: bool = False):
        super().__init__("PIN terkunci")
        self.sampai = sampai  # None = terkunci sampai di-reset Super Admin
        self.baru = baru  # True = terkunci karena percobaan ini (dicatat di audit)


# --- kunci dan enkripsi ---

def _kunci_dari(nama: str):
    nilai = os.environ.get(nama, "").strip()
    if not nilai:
        return None
    try:
        kunci = base64.b64decode(nilai, validate=True)
    except ValueError:
        return None
    return kunci if len(kunci) == 32 else None


def _kunci_utama() -> bytes:
    kunci = _kunci_dari(KUNCI_ENV)
    if kunci is None:
        raise PinTidakSiap()
    return kunci


def _versi() -> int:
    nilai = os.environ.get(VERSI_ENV, "").strip() or "1"
    if not re.fullmatch(r"[1-9][0-9]{0,3}", nilai, re.ASCII):
        raise PinTidakSiap()
    return int(nilai)


def _aad(versi: int, kode: str) -> bytes:
    return f"pin|v{versi}|{kode}".encode()


def enkripsi(pin: str, kode: str) -> dict:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    kunci, versi, nonce = _kunci_utama(), _versi(), os.urandom(12)
    return {"pin_enc": AESGCM(kunci).encrypt(nonce, pin.encode(), _aad(versi, kode)), "pin_nonce": nonce, "pin_versi": versi}


def _coba(kunci, baris, kode):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        return AESGCM(kunci).decrypt(bytes(baris["pin_nonce"]), bytes(baris["pin_enc"]),
                                     _aad(baris["pin_versi"], kode)).decode()
    except InvalidTag:
        return None


def dekripsi(baris, kode: str) -> str:
    pin = _coba(_kunci_utama(), baris, kode)
    lama = _kunci_dari(KUNCI_LAMA_ENV)
    if pin is None and lama is not None:
        pin = _coba(lama, baris, kode)
    if pin is None:
        raise PinRusak()
    return pin


def perlu_enkripsi_ulang(baris, kode: str) -> bool:
    """True bila PIN masih terenkripsi dengan kunci lama (rotasi)."""
    return baris["pin_versi"] != _versi() or _coba(_kunci_utama(), baris, kode) is None


def pin_lemah(pin, kode: str) -> bool:
    if not isinstance(pin, str) or not re.fullmatch(r"[0-9]{6}", pin, re.ASCII):
        return True
    angka = [int(c) for c in pin]
    if len(set(angka)) == 1 or {(b - a) % 10 for a, b in zip(angka, angka[1:])} in ({1}, {9}):  # termasuk 890123
        return True
    return pin in re.sub(r"[^0-9]", "", kode)


# --- database ---

async def _siapkan(conn, wadah):
    global _skema_siap
    await audit_log._ensure_schema(conn, wadah)
    if not _skema_siap:
        async with conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(hashtext('profil_fkrtl_skema'))")
            await conn.execute(SKEMA_SQL)
        _skema_siap = True


async def _db(kerja, *, baca: bool = False):
    async def bungkus(conn, wadah):
        await _siapkan(conn, wadah)
        return await kerja(conn)

    hasil = await audit_log._jalankan(bungkus, boleh_ulang=baca)
    if hasil is audit_log._TANPA_DSN:
        raise PinTidakSiap()
    return hasil


_BARIS = ("SELECT kode_ppk, pin_enc, pin_nonce, pin_versi, pin_gagal, pin_kunci_sampai, pin_riwayat_kunci, "
          "pin_kunci_tetap, diubah_pada, now() AS sekarang FROM profil_fkrtl WHERE kode_ppk = $1")


async def _kunci_baris(conn, kode):
    await conn.execute("INSERT INTO profil_fkrtl (kode_ppk) VALUES ($1) ON CONFLICT (kode_ppk) DO NOTHING", kode)
    return dict(await conn.fetchrow(_BARIS + " FOR UPDATE", kode))


async def _notifikasi(conn, kode, jenis, oleh):
    await conn.execute("INSERT INTO notifikasi_fkrtl (kode_ppk, jenis, oleh) VALUES ($1, $2, $3)", kode, jenis, oleh[:200])


async def _audit(conn, entry):
    await conn.execute(
        "INSERT INTO audit_log (actor, role, action, target, status, ip) VALUES ($1, $2, $3, $4, $5, $6)",
        entry["actor"], entry["role"], entry["action"], entry["target"], entry["status"], entry["ip"],
    )


async def _enkripsi_ulang(conn, kode, pin):
    baru = enkripsi(pin, kode)
    await conn.execute("UPDATE profil_fkrtl SET pin_enc = $2, pin_nonce = $3, pin_versi = $4 WHERE kode_ppk = $1",
                       kode, baru["pin_enc"], baru["pin_nonce"], baru["pin_versi"])


async def _cocokkan(conn, baris, pin):
    """Membandingkan PIN pada baris yang sudah dikunci (FOR UPDATE) lalu memperbarui penghitung dalam transaksi
    yang sama, sehingga percobaan serentak dihitung berurutan. Mengembalikan None bila benar, atau galat
    (PinSalah dengan sisa percobaan / PinTerkunci baru) untuk dilempar pemanggil SETELAH commit."""
    if baris["pin_enc"] is None:
        raise PinBelumAda()
    if baris["pin_kunci_tetap"]:
        raise PinTerkunci()
    if baris["pin_kunci_sampai"] is not None and baris["pin_kunci_sampai"] > baris["sekarang"]:
        raise PinTerkunci(baris["pin_kunci_sampai"])
    kode = baris["kode_ppk"]
    asli = dekripsi(baris, kode)
    if isinstance(pin, str) and re.fullmatch(r"[0-9]{6}", pin, re.ASCII) and hmac.compare_digest(asli.encode(), pin.encode()):
        await conn.execute("UPDATE profil_fkrtl SET pin_gagal = 0 WHERE kode_ppk = $1", kode)
        if perlu_enkripsi_ulang(baris, kode):
            await _enkripsi_ulang(conn, kode, asli)
        return None
    hasil = await conn.fetchrow(
        "UPDATE profil_fkrtl SET "
        "pin_riwayat_kunci = CASE WHEN pin_gagal + 1 >= $2 THEN "
        "  array_append(ARRAY(SELECT t FROM unnest(pin_riwayat_kunci) t WHERE t > now() - interval '24 hours'), now()) "
        "  ELSE pin_riwayat_kunci END, "
        f"pin_kunci_sampai = CASE WHEN pin_gagal + 1 >= $2 THEN now() + interval '{LAMA_KUNCI}' ELSE pin_kunci_sampai END, "
        "pin_gagal = CASE WHEN pin_gagal + 1 >= $2 THEN 0 ELSE pin_gagal + 1 END "
        "WHERE kode_ppk = $1 RETURNING pin_gagal, pin_kunci_sampai, pin_kunci_sampai > now() AS dikunci, "
        "cardinality(pin_riwayat_kunci) >= $3 AS tetap",
        kode, BATAS_SALAH, KUNCI_PER_HARI_TETAP,
    )
    if not hasil["dikunci"]:
        return PinSalah(BATAS_SALAH - hasil["pin_gagal"])
    if hasil["tetap"]:
        await conn.execute("UPDATE profil_fkrtl SET pin_kunci_tetap = true WHERE kode_ppk = $1", kode)
        await _notifikasi(conn, kode, "pin_dikunci", "")
        return PinTerkunci(None, baru=True)
    return PinTerkunci(hasil["pin_kunci_sampai"], baru=True)


async def status_pin(kode: str) -> dict:
    async def kerja(conn):
        return await conn.fetchrow(_BARIS, kode)

    baris = await _db(kerja, baca=True)
    siap = fitur_pin_siap()
    if baris is None:
        return {"pin_ada": False, "terkunci_sampai": None, "kunci_tetap": False, "aktif_sejak": None, "siap": siap}
    sampai, ada = baris["pin_kunci_sampai"], baris["pin_enc"] is not None
    return {"pin_ada": ada,
            "terkunci_sampai": sampai if sampai is not None and sampai > baris["sekarang"] else None,
            "kunci_tetap": bool(baris["pin_kunci_tetap"]), "aktif_sejak": baris["diubah_pada"] if ada else None,
            "siap": siap}


def fitur_pin_siap() -> bool:
    """False bila kunci atau versinya tidak sah: layar menjadikan data yang dilindungi PIN hanya baca."""
    try:
        _kunci_utama()
        _versi()
    except PinTidakSiap:
        return False
    return True


async def verifikasi_pin(kode: str, pin: str) -> bool:
    _kunci_utama()

    async def kerja(conn):
        async with conn.transaction():
            return await _cocokkan(conn, await _kunci_baris(conn, kode), pin)

    return await _db(kerja) is None


async def atur_pin(kode: str, pin_baru: str, pin_lama) -> None:
    """PIN pertama tanpa PIN lama; mengganti PIN wajib PIN lama yang benar (salahnya ikut dihitung)."""
    if pin_lemah(pin_baru, kode):
        raise PinLemah()
    baru = enkripsi(pin_baru, kode)

    async def kerja(conn):
        async with conn.transaction():
            baris = await _kunci_baris(conn, kode)
            if baris["pin_enc"] is not None:
                if pin_lama is None:
                    if baris["pin_kunci_tetap"]:
                        raise PinTerkunci()
                    if baris["pin_kunci_sampai"] is not None and baris["pin_kunci_sampai"] > baris["sekarang"]:
                        raise PinTerkunci(baris["pin_kunci_sampai"])
                    return PinSalah(BATAS_SALAH - baris["pin_gagal"])
                galat = await _cocokkan(conn, baris, pin_lama)
                if galat is not None:
                    return galat  # penghitung salah tetap di-commit
            await conn.execute("UPDATE profil_fkrtl SET pin_enc = $2, pin_nonce = $3, pin_versi = $4, pin_gagal = 0, "
                               "diubah_pada = now() WHERE kode_ppk = $1", kode, baru["pin_enc"], baru["pin_nonce"], baru["pin_versi"])
            return None

    galat = await _db(kerja)
    if galat is not None:
        raise galat


async def lihat_pin(kode: str, entry: dict, oleh: str) -> str:
    """Untuk Super Admin: kuota, baris audit, dan notifikasi RS ditulis dalam satu transaksi sebelum PIN dibuka."""
    _kunci_utama()

    async def kerja(conn):
        async with conn.transaction():
            jumlah = await conn.fetchval(
                "INSERT INTO kuota_lihat_pin (aktor, jam, jumlah) VALUES ($1, date_trunc('hour', now()), 1) "
                "ON CONFLICT (aktor, jam) DO UPDATE SET jumlah = kuota_lihat_pin.jumlah + 1 RETURNING jumlah",
                entry["actor"],
            )
            if jumlah > BATAS_LIHAT_PER_JAM:
                raise KuotaHabis()
            baris = await conn.fetchrow(_BARIS + " FOR UPDATE", kode)
            if baris is None or baris["pin_enc"] is None:
                raise PinBelumAda()
            pin = dekripsi(dict(baris), kode)  # PinRusak membatalkan kuota, audit, dan notifikasi
            if perlu_enkripsi_ulang(baris, kode):
                await _enkripsi_ulang(conn, kode, pin)
            await _audit(conn, entry)
            await _notifikasi(conn, kode, "pin_dilihat", oleh)
            return pin

    return await _db(kerja)


async def atur_ulang_pin(kode: str, entry: dict, oleh: str) -> None:
    async def kerja(conn):
        async with conn.transaction():
            await _kunci_baris(conn, kode)
            await conn.execute("UPDATE profil_fkrtl SET pin_enc = NULL, pin_nonce = NULL, pin_versi = NULL, pin_gagal = 0, "
                               "pin_kunci_sampai = NULL, pin_riwayat_kunci = '{}', pin_kunci_tetap = false, "
                               "diubah_pada = now() WHERE kode_ppk = $1", kode)
            await _audit(conn, entry)
            await _notifikasi(conn, kode, "pin_diatur_ulang", oleh)

    await _db(kerja)


async def daftar_notifikasi(kode: str) -> list:
    async def kerja(conn):
        return await conn.fetch("SELECT id, at, jenis, oleh, dibaca_pada FROM notifikasi_fkrtl WHERE kode_ppk = $1 "
                                "ORDER BY id DESC LIMIT $2", kode, BATAS_NOTIFIKASI)

    return [dict(r) for r in await _db(kerja, baca=True)]


async def tandai_dibaca(kode: str, nid: int) -> bool:
    async def kerja(conn):
        return await conn.fetchval("UPDATE notifikasi_fkrtl SET dibaca_pada = now() WHERE id = $1 AND kode_ppk = $2 "
                                   "AND dibaca_pada IS NULL RETURNING id", nid, kode)

    return await _db(kerja) is not None


async def catat_notifikasi(kode: str, jenis: str, oleh: str) -> None:
    async def kerja(conn):
        await _notifikasi(conn, kode, jenis, oleh)

    await _db(kerja)


async def enkripsi_ulang_semua() -> dict:
    """Menuntaskan rotasi kunci: semua PIN berversi lama dienkripsi ulang dengan kunci dan versi sekarang."""
    _versi()
    _kunci_utama()

    async def kerja(conn):
        diperbarui = gagal = 0
        async with conn.transaction():
            # Semua baris diperiksa, bukan hanya versi lama: kunci bisa diganti tanpa menaikkan versi.
            for baris in await conn.fetch(_BARIS.replace("WHERE kode_ppk = $1", "WHERE pin_enc IS NOT NULL") + " FOR UPDATE"):
                if not perlu_enkripsi_ulang(baris, baris["kode_ppk"]):
                    continue
                try:
                    pin = dekripsi(baris, baris["kode_ppk"])
                except PinRusak:
                    gagal += 1
                    continue
                await _enkripsi_ulang(conn, baris["kode_ppk"], pin)
                diperbarui += 1
        # sisa = PIN yang masih butuh kunci lama atau tidak terbaca; SAPA_PIN_KEY_LAMA aman dicabut bila 0.
        return {"diperbarui": diperbarui, "gagal": gagal, "sisa": gagal}

    return await _db(kerja)


# --- profil faskes: PIC, logo, email faskes ---
# Logo dan nama PIC bebas diubah; nomor HP PIC, email PIC, dan email faskes dilindungi PIN. Email faskes hanya berubah
# lewat tautan sekali pakai ke alamat baru (hash SHA-256 yang disimpan, 30 menit, satu permintaan aktif per faskes).

# Atom RFC 5322 tanpa karakter kontrol, koma, kurung, dan backslash: smtplib tidak akan menormalkan alamat ini
# menjadi kotak surat lain dari yang disimpan.
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_RE_EMAIL = re.compile(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@"
                       rf"(?:{_LABEL}\.)+[A-Za-z]{{2,63}}", re.ASCII)
_RE_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)
_PROFIL = ("SELECT kode_ppk, logo IS NOT NULL AS logo_ada, pic_nama, pic_hp, pic_email, email_faskes, profil_versi, "
           "profil_diubah_pada, profil_diubah_oleh, pic_diubah_oleh FROM profil_fkrtl WHERE kode_ppk = $1")


def jenis_logo(data: bytes):
    """Tipe gambar dari magic bytes (PNG/JPEG/WebP); None untuk selain itu, termasuk SVG."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def normalisasi_hp(teks) -> "str | None":
    """08xx / 628xx / +628xx (10-13 digit nasional) menjadi +628xx; None bila tidak sah."""
    if not isinstance(teks, str):
        return None
    angka = re.sub(r"[\s().-]", "", teks)
    for awalan in ("+62", "62", "0"):
        if angka.startswith(awalan):
            sisa = angka[len(awalan):]
            break
    else:
        return None
    return "+62" + sisa if re.fullmatch(r"8[0-9]{8,11}", sisa, re.ASCII) else None


def email_sah(teks) -> bool:
    return isinstance(teks, str) and len(teks) <= 254 and bool(_RE_EMAIL.fullmatch(teks))


def _hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _profil_dict(baris) -> dict:
    if baris is None:
        return {"logo_ada": False, "pic_nama": None, "pic_hp": None, "pic_email": None, "email_faskes": None,
                "versi": 0, "diubah_pada": None, "diubah_oleh": ""}
    return {"logo_ada": baris["logo_ada"], "pic_nama": baris["pic_nama"], "pic_hp": baris["pic_hp"],
            "pic_email": baris["pic_email"], "email_faskes": baris["email_faskes"], "versi": baris["profil_versi"],
            "diubah_pada": baris["profil_diubah_pada"], "diubah_oleh": baris["profil_diubah_oleh"]}


async def _permintaan(conn, kode):
    baris = await conn.fetchrow("SELECT email_baru, oleh, oleh_super_admin, dibuat_pada, kedaluwarsa, "
                                "kedaluwarsa <= now() AS lewat FROM token_email_fkrtl WHERE kode_ppk = $1 AND status = 'aktif'", kode)
    if baris is None:
        return None
    # oleh_super_admin: layar petugas menonaktifkan kirim ulang/batal/ganti selama permintaan ini berjalan
    return {"email_baru": baris["email_baru"], "oleh": baris["oleh"], "oleh_super_admin": baris["oleh_super_admin"],
            "dibuat_pada": baris["dibuat_pada"], "kedaluwarsa": baris["kedaluwarsa"], "kedaluwarsa_lewat": baris["lewat"]}


def lengkap(profil: dict) -> bool:
    return bool(profil.get("pic_nama") and profil.get("pic_hp") and profil.get("email_faskes"))


async def ambil_profil(kode: str) -> dict:
    async def kerja(conn):
        profil = _profil_dict(await conn.fetchrow(_PROFIL, kode))
        profil["permintaan_email"] = await _permintaan(conn, kode)
        return profil

    hasil = await _db(kerja, baca=True)
    hasil["lengkap"] = lengkap(hasil)
    return hasil


async def nama_admin(sub: str):
    """Nama tampilan Super Admin yang tersimpan, atau None."""
    return await _db(lambda conn: conn.fetchval("SELECT nama FROM profil_admin WHERE sub = $1", sub), baca=True)


async def simpan_nama_admin(sub: str, nama: str):
    """Menyimpan nama tampilan; mengembalikan nama sebelumnya (None bila belum pernah diisi) untuk riwayat."""
    async def kerja(conn):
        async with conn.transaction():
            lama = await conn.fetchval("SELECT nama FROM profil_admin WHERE sub = $1 FOR UPDATE", sub)
            await conn.execute("INSERT INTO profil_admin (sub, nama) VALUES ($1, $2) ON CONFLICT (sub) "
                               "DO UPDATE SET nama = EXCLUDED.nama, diubah_pada = now()", sub, nama)
            return lama

    return await _db(kerja)


async def ringkasan_profil() -> dict:
    """Untuk daftar Super Admin: kelengkapan per kode PPK, tanpa nilai PIC."""
    async def kerja(conn):
        return await conn.fetch(
            "SELECT p.kode_ppk, p.logo IS NOT NULL AS logo_ada, p.pic_nama IS NOT NULL AND p.pic_hp IS NOT NULL "
            "AND p.email_faskes IS NOT NULL AS lengkap, p.pin_enc IS NOT NULL AS pin_ada, p.profil_diubah_pada, "
            "EXISTS (SELECT 1 FROM token_email_fkrtl t WHERE t.kode_ppk = p.kode_ppk AND t.status = 'aktif') "
            "AS email_menunggu FROM profil_fkrtl p")

    return {r["kode_ppk"]: {"logo_ada": r["logo_ada"], "lengkap": r["lengkap"], "pin_ada": r["pin_ada"],
                            "email_menunggu": r["email_menunggu"], "diubah_pada": r["profil_diubah_pada"]}
            for r in await _db(kerja, baca=True)}


async def simpan_pic(kode: str, nama: str, hp, email, versi: int, pin, oleh: str) -> dict:
    """Menyimpan PIC bila versi cocok. Mengubah nomor HP atau email PIC butuh PIN yang benar; PIN salah tetap
    dihitung (di-commit) walau perubahan ditolak."""
    async def kerja(conn):
        async with conn.transaction():
            baris = await _kunci_baris(conn, kode)
            lama = await conn.fetchrow(_PROFIL + " FOR UPDATE", kode)
            if lama["profil_versi"] != versi:
                raise VersiLama(lama["pic_diubah_oleh"])  # versi hanya naik karena simpan PIC
            if (hp, email) != (lama["pic_hp"], lama["pic_email"]):
                if pin is None:
                    raise PinDiperlukan()
                galat = await _cocokkan(conn, baris, pin)
                if galat is not None:
                    return galat
            hasil = await conn.fetchrow(
                "UPDATE profil_fkrtl SET pic_nama = $2, pic_hp = $3, pic_email = $4, profil_versi = profil_versi + 1, "
                "profil_diubah_pada = now(), profil_diubah_oleh = $5, pic_diubah_oleh = $5 WHERE kode_ppk = $1 "
                "RETURNING profil_versi, profil_diubah_pada, profil_diubah_oleh", kode, nama, hp, email, oleh[:200])
            return {"versi": hasil["profil_versi"], "diubah_pada": hasil["profil_diubah_pada"],
                    "diubah_oleh": hasil["profil_diubah_oleh"]}

    hasil = await _db(kerja)
    if isinstance(hasil, Exception):
        raise hasil
    return hasil


async def simpan_logo(kode: str, data, oleh: str) -> None:
    """data None menghapus logo. Pemanggil sudah memeriksa ukuran dan jenis_logo."""
    tipe = None if data is None else jenis_logo(data)
    if data is not None and (tipe is None or len(data) > LOGO_MAKS):
        raise ValueError("logo tidak sah")

    async def kerja(conn):
        async with conn.transaction():
            await _kunci_baris(conn, kode)
            await conn.execute("UPDATE profil_fkrtl SET logo = $2, logo_tipe = $3, profil_diubah_pada = now(), "
                               "profil_diubah_oleh = $4 WHERE kode_ppk = $1", kode, data, tipe, oleh[:200])

    await _db(kerja)


async def ambil_logo(kode: str):
    async def kerja(conn):
        return await conn.fetchrow("SELECT logo, logo_tipe FROM profil_fkrtl WHERE kode_ppk = $1 AND logo IS NOT NULL", kode)

    baris = await _db(kerja, baca=True)
    return None if baris is None else (bytes(baris["logo"]), baris["logo_tipe"])


async def _cek_batas_kirim(conn, kode):
    baris = await conn.fetchrow(
        "SELECT count(*) FILTER (WHERE dibuat_pada > now() - interval '1 hour') AS sejam, "
        "extract(epoch FROM now() - max(dibuat_pada)) AS jeda FROM token_email_fkrtl WHERE kode_ppk = $1", kode)
    if baris["jeda"] is not None and baris["jeda"] < JEDA_KIRIM_DETIK:
        raise KirimTerlaluCepat(max(1, int(JEDA_KIRIM_DETIK - baris["jeda"])))
    if baris["sejam"] >= BATAS_KIRIM_PER_JAM:
        raise KirimTerlaluCepat(0)


async def _token_baru(conn, kode, email, oleh, super_admin: bool) -> str:
    await conn.execute("UPDATE token_email_fkrtl SET status = 'dicabut', selesai_pada = now() "
                       "WHERE kode_ppk = $1 AND status = 'aktif'", kode)
    token = secrets.token_urlsafe(32)  # 256 bit; hanya hash-nya yang disimpan
    await conn.execute("INSERT INTO token_email_fkrtl (token_hash, kode_ppk, email_baru, oleh, oleh_super_admin, kedaluwarsa) "
                       f"VALUES ($1, $2, $3, $4, $5, now() + interval '{TOKEN_BERLAKU}')",
                       _hash_token(token), kode, email, oleh[:200], super_admin)
    return token


async def _permintaan_aktif(conn, kode, petugas: bool, *, batal: bool = False):
    baris = await conn.fetchrow("SELECT email_baru, oleh, oleh_super_admin, kedaluwarsa <= now() AS lewat "
                                "FROM token_email_fkrtl WHERE kode_ppk = $1 AND status = 'aktif'", kode)
    if baris is None:
        raise TanpaPermintaan()
    # Permintaan Super Admin yang sudah kedaluwarsa boleh dibatalkan petugas, supaya faskes tidak tertahan.
    if petugas and baris["oleh_super_admin"] and not (batal and baris["lewat"]):
        raise PermintaanSuperAdmin()
    return baris


async def minta_ganti_email(kode: str, email: str, oleh: str, pin=None, *, wajib_pin: bool = True) -> str:
    """Membuat tautan konfirmasi ke email baru (mencabut permintaan lama). Petugas wajib PIN; Super Admin tidak
    (pemanggil memberi tahu faskes setelah email terkirim). Mengembalikan token polos untuk dikirim lewat email."""
    async def kerja(conn):
        async with conn.transaction():
            baris = await _kunci_baris(conn, kode)
            sekarang = await conn.fetchval("SELECT email_faskes FROM profil_fkrtl WHERE kode_ppk = $1", kode)
            if sekarang == email:
                raise EmailSama()
            if wajib_pin:  # keputusan CEO: selama permintaan Super Admin berjalan, petugas (walau ber-PIN) tidak bisa menimpanya
                admin = await conn.fetchval("SELECT oleh_super_admin AND kedaluwarsa > now() FROM token_email_fkrtl "
                                            "WHERE kode_ppk = $1 AND status = 'aktif'", kode)
                if admin:
                    raise PermintaanSuperAdmin()
            await _cek_batas_kirim(conn, kode)
            if wajib_pin:
                if pin is None:
                    raise PinDiperlukan()
                galat = await _cocokkan(conn, baris, pin)
                if galat is not None:
                    return galat
            return await _token_baru(conn, kode, email, oleh, super_admin=not wajib_pin)

    hasil = await _db(kerja)
    if isinstance(hasil, Exception):
        raise hasil
    return hasil


async def kirim_ulang_email(kode: str, *, petugas: bool = True) -> tuple:
    """Token baru untuk permintaan yang masih menunggu (termasuk yang kedaluwarsa), atas nama peminta aslinya.
    Mengembalikan (token, email_baru)."""
    async def kerja(conn):
        async with conn.transaction():
            await _kunci_baris(conn, kode)
            p = await _permintaan_aktif(conn, kode, petugas)
            await _cek_batas_kirim(conn, kode)
            return await _token_baru(conn, kode, p["email_baru"], p["oleh"], p["oleh_super_admin"]), p["email_baru"]

    return await _db(kerja)


async def batalkan_ganti_email(kode: str, *, petugas: bool = True) -> None:
    async def kerja(conn):
        async with conn.transaction():
            await _kunci_baris(conn, kode)
            await _permintaan_aktif(conn, kode, petugas, batal=True)
            await conn.execute("UPDATE token_email_fkrtl SET status = 'dicabut', selesai_pada = now() "
                               "WHERE kode_ppk = $1 AND status = 'aktif'", kode)

    await _db(kerja)


async def cabut_token(token: str) -> None:
    """Dipakai bila email konfirmasi gagal dikirim: tautannya tidak pernah sampai, jadi dicabut."""
    async def kerja(conn):
        await conn.execute("UPDATE token_email_fkrtl SET status = 'dicabut', selesai_pada = now() "
                           "WHERE token_hash = $1 AND status = 'aktif'", _hash_token(token))

    await _db(kerja)


async def konfirmasi_email(token) -> dict:
    """Menukar token: email faskes diganti, token dipakai, faskes diberi tahu. Mengembalikan kode, email baru dan lama."""
    if not isinstance(token, str) or not _RE_TOKEN.fullmatch(token):
        raise TokenTidakSah("tidak_dikenal")

    async def kerja(conn):
        async with conn.transaction():
            # Kunci baris profil dulu, baru baris token: urutan yang sama dengan minta/kirim ulang (tanpa deadlock).
            kode = await conn.fetchval("SELECT kode_ppk FROM token_email_fkrtl WHERE token_hash = $1", _hash_token(token))
            if kode is None:
                raise TokenTidakSah("tidak_dikenal")
            await _kunci_baris(conn, kode)
            t = await conn.fetchrow("SELECT kode_ppk, email_baru, oleh, status, kedaluwarsa <= now() AS lewat "
                                    "FROM token_email_fkrtl WHERE token_hash = $1 FOR UPDATE", _hash_token(token))
            if t["status"] != "aktif":
                raise TokenTidakSah("dipakai" if t["status"] == "dipakai" else "dicabut")
            if t["lewat"]:
                raise TokenTidakSah("kedaluwarsa")
            lama = await conn.fetchval("SELECT email_faskes FROM profil_fkrtl WHERE kode_ppk = $1", kode)
            await conn.execute("UPDATE profil_fkrtl SET email_faskes = $2, "
                               "profil_diubah_pada = now(), profil_diubah_oleh = $3 WHERE kode_ppk = $1",
                               kode, t["email_baru"], t["oleh"])
            await conn.execute("UPDATE token_email_fkrtl SET status = 'dipakai', selesai_pada = now() WHERE token_hash = $1",
                               _hash_token(token))
            await _notifikasi(conn, kode, "email_faskes_diganti", t["oleh"])
            return {"kode_ppk": kode, "email_baru": t["email_baru"], "email_lama": lama}

    return await _db(kerja)
