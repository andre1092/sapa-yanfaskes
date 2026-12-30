"""Staf Internal (staf BPJS Kesehatan cabang): lihat dan unduh data semua FKRTL, tanpa unggah, sinkron, atau administrasi.

Akunnya dikelola Super Admin di menu Pengguna Internal lewat Auth0 Management API (klien palsu, tanpa jaringan).
"""

import pytest

import test_pengguna_fkrtl as dasar
from test_api_auth import load_api

STAF = ["Staf Internal"]
SUB = "auth0|staf"
SA = ["super_admin"]
CEO = "auth0|ceo"


class FakeAuth0(dasar.FakeAuth0):
    def __init__(self):
        super().__init__()
        self.users[SUB] = {"user_id": SUB, "name": "Staf Cabang", "email": "staf@kantor.test", "blocked": False,
                           "app_metadata": {"sapa_peran": "staf_internal", "wajib_ganti_sandi": False}}

    def request(self, method, path, json=None, params=None):
        if method == "GET" and path == "/api/v2/users":
            self.calls.append((method, path, json))
            peran = params["q"].split('"')[1]
            return [u for u in self.users.values() if u["app_metadata"].get("sapa_peran") == peran]
        return super().request(method, path, json, params)


@pytest.fixture(autouse=True)
def _flag_0(monkeypatch):
    monkeypatch.setenv("SAPA_LOGIN_BFF", "0")


@pytest.fixture
def api(monkeypatch):
    module = load_api(monkeypatch, AUTH0_DOMAIN="sapa.test.auth0.com", AUTH0_ROLE_PETUGAS_RS_ID="rol_petugas",
                      AUTH0_ROLE_STAF_INTERNAL_ID="rol_staf")
    for name in ("GCP_SA_CREDENTIALS_BASE64", "GCP_SA_CREDENTIALS_JSON"):
        monkeypatch.delenv(name, raising=False)
    fake = FakeAuth0()
    monkeypatch.setattr(module.pengguna_service, "get_client", lambda: fake)
    module.pengguna_service.lupakan_status()
    monkeypatch.setattr(module, "fetch_csv_records", lambda *args, **kwargs: dasar.REF)
    module.fake = fake
    return module


def call(api, method, path, roles=STAF, sub=SUB, body=None):
    return dasar.call(api, method, path, roles, sub=sub, body=body)


# --- Hak peran ---
UNDUH = ["/api/v1/fkrtl-export?type=faskes", "/api/v1/ssbi-jadwal/bulan", "/api/v1/surat-kontrol-detail/bulan"]
TERLARANG = [("GET", "/api/v1/fkrtl-antrol-stats?refresh=true"), ("GET", "/api/v1/fktp-antrol-stats?refresh=true"),
             ("POST", "/api/v1/ssbi-jadwal/periksa"), ("POST", "/api/v1/ssbi-jadwal/integrasikan"), ("GET", "/api/v1/ssbi-jadwal/status"),
             ("POST", "/api/v1/surat-kontrol/integrasikan"), ("GET", "/api/v1/surat-kontrol/status"),
             ("POST", "/api/v1/surat-kontrol-detail/integrasikan"), ("GET", "/api/v1/surat-kontrol-detail/status"),
             ("GET", "/api/v1/audit-log"), ("GET", "/api/v1/pengguna-fkrtl"), ("GET", "/api/v1/pengguna-internal"),
             ("GET", "/api/v1/profil-rs")]


@pytest.mark.parametrize("roles", [STAF, ["staf_internal"]])
@pytest.mark.parametrize("path", dasar.FKRTL + UNDUH)
def test_staf_boleh_melihat_dan_mengunduh_data_fkrtl(api, roles, path):
    assert call(api, "GET", path, roles).status_code not in (401, 403)


@pytest.mark.parametrize("method,path", TERLARANG)
def test_staf_ditolak_di_sinkron_unggah_dan_administrasi(api, method, path):
    assert call(api, method, path).status_code == 403


