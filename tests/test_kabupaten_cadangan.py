"""Faskes yang belum ada di referensi (mis. 0188S002, 0191R006) memakai kabupaten dari awalan kode PPK."""
import asyncio
import importlib
import sys
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

import kabupaten_ppk  # noqa: E402
import kepatuhan_service  # noqa: E402
from api.laras_service import build_laras_data  # noqa: E402
from per_poli import build_poli_data  # noqa: E402

BULAN = "October 2026"


def test_kabupaten_dari_awalan_kode_ppk_kc_jember():
    assert kabupaten_ppk.kabupaten_dari_kode("0188S002") == "Lumajang"
    assert kabupaten_ppk.kabupaten_dari_kode(" 0191R006 ") == "Bondowoso"
    assert kabupaten_ppk.kabupaten_dari_kode("1329R001") == "Jember"
    assert kabupaten_ppk.kabupaten_dari_kode("9999R001") == ""
    assert kabupaten_ppk.kabupaten_dari_kode(None) == ""


# Tab 00 dan 05-08: dulu bawaan "Jember" untuk kode di luar referensi.
TAB_LAYANAN = {
    "process_ringkasan_kepatuhan": ("RINGKASAN_KEPATUHAN", "kode ppk"),
    "process_tmo_kepatuhan": ("TMO_DATA", "Kode FKRTL"),
    "process_antrean_wtl_kepatuhan": ("ANTREAN_WTL_DATA", "Kode FKTP"),
    "process_surkon_kepatuhan": ("SURKON_DATA", "Kode FKRTL"),
    "process_rme_kepatuhan": ("RME_DATA", "kode FKRTL"),
}


@pytest.mark.parametrize("fungsi,sumber", TAB_LAYANAN.items())
def test_tab_layanan_memakai_awalan_kode_bila_tidak_ada_di_referensi(monkeypatch, fungsi, sumber):
    label, kolom = sumber
    rows = [{kolom: "0188S002", "bulan": BULAN}, {kolom: "0191R006", "bulan": BULAN}]
    monkeypatch.setattr(kepatuhan_service, "fetch_sheet_csv", lambda sheet_id, lbl, gid=None: rows if lbl == label else [])
    kepatuhan_service.clear_kepatuhan_cache()
    hasil = getattr(kepatuhan_service, fungsi)(bulan=BULAN)
    assert {r["kode_ppk"]: r["kabupaten"] for r in hasil["table_data"]} == {"0188S002": "Lumajang", "0191R006": "Bondowoso"}
    assert set(hasil["filter_options"]["kabupaten"]) >= {"Lumajang", "Bondowoso"}
    assert "Jember" not in hasil["filter_options"]["kabupaten"]


# Tab 01-04: dulu bawaan "Lainnya".
TAB_INDEX = {
    "get_fkrtl_kepatuhan_nakes": "NAKES_DATA",
    "get_fkrtl_kepatuhan_pengaduan": "PENGADUAN_DATA",
    "get_fkrtl_kepatuhan_umabl": "KESSAN_DATA",
    "get_fkrtl_kepatuhan_display_tt": "DISPLAY_TT_DATA",
}


def load_api(monkeypatch):
    for name in ("AUTH0_DOMAIN", "SAPA_DEV_AUTH_BYPASS", "VERCEL_ENV", "SCIM_BEARER_TOKEN", "SMTP_HOST"):
        monkeypatch.delenv(name, raising=False)
    sys.modules.pop("index", None)
    return importlib.import_module("index")


@pytest.mark.parametrize("fungsi,label", TAB_INDEX.items())
def test_tab_01_04_memakai_awalan_kode_bila_tidak_ada_di_referensi(monkeypatch, fungsi, label):
    api = load_api(monkeypatch)
    rows = [{"kode_ppk": k, "Kode FKRTL": k, "Kode FKTP": k, "nama_ppk": k, "Nama FKRTL": k, "bulan": BULAN}
            for k in ("0188S002", "0191R006")]
    monkeypatch.setattr(api, "fetch_csv_records", lambda sheet_id, lbl: rows if lbl == label else [])
    hasil = asyncio.run(getattr(api, fungsi)(bulan=BULAN, user={"role": "admin"}))
    assert {r["kode_ppk"]: r["kabupaten"] for r in hasil["table_data"]} == {"0188S002": "Lumajang", "0191R006": "Bondowoso"}
    assert "Lainnya" not in hasil["filter_options"]["kabupaten"]


def test_laras_grafik_dan_unduhan_memakai_awalan_kode():
    baris = {"periode": "2026-10", "kode_faskes": "0188S002", "nama_faskes": "KLINIK UTAMA PANASEA",
             "jenis_task_id": "Rata-Rata Waktu 3-4 dan 2-4", "durasi_detik": "600", "durasi_asli": "",
             "status_hasil": "Sesuai", "bulan_filter": "(All)", "status_filter": "(All)", "poli_filter": "(All)",
             "jenis_kunjungan_filter": "(All)", "waktu_pencatatan_wib": "2026-10-20 10:00:00"}
    hasil = build_laras_data({"per_faskes": [baris], "per_poli": [{**baris, "kode_poli": "INT", "nama_poli": "Penyakit Dalam"}]}, {})
    assert [c["label"] for c in hasil["charts"]["per_kabupaten"]["points"]] == ["Lumajang"]
    assert {r["kabupaten"] for r in hasil["rincian_poli"]} == {"Lumajang"}


def test_antrol_fkrtl_mengisi_kabupaten_kosong_dari_awalan_kode(monkeypatch):
    api = load_api(monkeypatch)
    df = pl.DataFrame({"Kdppk": ["0188S002", "0189R015", "9999R001"], "Kabupaten": [None, "Jember", None]})
    assert api._isi_kabupaten_awalan(df, "Semua Kabupaten")["Kabupaten"].to_list() == ["Lumajang", "Jember", "Semua Kabupaten"]


def test_antrol_per_poli_memakai_awalan_kode_untuk_tabel_dan_filter():
    baris = {"Periode": "2026-10", "Kdppk": "0191R006", "Nmppk": "RS CAHYA MEDIKA", "Kode Poli": "005", "Nama Poli": "POLI A",
             "Sumber Antrean": "Mobile JKN", "Validasi Poli": "Include", "Waktu Pengambilan": "2026-10-21 11:27:37",
             "Last Update Dashboard": "2026-10-20 02:31:11", "Jumlah Antrean Sesuai Sumber": 10, "Jumlah SEP dengan Antrol": 20,
             "Jumlah SEP RJTL": 25, "Capaian (%)": "50.00%", "Jenis PPK": "(All)", "Kelas Faskes": "(All)"}
    meta = pl.DataFrame({"Kdppk": ["0001"], "Nama_FKRTL": ["RS A"], "Kabupaten": ["Jember"], "Kelas_RS": ["C"]})
    hasil = build_poli_data(pl.DataFrame([baris]), meta, sumber="Mobile JKN", kabupaten="Bondowoso")
    assert [r["Kabupaten"] for r in hasil["data"]] == ["Bondowoso"]
