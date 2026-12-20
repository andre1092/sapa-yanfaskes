"""Endpoint PIN profil RS: kode RS dari akun di server, step-up Super Admin, audit gagal tertutup, tanpa cache."""
import logging
import time

import pytest
from fastapi.testclient import TestClient

from test_api_auth import token
from test_pengguna_fkrtl import FakeAuth0, REF, _flag_0, api  # noqa: F401  (fixture)

KODE_PETUGAS = "0114R001"
PETUGAS, SUPER = ["Petugas RS"], ["super_admin"]


class Penyimpan:
    """Pengganti fungsi database profil_fkrtl; mencatat panggilan dan bisa dibuat galat."""

    def __init__(self, pf):
        self.pf, self.panggil, self.galat = pf, [], {}

    def pasang(self, monkeypatch, api):
        for nama, hasil in {"status_pin": {"pin_ada": True, "terkunci_sampai": None, "kunci_tetap": False},
                            "atur_pin": None, "lihat_pin": "482913", "atur_ulang_pin": None,
                            "daftar_notifikasi": [{"id": 7, "at": "2026-12-16T07:00:00+07:00", "jenis": "pin_dilihat",
                                                   "oleh": "Super Admin", "dibaca_pada": None}],
                            "tandai_dibaca": True, "catat_notifikasi": None,
                            "enkripsi_ulang_semua": {"diperbarui": 2, "gagal": 0, "sisa": 0}}.items():
            monkeypatch.setattr(api.profil_fkrtl, nama, self._palsu(nama, hasil))

    def _palsu(self, nama, hasil):
        async def f(*args):
            self.panggil.append((nama, args))
            if nama in self.galat:
                raise self.galat[nama]
            return hasil
        return f


@pytest.fixture
def db(api, monkeypatch):
    p = Penyimpan(api.profil_fkrtl)
    p.pasang(monkeypatch, api)
    tulis = []

    async def tulis_audit(entry):
        tulis.append(entry)

    monkeypatch.setattr(api.audit_log, "write_entry", tulis_audit)
    p.audit_middleware = tulis
    return p


def call(api, method, path, roles, sub="auth0|ceo", body=None, **klaim):
    headers = {"Authorization": f"Bearer {token(api, sub=sub, **{api.ROLES_CLAIM: roles}, **klaim)}"}
    return TestClient(api.app, raise_server_exceptions=False).request(method, path, headers=headers, json=body)


def segar(api, umur=10):
    return {api.AUTH_TIME_CLAIM: int(time.time()) - umur}


LIHAT = "/api/v1/pengguna-fkrtl/rs/0211R002/pin/lihat"


# --- petugas RS ---

def test_petugas_melihat_status_pin_rs_akunnya_sendiri(api, db):
    res = call(api, "GET", "/api/v1/profil-rs/pin", PETUGAS, sub="auth0|petugas")
    assert res.status_code == 200 and res.json()["pin_ada"] is True
    assert db.panggil == [("status_pin", (KODE_PETUGAS,))]
    assert res.headers["cache-control"] == "no-store"


def test_petugas_membuat_pin_untuk_rs_akunnya(api, db):
    res = call(api, "PUT", "/api/v1/profil-rs/pin", PETUGAS, sub="auth0|petugas", body={"pin_baru": "482913"})
    assert res.status_code == 204
    assert db.panggil == [("atur_pin", (KODE_PETUGAS, "482913", None))]


@pytest.mark.parametrize("galat,status", [("PinLemah", 400), ("PinSalah", 403), ("PinTerkunci", 423),
                                          ("PinTidakSiap", 503), ("PinRusak", 503)])
def test_galat_atur_pin_tidak_memantulkan_pin(api, db, galat, status):
    db.galat["atur_pin"] = getattr(api.profil_fkrtl, galat)()
    res = call(api, "PUT", "/api/v1/profil-rs/pin", PETUGAS, sub="auth0|petugas",
               body={"pin_baru": "482913", "pin_lama": "739154"})
    assert res.status_code == status
    assert "482913" not in res.text and "739154" not in res.text


@pytest.mark.parametrize("body", [{}, {"pin_baru": 482913}, {"pin_baru": ["482913"]}, {"pin_baru": "482913", "pin_lama": 1}, []])
def test_isian_tidak_sah_400_tanpa_memantulkan_isian(api, db, body):
    res = call(api, "PUT", "/api/v1/profil-rs/pin", PETUGAS, sub="auth0|petugas", body=body)
    assert res.status_code == 400 and "482913" not in res.text
    assert db.panggil == []


