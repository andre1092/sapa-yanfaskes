"""Akun petugas RS: peran Petugas RS, wajib ganti sandi, dan pengelolaan oleh Super Admin.

Semua panggilan ke Auth0 Management API diganti klien palsu; tes tidak memakai jaringan.
"""

import re

import pytest
from fastapi.testclient import TestClient

from test_api_auth import load_api, token

REF = [
    {"kode_ppk": "0114R001", "nama_ppk": "RSD dr Soebandi", "kabupaten": "Jember", "kelas_ppk": "B"},
    {"kode_ppk": "0211R002", "nama_ppk": "RS Bhayangkara Bondowoso", "kabupaten": "Bondowoso", "kelas_ppk": "C"},
]


class FakeAuth0:
    """Meniru Management API secukupnya dan mencatat setiap panggilan."""

    def __init__(self):
        self.calls = []
        self.users = {
            "auth0|petugas": {"user_id": "auth0|petugas", "name": "Petugas Soebandi", "email": "petugas@rs.test", "blocked": False,
                              "app_metadata": {"sapa_peran": "petugas_rs", "kode_ppk": "0114R001", "wajib_ganti_sandi": False}},
            "auth0|ceo": {"user_id": "auth0|ceo", "name": "CEO", "email": "ceo@test", "app_metadata": {}},
        }

    def request(self, method, path, json=None, params=None):
        self.calls.append((method, path, json))
        if method == "GET" and path == "/api/v2/users":
            return [u for u in self.users.values() if u["app_metadata"].get("sapa_peran") == "petugas_rs"]
        if method == "POST" and path == "/api/v2/users":
            user = {"user_id": "auth0|baru", "name": json["name"], "email": json["email"], "blocked": False, "app_metadata": json["app_metadata"]}
            self.users[user["user_id"]] = user
            return user
        if method == "POST" and path == "/api/v2/tickets/password-change":
            return {"ticket": "https://sapa.test.auth0.com/lo/reset?ticket=RAHASIA#"}
        match = re.fullmatch(r"/api/v2/users/([^/]+)", path)
        if match:
            from urllib.parse import unquote
            user = self.users.get(unquote(match[1]))
            if user is None:
                raise LookupError("tidak ada")
            if method == "PATCH":
                user.update({k: v for k, v in json.items() if k not in ("password", "connection", "app_metadata")})
                user["app_metadata"].update(json.get("app_metadata", {}))
            return user
        return {}

    def send_change_password_email(self, email):
        self.calls.append(("EMAIL", email, None))



@pytest.fixture(autouse=True)
def _flag_0(monkeypatch):
    """Menu Pengguna FKRTL memakai Auth0 Management; saat flag 1 fiturnya 503. Perilaku flag 1 diuji di test_auth_bff.py dan test_akun_lokal.py."""
    monkeypatch.setenv("SAPA_LOGIN_BFF", "0")

@pytest.fixture
def api(monkeypatch):
    module = load_api(monkeypatch, AUTH0_DOMAIN="sapa.test.auth0.com", AUTH0_ROLE_PETUGAS_RS_ID="rol_petugas")
    for name in ("GCP_SA_CREDENTIALS_BASE64", "GCP_SA_CREDENTIALS_JSON"):
        monkeypatch.delenv(name, raising=False)
    fake = FakeAuth0()
    monkeypatch.setattr(module.pengguna_service, "get_client", lambda: fake)
    module.pengguna_service.lupakan_status()
    monkeypatch.setattr(module, "fetch_csv_records", lambda *args, **kwargs: REF)
    module.fake = fake
    return module


def client():
    return TestClient


def call(api, method, path, roles, sub="auth0|ceo", body=None):
    claims = {} if roles is None else {api.ROLES_CLAIM: roles}
    headers = {"Authorization": f"Bearer {token(api, sub=sub, **claims)}"}
    return TestClient(api.app, raise_server_exceptions=False).request(method, path, headers=headers, json=body)