@pytest.mark.parametrize("roles", [STAF, ["staf_internal"]])
def test_staf_boleh_melihat_data_fktp(api, roles):
    # Keputusan CEO 2026-12-30: "Boleh lihat FKTP". Data FKTP hanya punya endpoint lihat, tanpa unduhan.
    assert call(api, "GET", "/api/v1/fktp-antrol-stats", roles).status_code not in (401, 403)
    assert call(api, "GET", "/api/v1/fktp-antrol-stats", dasar.PETUGAS, sub="auth0|petugas").status_code == 403


def test_akun_keliru_berperan_staf_dan_petugas_gagal_tertutup(api):
    dua = ["Staf Internal", "Petugas RS"]
    for path in ["/api/v1/fktp-antrol-stats", "/api/v1/fkrtl-export?type=faskes", "/api/v1/surat-kontrol-detail/bulan"]:
        assert call(api, "GET", path, dua).status_code == 403, path
    api.fake.users[SUB]["blocked"] = True
    api.pengguna_service.lupakan_status()  # status disimpan 30 detik; panggilan di atas sudah mengisinya
    res = call(api, "GET", "/api/v1/fkrtl-antrol-stats", dua)
    assert res.status_code == 403 and res.json() == {"detail": api.pengguna_service.PESAN_NONAKTIF}


@pytest.mark.parametrize("roles,sub", [(STAF, SUB), (["viewer"], CEO), (dasar.PETUGAS, "auth0|petugas")])
@pytest.mark.parametrize("nilai", ["on", "ON", "t", "Y", "yes", "True", "1"])
def test_sinkron_paksa_ditolak_untuk_semua_ejaan_benar(api, roles, sub, nilai):
    # FastAPI membaca on/t/y (huruf besar juga) sebagai benar; penjaga harus menolak semua ejaan itu.
    assert call(api, "GET", f"/api/v1/fkrtl-antrol-stats?refresh={nilai}", roles, sub=sub).status_code == 403
    assert call(api, "GET", f"/api/v1/fkrtl-antrol-stats?refresh=0&refresh={nilai}", roles, sub=sub).status_code == 403


@pytest.mark.parametrize("nilai", ["0", "false", "no", "off", "f", "n", ""])
def test_refresh_bernilai_salah_tetap_boleh(api, nilai):
    assert call(api, "GET", f"/api/v1/fkrtl-antrol-stats?refresh={nilai}").status_code not in (401, 403)


def test_unduhan_staf_tidak_dikunci_ke_satu_rs(api):
    # Petugas RS tanpa kode PPK ditolak (gagal tertutup); staf tidak punya kode PPK dan tetap boleh semua RS.
    api.fake.users["auth0|petugas"]["app_metadata"]["kode_ppk"] = ""
    assert call(api, "GET", "/api/v1/surat-kontrol-detail/bulan", dasar.PETUGAS, sub="auth0|petugas").status_code == 403
    assert call(api, "GET", "/api/v1/surat-kontrol-detail/bulan").status_code not in (401, 403)


def test_staf_wajib_ganti_sandi_awal_lalu_terbuka(api):
    api.fake.users[SUB]["app_metadata"]["wajib_ganti_sandi"] = True
    res = call(api, "GET", "/api/v1/fkrtl-export?type=faskes")
    assert res.status_code == 403 and res.json() == {"detail": api.pengguna_service.PESAN_WAJIB_GANTI}
    assert call(api, "GET", "/api/v1/akun/status").json()["wajib_ganti_sandi"] is True
    assert call(api, "POST", "/api/v1/akun/ganti-sandi", body={"sandi_baru": "SandiBaruKuat2026"}).status_code == 200
    assert call(api, "GET", "/api/v1/fkrtl-export?type=faskes").status_code not in (401, 403)