def test_petugas_wajib_ganti_sandi_belum_boleh_membuat_pin(api, db):
    api.fake.users["auth0|petugas"]["app_metadata"]["wajib_ganti_sandi"] = True
    assert call(api, "PUT", "/api/v1/profil-rs/pin", PETUGAS, sub="auth0|petugas", body={"pin_baru": "482913"}).status_code == 403
    assert db.panggil == []


@pytest.mark.parametrize("kode", ["", "bukan"])
def test_petugas_tanpa_kode_ppk_sah_ditolak(api, db, kode):
    api.fake.users["auth0|petugas"]["app_metadata"]["kode_ppk"] = kode
    assert call(api, "GET", "/api/v1/profil-rs/pin", PETUGAS, sub="auth0|petugas").status_code == 403


@pytest.mark.parametrize("roles", [["viewer"], ["admin"], SUPER])
def test_profil_rs_hanya_untuk_petugas(api, db, roles):
    assert call(api, "GET", "/api/v1/profil-rs/pin", roles).status_code == 403
    assert call(api, "GET", "/api/v1/profil-rs/notifikasi", roles).status_code == 403


def test_notifikasi_rs_sendiri_dan_tandai_dibaca(api, db):
    res = call(api, "GET", "/api/v1/profil-rs/notifikasi", PETUGAS, sub="auth0|petugas")
    assert res.status_code == 200 and res.json()[0]["jenis"] == "pin_dilihat"
    assert call(api, "POST", "/api/v1/profil-rs/notifikasi/7/dibaca", PETUGAS, sub="auth0|petugas").status_code == 204
    assert db.panggil[-1] == ("tandai_dibaca", (KODE_PETUGAS, 7))


def test_tandai_dibaca_milik_rs_lain_404(api, db, monkeypatch):
    async def tidak(*a):
        return False
    monkeypatch.setattr(api.profil_fkrtl, "tandai_dibaca", tidak)
    assert call(api, "POST", "/api/v1/profil-rs/notifikasi/8/dibaca", PETUGAS, sub="auth0|petugas").status_code == 404


# --- Super Admin melihat PIN ---

def test_super_admin_dengan_login_segar_melihat_pin(api, db):
    res = call(api, "POST", LIHAT, SUPER, **segar(api))
    assert res.status_code == 200 and res.json() == {"pin": "482913"}
    assert res.headers["cache-control"] == "no-store" and res.headers["pragma"] == "no-cache"
    nama, (kode, entry, oleh) = db.panggil[0]
    assert (nama, kode) == ("lihat_pin", "0211R002")
    assert entry["actor"] == "auth0|ceo" and entry["status"] == 200 and "482913" not in repr(entry)
    assert oleh == "Super Admin CEO"
    assert db.audit_middleware == []  # baris audit ditulis dalam transaksi, tidak dobel


@pytest.mark.parametrize("nama", ["", "ceo@test", None])
def test_nama_super_admin_tidak_terbaca_memakai_label_peran_dan_aksi_tetap_jalan(api, db, nama):
    """Nama akun Auth0 bisa berupa email: email admin tidak boleh sampai ke pemberitahuan faskes."""
    if nama is None:
        del api.fake.users["auth0|ceo"]
    else:
        api.fake.users["auth0|ceo"]["name"] = nama
    assert call(api, "POST", LIHAT, SUPER, **segar(api)).status_code == 200
    assert call(api, "POST", LIHAT.replace("lihat", "atur-ulang"), SUPER).status_code == 204
    assert [(n, a[2]) for n, a in db.panggil] == [("lihat_pin", "Super Admin"), ("atur_ulang_pin", "Super Admin")]


@pytest.mark.parametrize("klaim", [{}, "tua", "masa_depan", "teks"])
def test_tanpa_login_ulang_segar_403(api, db, klaim):
    if klaim == "tua":
        klaim = segar(api, umur=301)
    elif klaim == "masa_depan":
        klaim = segar(api, umur=-120)
    elif klaim == "teks":
        klaim = {api.AUTH_TIME_CLAIM: "sekarang"}
    res = call(api, "POST", LIHAT, SUPER, **klaim)
    assert res.status_code == 403 and res.json()["detail"] == api.PESAN_MASUK_ULANG
    assert db.panggil == []


