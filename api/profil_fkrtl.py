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
import hmac
import os
import re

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
CREATE TABLE IF NOT EXISTS kuota_lihat_pin (
    aktor TEXT NOT NULL,
    jam TIMESTAMPTZ NOT NULL,
    jumlah INTEGER NOT NULL,
    PRIMARY KEY (aktor, jam)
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
          "pin_kunci_tetap, now() AS sekarang FROM profil_fkrtl WHERE kode_ppk = $1")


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
    if baris is None:
        return {"pin_ada": False, "terkunci_sampai": None, "kunci_tetap": False}
    sampai = baris["pin_kunci_sampai"]
    return {"pin_ada": baris["pin_enc"] is not None,
            "terkunci_sampai": sampai if sampai is not None and sampai > baris["sekarang"] else None,
            "kunci_tetap": bool(baris["pin_kunci_tetap"])}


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
