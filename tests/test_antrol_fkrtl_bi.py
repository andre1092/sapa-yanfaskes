"""/api/v1/fkrtl-antrol-stats untuk tampilan ikut BI: jumlah, tren7, semua RS, cabang/kepwil."""
import asyncio
import importlib
import sys
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

KOLOM = ["Timestamp", "Kdppk", "Faskes", "Kdkr", "Kdkc", "Cabang", "Cabang_duplicated_0", "Kdkr_duplicated_0",
         "Capaian", "Jumlah Antrian by Sumber", "Jumlah Peserta Jkn", "Jumlah Sep Rjtl", "Sumber"]
RS_A, RS_B = ("0188R007", "RS ISLAM LUMAJANG"), ("0189R019", "RSU UNMUH JEMBER")


def _lap(ts, rs, antrean, sep_antrol, sep_rjtl, sumber="Mobile JKN"):
    kode, nama = rs
    return dict(zip(KOLOM, [ts, kode, f"{nama} ({kode})", "7", "1310", "JEMBER (1310)", "JEMBER (1310)", "7",
                            "0%", f"{antrean:,}", f"{sep_antrol:,}", f"{sep_rjtl:,}", sumber]))


def _ts(tahun, bulan):
    return f"{bulan}/28/{tahun} 23:59:59"


def _lap_rows(ekstra=()):
    rows = []
    # Jun–Nov 2026 RS A (Sep sengaja kosong untuk menguji "bulan tanpa data dilewati")
    for bulan, (a, s) in {6: (50, 100), 7: (60, 100), 8: (70, 100), 10: (80, 100), 11: (90, 100)}.items():
        rows.append(_lap(_ts(2026, bulan), RS_A, a, s, s + 10))
        rows.append(_lap(_ts(2026, bulan), RS_A, a + 5, a + 5, s + 10, "All Sumber"))
    rows.append(_lap(_ts(2026, 5), RS_A, 40, 100, 110))  # Mei: di luar jendela 7 bulan acuan Des
    # Des 2026: snapshot lama lalu snapshot terakhir (yang dipakai)
    rows.append(_lap("12/3/2026 1:00:00", RS_A, 1, 1, 1))
    rows.append(_lap("12/3/2026 1:00:00", RS_B, 1, 1, 1))
    rows.append(_lap("12/10/2026 0:35:53", RS_A, 988, 1035, 1045))
    rows.append(_lap("12/10/2026 0:35:53", RS_B, 107, 4000, 4100))
    rows.append(_lap("12/10/2026 0:35:53", RS_A, 990, 990, 1040, "All Sumber"))
    rows.append(_lap(_ts(2027, 1), RS_A, 10, 20, 30))  # Jan 2027 untuk jendela lintas tahun
    rows.extend(ekstra)
    return rows


def _faskes():
    return pl.DataFrame({"Kdppk": [RS_A[0], RS_B[0]], "Nama_FKRTL": [RS_A[1], RS_B[1]],
                         "Kabupaten": ["Lumajang", "Jember"], "Kelas_RS": ["C", "C"]})


def _poli(kode_rs, kode, nama, periode, antrean, sep_antrol, sep_rjtl, sumber="Mobile JKN"):
    return {"Periode": periode, "Kdppk": kode_rs, "Nmppk": "RS", "Kode Poli": kode, "Nama Poli": nama,
            "Sumber Antrean": sumber, "Validasi Poli": "Include", "Waktu Pengambilan": f"{periode}-21 11:27:37",
            "Last Update Dashboard": f"{periode}-20 02:31:11", "Jumlah Antrean Sesuai Sumber": str(antrean),
            "Jumlah SEP dengan Antrol": str(sep_antrol), "Jumlah SEP RJTL": str(sep_rjtl)}


POLI = [_poli(RS_A[0], "SAR", "SARAF", "2026-10", 30, 40, 45), _poli(RS_A[0], "SAR", "SARAF", "2026-11", 35, 40, 45),
        _poli(RS_A[0], "SAR", "SARAF", "2026-12", 36, 41, 50), _poli(RS_B[0], "INT", "PENYAKIT DALAM", "2026-12", 10, 20, 25)]