@pytest.mark.parametrize("roles", [["admin"], PETUGAS, ["viewer"]])
def test_hanya_super_admin(api, db, roles):
    assert call(api, "POST", LIHAT, roles, sub="auth0|petugas", **segar(api)).status_code == 403
    assert db.panggil == []


@pytest.mark.parametrize("galat,status", [("KuotaHabis", 429), ("PinBelumAda", 404), ("PinTidakSiap", 503),
                                          ("PinRusak", 503), (None, 503)])
def test_galat_lihat_pin_tanpa_pin(api, db, galat, status):
    db.galat["lihat_pin"] = getattr(api.profil_fkrtl, galat)() if galat else RuntimeError("audit gagal")
    res = call(api, "POST", LIHAT, SUPER, **segar(api))
    assert res.status_code == status and "482913" not in res.text
    assert db.audit_middleware and db.audit_middleware[0]["status"] == status  # percobaan gagal tetap tercatat


@pytest.mark.parametrize("kode", ["1329r001", "1329R00", "..", "1329R001x"])
def test_kode_path_tidak_sah(api, db, kode):
    res = call(api, "POST", f"/api/v1/pengguna-fkrtl/rs/{kode}/pin/lihat", SUPER, **segar(api))
    assert res.status_code in (400, 404)
    assert db.panggil == []


def test_atur_ulang_pin_oleh_super_admin(api, db):
    res = call(api, "POST", "/api/v1/pengguna-fkrtl/rs/0211R002/pin/atur-ulang", SUPER)
    assert res.status_code == 204
    nama, (kode, entry, oleh) = db.panggil[0]
    assert (nama, kode, entry["status"]) == ("atur_ulang_pin", "0211R002", 204)
    assert db.audit_middleware == []
    assert call(api, "POST", "/api/v1/pengguna-fkrtl/rs/0211R002/pin/atur-ulang", ["admin"]).status_code == 403


def test_pin_tidak_pernah_masuk_log(api, db, caplog):
    caplog.set_level(logging.DEBUG)
    call(api, "PUT", "/api/v1/profil-rs/pin", PETUGAS, sub="auth0|petugas", body={"pin_baru": "482913"})
    call(api, "POST", LIHAT, SUPER, **segar(api))
    db.galat["lihat_pin"] = RuntimeError("482913")  # galat yang memuat PIN pun tidak dicetak
    call(api, "POST", LIHAT, SUPER, **segar(api))
    assert "482913" not in caplog.text


def test_pin_salah_memberi_sisa_percobaan(api, db):
    db.galat["atur_pin"] = api.profil_fkrtl.PinSalah(3)
    res = call(api, "PUT", "/api/v1/profil-rs/pin", PETUGAS, sub="auth0|petugas", body={"pin_baru": "482913", "pin_lama": "000001"})
    assert res.status_code == 403 and res.json()["detail"] == "PIN lama salah. Sisa 3 percobaan."


def test_penguncian_baru_tercatat_di_audit(api, db):
    db.galat["atur_pin"] = api.profil_fkrtl.PinTerkunci(sampai=None, baru=True)
    res = call(api, "PUT", "/api/v1/profil-rs/pin", PETUGAS, sub="auth0|petugas", body={"pin_baru": "482913", "pin_lama": "000001"})
    assert res.status_code == 423
    assert db.audit_middleware[-1]["target"].endswith("pin_dikunci_tetap")


@pytest.mark.parametrize("nid", ["99999999999999999999", "0", "-1"])
def test_id_notifikasi_di_luar_rentang_bukan_503(api, db, nid):
    res = call(api, "POST", f"/api/v1/profil-rs/notifikasi/{nid}/dibaca", PETUGAS, sub="auth0|petugas")
    assert res.status_code in (404, 422)
    assert db.panggil == []


TANPA_AKUN = {"kode_ppk": "9999S999", "nama_ppk": "KLINIK CONTOH", "kabupaten": "Contoh", "kelas_ppk": "D"}


@pytest.fixture
def dikecualikan(monkeypatch):
    monkeypatch.setenv("SAPA_FASKES_TANPA_AKUN", " 9999s999 ,")


