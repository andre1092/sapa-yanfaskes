"""Endpoint profil faskes: penjaga akses, validasi isian, PIN untuk data yang dilindungi, logo, dan ganti email."""
import pytest

from test_pengguna_fkrtl import FakeAuth0, REF, _flag_0, api  # noqa: F401  (fixture)
from test_pin_profil_rs_api import KODE_PETUGAS, PETUGAS, SUPER, call

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
TOKEN = "t" * 43
PROFIL = {"logo_ada": False, "pic_nama": "Ani", "pic_hp": "+6281234567890", "pic_email": None, "email_faskes": None,
          "versi": 3, "diubah_pada": None, "diubah_oleh": "Petugas Soebandi", "permintaan_email": None, "lengkap": False}


class Profil:
    """Pengganti fungsi database profil faskes; mencatat panggilan dan bisa dibuat galat."""

    def __init__(self):
        self.panggil, self.galat, self.email = [], {}, []

    def pasang(self, monkeypatch, api):
        hasil = {"ambil_profil": PROFIL, "simpan_pic": {"versi": 4, "diubah_pada": None, "diubah_oleh": "Petugas Soebandi"},
                 "simpan_logo": None, "ambil_logo": (PNG, "image/png"), "minta_ganti_email": TOKEN,
                 "kirim_ulang_email": (TOKEN, "baru@rs.test"), "batalkan_ganti_email": None, "cabut_token": None,
                 "konfirmasi_email": {"kode_ppk": KODE_PETUGAS, "email_baru": "baru@rs.test", "email_lama": "lama@rs.test"},
                 "ringkasan_profil": {KODE_PETUGAS: {"lengkap": True, "logo_ada": False, "pin_ada": True,
                                                     "email_menunggu": False, "diubah_pada": None}},
                 "status_pin": {"pin_ada": True, "terkunci_sampai": None, "kunci_tetap": False}, "catat_notifikasi": None}
        for nama, h in hasil.items():
            monkeypatch.setattr(api.profil_fkrtl, nama, self._palsu(nama, h))
        monkeypatch.setattr(api, "_kirim_email", lambda ke, subjek, isi: self.email.append((ke, subjek, isi)) or True)

    def _palsu(self, nama, hasil):
        async def f(*args, **kwargs):
            self.panggil.append((nama, args, kwargs))
            if nama in self.galat:
                raise self.galat[nama]
            return hasil
        return f

    def nama(self):
        return [p[0] for p in self.panggil]


@pytest.fixture
def pr(api, monkeypatch):
    for nama in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.setenv(nama, "uji")
    p = Profil()
    p.pasang(monkeypatch, api)
    tulis = []

    async def tulis_audit(entry):
        tulis.append(entry)

    monkeypatch.setattr(api.audit_log, "write_entry", tulis_audit)
    p.audit = tulis
    return p


def petugas(api, method, path, body=None):
    return call(api, method, path, PETUGAS, sub="auth0|petugas", body=body)


def raw(api, method, path, data, roles=PETUGAS, sub="auth0|petugas"):
    from fastapi.testclient import TestClient

    from test_api_auth import token
    headers = {"Authorization": f"Bearer {token(api, sub=sub, **{api.ROLES_CLAIM: roles})}", "Content-Type": "image/png"}
    return TestClient(api.app, raise_server_exceptions=False).request(method, path, headers=headers, content=data)


ISIAN = {"pic_nama": "Ani", "pic_hp": "0812 3456 7890", "pic_email": "", "versi": 3}


# --- petugas: profil dan PIC ---

def test_petugas_membuka_profil_faskes_akunnya_dengan_identitas_master(api, pr):
    res = petugas(api, "GET", "/api/v1/profil-rs")
    assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
    assert res.json()["faskes"] == {"kode_ppk": KODE_PETUGAS, "nama_ppk": "RSD dr Soebandi", "kabupaten": "Jember", "jenis": "Rumah sakit"}
    assert pr.panggil == [("ambil_profil", (KODE_PETUGAS,), {})]


