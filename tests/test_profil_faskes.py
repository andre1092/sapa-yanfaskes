"""Profil faskes di Postgres asli: PIC dengan versi dan PIN, logo, dan ganti email lewat token sekali pakai."""
import os

import pytest

import test_api_auth  # noqa: F401  (menambahkan api/ ke sys.path)
import profil_fkrtl as pf  # noqa: E402
from test_pin_profil_rs import KODE, KODE_LAIN, _jalan, db, klaster, kunci  # noqa: F401  (fixture)

PIN = "482913"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.mark.parametrize("teks,hasil", [("0812 3456 7890", "+6281234567890"), ("+62 812-3456-789", "+628123456789"),
                                        ("6281234567890", "+6281234567890"), ("6281234567", None), ("08123456", None), ("0212345678", None),
                                        ("08123456789012", None), ("0812345678a", None), (812345678, None), ("", None)])
def test_normalisasi_hp(teks, hasil):
    assert pf.normalisasi_hp(teks) == hasil


@pytest.mark.parametrize("data,tipe", [(PNG, "image/png"), (b"\xff\xd8\xff\xe0" + b"\x00" * 8, "image/jpeg"),
                                       (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp"), (b"<svg xmlns='x'/>", None),
                                       (b"GIF89a", None), (b"RIFF\x00\x00\x00\x00WAVE", None), (b"", None)])
def test_jenis_logo_dari_magic_bytes(data, tipe):
    assert pf.jenis_logo(data) == tipe


def test_profil_kosong_belum_lengkap(db):
    profil = _jalan(pf.ambil_profil(KODE))
    assert profil["versi"] == 0 and profil["lengkap"] is False and profil["permintaan_email"] is None


def test_nama_pic_tanpa_pin_tetapi_hp_dan_email_pic_butuh_pin(db):
    hasil = _jalan(pf.simpan_pic(KODE, "Ani", None, None, 0, None, "Petugas A"))
    assert hasil["versi"] == 1 and hasil["diubah_oleh"] == "Petugas A"
    with pytest.raises(pf.PinDiperlukan):
        _jalan(pf.simpan_pic(KODE, "Ani", "+6281234567890", None, 1, None, "Petugas A"))
    with pytest.raises(pf.PinBelumAda):
        _jalan(pf.simpan_pic(KODE, "Ani", "+6281234567890", None, 1, PIN, "Petugas A"))
    _jalan(pf.atur_pin(KODE, PIN, None))
    hasil = _jalan(pf.simpan_pic(KODE, "Ani", "+6281234567890", "ani@rs.test", 1, PIN, "Petugas A"))
    profil = _jalan(pf.ambil_profil(KODE))
    assert hasil["versi"] == 2 and profil["pic_hp"] == "+6281234567890" and profil["pic_email"] == "ani@rs.test"
    with pytest.raises(pf.PinDiperlukan):  # mengosongkan nomor tersimpan juga perubahan yang dilindungi
        _jalan(pf.simpan_pic(KODE, "Ani", None, "ani@rs.test", 2, None, "Petugas A"))


def test_pin_salah_saat_simpan_pic_dihitung_dan_data_tidak_berubah(db):
    _jalan(pf.atur_pin(KODE, PIN, None))
    with pytest.raises(pf.PinSalah) as e:
        _jalan(pf.simpan_pic(KODE, "Ani", "+6281234567890", None, 0, "739154", "Petugas A"))
    assert e.value.sisa == 4
    assert db("SELECT pin_gagal, pic_hp, profil_versi FROM profil_fkrtl")[0][:] == (1, None, 0)


def test_versi_lama_ditolak_dengan_nama_pengubah(db):
    _jalan(pf.simpan_pic(KODE, "Ani", None, None, 0, None, "Petugas A"))
    with pytest.raises(pf.VersiLama) as e:
        _jalan(pf.simpan_pic(KODE, "Budi", None, None, 0, None, "Petugas B"))
    assert e.value.oleh == "Petugas A"
    assert _jalan(pf.ambil_profil(KODE))["pic_nama"] == "Ani"


def test_logo_simpan_ambil_hapus(db):
    _jalan(pf.simpan_logo(KODE, PNG, "Petugas A"))
    assert _jalan(pf.ambil_logo(KODE)) == (PNG, "image/png")
    assert _jalan(pf.ambil_profil(KODE))["logo_ada"] is True
    _jalan(pf.simpan_logo(KODE, None, "Petugas A"))
    assert _jalan(pf.ambil_logo(KODE)) is None


@pytest.mark.parametrize("data", [b"<svg/>", PNG + b"\x00" * pf.LOGO_MAKS])
def test_logo_tidak_sah_ditolak_sebelum_database(db, data):
    with pytest.raises(ValueError):
        _jalan(pf.simpan_logo(KODE, data, "Petugas A"))


def _mundurkan(db, detik):
    db("UPDATE token_email_fkrtl SET dibuat_pada = dibuat_pada - make_interval(secs => $1), "
       "kedaluwarsa = kedaluwarsa - make_interval(secs => $1)", float(detik))


def test_ganti_email_lewat_token_sekali_pakai(db):
    _jalan(pf.atur_pin(KODE, PIN, None))
    token = _jalan(pf.minta_ganti_email(KODE, "faskes@rs.test", "Petugas A", PIN))
    assert len(token) == 43 and db("SELECT count(*) FROM token_email_fkrtl WHERE token_hash = $1", token.encode())[0][0] == 0
    profil = _jalan(pf.ambil_profil(KODE))
    assert profil["email_faskes"] is None and profil["permintaan_email"]["email_baru"] == "faskes@rs.test"
    hasil = _jalan(pf.konfirmasi_email(token))
    assert hasil == {"kode_ppk": KODE, "email_baru": "faskes@rs.test", "email_lama": None}
    profil = _jalan(pf.ambil_profil(KODE))
    assert profil["email_faskes"] == "faskes@rs.test" and profil["permintaan_email"] is None
    assert profil["diubah_oleh"] == "Petugas A"
    assert [r["jenis"] for r in _jalan(pf.daftar_notifikasi(KODE))] == ["email_faskes_diganti"]
    with pytest.raises(pf.TokenTidakSah) as e:
        _jalan(pf.konfirmasi_email(token))
    assert e.value.keadaan == "dipakai"


def test_permintaan_baru_mencabut_token_lama(db):
    _jalan(pf.atur_pin(KODE, PIN, None))
    lama = _jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Petugas A", PIN))
    _mundurkan(db, 61)
    baru = _jalan(pf.minta_ganti_email(KODE, "b@rs.test", "Petugas A", PIN))
    with pytest.raises(pf.TokenTidakSah) as e:
        _jalan(pf.konfirmasi_email(lama))
    assert e.value.keadaan == "dicabut"
    assert _jalan(pf.konfirmasi_email(baru))["email_baru"] == "b@rs.test"


def test_token_kedaluwarsa_dan_tidak_dikenal(db):
    token = _jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Super Admin", wajib_pin=False))
    _mundurkan(db, 31 * 60)
    assert _jalan(pf.ambil_profil(KODE))["permintaan_email"]["kedaluwarsa_lewat"] is True
    for t, keadaan in ((token, "kedaluwarsa"), ("x" * 43, "tidak_dikenal"), ("pendek", "tidak_dikenal"), (None, "tidak_dikenal")):
        with pytest.raises(pf.TokenTidakSah) as e:
            _jalan(pf.konfirmasi_email(t))
        assert e.value.keadaan == keadaan


def test_ganti_email_petugas_wajib_pin_dan_pin_salah_tidak_membuat_token(db):
    with pytest.raises(pf.PinDiperlukan):
        _jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Petugas A", None))
    _jalan(pf.atur_pin(KODE, PIN, None))
    with pytest.raises(pf.PinSalah):
        _jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Petugas A", "739154"))
    assert db("SELECT count(*) FROM token_email_fkrtl")[0][0] == 0
    assert db("SELECT pin_gagal FROM profil_fkrtl")[0][0] == 1


def test_batas_kirim_jeda_60_detik_dan_5_per_jam(db):
    _jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Super Admin", wajib_pin=False))
    with pytest.raises(pf.KirimTerlaluCepat) as e:
        _jalan(pf.kirim_ulang_email(KODE, petugas=False))
    assert 0 < e.value.tunggu <= 60
    for _ in range(4):
        _mundurkan(db, 61)
        _jalan(pf.kirim_ulang_email(KODE, petugas=False))
    _mundurkan(db, 61)
    with pytest.raises(pf.KirimTerlaluCepat) as e:
        _jalan(pf.kirim_ulang_email(KODE, petugas=False))
    assert e.value.tunggu == 0
    assert db("SELECT count(*) FROM token_email_fkrtl WHERE status = 'aktif'")[0][0] == 1


def test_email_sama_dan_batal_dan_kirim_ulang_tanpa_permintaan(db):
    _jalan(pf.konfirmasi_email(_jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Super Admin", wajib_pin=False))))
    with pytest.raises(pf.EmailSama):
        _jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Super Admin", wajib_pin=False))
    with pytest.raises(pf.TanpaPermintaan):
        _jalan(pf.kirim_ulang_email(KODE, petugas=False))
    with pytest.raises(pf.TanpaPermintaan):
        _jalan(pf.batalkan_ganti_email(KODE))
    _mundurkan(db, 61)
    token = _jalan(pf.minta_ganti_email(KODE, "b@rs.test", "Super Admin", wajib_pin=False))
    _jalan(pf.batalkan_ganti_email(KODE, petugas=False))
    with pytest.raises(pf.TokenTidakSah):
        _jalan(pf.konfirmasi_email(token))


def test_cabut_token_setelah_email_gagal_dikirim(db):
    token = _jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Super Admin", wajib_pin=False))
    _jalan(pf.cabut_token(token))
    assert _jalan(pf.ambil_profil(KODE))["permintaan_email"] is None


def test_ringkasan_tanpa_nilai_pic_dan_profil_terpisah_per_kode(db):
    _jalan(pf.atur_pin(KODE, PIN, None))
    _jalan(pf.simpan_pic(KODE, "Ani", "+6281234567890", None, 0, PIN, "Petugas A"))
    _jalan(pf.konfirmasi_email(_jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Super Admin", wajib_pin=False))))
    ringkas = _jalan(pf.ringkasan_profil())
    assert ringkas[KODE]["lengkap"] is True and ringkas[KODE]["pin_ada"] is True
    assert "Ani" not in repr(ringkas) and "+62" not in repr(ringkas)
    assert _jalan(pf.ambil_profil(KODE_LAIN))["pic_nama"] is None


def test_kolom_profil_diubah_sebelum_ddl_notifikasi():
    """Urutan kunci skema harus sama dengan transaksi biasa (profil lalu notifikasi), supaya cold start tidak deadlock."""
    assert pf.SKEMA_SQL.rindex("ALTER TABLE profil_fkrtl") < pf.SKEMA_SQL.index("CREATE TABLE IF NOT EXISTS notifikasi_fkrtl")


def test_konfirmasi_email_dan_logo_tidak_membuat_form_pic_bentrok(db):
    _jalan(pf.simpan_pic(KODE, "Ani", None, None, 0, None, "Petugas B"))
    _jalan(pf.simpan_logo(KODE, PNG, "Petugas C"))
    _jalan(pf.konfirmasi_email(_jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Super Admin", wajib_pin=False))))
    profil = _jalan(pf.ambil_profil(KODE))
    assert profil["versi"] == 1 and profil["diubah_oleh"] == "Super Admin"
    _jalan(pf.simpan_pic(KODE, "Ani Lagi", None, None, 1, None, "Petugas D"))  # versi tetap 1: tanpa bentrok
    with pytest.raises(pf.VersiLama) as e:
        _jalan(pf.simpan_pic(KODE, "Budi", None, None, 1, None, "Petugas E"))
    assert e.value.oleh == "Petugas D"


def test_status_pin_memberi_tanggal_aktif_dan_kesiapan_fitur(db, monkeypatch):
    _jalan(pf.atur_pin(KODE, PIN, None))
    status = _jalan(pf.status_pin(KODE))
    assert status["aktif_sejak"] is not None and status["siap"] is True
    monkeypatch.delenv(pf.KUNCI_ENV)
    assert _jalan(pf.status_pin(KODE))["siap"] is False


def test_konfirmasi_dan_kirim_ulang_serentak_tanpa_deadlock(db):
    """Konfirmasi dan kirim ulang pada faskes yang sama: keduanya mengunci baris profil dulu, jadi salah satu menunggu."""
    import asyncio

    for _ in range(5):
        token = _jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Super Admin", wajib_pin=False))
        _mundurkan(db, 3700)

        async def serentak():
            return await asyncio.gather(pf.konfirmasi_email(token), pf.kirim_ulang_email(KODE, petugas=False),
                                        return_exceptions=True)

        for hasil in _jalan(serentak()):
            assert not isinstance(hasil, Exception) or isinstance(hasil, (pf.TokenTidakSah, pf.TanpaPermintaan)), repr(hasil)
        db("UPDATE profil_fkrtl SET email_faskes = NULL")
        _mundurkan(db, 3700)


def test_permintaan_super_admin_tidak_bisa_dibatalkan_atau_dikirim_ulang_petugas(db):
    token = _jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Super Admin", wajib_pin=False))
    _mundurkan(db, 61)
    for aksi in (pf.kirim_ulang_email(KODE), pf.batalkan_ganti_email(KODE)):
        with pytest.raises(pf.PermintaanSuperAdmin):
            _jalan(aksi)
    _jalan(pf.konfirmasi_email(token))  # tautannya tetap berlaku
    assert _jalan(pf.ambil_profil(KODE))["email_faskes"] == "a@rs.test"


def test_kirim_ulang_tetap_atas_nama_peminta_asli(db):
    _jalan(pf.atur_pin(KODE, PIN, None))
    _jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Petugas A", PIN))
    _mundurkan(db, 61)
    token, email = _jalan(pf.kirim_ulang_email(KODE))
    _jalan(pf.konfirmasi_email(token))
    assert email == "a@rs.test" and _jalan(pf.ambil_profil(KODE))["diubah_oleh"] == "Petugas A"
    assert db("SELECT DISTINCT oleh FROM token_email_fkrtl")[0][0] == "Petugas A"


@pytest.mark.parametrize("email,sah", [
    ("pic.rs+1@rs-contoh.co.id", True), ("a@b.co", True), ("a@b.com\x1fx.co", False), ("(c)a@b.com", False),
    ("a,b@rs.test", False), ("a\\b@rs.test", False), ("a\x00@rs.test", False), ("a@-rs.test", False),
    ("a b@rs.test", False), ("a@rs.test\r\nBcc: x@y.co", False), ("a" * 250 + "@b.co", False)])
def test_email_sah_menolak_alamat_yang_dinormalkan_smtplib(email, sah):
    assert pf.email_sah(email) is sah


def test_skema_diulang_tanpa_alter_bila_kolom_lengkap_dan_melengkapi_bila_kurang(db):
    import asyncpg

    _jalan(pf.ambil_profil(KODE))  # skema pertama kali
    dsn = os.environ[pf.audit_log.DSN_ENV]

    async def ulang():
        conn = await asyncpg.connect(dsn)
        try:
            async with conn.transaction():
                await conn.execute(pf.SKEMA_SQL)
                return await conn.fetchval(
                    "SELECT count(*) FROM pg_locks WHERE locktype = 'relation' AND mode = 'AccessExclusiveLock' "
                    "AND relation = 'profil_fkrtl'::regclass AND pid = pg_backend_pid()")
        finally:
            await conn.close()

    assert _jalan(ulang()) == 0
    db("ALTER TABLE profil_fkrtl DROP COLUMN pic_diubah_oleh")
    assert _jalan(ulang()) == 1
    assert db("SELECT count(*) FROM information_schema.columns WHERE table_name = 'profil_fkrtl' "
              "AND column_name = 'pic_diubah_oleh'")[0][0] == 1


def test_permintaan_super_admin_kedaluwarsa_boleh_dibatalkan_petugas(db):
    _jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Super Admin", wajib_pin=False))
    _mundurkan(db, 31 * 60)
    with pytest.raises(pf.PermintaanSuperAdmin):
        _jalan(pf.kirim_ulang_email(KODE))
    _jalan(pf.batalkan_ganti_email(KODE))
    assert _jalan(pf.ambil_profil(KODE))["permintaan_email"] is None


def test_tabel_token_lama_tanpa_kolom_super_admin_dilengkapi_saat_cold_start(db, monkeypatch):
    _jalan(pf.ambil_profil(KODE))
    db("ALTER TABLE token_email_fkrtl DROP COLUMN oleh_super_admin")
    monkeypatch.setattr(pf, "_skema_siap", False)  # cold start berikutnya
    token = _jalan(pf.minta_ganti_email(KODE, "a@rs.test", "Super Admin", wajib_pin=False))
    _mundurkan(db, 61)
    with pytest.raises(pf.PermintaanSuperAdmin):
        _jalan(pf.batalkan_ganti_email(KODE))
    _jalan(pf.konfirmasi_email(token))


def test_petugas_ber_pin_tidak_bisa_menimpa_permintaan_super_admin_yang_berjalan(db):
    _jalan(pf.atur_pin(KODE, PIN, None))
    token = _jalan(pf.minta_ganti_email(KODE, "admin@rs.test", "Super Admin", wajib_pin=False))
    _mundurkan(db, 61)
    with pytest.raises(pf.PermintaanSuperAdmin):
        _jalan(pf.minta_ganti_email(KODE, "petugas@rs.test", "Petugas A", PIN))
    assert db("SELECT pin_gagal FROM profil_fkrtl")[0][0] == 0  # ditolak sebelum PIN diperiksa
    assert _jalan(pf.ambil_profil(KODE))["permintaan_email"]["oleh_super_admin"] is True
    _jalan(pf.konfirmasi_email(token))  # tautan Super Admin tetap berlaku


def test_petugas_boleh_minta_baru_setelah_permintaan_super_admin_kedaluwarsa(db):
    _jalan(pf.atur_pin(KODE, PIN, None))
    _jalan(pf.minta_ganti_email(KODE, "admin@rs.test", "Super Admin", wajib_pin=False))
    _mundurkan(db, 31 * 60)
    _jalan(pf.minta_ganti_email(KODE, "petugas@rs.test", "Petugas A", PIN))
    permintaan = _jalan(pf.ambil_profil(KODE))["permintaan_email"]
    assert permintaan["email_baru"] == "petugas@rs.test" and permintaan["oleh_super_admin"] is False


def test_nama_tampilan_super_admin_per_akun_dengan_nama_lama(db):
    assert _jalan(pf.nama_admin("auth0|ceo")) is None
    assert _jalan(pf.simpan_nama_admin("auth0|ceo", "Andi")) is None
    assert _jalan(pf.simpan_nama_admin("auth0|ceo", "Andi Admin")) == "Andi"
    assert _jalan(pf.nama_admin("auth0|ceo")) == "Andi Admin"
    assert _jalan(pf.nama_admin("auth0|lain")) is None