def _panggil(monkeypatch, lap=None, poli=POLI, sheets=None, **filter_):
    for name in ("AUTH0_DOMAIN", "SAPA_DEV_AUTH_BYPASS", "VERCEL_ENV", "SCIM_BEARER_TOKEN", "SMTP_HOST"):
        monkeypatch.delenv(name, raising=False)
    sys.modules.pop("index", None)
    api = importlib.import_module("index")
    data = sheets if sheets is not None else {
        "DB_FASKES": _faskes(), "DB_LAP_ANTROL_FKRTL": pl.DataFrame(lap or _lap_rows()), "per_poli": pl.DataFrame(poli)}
    monkeypatch.setattr(api, "fetch_multiple_sheets", lambda *a, **k: data)
    args = {"tahun": "2026", "bulan": "(All)", "kabupaten": "(All)", "nama_rs": "(All)", "kelas_rs": None,
            "sumber": "Mobile JKN", "refresh": False, **filter_}
    return asyncio.run(api.get_fkrtl_antrol_stats(**args, user={"role": "viewer"}))


def _tren(t):
    return [(p["month"], p["capaian"]) for p in t]


def test_kartu_jumlah_dan_capaian_dari_snapshot_terakhir_dibulatkan_half_up(monkeypatch):
    r = _panggil(monkeypatch, bulan="Desember 2026")
    k = r["kpi"]
    assert (k["antrean"], k["sep_antrol"], k["sep_rjtl"]) == (988 + 107, 1035 + 4000, 1045 + 4100)
    assert k["capaian"] == r["kpi_capaian"] == 21.75  # 1095 / 5035
    rs_b = next(f for f in r["top_faskes"] if f["kode"] == RS_B[0])
    assert rs_b["avg_capaian"] == 2.68  # 107/4000 = 2,675 → half-up; round() float memberi 2,67


def test_target_cabang_dan_kepwil(monkeypatch):
    r = _panggil(monkeypatch, bulan="Desember 2026")
    assert (r["target"], r["cabang"], r["kepwil"]) == (80, "JEMBER (1310)", "07")
    assert _panggil(monkeypatch, bulan="Desember 2026", sumber="All Sumber")["target"] == 95


def test_faskes_lengkap_dengan_jumlah_kabupaten_dan_semua_rs(monkeypatch):
    ekstra = [_lap("12/10/2026 0:35:53", (f"0199R{i:03d}", f"RS TAMBAHAN {i:02d}"), 50, 100, 110) for i in range(16)]
    r = _panggil(monkeypatch, lap=_lap_rows(ekstra), bulan="Desember 2026")
    assert len(r["top_faskes"]) == 18  # tidak lagi dibatasi 15
    a = r["top_faskes"][0]
    assert (a["faskes"], a["kode"], a["kabupaten"], a["avg_capaian"]) == (
        "RS ISLAM LUMAJANG (0188R007)", RS_A[0], "Lumajang", 95.46)
    assert (a["antrean"], a["sep_rjtl"], a["sep_antrol"]) == (988, 1045, 1035)
    sama = [f["faskes"] for f in r["top_faskes"] if f["avg_capaian"] == 50.0]
    assert sama == sorted(sama)  # capaian sama: nama A–Z


def test_tren_per_bulan_membawa_jumlah_dan_nomor_bulan(monkeypatch):
    r = _panggil(monkeypatch, bulan="Desember 2026")
    des = next(t for t in r["trend_per_bulan"] if t["month_full"] == "Desember 2026")
    assert (des["bulan_ke"], des["tahun"], des["antrean"], des["sep_antrol"], des["sep_rjtl"]) == (
        12, "2026", 1095, 5035, 5145)
    assert des["avg_capaian"] == 21.75
    assert [t["bulan_ke"] for t in r["trend_per_bulan"]] == [5, 6, 7, 8, 10, 11, 12]


def test_tren7_kartu_dan_faskes_jendela_7_bulan_bulan_kosong_dilewati(monkeypatch):
    r = _panggil(monkeypatch, bulan="(All)")  # acuan = bulan terbaru di 2026 = Des
    assert _tren(r["kpi"]["tren7"]) == [("Jun 26", 50.0), ("Jul 26", 60.0), ("Agu 26", 70.0), ("Okt 26", 80.0),
                                        ("Nov 26", 90.0), ("Des 26", 21.75)]
    a = next(f for f in r["top_faskes"] if f["kode"] == RS_A[0])
    assert _tren(a["tren7"])[-1] == ("Des 26", 95.46) and len(a["tren7"]) == 6
    assert r["kpi"]["tren7"][0]["month_full"] == "Juni 2026"


