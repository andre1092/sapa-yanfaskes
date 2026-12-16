"""Faskes tanpa data di bulan tampil tidak boleh muncul di menu (perintah CEO 2026-11-30)."""
import asyncio
import importlib
import sys
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

import kepatuhan_service  # noqa: E402
from api.laras_service import build_laras_data  # noqa: E402

KLINIK, RS = "KLINIK BERSALIN CONTOH", "RS CONTOH"


def _nama(nama):
    return {"nama_ppk": nama, "Nama FKRTL": nama, "Nama FKTP": nama, "nama ppk": nama, "nama FKRTL": nama}


def _kode(kode):
    return {"kode_ppk": kode, "Kode FKRTL": kode, "Kode FKTP": kode, "kode ppk": kode, "kode FKRTL": kode}


def _baris(kode, nama, tipe, bulan):
    return {**_kode(kode), **_nama(nama), "Tipe Faskes": tipe, "tipe ppk": tipe, "Nmtypeppk": tipe, "bulan": bulan}


ROWS = [_baris("9999S999", KLINIK, "Klinik Utama", "January 2026"),
        _baris("0189R001", RS, "RS Kelas C", "October 2026"),
        _baris("0189R001", RS, "RS Kelas C", "November 2026")]

TAB_INDEX = {"get_fkrtl_kepatuhan_nakes": "NAKES_DATA", "get_fkrtl_kepatuhan_pengaduan": "PENGADUAN_DATA",
             "get_fkrtl_kepatuhan_umabl": "KESSAN_DATA", "get_fkrtl_kepatuhan_display_tt": "DISPLAY_TT_DATA"}


def load_api(monkeypatch):
    for name in ("AUTH0_DOMAIN", "SAPA_DEV_AUTH_BYPASS", "VERCEL_ENV", "SCIM_BEARER_TOKEN", "SMTP_HOST"):
        monkeypatch.delenv(name, raising=False)
    sys.modules.pop("index", None)
    return importlib.import_module("index")


@pytest.mark.parametrize("fungsi,label", TAB_INDEX.items())
def test_tab_01_04_opsi_faskes_dan_tipe_hanya_dari_bulan_terpilih(monkeypatch, fungsi, label):
    api = load_api(monkeypatch)
    monkeypatch.setattr(api, "fetch_csv_records", lambda sheet_id, lbl: ROWS if lbl == label else [])
    opsi = asyncio.run(getattr(api, fungsi)(bulan="November 2026", user={"role": "admin"}))["filter_options"]
    assert opsi["nama_ppk"] == ["Semua Faskes", RS]
    assert opsi["tipe_faskes"] == ["Semua Tipe Faskes", "RS Kelas C"]
    semua = asyncio.run(getattr(api, fungsi)(bulan="Semua Bulan", user={"role": "admin"}))["filter_options"]
    assert KLINIK in semua["nama_ppk"]  # punya data di salah satu bulan


TAB_LAYANAN = {"process_ringkasan_kepatuhan": "RINGKASAN_KEPATUHAN", "process_tmo_kepatuhan": "TMO_DATA",
               "process_antrean_wtl_kepatuhan": "ANTREAN_WTL_DATA", "process_surkon_kepatuhan": "SURKON_DATA",
               "process_rme_kepatuhan": "RME_DATA"}


@pytest.mark.parametrize("bulan", [None, "November 2026"])
@pytest.mark.parametrize("fungsi,label", TAB_LAYANAN.items())
def test_tab_00_05_08_opsi_faskes_hanya_dari_bulan_tampil(monkeypatch, fungsi, label, bulan):
    monkeypatch.setattr(kepatuhan_service, "fetch_sheet_csv", lambda sheet_id, lbl, gid=None: ROWS if lbl == label else [])
    kepatuhan_service.clear_kepatuhan_cache()
    opsi = getattr(kepatuhan_service, fungsi)(bulan=bulan)["filter_options"]
    assert KLINIK not in opsi["nama_ppk"] and RS in opsi["nama_ppk"]
    assert "Klinik Utama" not in opsi["tipe_faskes"]


def test_tmo_baris_non_tmo_tetap_dihitung_seperti_bi(monkeypatch):
    # CEO 2026-11-30: "Ikuti BI, tetap dihitung" (BI menampilkan faskes NON TMO dengan nilai 100).
    rows = [{**_baris("9999S999", KLINIK, "Klinik Utama", "January 2026"), "Flagtarget": "NON TMO", "Capaian Nilai": "100"},
            {**_baris("0189R001", RS, "RS Kelas C", "January 2026"), "Flagtarget": "TMO", "Capaian Nilai": "0"}]
    monkeypatch.setattr(kepatuhan_service, "fetch_sheet_csv", lambda sheet_id, lbl, gid=None: rows if lbl == "TMO_DATA" else [])
    kepatuhan_service.clear_kepatuhan_cache()
    hasil = kepatuhan_service.process_tmo_kepatuhan(bulan="January 2026")
    assert sorted(r["kode_ppk"] for r in hasil["table_data"]) == ["0189R001", "9999S999"]
    assert hasil["monthly_chart"][0]["avg_capaian"] == 50.0
    assert KLINIK in hasil["filter_options"]["nama_ppk"]