def test_profil_tetap_terbuka_bila_referensi_faskes_gagal(api, pr, monkeypatch):
    monkeypatch.setattr(api, "fetch_csv_records", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("sheets")))
    res = petugas(api, "GET", "/api/v1/profil-rs")
    assert res.status_code == 200 and res.json()["faskes"]["nama_ppk"] == ""


def test_simpan_pic_menormalkan_hp_dan_mencatat_nama_petugas(api, pr):
    res = petugas(api, "PUT", "/api/v1/profil-rs", {**ISIAN, "pin": "482913"})
    assert res.status_code == 200 and res.json()["versi"] == 4
    assert pr.panggil == [("simpan_pic", (KODE_PETUGAS, "Ani", "+6281234567890", None, 3, "482913", "Petugas Soebandi"), {})]
    assert pr.audit and pr.audit[-1]["action"] == "PUT /api/v1/profil-rs"


@pytest.mark.parametrize("ubah,pesan", [({"pic_nama": "An"}, "Nama PIC"), ({"pic_nama": None}, "Nama PIC"),
                                        ({"pic_hp": "0212345678"}, "Nomor HP"), ({"pic_hp": 812}, "Nomor HP"),
                                        ({"pic_email": "bukan-email"}, "Format email"), ({"versi": "3"}, "Versi"),
                                        ({"versi": True}, "Versi"), ({"versi": -1}, "Versi"), ({"pin": 482913}, "PIN")])
def test_isian_pic_tidak_sah_400_tanpa_menyimpan(api, pr, ubah, pesan):
    res = petugas(api, "PUT", "/api/v1/profil-rs", {**ISIAN, **ubah})
    assert res.status_code == 400 and pesan in res.json()["detail"]
    assert pr.panggil == []


@pytest.mark.parametrize("kosong", [None, "", "  "])
def test_nama_pic_tersimpan_tanpa_nomor_hp_selama_fitur_pin_mati(api, pr, monkeypatch, kosong):
    """Nomor HP hanya wajib bila bisa diisi; mengosongkan nomor yang sudah ada tetap butuh PIN di simpan_pic."""
    monkeypatch.setattr(api.profil_fkrtl, "fitur_pin_siap", lambda: False)
    assert petugas(api, "PUT", "/api/v1/profil-rs", {**ISIAN, "pic_hp": kosong}).status_code == 200
    assert pr.panggil[0][1][:4] == (KODE_PETUGAS, "Ani", None, None)
    assert petugas(api, "PUT", "/api/v1/profil-rs", {**ISIAN, "pic_hp": "0812"}).status_code == 400


@pytest.mark.parametrize("kosong", [None, "", "  "])
def test_nomor_hp_tetap_wajib_saat_fitur_pin_aktif(api, pr, monkeypatch, kosong):
    monkeypatch.setattr(api.profil_fkrtl, "fitur_pin_siap", lambda: True)
    assert petugas(api, "PUT", "/api/v1/profil-rs", {**ISIAN, "pic_hp": kosong}).status_code == 400
    assert pr.panggil == []


@pytest.mark.parametrize("galat,status,teks", [
    ("VersiLama", 409, "Profil baru saja diubah oleh Petugas B"), ("PinDiperlukan", 403, "PIN profil diperlukan"),
    ("PinSalah", 403, "PIN salah. Sisa 2 percobaan sebelum PIN terkunci 15 menit."), ("PinBelumAda", 404, "PIN belum dibuat"),
    ("PinTerkunci", 423, "terkunci"), ("PinTidakSiap", 503, "Profil faskes belum dapat diproses")])
def test_galat_simpan_pic(api, pr, galat, status, teks):
    kelas = getattr(api.profil_fkrtl, galat)
    pr.galat["simpan_pic"] = {"VersiLama": lambda: kelas("Petugas B"), "PinSalah": lambda: kelas(2)}.get(galat, kelas)()
    res = petugas(api, "PUT", "/api/v1/profil-rs", {**ISIAN, "pin": "739154"})
    assert res.status_code == status and teks in res.json()["detail"]
    assert "739154" not in res.text