def test_tren7_bulan_terpilih_menjadi_acuan(monkeypatch):
    r = _panggil(monkeypatch, bulan="November 2026")
    assert _tren(r["kpi"]["tren7"]) == [("Mei 26", 40.0), ("Jun 26", 50.0), ("Jul 26", 60.0), ("Agu 26", 70.0),
                                        ("Okt 26", 80.0), ("Nov 26", 90.0)]


def test_tren7_boleh_melewati_batas_tahun(monkeypatch):
    r = _panggil(monkeypatch, tahun="2027")
    assert [p["month"] for p in r["kpi"]["tren7"]] == ["Jul 26", "Agu 26", "Okt 26", "Nov 26", "Des 26", "Jan 27"]


def test_poli_jumlah_dan_tren_poli_sendiri(monkeypatch):
    r = _panggil(monkeypatch, bulan="Desember 2026")
    sar = next(p for p in r["top_poli"] if p["kode_poli"] == "SAR")
    assert (sar["antrean"], sar["sep_antrol"], sar["sep_rjtl"], sar["avg_capaian"]) == (36, 41, 50, 87.8)
    assert _tren(sar["tren7"]) == [("Okt 26", 75.0), ("Nov 26", 87.5), ("Des 26", 87.8)]
    dalam = next(p for p in r["top_poli"] if p["kode_poli"] == "INT")
    assert _tren(dalam["tren7"]) == [("Des 26", 50.0)]


def test_filter_rs_berlaku_untuk_kartu_tren_dan_poli(monkeypatch):
    r = _panggil(monkeypatch, bulan="Desember 2026", nama_rs=RS_B[1])
    assert [f["kode"] for f in r["top_faskes"]] == [RS_B[0]]
    assert r["kpi"]["antrean"] == 107 and [p["kode_poli"] for p in r["top_poli"]] == ["INT"]
    assert _tren(r["kpi"]["tren7"]) == [("Des 26", 2.68)]


def test_tanpa_data_kpi_kosong_dan_pesan_indonesia(monkeypatch):
    r = _panggil(monkeypatch, bulan="Desember 2026", kabupaten="Bondowoso")
    assert r["status"] == "no_data" and r["kpi"] is None and r["top_faskes"] == []
    assert r["message"] == "Tidak ada data untuk filter yang dipilih."


def test_nama_faskes_kosong_memakai_kode_tanpa_galat(monkeypatch):
    kosong = {**_lap("12/10/2026 0:35:53", ("0199R001", "X"), 50, 100, 110), "Faskes": None}
    lain = _lap("12/10/2026 0:35:53", ("0199R002", "RS LAIN"), 50, 100, 110)
    r = _panggil(monkeypatch, lap=_lap_rows([kosong, lain]), bulan="Desember 2026")
    assert {f["kode"]: f["faskes"] for f in r["top_faskes"]}["0199R001"] == "0199R001"


@pytest.mark.parametrize("sheets", [{}, {"DB_FASKES": _faskes(), "per_poli": pl.DataFrame(POLI),
                                         "DB_LAP_ANTROL_FKRTL": pl.DataFrame([_lap("bukan tanggal", RS_A, 1, 2, 3)])}])
def test_sumber_tidak_terbaca_adalah_galat_bukan_tanpa_data(monkeypatch, sheets):
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        _panggil(monkeypatch, sheets=sheets)
    assert e.value.status_code == 503


def test_snapshot_terakhir_menurut_waktu_bukan_urutan_baris(monkeypatch):
    # Snapshot terbaru (12/14) sengaja ditulis di atas snapshot lama (12/10), seperti urutan Jan 2026 di sheet.
    baru = [_lap("12/14/2026 0:33:06", RS_A, 30, 40, 50), _lap("12/14/2026 0:33:06", RS_B, 10, 20, 25)]
    lap = baru + _lap_rows()
    k = _panggil(monkeypatch, lap=lap, bulan="Desember 2026")["kpi"]
    assert (k["antrean"], k["sep_antrol"]) == (40, 60)
    des = next(p for p in _panggil(monkeypatch, lap=lap)["trend_per_bulan"] if p["month"] == "Des 26")
    assert (des["antrean"], des["sep_antrol"], des["avg_capaian"]) == (40, 60, 66.67)