def test_staf_yang_sudah_ganti_sandi_diarahkan_ke_lupa_sandi(api):
    res = call(api, "POST", "/api/v1/akun/ganti-sandi", body={"sandi_baru": "SandiBaruKuat2026"})
    assert res.status_code == 403 and res.json()["detail"] == api.pengguna_service.PESAN_SUDAH_DIGANTI_STAF


def test_staf_nonaktif_ditolak_walau_token_masih_berlaku(api):
    api.fake.users[SUB]["blocked"] = True
    res = call(api, "GET", "/api/v1/fkrtl-antrol-stats")
    assert res.status_code == 403 and res.json() == {"detail": api.pengguna_service.PESAN_NONAKTIF}


def test_peran_lama_tidak_berubah(api):
    assert call(api, "GET", "/api/v1/fkrtl-export?type=faskes", ["viewer"], sub="auth0|ceo").status_code == 403
    assert call(api, "GET", "/api/v1/fktp-antrol-stats", ["viewer"], sub="auth0|ceo").status_code not in (401, 403)
    assert call(api, "GET", "/api/v1/surat-kontrol/status", ["admin"], sub="auth0|ceo").status_code not in (401, 403)


def test_label_peran_di_riwayat_aktivitas(api):
    assert api.role_label({api.ROLES_CLAIM: STAF}) == "staf_internal"
    assert api.audit_log.should_record("POST", "/api/v1/pengguna-internal", 201, "")
    assert api.audit_log.should_record("POST", "/api/v1/pengguna-internal/auth0%7Cstaf/atur-ulang-sandi", 200, "")
    assert api.audit_log.should_record("PATCH", "/api/v1/pengguna-internal/auth0%7Cstaf", 200, "")


# --- Menu Pengguna Internal (Super Admin) ---


@pytest.mark.parametrize("roles", [["viewer"], ["admin"], STAF, dasar.PETUGAS])
@pytest.mark.parametrize("method,path", [("GET", "/api/v1/pengguna-internal"), ("POST", "/api/v1/pengguna-internal"),
                                         ("POST", "/api/v1/pengguna-internal/auth0%7Cstaf/atur-ulang-sandi"),
                                         ("PATCH", "/api/v1/pengguna-internal/auth0%7Cstaf")])
def test_kelola_staf_hanya_super_admin(api, roles, method, path):
    body = {"nama": "A", "email": "a@kantor.test"} if path.endswith("internal") else {"aktif": False}
    assert call(api, method, path, roles, sub=CEO, body=body if method != "GET" else None).status_code == 403
    assert api.fake.users[SUB]["blocked"] is False


def test_daftar_hanya_staf(api):
    res = call(api, "GET", "/api/v1/pengguna-internal", SA, sub=CEO)
    assert res.status_code == 200 and res.json()["siap"] is True
    assert [(p["email"], p["aktif"]) for p in res.json()["pengguna"]] == [("staf@kantor.test", True)]
    assert "login_terakhir" in res.json()["pengguna"][0]


def test_buat_staf_memberi_sandi_awal_sekali(api):
    res = call(api, "POST", "/api/v1/pengguna-internal", SA, sub=CEO, body={"nama": "Staf Baru", "email": "Baru@Kantor.test"})
    assert res.status_code == 201 and res.headers["cache-control"] == "no-store"
    sandi = res.json()["sandi_awal"]
    assert api.pengguna_service.cek_sandi(sandi) is None
    dibuat = next(c for c in api.fake.calls if c[:2] == ("POST", "/api/v2/users"))[2]
    assert dibuat["password"] == sandi and dibuat["email"] == "baru@kantor.test"
    assert dibuat["app_metadata"] == {"sapa_peran": "staf_internal", "wajib_ganti_sandi": True}
    assert ("POST", "/api/v2/roles/rol_staf/users", {"users": ["auth0|baru"]}) in api.fake.calls


def test_buat_staf_dengan_username_bila_auth0_memakainya(api, monkeypatch):
    monkeypatch.setenv("AUTH0_PAKAI_USERNAME", "1")
    assert call(api, "POST", "/api/v1/pengguna-internal", SA, sub=CEO, body={"nama": "Staf Baru", "email": "b@kantor.test"}).status_code == 201
    assert next(c for c in api.fake.calls if c[:2] == ("POST", "/api/v2/users"))[2]["username"] == "staf-staf-baru-01"