PETUGAS = ["Petugas RS"]
FKRTL = ["/api/v1/fkrtl-antrol-stats", "/api/v1/dashboard-stats", "/api/v1/monitoring-laras",
         "/api/v1/fkrtl-kepatuhan/ringkasan", "/api/v1/fkrtl-kepatuhan/antrean-wtl", "/api/v1/fkrtl-export?type=faskes"]
TERLARANG = [("GET", "/api/v1/fktp-antrol-stats"), ("GET", "/api/v1/fkrtl-antrol-stats?refresh=true"),
             ("POST", "/api/v1/ssbi-jadwal/integrasikan"), ("GET", "/api/v1/ssbi-jadwal/status"), ("GET", "/api/v1/audit-log"),
             ("GET", "/api/v1/pengguna-fkrtl")]


@pytest.mark.parametrize("roles", [PETUGAS, ["petugas_rs"]])
@pytest.mark.parametrize("path", FKRTL)
def test_petugas_rs_boleh_melihat_dan_mengunduh_data_fkrtl(api, roles, path):
    assert call(api, "GET", path, roles, sub="auth0|petugas").status_code not in (401, 403)


@pytest.mark.parametrize("method,path", TERLARANG)
def test_petugas_rs_ditolak_di_fktp_sinkron_dan_administrasi(api, method, path):
    assert call(api, method, path, PETUGAS, sub="auth0|petugas").status_code == 403


def test_viewer_tetap_tidak_boleh_ekspor_tetapi_boleh_fktp(api):
    assert call(api, "GET", "/api/v1/fkrtl-export?type=faskes", ["viewer"]).status_code == 403
    assert call(api, "GET", "/api/v1/fktp-antrol-stats", ["viewer"]).status_code not in (401, 403)


def test_petugas_wajib_ganti_sandi_ditolak_semua_data(api):
    api.fake.users["auth0|petugas"]["app_metadata"]["wajib_ganti_sandi"] = True
    res = call(api, "GET", "/api/v1/fkrtl-antrol-stats", PETUGAS, sub="auth0|petugas")
    assert res.status_code == 403
    assert res.json() == {"detail": api.pengguna_service.PESAN_WAJIB_GANTI}
    assert call(api, "GET", "/api/v1/akun/status", PETUGAS, sub="auth0|petugas").json() == {"wajib_ganti_sandi": True, "petugas_rs": True, "nonaktif": False}


def test_status_akun_peran_lain_tidak_memanggil_auth0(api):
    assert call(api, "GET", "/api/v1/akun/status", ["viewer"]).json() == {"wajib_ganti_sandi": False, "petugas_rs": False, "nonaktif": False}
    assert api.fake.calls == []


@pytest.mark.parametrize("sandi", ["pendek1A!", "tanpaangkasamasekali", "123456789012", ""])
def test_ganti_sandi_menolak_sandi_lemah(api, sandi):
    api.fake.users["auth0|petugas"]["app_metadata"]["wajib_ganti_sandi"] = True
    res = call(api, "POST", "/api/v1/akun/ganti-sandi", PETUGAS, sub="auth0|petugas", body={"sandi_baru": sandi})
    assert res.status_code in (400, 422)
    assert not [c for c in api.fake.calls if c[0] == "PATCH"]


def test_ganti_sandi_berhasil_membuka_akses(api):
    api.fake.users["auth0|petugas"]["app_metadata"]["wajib_ganti_sandi"] = True
    assert call(api, "GET", "/api/v1/fkrtl-antrol-stats", PETUGAS, sub="auth0|petugas").status_code == 403
    res = call(api, "POST", "/api/v1/akun/ganti-sandi", PETUGAS, sub="auth0|petugas", body={"sandi_baru": "SandiBaruKuat2026"})
    assert res.status_code == 200
    patches = [c for c in api.fake.calls if c[0] == "PATCH"]
    assert any(c[2].get("password") == "SandiBaruKuat2026" for c in patches)
    assert api.fake.users["auth0|petugas"]["app_metadata"]["wajib_ganti_sandi"] is False
    assert call(api, "GET", "/api/v1/fkrtl-antrol-stats", PETUGAS, sub="auth0|petugas").status_code not in (401, 403)