def _laras(kode, nama, periode):
    return {"periode": periode, "kode_faskes": kode, "nama_faskes": nama, "jenis_task_id": "Rata-Rata Waktu 3-4 dan 2-4",
            "durasi_detik": "600", "durasi_asli": "", "status_hasil": "Sesuai", "bulan_filter": "(All)",
            "status_filter": "(All)", "poli_filter": "(All)", "jenis_kunjungan_filter": "(All)",
            "waktu_pencatatan_wib": f"{periode}-20 10:00:00"}


def test_laras_opsi_faskes_hanya_dari_periode_tampil():
    sheets = {"per_faskes": [_laras("9999S999", KLINIK, "2026-01"), _laras("0189R001", RS, "2026-11")]}
    assert [o["label"] for o in build_laras_data(sheets, {})["filter_options"]["faskes"]] == [RS]  # bawaan: periode terbaru
    assert [o["label"] for o in build_laras_data(sheets, {}, bulan="2026-01")["filter_options"]["faskes"]] == [KLINIK]


def _rme(kode, nama, sep):
    return {**_baris(kode, nama, "RS Kelas C", "January 2026"), "Capaian": "0", "Jlh Sep Ritl > 7 hari": "0",
            "Jlh Sep Ritl < 7 hari": str(sep), "Jlh Sep Rjtl > 7 hari": "0", "Jlh Sep Rjtl < 7 hari": "0"}


def test_rme_faskes_dikecualikan_tanpa_sep_tidak_tampil_tetapi_rs_lain_bernilai_0_tetap_tampil(monkeypatch):
    monkeypatch.setenv("SAPA_RME_SEMBUNYI_TANPA_SEP", " 9999s999 ,")
    rows = [_rme("9999S999", KLINIK, 0), _rme("0188R010", "RS NU CONTOH", 0), _rme("0189R001", RS, 5)]
    monkeypatch.setattr(kepatuhan_service, "fetch_sheet_csv", lambda sheet_id, lbl, gid=None: rows if lbl == "RME_DATA" else [])
    kepatuhan_service.clear_kepatuhan_cache()
    hasil = kepatuhan_service.process_rme_kepatuhan(bulan="January 2026")
    assert sorted(r["kode_ppk"] for r in hasil["table_data"]) == ["0188R010", "0189R001"]  # hanya kode di env
    rows[0] = _rme("9999S999", KLINIK, 3)  # punya SEP: tampil
    kepatuhan_service.clear_kepatuhan_cache()
    assert "9999S999" in {r["kode_ppk"] for r in kepatuhan_service.process_rme_kepatuhan(bulan="January 2026")["table_data"]}


def test_saring_bulan_antrol_bulan_tanpa_snapshot_tetap_disaring_per_bulan(monkeypatch):
    api = load_api(monkeypatch)
    df = pl.DataFrame({"BulanTahun": ["Januari 2026", "Januari 2026", "Februari 2026"],
                       "RawTimestamp": ["1/5/2026", "1/31/2026", "2/28/2026"]})
    latest = {"Januari 2026": "1/31/2026", "Februari 2026": "2/28/2026"}
    ambil = lambda bulan, peta=latest: api._saring_bulan_antrol(df, bulan, peta)["RawTimestamp"].to_list()
    assert ambil("Januari 2026") == ["1/31/2026"]  # snapshot terakhir saja
    assert ambil("(All)") == ["1/31/2026", "2/28/2026"]
    assert ambil("Februari 2026", {"Januari 2026": "1/31/2026"}) == ["2/28/2026"]  # dulu: semua snapshot ikut


def test_rme_tanpa_env_tidak_ada_faskes_disembunyikan(monkeypatch):
    monkeypatch.delenv("SAPA_RME_SEMBUNYI_TANPA_SEP", raising=False)
    rows = [_rme("9999S999", KLINIK, 0), _rme("0189R001", RS, 5)]
    monkeypatch.setattr(kepatuhan_service, "fetch_sheet_csv", lambda sheet_id, lbl, gid=None: rows if lbl == "RME_DATA" else [])
    kepatuhan_service.clear_kepatuhan_cache()
    hasil = kepatuhan_service.process_rme_kepatuhan(bulan="January 2026")
    assert sorted(r["kode_ppk"] for r in hasil["table_data"]) == ["0189R001", "9999S999"]
