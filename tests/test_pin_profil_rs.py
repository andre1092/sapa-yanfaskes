"""PIN profil RS: enkripsi, PIN lemah, penyimpanan atomik di Postgres, dan endpoint (petugas dan Super Admin)."""
import asyncio
import base64
import os
import shutil
import socket
import subprocess
import time

import pytest

import test_api_auth  # noqa: F401  (menambahkan api/ ke sys.path)
import audit_log  # noqa: E402
import profil_fkrtl as pf  # noqa: E402

KODE, KODE_LAIN = "1329R001", "0189R019"
KUNCI = base64.b64encode(bytes(range(32))).decode()
KUNCI_LAIN = base64.b64encode(bytes(range(1, 33))).decode()


@pytest.fixture
def kunci(monkeypatch):
    monkeypatch.setenv(pf.KUNCI_ENV, KUNCI)
    monkeypatch.delenv(pf.KUNCI_LAMA_ENV, raising=False)


# --- kunci dan enkripsi ---

@pytest.mark.parametrize("nilai", [None, "", "bukan base64!", base64.b64encode(b"x" * 31).decode(),
                                   base64.b64encode(b"x" * 33).decode()])
def test_kunci_tidak_sah_berarti_tidak_siap(monkeypatch, nilai):
    if nilai is None:
        monkeypatch.delenv(pf.KUNCI_ENV, raising=False)
    else:
        monkeypatch.setenv(pf.KUNCI_ENV, nilai)
    with pytest.raises(pf.PinTidakSiap):
        pf.enkripsi("482913", KODE)


def test_enkripsi_bolak_balik_dan_nonce_acak(kunci):
    a, b = pf.enkripsi("482913", KODE), pf.enkripsi("482913", KODE)
    assert a["pin_enc"] != b["pin_enc"] and a["pin_nonce"] != b["pin_nonce"]
    assert b"482913" not in a["pin_enc"]
    assert pf.dekripsi(a, KODE) == "482913"


def test_pin_tidak_bisa_dipindah_ke_rs_lain(kunci):
    with pytest.raises(pf.PinRusak):
        pf.dekripsi(pf.enkripsi("482913", KODE), KODE_LAIN)


def test_rotasi_kunci_lama_hanya_untuk_dekripsi(monkeypatch, kunci):
    lama = pf.enkripsi("482913", KODE)
    monkeypatch.setenv(pf.KUNCI_ENV, KUNCI_LAIN)
    with pytest.raises(pf.PinRusak):
        pf.dekripsi(lama, KODE)
    monkeypatch.setenv(pf.KUNCI_LAMA_ENV, KUNCI)
    assert pf.dekripsi(lama, KODE) == "482913"
    assert pf.perlu_enkripsi_ulang(lama, KODE)
    assert not pf.perlu_enkripsi_ulang(pf.enkripsi("482913", KODE), KODE)


@pytest.mark.parametrize("pin", ["12345", "1234567", "12a456", "111111", "123456", "654321", "329001", "132900",
                                 " 48291", "４８２９１３"])
def test_pin_lemah_ditolak(pin):
    assert pf.pin_lemah(pin, KODE)


def test_pin_kuat_diterima():
    assert not pf.pin_lemah("482913", KODE)


# --- penyimpanan di Postgres asli (dilewati bila initdb tidak tersedia) ---