def test_faskes_tanpa_akun_tidak_bisa_diberi_akun(api, db, monkeypatch, dikecualikan):
    monkeypatch.setattr(api, "fetch_csv_records", lambda *a, **k: REF + [TANPA_AKUN])
    daftar = call(api, "GET", "/api/v1/pengguna-fkrtl", SUPER).json()["faskes"]
    assert "9999S999" not in {f["kode_ppk"] for f in daftar} and len(daftar) == len(REF)
    res = call(api, "POST", "/api/v1/pengguna-fkrtl", SUPER, body={"nama": "Petugas", "email": "p@rs.test", "kode_ppk": "9999S999"})
    assert res.status_code == 400
    for path in ("/api/v1/pengguna-fkrtl/rs/9999S999/pin/lihat", "/api/v1/pengguna-fkrtl/rs/9999S999/pin/atur-ulang"):
        assert call(api, "POST", path, SUPER, **segar(api)).status_code == 404
    assert db.panggil == []


def test_akun_lama_faskes_tanpa_akun_tetap_berlabel(api, db, monkeypatch, dikecualikan):
    monkeypatch.setattr(api, "fetch_csv_records", lambda *a, **k: REF + [TANPA_AKUN])
    api.fake.users["auth0|petugas"]["app_metadata"]["kode_ppk"] = "9999S999"
    pengguna = call(api, "GET", "/api/v1/pengguna-fkrtl", SUPER).json()["pengguna"]
    assert next(p for p in pengguna if p["kode_ppk"] == "9999S999")["faskes"]["nama_ppk"] == TANPA_AKUN["nama_ppk"]


def test_pemeriksaan_kode_tanpa_google_sheets(api, db, monkeypatch):
    def gagal(*a, **k):
        raise AssertionError("tidak boleh mengambil Google Sheets")
    monkeypatch.setattr(api, "fetch_csv_records", gagal)
    assert call(api, "POST", LIHAT, SUPER, **segar(api)).status_code == 200
    assert call(api, "GET", "/api/v1/profil-rs/pin", PETUGAS, sub="auth0|petugas").status_code == 200


def test_atur_ulang_sandi_tetap_200_bila_metadata_aneh(api, db):
    api.fake.users["auth0|petugas"]["app_metadata"]["kode_ppk"] = 12345
    res = call(api, "POST", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas/atur-ulang-sandi", SUPER)
    assert res.status_code == 200 and res.json()["sandi_awal"]


def test_petugas_faskes_tanpa_akun_ditolak(api, db, monkeypatch, dikecualikan):
    monkeypatch.setattr(api, "fetch_csv_records", lambda *a, **k: REF + [TANPA_AKUN])
    api.fake.users["auth0|petugas"]["app_metadata"]["kode_ppk"] = "9999S999"
    assert call(api, "GET", "/api/v1/profil-rs/pin", PETUGAS, sub="auth0|petugas").status_code == 403


def test_atur_ulang_sandi_memberi_notifikasi_rs(api, db):
    assert call(api, "POST", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas/atur-ulang-sandi", SUPER).status_code == 200
    assert ("catat_notifikasi", (KODE_PETUGAS, "sandi_diatur_ulang", "Super Admin CEO untuk akun Petugas Soebandi")) in db.panggil


def test_rotasi_kunci_oleh_super_admin(api, db):
    res = call(api, "POST", "/api/v1/pengguna-fkrtl/pin/rotasi", SUPER)
    assert res.status_code == 200 and res.json() == {"diperbarui": 2, "gagal": 0, "sisa": 0}
    assert call(api, "POST", "/api/v1/pengguna-fkrtl/pin/rotasi", ["admin"]).status_code == 403


def test_notifikasi_atur_ulang_sandi_gagal_terlihat_di_audit(api, db):
    db.galat["catat_notifikasi"] = RuntimeError("db mati")
    res = call(api, "POST", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas/atur-ulang-sandi", SUPER)
    assert res.status_code == 200 and res.json()["sandi_awal"]
    assert db.audit_middleware[-1]["target"].endswith("notifikasi_gagal")


def test_tanpa_env_tidak_ada_faskes_dikecualikan(api, db, monkeypatch):
    monkeypatch.delenv("SAPA_FASKES_TANPA_AKUN", raising=False)
    monkeypatch.setattr(api, "fetch_csv_records", lambda *a, **k: REF + [TANPA_AKUN])
    daftar = call(api, "GET", "/api/v1/pengguna-fkrtl", SUPER).json()["faskes"]
    assert "9999S999" in {f["kode_ppk"] for f in daftar}
    assert call(api, "POST", "/api/v1/pengguna-fkrtl/rs/9999S999/pin/lihat", SUPER, **segar(api)).status_code == 200