@pytest.mark.parametrize("roles", [["viewer"], ["admin"], SUPER])
def test_profil_rs_hanya_untuk_petugas(api, pr, roles):
    for method, path in (("GET", "/api/v1/profil-rs"), ("PUT", "/api/v1/profil-rs"), ("GET", "/api/v1/profil-rs/logo"),
                         ("POST", "/api/v1/profil-rs/email"), ("DELETE", "/api/v1/profil-rs/email/permintaan")):
        assert call(api, method, path, roles, body=ISIAN).status_code == 403
    assert pr.panggil == []


def test_petugas_wajib_ganti_sandi_belum_boleh_membuka_profil(api, pr):
    api.fake.users["auth0|petugas"]["app_metadata"]["wajib_ganti_sandi"] = True
    assert petugas(api, "GET", "/api/v1/profil-rs").status_code == 403


# --- logo ---

def test_unggah_logo_png_dan_sajikan_dengan_nosniff(api, pr):
    assert raw(api, "PUT", "/api/v1/profil-rs/logo", PNG).status_code == 204
    assert pr.panggil[-1] == ("simpan_logo", (KODE_PETUGAS, PNG, "Petugas Soebandi"), {})
    res = petugas(api, "GET", "/api/v1/profil-rs/logo")
    assert res.status_code == 200 and res.content == PNG and res.headers["content-type"] == "image/png"
    assert res.headers["x-content-type-options"] == "nosniff" and "sandbox" in res.headers["content-security-policy"]


@pytest.mark.parametrize("data,status", [(b"<svg xmlns='http://www.w3.org/2000/svg'/>", 415), (b"GIF89a....", 415),
                                         (PNG + b"\x00" * (100 * 1024), 413), (b"", 415)])
def test_logo_tidak_sah_ditolak(api, pr, data, status):
    assert raw(api, "PUT", "/api/v1/profil-rs/logo", data).status_code == status
    assert pr.panggil == []


def test_hapus_logo_dan_logo_belum_ada(api, pr):
    assert petugas(api, "DELETE", "/api/v1/profil-rs/logo").status_code == 204
    assert pr.panggil[-1] == ("simpan_logo", (KODE_PETUGAS, None, "Petugas Soebandi"), {})


def test_logo_belum_ada_404(api, pr, monkeypatch):
    pr2 = Profil()
    pr2.pasang(monkeypatch, api)

    async def tidak_ada(kode):
        return None
    monkeypatch.setattr(api.profil_fkrtl, "ambil_logo", tidak_ada)
    assert petugas(api, "GET", "/api/v1/profil-rs/logo").status_code == 404


# --- email faskes ---

def test_minta_ganti_email_mengirim_tautan_dengan_token_di_fragmen(api, pr):
    res = petugas(api, "POST", "/api/v1/profil-rs/email", {"email": " Baru@RS.test ", "pin": "482913"})
    assert res.status_code == 202 and res.json() == {"email_baru": "baru@rs.test"}
    assert pr.panggil == [("minta_ganti_email", (KODE_PETUGAS, "baru@rs.test", "Petugas Soebandi", "482913"), {})]
    ke, _, isi = pr.email[0]
    assert ke == "baru@rs.test" and f"/konfirmasi-email#token={TOKEN}" in isi
    assert TOKEN not in res.text and TOKEN not in repr(pr.audit)


def test_email_gagal_dikirim_mencabut_token_dan_503(api, pr, monkeypatch):
    monkeypatch.setattr(api, "_kirim_email", lambda *a: False)
    res = petugas(api, "POST", "/api/v1/profil-rs/email", {"email": "baru@rs.test", "pin": "482913"})
    assert res.status_code == 503 and "Email konfirmasi belum bisa dikirim" in res.json()["detail"]
    assert pr.nama() == ["minta_ganti_email", "cabut_token"] and pr.panggil[-1][1] == (TOKEN,)


def test_tanpa_smtp_email_tidak_terkirim(api, monkeypatch):
    for nama in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.delenv(nama, raising=False)
    assert api._kirim_email("a@rs.test", "s", "i") is False