def test_buat_staf_tanpa_role_auth0_belum_siap(api, monkeypatch):
    monkeypatch.delenv("AUTH0_ROLE_STAF_INTERNAL_ID")
    res = call(api, "POST", "/api/v1/pengguna-internal", SA, sub=CEO, body={"nama": "Staf Baru", "email": "b@kantor.test"})
    assert res.status_code == 503 and res.json()["detail"] == api.pengguna_service.PESAN_BELUM_SIAP
    assert not [c for c in api.fake.calls if c[:2] == ("POST", "/api/v2/users")]


@pytest.mark.parametrize("body", [{"nama": "A", "email": "bukan-email"}, {"nama": "", "email": "a@kantor.test"},
                                  {"nama": "x" * 101, "email": "a@kantor.test"}])
def test_buat_staf_menolak_isian_salah(api, body):
    assert call(api, "POST", "/api/v1/pengguna-internal", SA, sub=CEO, body=body).status_code in (400, 422)
    assert not [c for c in api.fake.calls if c[:2] == ("POST", "/api/v2/users")]


def test_atur_ulang_sandi_staf_mewajibkan_ganti_dan_mengakhiri_sesi(api):
    res = call(api, "POST", "/api/v1/pengguna-internal/auth0%7Cstaf/atur-ulang-sandi", SA, sub=CEO)
    assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
    assert api.pengguna_service.cek_sandi(res.json()["sandi_awal"]) is None
    assert api.fake.users[SUB]["app_metadata"]["wajib_ganti_sandi"] is True
    assert ("DELETE", "/api/v2/users/auth0%7Cstaf/sessions", None) in api.fake.calls


@pytest.mark.parametrize("method,path,body", [("POST", "/api/v1/pengguna-internal/auth0%7Cstaf/atur-ulang-sandi", None),
                                              ("PATCH", "/api/v1/pengguna-internal/auth0%7Cstaf", {"aktif": False})])
def test_auth0_bermasalah_dijawab_502_bukan_500(api, monkeypatch, method, path, body):
    asli = api.fake.request

    def gagal(m, p, json=None, params=None):
        if m == "GET" and p.startswith("/api/v2/users/"):
            raise api.pengguna_service.Auth0Error(503)
        return asli(m, p, json, params)

    monkeypatch.setattr(api.fake, "request", gagal)
    assert call(api, method, path, SA, sub=CEO, body=body).status_code == 502


def test_nonaktifkan_staf_mengakhiri_sesi(api):
    res = call(api, "PATCH", "/api/v1/pengguna-internal/auth0%7Cstaf", SA, sub=CEO, body={"aktif": False})
    assert res.status_code == 200 and api.fake.users[SUB]["blocked"] is True
    assert ("DELETE", "/api/v2/users/auth0%7Cstaf/sessions", None) in api.fake.calls


@pytest.mark.parametrize("method,path,body", [
    ("POST", "/api/v1/pengguna-internal/auth0%7Cpetugas/atur-ulang-sandi", None),
    ("PATCH", "/api/v1/pengguna-internal/auth0%7Cpetugas", {"aktif": False}),
    ("PATCH", "/api/v1/pengguna-internal/auth0%7Cceo", {"aktif": False}),
    ("POST", "/api/v1/pengguna-fkrtl/auth0%7Cstaf/atur-ulang-sandi", None),
    ("PATCH", "/api/v1/pengguna-fkrtl/auth0%7Cstaf", {"aktif": False}),
])
def test_tiap_menu_hanya_mengubah_akun_perannya(api, method, path, body):
    assert call(api, method, path, SA, sub=CEO, body=body).status_code == 404
    assert not [c for c in api.fake.calls if c[0] == "PATCH"]
