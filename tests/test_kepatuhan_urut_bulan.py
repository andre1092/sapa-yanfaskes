"""Tab 01-04 Laporan Kepatuhan: bulan urut kronologis dan berlabel Indonesia, termasuk Oktober-Desember."""
import asyncio
import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

BULAN = ["September 2026", "November 2026", "October 2026", "December 2026"]
TAB = {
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


@pytest.mark.parametrize("fungsi,label", TAB.items())
def test_bulan_oktober_november_desember_urut_dan_berlabel_indonesia(monkeypatch, fungsi, label):
    api = load_api(monkeypatch)
    kode = {"kode_ppk": "0000R001", "Kode FKRTL": "0000R001", "Kode FKTP": "0000R001"}  # nama kolom kode beda per sheet
    rows = [{**kode, "nama_ppk": "RS CONTOH", "Nama FKRTL": "RS CONTOH", "Tipe Faskes": "RS Kelas D", "bulan": b} for b in BULAN]
    monkeypatch.setattr(api, "fetch_csv_records", lambda sheet_id, lbl: rows if lbl == label else [])
    hasil = asyncio.run(getattr(api, fungsi)(bulan="Oktober 2026", user={"role": "admin"}))

    urut = ["September 2026", "October 2026", "November 2026", "December 2026"]
    assert hasil["filter_options"]["bulan"] == ["Semua Bulan"] + urut
    grafik = hasil["monthly_chart"]
    assert [m["bulan"] for m in grafik] == urut
    assert [m["short_name"] for m in grafik] == ["Sep", "Okt", "Nov", "Des"]
    assert [m["bulan_indo"] for m in grafik] == ["September 2026", "Oktober 2026", "November 2026", "Desember 2026"]
    assert [m["is_selected"] for m in grafik] == [False, True, False, False]
