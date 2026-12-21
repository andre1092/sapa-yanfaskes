"""Profil saya untuk Super Admin: nama tampilan di database SAPA, dipakai di chip dan di teks yang dilihat faskes."""
import pytest

from test_pengguna_fkrtl import FakeAuth0, REF, _flag_0, api  # noqa: F401  (fixture)
from test_pin_profil_rs_api import KODE_PETUGAS, PETUGAS, SUPER, call
from test_profil_faskes_api import pr  # noqa: F401  (fixture)


@pytest.fixture
def nama(api, monkeypatch):
    """Pengganti tabel profil_admin: satu nama per sub."""
    simpanan = {}

    async def ambil(sub):
        return simpanan.get(sub)

    async def simpan(sub, baru):
        lama = simpanan.get(sub)
        simpanan[sub] = baru
        return lama

    monkeypatch.setattr(api.profil_fkrtl, "nama_admin", ambil)
    monkeypatch.setattr(api.profil_fkrtl, "simpan_nama_admin", simpan)
    return simpanan


def test_profil_saya_awalnya_tanpa_nama_tersimpan(api, pr, nama):
    res = call(api, "GET", "/api/v1/profil-admin", SUPER)
    assert res.status_code == 200 and res.json() == {"nama": None} and res.headers["cache-control"] == "no-store"


def test_simpan_nama_tampilan_dan_riwayat_mencatat_nama_lama_dan_baru(api, pr, nama):
    nama["auth0|ceo"] = "Andi"
    res = call(api, "PUT", "/api/v1/profil-admin", SUPER, body={"nama": "  Andi   Admin "})
    assert res.status_code == 200 and res.json() == {"nama": "Andi Admin"}
    assert nama["auth0|ceo"] == "Andi Admin"
    assert pr.audit[-1]["action"] == "PUT /api/v1/profil-admin"
    assert pr.audit[-1]["target"] == "/api/v1/profil-admin nama tampilan: Andi -> Andi Admin"


@pytest.mark.parametrize("isian,pesan", [
    ({"nama": "Ab"}, "Nama tampilan perlu 3–60 karakter."), ({"nama": "A" * 61}, "Nama tampilan perlu 3–60 karakter."),
    ({"nama": None}, "Nama tampilan perlu 3–60 karakter."), ({}, "Nama tampilan perlu 3–60 karakter."),
    ({"nama": "andi@contoh.invalid"}, "Jangan pakai alamat email sebagai nama tampilan."),
    ({"nama": "Andi <b>"}, "Nama tampilan hanya boleh berisi huruf, angka, spasi, dan tanda . , ' ( ) -."),
    ({"nama": "((( 123"}, "Nama tampilan perlu memuat huruf."), ({"nama": "\u3164\u3164\u3164"}, "Nama tampilan perlu memuat huruf."),
    ({"nama": "super admin Budi"}, 'Tidak perlu menulis "Super Admin"; awalan itu ditambahkan otomatis.'),
])
def test_nama_tampilan_tidak_sah_400_tanpa_menyimpan(api, pr, nama, isian, pesan):
    res = call(api, "PUT", "/api/v1/profil-admin", SUPER, body=isian)
    assert res.status_code == 400 and res.json()["detail"] == pesan
    assert nama == {}


@pytest.mark.parametrize("roles", [["viewer"], ["admin"], PETUGAS])
def test_profil_saya_hanya_super_admin(api, pr, nama, roles):
    for method in ("GET", "PUT"):
        assert call(api, method, "/api/v1/profil-admin", roles, sub="auth0|lain", body={"nama": "Nama Baru"}).status_code == 403
    assert nama == {}


def test_database_mati_503(api, pr, monkeypatch):
    async def mati(*args):
        raise api.profil_fkrtl.PinTidakSiap()

    monkeypatch.setattr(api.profil_fkrtl, "nama_admin", mati)
    monkeypatch.setattr(api.profil_fkrtl, "simpan_nama_admin", mati)
    assert call(api, "GET", "/api/v1/profil-admin", SUPER).status_code == 503
    assert call(api, "PUT", "/api/v1/profil-admin", SUPER, body={"nama": "Andi Admin"}).status_code == 503


def test_faskes_melihat_nama_tampilan_tersimpan(api, pr, nama):
    nama["auth0|ceo"] = "Andi Admin"
    res = call(api, "POST", f"/api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/email", SUPER, body={"email": "baru@rs.test"})
    assert res.status_code == 202
    assert ("catat_notifikasi", (KODE_PETUGAS, "email_faskes_diminta", "Super Admin Andi Admin"), {}) in pr.panggil


def test_tanpa_nama_tersimpan_atau_database_mati_tetap_memakai_nama_akun_login(api, pr, nama, monkeypatch):
    res = call(api, "POST", f"/api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/email", SUPER, body={"email": "baru@rs.test"})
    assert res.status_code == 202 and ("catat_notifikasi", (KODE_PETUGAS, "email_faskes_diminta", "Super Admin CEO"), {}) in pr.panggil

    async def mati(sub):
        raise RuntimeError("db")

    monkeypatch.setattr(api.profil_fkrtl, "nama_admin", mati)
    pr.panggil.clear()
    res = call(api, "POST", f"/api/v1/pengguna-fkrtl/rs/{KODE_PETUGAS}/email", SUPER, body={"email": "baru@rs.test"})
    assert res.status_code == 202 and ("catat_notifikasi", (KODE_PETUGAS, "email_faskes_diminta", "Super Admin CEO"), {}) in pr.panggil