def _port_bebas():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def klaster(tmp_path_factory):
    initdb, pg_ctl = shutil.which("initdb"), shutil.which("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.skip("Postgres lokal tidak tersedia")
    data = tmp_path_factory.mktemp("pg")
    env = {**os.environ, "LC_ALL": "C", "LANG": "C"}
    subprocess.run([initdb, "-D", str(data), "-U", "uji", "--auth=trust", "-E", "UTF8", "--no-locale"], check=True, capture_output=True, env=env)
    port = _port_bebas()
    subprocess.run([pg_ctl, "-D", str(data), "-o", f"-p {port} -c listen_addresses=127.0.0.1 -c unix_socket_directories=''",
                    "-l", str(data / "log"), "-w", "start"],
                   check=True, capture_output=True, env=env)
    try:
        yield port
    finally:
        subprocess.run([pg_ctl, "-D", str(data), "-m", "immediate", "stop"], capture_output=True)


@pytest.fixture
def db(klaster, monkeypatch, kunci, request):
    import asyncpg

    nama = "uji_" + request.node.name.lower().replace("[", "_").replace("]", "").replace("-", "_")[:50]

    async def buat():
        conn = await asyncpg.connect(f"postgresql://uji@127.0.0.1:{klaster}/postgres")
        await conn.execute(f'DROP DATABASE IF EXISTS "{nama}"')
        await conn.execute(f'CREATE DATABASE "{nama}"')
        await conn.close()

    asyncio.run(buat())
    monkeypatch.setenv(audit_log.DSN_ENV, f"postgresql://uji@127.0.0.1:{klaster}/{nama}")
    monkeypatch.setattr(audit_log, "_schema_ready", False)
    monkeypatch.setattr(audit_log, "_wadah_per_loop", {}, raising=False)
    monkeypatch.setattr(pf, "_skema_siap", False)

    async def sql(perintah, *args):
        conn = await asyncpg.connect(f"postgresql://uji@127.0.0.1:{klaster}/{nama}")
        try:
            return await conn.fetch(perintah, *args)
        finally:
            await conn.close()

    return lambda perintah, *args: asyncio.run(sql(perintah, *args))


AUDIT = {"actor": "auth0|ceo", "role": "super_admin", "action": "POST /api/v1/pengguna-fkrtl/rs/1329R001/pin/lihat",
         "target": "/api/v1/pengguna-fkrtl/rs/1329R001/pin/lihat", "status": 200, "ip": "10.0.0.0"}


def _jalan(coro):
    return asyncio.run(coro)


def test_pin_pertama_lalu_ganti_butuh_pin_lama(db):
    assert _jalan(pf.status_pin(KODE)) == {"pin_ada": False, "terkunci_sampai": None, "kunci_tetap": False,
                                           "aktif_sejak": None, "siap": True}
    _jalan(pf.atur_pin(KODE, "482913", None))
    assert _jalan(pf.status_pin(KODE))["pin_ada"]
    with pytest.raises(pf.PinSalah):
        _jalan(pf.atur_pin(KODE, "739154", None))
    with pytest.raises(pf.PinSalah):
        _jalan(pf.atur_pin(KODE, "739154", "000001"))
    _jalan(pf.atur_pin(KODE, "739154", "482913"))
    assert _jalan(pf.verifikasi_pin(KODE, "739154"))
    assert b"739154" not in bytes(db("SELECT pin_enc FROM profil_fkrtl")[0]["pin_enc"])


def test_lima_salah_dikunci_dan_benar_mengosongkan_penghitung(db):
    _jalan(pf.atur_pin(KODE, "482913", None))
    for _ in range(4):
        assert not _jalan(pf.verifikasi_pin(KODE, "000001"))
    assert _jalan(pf.verifikasi_pin(KODE, "482913"))
    assert db("SELECT pin_gagal FROM profil_fkrtl")[0]["pin_gagal"] == 0
    for _ in range(5):
        assert not _jalan(pf.verifikasi_pin(KODE, "000001"))
    with pytest.raises(pf.PinTerkunci):
        _jalan(pf.verifikasi_pin(KODE, "482913"))  # PIN benar pun ditolak selama terkunci


def test_percobaan_serentak_tetap_terhitung_semua(db):
    _jalan(pf.atur_pin(KODE, "482913", None))

    async def serentak():
        return await asyncio.gather(*[pf.verifikasi_pin(KODE, "000001") for _ in range(4)], return_exceptions=True)

    _jalan(serentak())
    assert db("SELECT pin_gagal FROM profil_fkrtl")[0]["pin_gagal"] == 4


def test_tiga_kali_terkunci_dalam_sehari_menjadi_kunci_tetap(db):
    _jalan(pf.atur_pin(KODE, "482913", None))
    for putaran in range(3):
        for _ in range(5):
            try:
                _jalan(pf.verifikasi_pin(KODE, "000001"))
            except pf.PinTerkunci:
                pass
        if putaran < 2:  # kunci sementara habis
            db("UPDATE profil_fkrtl SET pin_kunci_sampai = now() - interval '1 second'")
    db("UPDATE profil_fkrtl SET pin_kunci_sampai = now() - interval '1 second'")
    assert _jalan(pf.status_pin(KODE))["kunci_tetap"]
    with pytest.raises(pf.PinTerkunci):
        _jalan(pf.verifikasi_pin(KODE, "482913"))
    _jalan(pf.atur_ulang_pin(KODE, AUDIT, "Super Admin"))
    assert _jalan(pf.status_pin(KODE)) == {"pin_ada": False, "terkunci_sampai": None, "kunci_tetap": False,
                                           "aktif_sejak": None, "siap": True}


def test_lihat_pin_menulis_audit_dan_notifikasi_dalam_satu_transaksi(db):
    _jalan(pf.atur_pin(KODE, "482913", None))
    assert _jalan(pf.lihat_pin(KODE, AUDIT, "Super Admin")) == "482913"
    audit = db("SELECT actor, action, target, status FROM audit_log")
    assert [dict(r) for r in audit] == [{k: AUDIT[k] for k in ("actor", "action", "target", "status")}]
    assert "482913" not in repr(audit)
    notif = _jalan(pf.daftar_notifikasi(KODE))
    assert [(n["jenis"], n["oleh"], n["dibaca_pada"]) for n in notif] == [("pin_dilihat", "Super Admin", None)]


def test_audit_gagal_berarti_pin_tidak_keluar_dan_notifikasi_batal(db):
    _jalan(pf.atur_pin(KODE, "482913", None))
    _jalan(pf.daftar_notifikasi(KODE))  # skema audit dan profil sudah dibuat
    db("CREATE OR REPLACE FUNCTION tolak() RETURNS trigger AS $$ BEGIN RAISE EXCEPTION 'tolak'; END $$ LANGUAGE plpgsql")
    db("CREATE TRIGGER tolak_insert BEFORE INSERT ON audit_log FOR EACH ROW EXECUTE FUNCTION tolak()")
    with pytest.raises(Exception):
        _jalan(pf.lihat_pin(KODE, AUDIT, "Super Admin"))
    assert _jalan(pf.daftar_notifikasi(KODE)) == []


def test_tanpa_dsn_tidak_siap(monkeypatch, kunci):
    monkeypatch.delenv(audit_log.DSN_ENV, raising=False)
    with pytest.raises(pf.PinTidakSiap):
        _jalan(pf.lihat_pin(KODE, AUDIT, "Super Admin"))


def test_kuota_sepuluh_lihat_per_jam_per_super_admin(db):
    _jalan(pf.atur_pin(KODE, "482913", None))
    for _ in range(10):
        _jalan(pf.lihat_pin(KODE, AUDIT, "Super Admin"))
    with pytest.raises(pf.KuotaHabis):
        _jalan(pf.lihat_pin(KODE, AUDIT, "Super Admin"))
    assert len(db("SELECT 1 FROM audit_log")) == 10
    _jalan(pf.lihat_pin(KODE, {**AUDIT, "actor": "auth0|lain"}, "Super Admin 2"))


def test_lihat_pin_belum_dibuat(db):
    with pytest.raises(pf.PinBelumAda):
        _jalan(pf.lihat_pin(KODE, AUDIT, "Super Admin"))


def test_notifikasi_tidak_bisa_dihapus_dan_dibaca_hanya_sekali(db):
    _jalan(pf.atur_pin(KODE, "482913", None))
    _jalan(pf.lihat_pin(KODE, AUDIT, "Super Admin"))
    nid = _jalan(pf.daftar_notifikasi(KODE))[0]["id"]
    assert not _jalan(pf.tandai_dibaca(KODE_LAIN, nid))  # RS lain tidak bisa menandai
    assert _jalan(pf.tandai_dibaca(KODE, nid))
    assert _jalan(pf.daftar_notifikasi(KODE))[0]["dibaca_pada"] is not None
    for perintah in ("DELETE FROM notifikasi_fkrtl", "UPDATE notifikasi_fkrtl SET dibaca_pada = NULL",
                     "UPDATE notifikasi_fkrtl SET jenis = 'lain'", "TRUNCATE notifikasi_fkrtl"):
        with pytest.raises(Exception):
            db(perintah)


# --- perbaikan dari review ---

@pytest.mark.parametrize("pin", ["890123", "098765", "109876", "567890"])
def test_urutan_melingkar_lemah(pin):
    assert pf.pin_lemah(pin, KODE)


def _putar_kunci(monkeypatch):
    monkeypatch.setenv(pf.KUNCI_ENV, KUNCI_LAIN)
    monkeypatch.setenv(pf.VERSI_ENV, "2")
    monkeypatch.setenv(pf.KUNCI_LAMA_ENV, KUNCI)


def test_rotasi_selesai_lewat_lihat_dan_rotasi_semua(db, monkeypatch):
    _jalan(pf.atur_pin(KODE, "482913", None))
    _jalan(pf.atur_pin(KODE_LAIN, "739154", None))
    _putar_kunci(monkeypatch)
    assert _jalan(pf.lihat_pin(KODE, AUDIT, "Super Admin")) == "482913"
    assert [r["pin_versi"] for r in db("SELECT pin_versi FROM profil_fkrtl ORDER BY kode_ppk")] == [1, 2]  # 0189…, 1329…
    assert _jalan(pf.enkripsi_ulang_semua()) == {"diperbarui": 1, "gagal": 0, "sisa": 0}
    monkeypatch.delenv(pf.KUNCI_LAMA_ENV)
    assert _jalan(pf.lihat_pin(KODE_LAIN, AUDIT, "Super Admin")) == "739154"
    assert _jalan(pf.verifikasi_pin(KODE, "482913"))


@pytest.mark.parametrize("nilai", ["0", "-1", "abc", "1.5"])
def test_versi_kunci_tidak_sah_tidak_siap(monkeypatch, kunci, nilai):
    monkeypatch.setenv(pf.VERSI_ENV, nilai)
    with pytest.raises(pf.PinTidakSiap):
        pf.enkripsi("482913", KODE)


def test_pin_rusak_tidak_meninggalkan_audit_notifikasi_kuota(db, monkeypatch):
    _jalan(pf.atur_pin(KODE, "482913", None))
    monkeypatch.setenv(pf.KUNCI_ENV, KUNCI_LAIN)  # kunci salah, tanpa kunci lama
    with pytest.raises(pf.PinRusak):
        _jalan(pf.lihat_pin(KODE, AUDIT, "Super Admin"))
    assert db("SELECT 1 FROM audit_log") == [] and db("SELECT 1 FROM notifikasi_fkrtl") == []
    assert db("SELECT 1 FROM kuota_lihat_pin") == []


@pytest.mark.parametrize("aneh", ["\ud800\ud800\ud800", "48291３", None, 482913])
def test_pin_lama_aneh_dihitung_salah(db, aneh):
    _jalan(pf.atur_pin(KODE, "482913", None))
    with pytest.raises(pf.PinSalah) as galat:
        _jalan(pf.atur_pin(KODE, "739154", aneh if aneh is not None else ""))
    assert galat.value.sisa == 4
    assert db("SELECT pin_gagal FROM profil_fkrtl")[0]["pin_gagal"] == 1


def test_salah_kelima_langsung_terkunci_dan_sisa_berkurang(db):
    _jalan(pf.atur_pin(KODE, "482913", None))
    for sisa in (4, 3, 2, 1):
        with pytest.raises(pf.PinSalah) as galat:
            _jalan(pf.atur_pin(KODE, "739154", "000001"))
        assert galat.value.sisa == sisa
    with pytest.raises(pf.PinTerkunci) as galat:
        _jalan(pf.atur_pin(KODE, "739154", "000001"))
    assert galat.value.sampai is not None and galat.value.baru


def test_catat_notifikasi_untuk_rs(db):
    _jalan(pf.catat_notifikasi(KODE, "sandi_diatur_ulang", "Super Admin"))
    assert [n["jenis"] for n in _jalan(pf.daftar_notifikasi(KODE))] == ["sandi_diatur_ulang"]


def test_rotasi_tanpa_naik_versi_tetap_tuntas(db, monkeypatch):
    _jalan(pf.atur_pin(KODE, "482913", None))
    monkeypatch.setenv(pf.KUNCI_ENV, KUNCI_LAIN)  # versi tetap 1
    monkeypatch.setenv(pf.KUNCI_LAMA_ENV, KUNCI)
    assert _jalan(pf.enkripsi_ulang_semua()) == {"diperbarui": 1, "gagal": 0, "sisa": 0}
    monkeypatch.delenv(pf.KUNCI_LAMA_ENV)
    assert _jalan(pf.lihat_pin(KODE, AUDIT, "Super Admin")) == "482913"


def test_ganti_pin_tanpa_pin_lama_saat_terkunci_423(db):
    _jalan(pf.atur_pin(KODE, "482913", None))
    db("UPDATE profil_fkrtl SET pin_kunci_tetap = true")
    with pytest.raises(pf.PinTerkunci):
        _jalan(pf.atur_pin(KODE, "739154", None))


def test_modul_bisa_diimpor_sebagai_paket():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    hasil = subprocess.run([__import__("sys").executable, "-c", "import api.index"], cwd=root, capture_output=True, text=True)
    assert hasil.returncode == 0, hasil.stderr[-500:]