@pytest.mark.parametrize("body", [{"email": "bukan"}, {"email": None}, {"email": "a@rs.test", "pin": 1}, []])
def test_isian_email_tidak_sah(api, pr, body):
    assert petugas(api, "POST", "/api/v1/profil-rs/email", body).status_code == 400
    assert pr.panggil == []


@pytest.mark.parametrize("galat,status", [("EmailSama", 400), ("PinDiperlukan", 403), ("TanpaPermintaan", 404),
                                          ("PermintaanSuperAdmin", 403)])
def test_galat_minta_email(api, pr, galat, status):
    pr.galat["minta_ganti_email"] = getattr(api.profil_fkrtl, galat)()
    assert petugas(api, "POST", "/api/v1/profil-rs/email", {"email": "a@rs.test", "pin": "482913"}).status_code == status
    assert pr.email == []


@pytest.mark.parametrize("tunggu,teks", [(45, "Tunggu 45 detik"), (0, "Coba lagi dalam 1 jam")])
def test_kirim_ulang_dibatasi(api, pr, tunggu, teks):
    pr.galat["kirim_ulang_email"] = api.profil_fkrtl.KirimTerlaluCepat(tunggu)
    res = petugas(api, "POST", "/api/v1/profil-rs/email/kirim-ulang")
    assert res.status_code == 429 and teks in res.json()["detail"]


def test_kirim_ulang_dan_batal(api, pr):
    assert petugas(api, "POST", "/api/v1/profil-rs/email/kirim-ulang").status_code == 202
    assert pr.email[0][0] == "baru@rs.test"
    assert petugas(api, "DELETE", "/api/v1/profil-rs/email/permintaan").status_code == 204
    assert pr.panggil[-1][0] == "batalkan_ganti_email"


def test_konfirmasi_tanpa_masuk_dan_email_lama_diberi_tahu_tersamar(api, pr):
    from fastapi.testclient import TestClient
    res = TestClient(api.app, raise_server_exceptions=False).post("/api/v1/profil-rs/email/konfirmasi", json={"token": TOKEN})
    assert res.status_code == 200 and res.json() == {"email_baru": "baru@rs.test", "keadaan": "berhasil"}
    ke, _, isi = pr.email[0]
    assert ke == "lama@rs.test" and "b•••@rs.test" in isi and "baru@rs.test" not in isi
    assert pr.audit[-1]["action"] == "POST /api/v1/profil-rs/email/konfirmasi" and TOKEN not in repr(pr.audit)
    assert pr.audit[-1]["target"].endswith(KODE_PETUGAS) and "rs.test" not in repr(pr.audit)


@pytest.mark.parametrize("keadaan,status", [("tidak_dikenal", 404), ("dipakai", 409), ("dicabut", 410), ("kedaluwarsa", 410)])
def test_konfirmasi_gagal_memberi_keadaan(api, pr, keadaan, status):
    from fastapi.testclient import TestClient
    pr.galat["konfirmasi_email"] = api.profil_fkrtl.TokenTidakSah(keadaan)
    res = TestClient(api.app, raise_server_exceptions=False).post("/api/v1/profil-rs/email/konfirmasi", json={"token": TOKEN})
    assert res.status_code == status and res.json()["keadaan"] == keadaan and pr.email == []


# --- Super Admin ---

def test_ringkasan_profil_untuk_daftar_per_faskes(api, pr):
    res = call(api, "GET", "/api/v1/pengguna-fkrtl/profil", SUPER)
    assert res.status_code == 200 and res.json()[KODE_PETUGAS]["lengkap"] is True


def test_detail_profil_super_admin_dicatat_di_audit(api, pr):
    res = call(api, "GET", f"/api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/profil", SUPER)
    assert res.status_code == 200 and res.json()["pic_hp"] == "+6281234567890" and res.json()["pin"]["pin_ada"] is True
    assert pr.audit[-1]["action"] == f"GET /api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/profil"
    assert "+62" not in repr(pr.audit)