def test_ekspor_faskes_persen_half_up_sama_dengan_halaman(monkeypatch):
    for name in ("AUTH0_DOMAIN", "SAPA_DEV_AUTH_BYPASS", "VERCEL_ENV", "SCIM_BEARER_TOKEN", "SMTP_HOST"):
        monkeypatch.delenv(name, raising=False)
    sys.modules.pop("index", None)
    api = importlib.import_module("index")
    data = {"DB_FASKES": _faskes(), "DB_LAP_ANTROL_FKRTL": pl.DataFrame(_lap_rows()), "per_poli": pl.DataFrame(POLI)}
    monkeypatch.setattr(api, "fetch_multiple_sheets", lambda *a, **k: data)
    r = asyncio.run(api.export_fkrtl_data(type="faskes", tahun="2026", bulan="Desember 2026", kabupaten="(All)",
                                          kelas_rs=None, nama_rs="(All)", sumber="Mobile JKN", user={"role": "viewer"}))
    rs_b = next(f for f in r["data"] if RS_B[0] in f["Faskes"])
    assert rs_b["mjkn_pct"] == 2.68  # 107/4000 = 2,675 → half-up, sama dengan halaman


def test_last_update_menurut_waktu_bukan_baris_paling_bawah(monkeypatch):
    lap = _lap_rows() + [_lap("1/31/2026 23:59:59", RS_A, 1, 1, 1)]  # baris lama ditempel di bawah
    assert _panggil(monkeypatch, lap=lap)["last_update"] == "01/28/2027 23:59:59"


def test_snapshot_tanpa_jam_dibandingkan_menurut_tanggal(monkeypatch):
    sys.modules.pop("index", None)
    api = importlib.import_module("index")
    df = pl.DataFrame({"BulanTahun": ["Agustus 2026"] * 2, "RawTimestamp": ["8/25/2026 5:32:44", "8/31/2026"]})
    assert api._snapshot_terakhir_per_bulan(df) == {"Agustus 2026": "8/31/2026"}


def test_faskes_membawa_nama_rs_untuk_filter_klik(monkeypatch):
    # Klik batang RS mengisi filter Nama Faskes; nilainya harus persis opsi dropdown (dari DB_FASKES).
    r = _panggil(monkeypatch, bulan="Desember 2026")
    nama = {f["kode"]: f["nama_rs"] for f in r["top_faskes"]}
    assert nama == {RS_A[0]: RS_A[1], RS_B[0]: RS_B[1]}
    assert set(nama.values()) <= set(r["filter_options"]["nama_rs"])
    pilih = _panggil(monkeypatch, bulan="Desember 2026", nama_rs=RS_B[1])
    assert [f["kode"] for f in pilih["top_faskes"]] == [RS_B[0]] and pilih["kpi"]["antrean"] == 107


def _ekspor(monkeypatch, type_, user, **filter_):
    for name in ("AUTH0_DOMAIN", "SAPA_DEV_AUTH_BYPASS", "VERCEL_ENV", "SCIM_BEARER_TOKEN", "SMTP_HOST"):
        monkeypatch.delenv(name, raising=False)
    sys.modules.pop("index", None)
    api = importlib.import_module("index")
    data = {"DB_FASKES": _faskes(), "DB_LAP_ANTROL_FKRTL": pl.DataFrame(_lap_rows()), "per_poli": pl.DataFrame(POLI)}
    monkeypatch.setattr(api, "fetch_multiple_sheets", lambda *a, **k: data)
    args = {"tahun": "2026", "bulan": "Desember 2026", "kabupaten": "(All)", "kelas_rs": None, "nama_rs": "(All)",
            "sumber": "Mobile JKN", **filter_}
    return asyncio.run(api.export_fkrtl_data(type=type_, **args, user=user))["data"]


def test_ekspor_faskes_akun_rs_tetap_nilai_semua_rs(monkeypatch):
    # Nilai per faskes boleh dilihat semua RS (sama dengan halaman); hanya detail per poli yang dikunci.
    assert len(_ekspor(monkeypatch, "faskes", {"kode": RS_B[0]})) == 2


@pytest.mark.parametrize("nama_rs", ["(All)", RS_A[1]])
def test_ekspor_poli_akun_rs_hanya_rs_sendiri(monkeypatch, nama_rs):
    data = _ekspor(monkeypatch, "poli", {"kode": RS_B[0]}, nama_rs=nama_rs)
    assert data and {r["Kdppk"] for r in data} == {RS_B[0]}


def test_ekspor_admin_tetap_semua_rs(monkeypatch):
    data = _ekspor(monkeypatch, "faskes", {"kode": None})
    assert len(data) == 2


def test_statistik_antrol_tanpa_blok_debug(monkeypatch):
    assert "debug" not in _panggil(monkeypatch)