def test_ganti_sandi_hanya_untuk_petugas_rs(api):
    assert call(api, "POST", "/api/v1/akun/ganti-sandi", ["viewer"], body={"sandi_baru": "SandiBaruKuat2026"}).status_code == 403


@pytest.mark.parametrize("roles", [["viewer"], ["admin"], PETUGAS])
@pytest.mark.parametrize("method,path", [("GET", "/api/v1/pengguna-fkrtl"), ("POST", "/api/v1/pengguna-fkrtl"),
                                         ("POST", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas/atur-ulang-sandi")])
def test_kelola_pengguna_hanya_super_admin(api, roles, method, path):
    body = {"nama": "A", "email": "a@rs.test", "kode_ppk": "0114R001"} if method == "POST" else None
    assert call(api, method, path, roles, body=body).status_code == 403


def test_daftar_pengguna_dan_faskes(api):
    res = call(api, "GET", "/api/v1/pengguna-fkrtl", ["super_admin"])
    assert res.status_code == 200
    data = res.json()
    assert data["siap"] is True
    assert [p["email"] for p in data["pengguna"]] == ["petugas@rs.test"]
    assert data["pengguna"][0]["faskes"] == {"kode_ppk": "0114R001", "nama_ppk": "RSD dr Soebandi", "kabupaten": "Jember"}
    assert [f["kode_ppk"] for f in data["faskes"]] == ["0211R002", "0114R001"]  # urut nama


def test_buat_pengguna_memberi_sandi_awal_sekali(api):
    res = call(api, "POST", "/api/v1/pengguna-fkrtl", ["super_admin"], body={"nama": "Petugas Bondowoso", "email": "p@rs.test", "kode_ppk": "0211R002"})
    assert res.status_code == 201
    assert res.headers["cache-control"] == "no-store"
    sandi = res.json()["sandi_awal"]
    assert api.pengguna_service.cek_sandi(sandi) is None
    dibuat = next(c for c in api.fake.calls if c[:2] == ("POST", "/api/v2/users"))[2]
    assert dibuat["password"] == sandi
    assert dibuat["app_metadata"] == {"sapa_peran": "petugas_rs", "kode_ppk": "0211R002", "wajib_ganti_sandi": True}
    assert ("POST", "/api/v2/roles/rol_petugas/users", {"users": ["auth0|baru"]}) in api.fake.calls


@pytest.mark.parametrize("body", [{"nama": "A", "email": "bukan-email", "kode_ppk": "0114R001"},
                                  {"nama": "A", "email": "a@rs.test", "kode_ppk": "9999X999"},
                                  {"nama": "", "email": "a@rs.test", "kode_ppk": "0114R001"}])
def test_buat_pengguna_menolak_isian_salah(api, body):
    assert call(api, "POST", "/api/v1/pengguna-fkrtl", ["super_admin"], body=body).status_code in (400, 422)
    assert not [c for c in api.fake.calls if c[:2] == ("POST", "/api/v2/users")]


def test_atur_ulang_sandi_mewajibkan_ganti_lagi(api):
    res = call(api, "POST", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas/atur-ulang-sandi", ["super_admin"])
    assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
    assert api.pengguna_service.cek_sandi(res.json()["sandi_awal"]) is None
    assert api.fake.users["auth0|petugas"]["app_metadata"]["wajib_ganti_sandi"] is True


def test_undangan_dan_nonaktif(api):
    assert call(api, "POST", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas/undangan", ["super_admin"]).status_code == 200
    assert ("EMAIL", "petugas@rs.test", None) in api.fake.calls
    assert call(api, "PATCH", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas", ["super_admin"], body={"aktif": False}).status_code == 200
    assert api.fake.users["auth0|petugas"]["blocked"] is True


def test_akun_bukan_petugas_tidak_bisa_diubah_lewat_menu_ini(api):
    for method, path, body in [("POST", "/api/v1/pengguna-fkrtl/auth0%7Cceo/atur-ulang-sandi", None),
                               ("PATCH", "/api/v1/pengguna-fkrtl/auth0%7Cceo", {"aktif": False}),
                               ("POST", "/api/v1/pengguna-fkrtl/auth0%7Ctidakada/undangan", None)]:
        assert call(api, method, path, ["super_admin"], body=body).status_code == 404
    assert not [c for c in api.fake.calls if c[0] in ("PATCH", "EMAIL")]


def test_belum_dikonfigurasi_memberi_503(api, monkeypatch):
    monkeypatch.setattr(api.pengguna_service, "get_client", lambda: None)
    res = call(api, "GET", "/api/v1/pengguna-fkrtl", ["super_admin"])
    assert res.status_code == 200 and res.json()["siap"] is False
    assert call(api, "POST", "/api/v1/pengguna-fkrtl", ["super_admin"], body={"nama": "A", "email": "a@rs.test", "kode_ppk": "0114R001"}).status_code == 503
    # Tanpa Management API status sandi petugas tidak bisa dicek: akses data ditutup.
    assert call(api, "GET", "/api/v1/fkrtl-antrol-stats", PETUGAS, sub="auth0|petugas").status_code == 503


def test_sandi_awal_acak_dan_kuat(api):
    sandi = {api.pengguna_service.buat_sandi_awal() for _ in range(50)}
    assert len(sandi) == 50
    assert all(api.pengguna_service.cek_sandi(s) is None and len(s) >= 16 for s in sandi)


def test_tindakan_akun_tercatat_di_audit_log(api):
    for path in ("/api/v1/pengguna-fkrtl", "/api/v1/pengguna-fkrtl/auth0|x/atur-ulang-sandi",
                 "/api/v1/pengguna-fkrtl/auth0|x/undangan", "/api/v1/pengguna-fkrtl/auth0|x", "/api/v1/akun/ganti-sandi"):
        assert api.audit_log.should_record("POST", path, 200, ""), path


# --- status akun, atur ulang sandi, dan sesi browser lama ---
def test_ganti_sandi_ditolak_bila_tidak_wajib_ganti(api):
    # Token curian atau browser yang ditinggal terbuka tidak bisa mengganti sandi lewat SAPA.
    res = call(api, "POST", "/api/v1/akun/ganti-sandi", PETUGAS, sub="auth0|petugas", body={"sandi_baru": "SandiBaruKuat2026"})
    assert res.status_code == 403
    assert not [c for c in api.fake.calls if c[0] == "PATCH"]


def test_ganti_sandi_membaca_status_langsung_dari_auth0(api):
    api.fake.users["auth0|petugas"]["app_metadata"]["wajib_ganti_sandi"] = True
    assert call(api, "GET", "/api/v1/fkrtl-antrol-stats", PETUGAS, sub="auth0|petugas").status_code == 403  # status tersimpan: wajib
    api.fake.users["auth0|petugas"]["app_metadata"]["wajib_ganti_sandi"] = False  # sudah diganti di tempat lain
    res = call(api, "POST", "/api/v1/akun/ganti-sandi", PETUGAS, sub="auth0|petugas", body={"sandi_baru": "SandiBaruKuat2026"})
    assert res.status_code == 403
    assert not [c for c in api.fake.calls if c[0] == "PATCH"]


def test_akun_nonaktif_ditolak_walau_token_masih_berlaku(api):
    api.fake.users["auth0|petugas"]["blocked"] = True
    res = call(api, "GET", "/api/v1/fkrtl-antrol-stats", PETUGAS, sub="auth0|petugas")
    assert res.status_code == 403
    assert res.json() == {"detail": api.pengguna_service.PESAN_NONAKTIF}
    assert call(api, "GET", "/api/v1/akun/status", PETUGAS, sub="auth0|petugas").json() == {"wajib_ganti_sandi": False, "petugas_rs": True, "nonaktif": True}
    api.fake.users["auth0|petugas"]["app_metadata"]["wajib_ganti_sandi"] = True
    assert call(api, "POST", "/api/v1/akun/ganti-sandi", PETUGAS, sub="auth0|petugas", body={"sandi_baru": "SandiBaruKuat2026"}).status_code == 403


def test_nonaktifkan_langsung_berlaku_di_instance_yang_sama(api):
    assert call(api, "GET", "/api/v1/fkrtl-antrol-stats", PETUGAS, sub="auth0|petugas").status_code not in (401, 403)
    assert call(api, "PATCH", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas", ["super_admin"], body={"aktif": False}).status_code == 200
    assert call(api, "GET", "/api/v1/fkrtl-antrol-stats", PETUGAS, sub="auth0|petugas").status_code == 403


def test_atur_ulang_memasang_wajib_ganti_sebelum_sandi_baru(api):
    call(api, "POST", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas/atur-ulang-sandi", ["super_admin"])
    patches = [c[2] for c in api.fake.calls if c[0] == "PATCH"]
    assert patches[0]["app_metadata"]["wajib_ganti_sandi"] is True and "password" not in patches[0]
    assert "password" in patches[1]


def test_token_lama_tidak_bisa_menetapkan_sandi_setelah_atur_ulang(api):
    # Token yang terbit sebelum atur ulang ditolak.
    import time as _time
    lama = int(_time.time()) - 600
    assert call(api, "POST", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas/atur-ulang-sandi", ["super_admin"]).status_code == 200
    meta = api.fake.users["auth0|petugas"]["app_metadata"]
    assert isinstance(meta.get("sandi_diatur_ulang_pada"), int)
    headers_lama = {"Authorization": f"Bearer {token(api, sub='auth0|petugas', iat=lama, **{api.ROLES_CLAIM: PETUGAS})}"}
    client = TestClient(api.app, raise_server_exceptions=False)
    res = client.post("/api/v1/akun/ganti-sandi", headers=headers_lama, json={"sandi_baru": "SandiBaruKuat2026"})
    assert res.status_code == 403
    assert res.json() == {"detail": api.pengguna_service.PESAN_SESI_LAMA}
    baru = meta["sandi_diatur_ulang_pada"]  # terbit pada detik atur ulang atau sesudahnya
    headers_baru = {"Authorization": f"Bearer {token(api, sub='auth0|petugas', iat=baru, **{api.ROLES_CLAIM: PETUGAS})}"}
    assert client.post("/api/v1/akun/ganti-sandi", headers=headers_baru, json={"sandi_baru": "SandiBaruKuat2026"}).status_code == 200


def test_atur_ulang_mengakhiri_sesi_lama_petugas(api):
    # Browser lama tidak boleh diam-diam mendapat token baru.
    res = call(api, "POST", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas/atur-ulang-sandi", ["super_admin"])
    assert res.status_code == 200 and res.json()["sesi_dihapus"] is True
    hapus = [c[1] for c in api.fake.calls if c[0] == "DELETE"]
    assert hapus == ["/api/v2/users/auth0%7Cpetugas/sessions", "/api/v2/users/auth0%7Cpetugas/refresh-tokens"]
    urutan = [c[0] for c in api.fake.calls if c[0] in ("PATCH", "DELETE")]
    assert urutan == ["PATCH", "PATCH", "DELETE", "DELETE"]  # sandi baru dulu, baru sesi diakhiri


def test_atur_ulang_tetap_berhasil_bila_tenant_tidak_mendukung_hapus_sesi(api, monkeypatch):
    asli = api.fake.request

    def tolak_delete(method, path, json=None, params=None):
        if method == "DELETE":
            api.fake.calls.append((method, path, None))
            raise api.pengguna_service.Auth0Error(403)
        return asli(method, path, json=json, params=params)

    monkeypatch.setattr(api.fake, "request", tolak_delete)
    res = call(api, "POST", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas/atur-ulang-sandi", ["super_admin"])
    assert res.status_code == 200
    assert res.json()["sesi_dihapus"] is False
    assert api.pengguna_service.cek_sandi(res.json()["sandi_awal"]) is None
    assert api.fake.users["auth0|petugas"]["app_metadata"]["wajib_ganti_sandi"] is True


def test_variabel_auth0_dirapikan_dari_spasi_dan_baris_baru(monkeypatch):
    # Nilai yang ditempel di Vercel bisa membawa spasi atau baris baru; Auth0 lalu menolak (401).
    import pengguna_service
    monkeypatch.setattr(pengguna_service, "_client", None)
    monkeypatch.setenv("AUTH0_DOMAIN", " sapa.test.auth0.com\n")
    monkeypatch.setenv("AUTH0_MGMT_CLIENT_ID", "  id-uji \n")
    monkeypatch.setenv("AUTH0_MGMT_CLIENT_SECRET", "rahasia-uji\n")
    monkeypatch.setenv("AUTH0_SPA_CLIENT_ID", " spa-uji\t")
    monkeypatch.setenv("AUTH0_ROLE_PETUGAS_RS_ID", " rol_uji \n")
    client = pengguna_service.get_client()
    assert (client.domain, client.client_id, client._secret, client.spa_client_id) == ("sapa.test.auth0.com", "id-uji", "rahasia-uji", "spa-uji")
    assert pengguna_service.role_id() == "rol_uji"


def test_nonaktifkan_juga_mengakhiri_sesi_lama(api):
    # Sesi browser lama tidak boleh hidup kembali saat akun diaktifkan lagi.
    res = call(api, "PATCH", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas", ["super_admin"], body={"aktif": False})
    assert res.status_code == 200 and res.json()["sesi_dihapus"] is True
    assert [c[1] for c in api.fake.calls if c[0] == "DELETE"] == [
        "/api/v2/users/auth0%7Cpetugas/sessions", "/api/v2/users/auth0%7Cpetugas/refresh-tokens"]
    urutan = [c[0] for c in api.fake.calls if c[0] in ("PATCH", "DELETE")]
    assert urutan == ["PATCH", "DELETE", "DELETE"]  # blokir dulu, baru sesi diakhiri


def test_mengaktifkan_kembali_tidak_mengakhiri_sesi(api):
    api.fake.users["auth0|petugas"]["blocked"] = True
    res = call(api, "PATCH", "/api/v1/pengguna-fkrtl/auth0%7Cpetugas", ["super_admin"], body={"aktif": True})
    assert res.status_code == 200 and "sesi_dihapus" not in res.json()
    assert not [c for c in api.fake.calls if c[0] == "DELETE"]


def test_ekspor_petugas_wajib_ganti_sandi_ditolak(api):
    api.fake.users["auth0|petugas"]["app_metadata"]["wajib_ganti_sandi"] = True
    assert call(api, "GET", "/api/v1/fkrtl-export?type=faskes", PETUGAS, sub="auth0|petugas").status_code == 403


@pytest.mark.parametrize("kode", ["", "bukan-kode"])
def test_ekspor_petugas_tanpa_kode_ppk_sah_ditolak(api, kode):
    api.fake.users["auth0|petugas"]["app_metadata"]["kode_ppk"] = kode
    assert call(api, "GET", "/api/v1/fkrtl-export?type=poli", PETUGAS, sub="auth0|petugas").status_code == 403


TAUTAN_SANDI = "/api/v1/pengguna-fkrtl/auth0%7Cpetugas/tautan-sandi-faskes"


@pytest.fixture
def faskes_berprofil(api, monkeypatch):
    """Profil faskes palsu dan SMTP palsu; email yang terkirim dicatat di api.terkirim."""
    profil = {"email_faskes": "faskes@rs.test"}
    api.terkirim = []

    async def ambil_profil(kode):
        assert kode == "0114R001"
        return dict(profil)

    api.notifikasi = []

    async def catat_notifikasi(*isi):
        api.notifikasi.append(isi)

    monkeypatch.setattr(api.profil_fkrtl, "ambil_profil", ambil_profil)
    monkeypatch.setattr(api.profil_fkrtl, "catat_notifikasi", catat_notifikasi)
    for nama, nilai in (("SMTP_HOST", "smtp.test"), ("SMTP_USER", "sapa@test"), ("SMTP_PASSWORD", "x")):
        monkeypatch.setenv(nama, nilai)
    monkeypatch.setattr(api, "_kirim_email", lambda ke, subjek, isi: api.terkirim.append((ke, isi)) or True)
    return profil


def test_tautan_sandi_dikirim_hanya_ke_email_faskes(api, faskes_berprofil):
    res = call(api, "POST", TAUTAN_SANDI, ["super_admin"])
    assert res.status_code == 200, res.text
    assert res.json() == {"terkirim_ke": "faskes@rs.test"}
    assert "RAHASIA" not in res.text
    tiket = [c for c in api.fake.calls if c[1] == "/api/v2/tickets/password-change"]
    assert tiket and tiket[0][2]["user_id"] == "auth0|petugas"
    assert [ke for ke, _ in api.terkirim] == ["faskes@rs.test"]
    assert "RAHASIA" in api.terkirim[0][1]
    assert api.notifikasi == [("0114R001", "sandi_tautan_dikirim", "Super Admin CEO untuk akun Petugas Soebandi")]


def test_nama_akun_petugas_berupa_email_tidak_ditulis_di_pemberitahuan(api, faskes_berprofil):
    api.fake.users["auth0|petugas"]["name"] = "petugas@rs.test"
    assert call(api, "POST", TAUTAN_SANDI, ["super_admin"]).status_code == 200
    assert api.notifikasi == [("0114R001", "sandi_tautan_dikirim", "Super Admin CEO")]


def test_tautan_sandi_ditolak_tanpa_email_faskes(api, faskes_berprofil):
    faskes_berprofil["email_faskes"] = None
    res = call(api, "POST", TAUTAN_SANDI, ["super_admin"])
    assert res.status_code == 409
    assert "email faskes" in res.json()["detail"]
    assert not [c for c in api.fake.calls if c[1] == "/api/v2/tickets/password-change"]


def test_tautan_sandi_gagal_kirim_503(api, faskes_berprofil, monkeypatch):
    monkeypatch.setattr(api, "_kirim_email", lambda *a: False)
    res = call(api, "POST", TAUTAN_SANDI, ["super_admin"])
    assert res.status_code == 503
    assert "RAHASIA" not in res.text
    assert api.notifikasi == []


def test_tautan_sandi_tanpa_smtp_tidak_membuat_tiket(api, faskes_berprofil, monkeypatch):
    monkeypatch.delenv("SMTP_PASSWORD")
    res = call(api, "POST", TAUTAN_SANDI, ["super_admin"])
    assert res.status_code == 503
    assert "setel sandi" in res.json()["detail"] and "konfirmasi" not in res.json()["detail"]
    assert not [c for c in api.fake.calls if c[1] == "/api/v2/tickets/password-change"]


def test_tautan_sandi_tetap_berhasil_bila_notifikasi_gagal(api, faskes_berprofil, monkeypatch):
    async def gagal(*isi):
        raise RuntimeError("db")

    monkeypatch.setattr(api.profil_fkrtl, "catat_notifikasi", gagal)
    assert call(api, "POST", TAUTAN_SANDI, ["super_admin"]).status_code == 200
    assert len(api.terkirim) == 1


def test_tautan_sandi_hanya_super_admin_dan_akun_petugas(api, faskes_berprofil):
    assert call(api, "POST", TAUTAN_SANDI, ["admin"]).status_code == 403
    assert call(api, "POST", "/api/v1/pengguna-fkrtl/auth0%7Ctidakada/tautan-sandi-faskes", ["super_admin"]).status_code == 404
    assert call(api, "POST", "/api/v1/pengguna-fkrtl/auth0%7Cceo/tautan-sandi-faskes", ["super_admin"]).status_code == 404
    assert api.terkirim == []