@pytest.mark.parametrize("roles", [["viewer"], ["admin"], PETUGAS])
def test_detail_profil_dan_pic_hanya_super_admin(api, pr, roles):
    for method, path in (("GET", f"/api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/profil"), ("GET", "/api/v1/pengguna-fkrtl/profil"),
                         ("GET", f"/api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/logo"),
                         ("POST", f"/api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/email")):
        assert call(api, method, path, roles, sub="auth0|petugas", body={"email": "a@rs.test"}).status_code == 403
    assert pr.panggil == []


def test_super_admin_ganti_email_tanpa_pin_dengan_notifikasi_faskes(api, pr):
    res = call(api, "POST", f"/api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/email", SUPER, body={"email": "baru@rs.test"})
    assert res.status_code == 202
    assert pr.panggil == [("minta_ganti_email", (KODE_PETUGAS, "baru@rs.test", "Super Admin CEO"), {"wajib_pin": False}),
                          ("catat_notifikasi", (KODE_PETUGAS, "email_faskes_diminta", "Super Admin CEO"), {})]
    assert call(api, "DELETE", f"/api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/email/permintaan", SUPER).status_code == 204


@pytest.mark.parametrize("kode,status", [("bukan", 400), ("9999S999", 404)])
def test_kode_path_profil_diperiksa(api, pr, monkeypatch, kode, status):
    monkeypatch.setenv("SAPA_FASKES_TANPA_AKUN", "9999S999")
    assert call(api, "GET", f"/api/v1/pengguna-fkrtl/rs/{kode}/profil", SUPER).status_code == status
    assert pr.panggil == []


def test_jenis_faskes_dari_kode():
    import index
    assert (index._jenis_faskes("0114R001"), index._jenis_faskes("9999S999"), index._jenis_faskes("x")) == ("Rumah sakit", "Klinik utama", "")


@pytest.mark.parametrize("method,path,roles,body", [
    ("POST", "/api/v1/profil-rs/email", PETUGAS, {"email": "a@rs.test", "pin": "482913"}),
    ("POST", "/api/v1/profil-rs/email/kirim-ulang", PETUGAS, None),
    ("POST", f"/api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/email", SUPER, {"email": "a@rs.test"})])
def test_tanpa_smtp_tidak_ada_token_notifikasi_atau_jatah_terpakai(api, pr, monkeypatch, method, path, roles, body):
    monkeypatch.delenv("SMTP_HOST")
    res = call(api, method, path, roles, sub="auth0|petugas" if roles == PETUGAS else "auth0|ceo", body=body)
    assert res.status_code == 503 and "Email konfirmasi belum bisa dikirim" in res.json()["detail"]
    assert pr.panggil == []


def test_admin_gagal_kirim_tidak_memberi_notifikasi(api, pr, monkeypatch):
    monkeypatch.setattr(api, "_kirim_email", lambda *a: False)
    assert call(api, "POST", f"/api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/email", SUPER, body={"email": "a@rs.test"}).status_code == 503
    assert "catat_notifikasi" not in pr.nama()


@pytest.mark.parametrize("method,path", [("POST", "/api/v1/profil-rs/email/kirim-ulang"), ("DELETE", "/api/v1/profil-rs/email/permintaan")])
def test_petugas_tidak_bisa_mengubah_permintaan_super_admin(api, pr, method, path):
    pr.galat["kirim_ulang_email"] = pr.galat["batalkan_ganti_email"] = api.profil_fkrtl.PermintaanSuperAdmin()
    res = petugas(api, method, path)
    assert res.status_code == 403 and "dimulai Super Admin" in res.json()["detail"] and pr.email == []


def test_kirim_ulang_petugas_dan_batal_super_admin_memakai_peran_yang_benar(api, pr):
    petugas(api, "POST", "/api/v1/profil-rs/email/kirim-ulang")
    call(api, "DELETE", f"/api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/email/permintaan", SUPER)
    assert pr.panggil == [("kirim_ulang_email", (KODE_PETUGAS,), {}),
                          ("batalkan_ganti_email", (KODE_PETUGAS,), {"petugas": False})]


@pytest.mark.parametrize("body", [{"token": "x"}, {"token": 5}, {}, {"token": "t" * 44}])
def test_konfirmasi_sampah_tidak_menulis_audit(api, pr, body):
    from fastapi.testclient import TestClient
    pr.galat["konfirmasi_email"] = api.profil_fkrtl.TokenTidakSah("tidak_dikenal")  # seperti fungsi aslinya
    res = TestClient(api.app, raise_server_exceptions=False).post("/api/v1/profil-rs/email/konfirmasi", json=body)
    assert res.status_code == 404 and pr.audit == []


def test_galat_db_profil_bukan_pesan_pin(api, pr):
    pr.galat["simpan_logo"] = RuntimeError("db")
    res = petugas(api, "DELETE", "/api/v1/profil-rs/logo")
    assert res.status_code == 503 and res.json()["detail"] == api.PESAN_PROFIL_GAGAL and "PIN" not in res.text


def test_logo_besar_ditolak_dari_content_length(api, pr):
    res = raw(api, "PUT", "/api/v1/profil-rs/logo", PNG + b"\x00" * (100 * 1024))
    assert res.status_code == 413 and pr.panggil == []


class _SMTP:
    gagal = None

    def __init__(self, *a, **k):
        self.terkirim = False

    def starttls(self):
        pass

    def login(self, *a):
        if _SMTP.gagal == "login":
            raise OSError("login")

    def sendmail(self, *a):
        _SMTP.terkirim = True

    def quit(self):
        if _SMTP.gagal == "quit":
            raise OSError("quit")


@pytest.mark.parametrize("gagal,hasil", [(None, True), ("quit", True), ("login", False)])
def test_kirim_email_benar_bila_sendmail_sukses_walau_quit_gagal(api, monkeypatch, gagal, hasil):
    for nama in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.setenv(nama, "uji")
    monkeypatch.setattr(_SMTP, "gagal", gagal)
    monkeypatch.setattr(api.smtplib, "SMTP", _SMTP)
    assert api._kirim_email("a@rs.test", "s", "<p>i</p>") is hasil


@pytest.mark.parametrize("email", ["a@b.com\x1fx.co", "(c)a@b.com", "a\x00b@c.com", "a,b@c.com"])
def test_email_yang_dinormalkan_smtplib_ditolak_400(api, pr, email):
    assert petugas(api, "POST", "/api/v1/profil-rs/email", {"email": email, "pin": "482913"}).status_code == 400
    assert call(api, "POST", f"/api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/email", SUPER, body={"email": email}).status_code == 400
    assert petugas(api, "PUT", "/api/v1/profil-rs", {**ISIAN, "pic_email": email}).status_code == 400
    assert pr.panggil == [] and pr.email == []


@pytest.mark.parametrize("panjang,status", [(b"9" * 5000, 413), (b"\xb2", 204), (b"102401", 413)])
def test_content_length_aneh_atau_besar_tidak_500(api, pr, panjang, status):
    """Header mentah lewat ASGI langsung: klien HTTP biasa menolak mengirim header non-ASCII."""
    import asyncio

    from test_api_auth import token
    auth = f"Bearer {token(api, sub='auth0|petugas', **{api.ROLES_CLAIM: PETUGAS})}".encode()
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "PUT", "scheme": "https",
             "path": "/api/v1/profil-rs/logo", "raw_path": b"/api/v1/profil-rs/logo", "root_path": "", "query_string": b"",
             "headers": [(b"host", b"testserver"), (b"authorization", auth), (b"content-type", b"image/png"),
                         (b"content-length", panjang)], "client": ("127.0.0.1", 1), "server": ("testserver", 443)}
    terkirim = []

    async def terima():
        return {"type": "http.request", "body": PNG, "more_body": False}

    async def kirim(pesan):
        terkirim.append(pesan)

    asyncio.run(api.app(scope, terima, kirim))
    assert terkirim[0]["status"] == status
