import io
import csv
import time
import logging
import os
from datetime import datetime
from typing import Optional, List, Dict, Any

try:
    from .sheets_source import read_sheet_csv
except ImportError:
    from sheets_source import read_sheet_csv
try:
    from .kabupaten_ppk import kabupaten_dari_kode
except ImportError:
    from kabupaten_ppk import kabupaten_dari_kode

logger = logging.getLogger("sapa-api")

# Spreadsheet IDs terverifikasi langsung dari Google Drive Folder
RINGKASAN_KEPATUHAN_SPREADSHEET_ID = "1jzNWEPc4yGodIQQJ8VgVsN3V3mgQ_WaIWDxyYgjhAkM"
TMO_SPREADSHEET_ID = "1zVl0oKveMyQTPOC9wYyWPb41apzK0xu9h2dVbh2gMkY"
ANTREAN_WTL_SPREADSHEET_ID = "16bki76IUsf9BzsIxFBlmKMcN5qJ6Eh7-3oZWY0fLm4c"
SURKON_SPREADSHEET_ID = "1zgkvAL2qu2pcUtphUNJtcqDsFZFWFmxm91Jivwp3PCM"
RME_SPREADSHEET_ID = "1pFTad-Hwl8PqVxgf5xiJn0lE63ssI9ZeI4VLpLwtl7c"
REF_FASKES_SPREADSHEET_ID = "17562YXR6wJq8Az6ibi40_fwsmzdnzaqCorytQTnnWxs"

# Nilai akhir kepatuhan FKRTL dihitung Patuh mulai dari angka ini.
AMBANG_PATUH_NILAI_AKHIR = 70.0

# RME: kode PPK (dipisah koma) yang disembunyikan bila semua SEP-nya 0; RS lain bernilai 0 tetap tampil.
# Diisi di pengaturan Vercel, tidak ditanam di kode; kosong berarti tidak ada yang disembunyikan.
ENV_RME_SEMBUNYI_TANPA_SEP = "SAPA_RME_SEMBUNYI_TANPA_SEP"


def _kode_sembunyi_rme_tanpa_sep() -> frozenset:
    return frozenset(k.strip().upper() for k in os.environ.get(ENV_RME_SEMBUNYI_TANPA_SEP, "").split(",") if k.strip())

MONTH_ORDER = [
    "January 2026", "February 2026", "March 2026",
    "April 2026", "May 2026", "June 2026",
    "July 2026", "August 2026", "September 2026",
    "October 2026", "November 2026", "December 2026"
]

MONTH_INDO = {
    "January 2026": "Januari 2026",
    "February 2026": "Februari 2026",
    "March 2026": "Maret 2026",
    "April 2026": "April 2026",
    "May 2026": "Mei 2026",
    "June 2026": "Juni 2026",
    "July 2026": "Juli 2026",
    "August 2026": "Agustus 2026",
    "September 2026": "September 2026",
    "October 2026": "Oktober 2026",
    "November 2026": "November 2026",
    "December 2026": "Desember 2026"
}

_SERVICE_CACHE = {}
_SERVICE_CACHE_TTL = 300  # 5 menit

def normalize_month(m_str: Optional[str]) -> str:
    if not m_str:
        return ""
    cleaned = str(m_str).replace("\xa0", " ").strip()
    if "/" in cleaned:
        parts = cleaned.split("/")
        if len(parts) >= 2:
            try:
                m_num = int(parts[0])
                m_map = {
                    1: "January 2026", 2: "February 2026", 3: "March 2026",
                    4: "April 2026", 5: "May 2026", 6: "June 2026",
                    7: "July 2026", 8: "August 2026", 9: "September 2026",
                    10: "October 2026", 11: "November 2026", 12: "December 2026"
                }
                return m_map.get(m_num, cleaned)
            except Exception:
                pass
    return cleaned

def fetch_sheet_csv(spreadsheet_id: str, label: str, gid=None) -> List[Dict[str, str]]:
    cache_key = f"svc_{spreadsheet_id}_{label}"
    now = time.time()
    if cache_key in _SERVICE_CACHE:
        cached_time, recs = _SERVICE_CACHE[cache_key]
        if (now - cached_time) < _SERVICE_CACHE_TTL:
            return recs

    content = read_sheet_csv(spreadsheet_id, gid, label)
    if content:
        records = list(csv.DictReader(io.StringIO(content.decode("utf-8", errors="ignore"))))
        _SERVICE_CACHE[cache_key] = (now, records)
        return records
    logger.error("Lembar %s tidak terbaca lewat akun layanan", label)
    if cache_key in _SERVICE_CACHE:
        return _SERVICE_CACHE[cache_key][1]
    return []

def clear_kepatuhan_cache(module: Optional[str] = None) -> Dict[str, Any]:
    global _SERVICE_CACHE
    if not module or module == "all":
        cleared_count = len(_SERVICE_CACHE)
        _SERVICE_CACHE.clear()
        logger.info(f"Semua cache kepatuhan ({cleared_count} keys) berhasil dibersihkan.")
        return {"status": "success", "cleared_count": cleared_count, "target": "all"}

    keys_to_del = [k for k in _SERVICE_CACHE if module.lower() in k.lower()]
    for k in keys_to_del:
        _SERVICE_CACHE.pop(k, None)
    logger.info(f"Cache kepatuhan untuk modul '{module}' ({len(keys_to_del)} keys) berhasil dibersihkan.")
    return {"status": "success", "cleared_count": len(keys_to_del), "target": module}

# Tab "last_update_bi" di spreadsheet nilai_kepatuhan_fkrtl: waktu Last Update tiap
# indikator seperti tertulis di dashboard BI BPJS. Diisi Agen Kris setiap update kepatuhan.
LAST_UPDATE_BI_GID = 288075315
LAST_UPDATE_TABS = [
    "01-nakes", "02-pengaduan", "03-umabl", "04-display-tt",
    "05-tmo", "06-antrean-wtl", "07-surkon", "08-rme",
]


def _parse_waktu_bi(teks: str) -> Optional[datetime]:
    teks = str(teks or "").replace("\xa0", " ").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S", "%m/%d/%Y %I:%M:%S %p"):
        try:
            return datetime.strptime(teks.split(".")[0] if fmt.startswith("%Y") else teks, fmt)
        except ValueError:
            continue
    return None


def get_last_update_bi() -> Dict[str, Any]:
    """Last Update BI per tab, ditulis DD/MM/YYYY HH:MM:SS.

    Ringkasan (00) tidak punya Last Update di BI; isinya waktu terbaru dari indikator 01-08.
    """
    raw = fetch_sheet_csv(RINGKASAN_KEPATUHAN_SPREADSHEET_ID, "LAST_UPDATE_BI", LAST_UPDATE_BI_GID)
    waktu: Dict[str, datetime] = {}
    for r in raw:
        tab = str(r.get("indikator", "")).strip()
        dt = _parse_waktu_bi(r.get("last_update_bi", ""))
        if tab in LAST_UPDATE_TABS and dt:
            waktu[tab] = dt
    tabs = {tab: dt.strftime("%d/%m/%Y %H:%M:%S") for tab, dt in waktu.items()}
    if waktu:
        tabs["00-ringkasan"] = max(waktu.values()).strftime("%d/%m/%Y %H:%M:%S")
    return {"status": "success", "sumber": "BI BPJS Kesehatan", "tabs": tabs}


def get_ref_lookup() -> Dict[str, Dict[str, str]]:
    raw = fetch_sheet_csv(REF_FASKES_SPREADSHEET_ID, "REF_FASKES")
    lookup = {}
    for r in raw:
        k = r.get("kode_ppk", "").strip()
        if k:
            lookup[k] = r
    return lookup

# ------------------------------------------------------------------------------
# 1. TAB 0: RINGKASAN NILAI AKHIR KEPATUHAN FKRTL
# ------------------------------------------------------------------------------
def process_ringkasan_kepatuhan(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None
) -> Dict[str, Any]:
    raw = fetch_sheet_csv(RINGKASAN_KEPATUHAN_SPREADSHEET_ID, "RINGKASAN_KEPATUHAN")
    ref = get_ref_lookup()

    joined = []
    for r in raw:
        k = r.get("kode ppk", "").strip()
        if not k:
            continue
        ref_item = ref.get(k, {})
        kab = ref_item.get("kabupaten", "").strip() or kabupaten_dari_kode(k) or "Lainnya"
        nama_rs = ref_item.get("nama_ppk", r.get("nama ppk", "")).strip()
        tipe = r.get("tipe ppk", ref_item.get("kelas_ppk", "RS")).strip()
        m = normalize_month(r.get("bulan", "September 2026"))

        try:
            nilai_all = float(r.get("Nilai akhir all", 0) or 0)
        except Exception:
            nilai_all = 0.0

        def parse_val(col):
            try:
                return float(r.get(col, 0) or 0)
            except Exception:
                return 0.0

        jadwal_pct = parse_val("Nilai Akhir Jadwaldokter")
        pengaduan_pct = parse_val("Nilai Akhir Pengaduan")
        kessan_pct = parse_val("Nilai Akhir Kessan")
        tt_pct = parse_val("Nilai Akhir Tt")
        tmo_pct = parse_val("Nilai Akhir Tmo")
        surkon_pct = parse_val("Nilai Akhir Surkon")
        waktulayan_pct = parse_val("Nilai Akhir Waktulayan")
        rme_pct = parse_val("Nilai Akhir Rme")

        joined.append({
            "no": len(joined) + 1,
            "kode_ppk": k,
            "nama_ppk": nama_rs,
            "kabupaten": kab,
            "tipe_faskes": tipe,
            "kelas_ppk": ref_item.get("kelas_ppk", "RS"),
            "bulan": m,
            "nilai_akhir": nilai_all,
            "nilai_akhir_all": nilai_all,
            "jadwal_dokter_pct": jadwal_pct,
            "nilai_jadwal_dokter": jadwal_pct,
            "pengaduan_pct": pengaduan_pct,
            "nilai_pengaduan": pengaduan_pct,
            "waktu_layan_pct": waktulayan_pct,
            "nilai_waktulayan": waktulayan_pct,
            "kessan_pct": kessan_pct,
            "nilai_kessan": kessan_pct,
            "display_tt_pct": tt_pct,
            "nilai_tt": tt_pct,
            "tmo_pct": tmo_pct,
            "nilai_tmo": tmo_pct,
            "surkon_pct": surkon_pct,
            "nilai_surkon": surkon_pct,
            "rme_pct": rme_pct,
            "nilai_rme": rme_pct,
            "is_met": nilai_all >= AMBANG_PATUH_NILAI_AKHIR,
            "status": "Patuh" if nilai_all >= AMBANG_PATUH_NILAI_AKHIR else "Belum Patuh"
        })

    # Filter Cascading & Normalisasi Bulan Kronologis
    all_kab = sorted(list(set(r["kabupaten"] for r in joined if r["kabupaten"])))
    all_bulan = sorted(
        list(set(r["bulan"] for r in joined if r["bulan"])),
        key=lambda x: MONTH_ORDER.index(x) if x in MONTH_ORDER else 999
    )
    latest_month = all_bulan[-1] if all_bulan else "October 2026"

    # Jika bulan tidak ditentukan atau kosong, pakai bulan terakhir yang ada di spreadsheet
    target_bulan = bulan if (bulan and bulan != "undefined") else latest_month

    # Bangun Data Grafik Bulanan Dinamis (Menampilkan Semua Bulan yang Tersedia)
    chart_pool = joined
    if kabupaten and kabupaten != "Semua Kabupaten":
        chart_pool = [r for r in chart_pool if r["kabupaten"].lower() == kabupaten.lower()]
    if nama_ppk and nama_ppk != "Semua Faskes":
        chart_pool = [r for r in chart_pool if r["nama_ppk"].lower() == nama_ppk.lower()]
    if tipe_faskes and tipe_faskes != "Semua Tipe Faskes":
        chart_pool = [r for r in chart_pool if r["tipe_faskes"].lower() == tipe_faskes.lower()]

    monthly_chart = []
    for b in all_bulan:
        b_rows = [r for r in chart_pool if r["bulan"] == b]
        b_total = len(b_rows)
        b_avg = round(sum(r["nilai_akhir_all"] for r in b_rows) / b_total, 2) if b_total else 0.0
        b_met = sum(1 for r in b_rows if r["nilai_akhir_all"] >= AMBANG_PATUH_NILAI_AKHIR)

        parts = b.split()
        short_m = parts[0][:3] if parts else b
        short_yr = parts[1][-2:] if len(parts) > 1 else ""
        short_name = f"{short_m} {short_yr}".strip()

        monthly_chart.append({
            "bulan": b,
            "bulan_indo": MONTH_INDO.get(b, b),
            "short_name": short_name,
            "avg_capaian": b_avg,
            "faskes_count": b_total,
            "met_count": b_met
        })

    # Filter Baris Tabel & Indikator KPI Berdasarkan Kriteria & Bulan Aktif
    filtered = joined
    if kabupaten and kabupaten != "Semua Kabupaten":
        filtered = [r for r in filtered if r["kabupaten"].lower() == kabupaten.lower()]

    # Opsi hanya dari bulan yang tampil: faskes tanpa data di bulan itu tidak muncul (CEO 2026-11-30).
    opsi = [r for r in filtered if target_bulan == "Semua Bulan" or r["bulan"].lower() == target_bulan.lower()]
    avail_faskes = sorted(list(set(r["nama_ppk"] for r in opsi if r["nama_ppk"])))
    avail_tipe = sorted(list(set(r["tipe_faskes"] for r in opsi if r["tipe_faskes"])))

    if nama_ppk and nama_ppk != "Semua Faskes":
        filtered = [r for r in filtered if r["nama_ppk"].lower() == nama_ppk.lower()]
    if tipe_faskes and tipe_faskes != "Semua Tipe Faskes":
        filtered = [r for r in filtered if r["tipe_faskes"].lower() == tipe_faskes.lower()]
    if target_bulan and target_bulan != "Semua Bulan":
        filtered = [r for r in filtered if r["bulan"].lower() == target_bulan.lower()]

    # Sort berdasarkan nilai akhir tertinggi dan re-index nomor urut
    filtered.sort(key=lambda x: x["nilai_akhir_all"], reverse=True)
    for idx, item in enumerate(filtered, start=1):
        item["no"] = idx

    total_faskes = len(filtered)
    avg_all = round(sum(r["nilai_akhir_all"] for r in filtered) / total_faskes, 2) if total_faskes else 0.0
    patuh_count = sum(1 for r in filtered if r["nilai_akhir_all"] >= AMBANG_PATUH_NILAI_AKHIR)

    pilar_keys = [
        ("Jadwal Dokter (25%)", "nilai_jadwal_dokter"),
        ("Pengaduan (20%)", "nilai_pengaduan"),
        ("Waktu Layan (20%)", "nilai_waktulayan"),
        ("KESSAN (10%)", "nilai_kessan"),
        ("Display TT (10%)", "nilai_tt"),
        ("TMO (5%)", "nilai_tmo"),
        ("Surkon (5%)", "nilai_surkon"),
        ("RME (5%)", "nilai_rme")
    ]

    pilar_summary = []
    for label, col in pilar_keys:
        val = round(sum(r[col] for r in filtered) / total_faskes, 2) if total_faskes else 0.0
        pilar_summary.append({"label": label, "avg_nilai": val})

    # Opsi bulan: sediakan urutan kronologis dan 'Semua Bulan'
    bulan_options = ["Semua Bulan"] + list(reversed(all_bulan))

    return {
        "status": "success",
        "selected_period": target_bulan,
        "kpi": {
            "avg_nilai_akhir": avg_all,
            "target_nasional": AMBANG_PATUH_NILAI_AKHIR,
            "total_faskes": total_faskes,
            "total_patuh": patuh_count,
            "total_belum_patuh": total_faskes - patuh_count,
            "persen_kepatuhan": round((patuh_count / total_faskes * 100), 1) if total_faskes else 0.0,
            "pilar_summary": pilar_summary
        },
        "monthly_chart": monthly_chart,
        "table_data": filtered,
        "filter_options": {
            "kabupaten": ["Semua Kabupaten"] + all_kab,
            "nama_ppk": ["Semua Faskes"] + avail_faskes,
            "bulan": bulan_options,
            "tipe_faskes": ["Semua Tipe Faskes"] + avail_tipe
        },
        "active_filters": {
            "kabupaten": kabupaten or "Semua Kabupaten",
            "nama_ppk": nama_ppk or "Semua Faskes",
            "bulan": target_bulan,
            "tipe_faskes": tipe_faskes or "Semua Tipe Faskes"
        }
    }

# ------------------------------------------------------------------------------
# 2. TAB 05: UPDATE TMO & JADWAL OPERASI
# ------------------------------------------------------------------------------
def process_tmo_kepatuhan(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None
) -> Dict[str, Any]:
    raw = fetch_sheet_csv(TMO_SPREADSHEET_ID, "TMO_DATA")
    ref = get_ref_lookup()

    joined = []
    for r in raw:
        k = r.get("Kode FKRTL", "").strip()
        if not k:
            continue
        ref_item = ref.get(k, {})
        kab = ref_item.get("kabupaten", "").strip() or kabupaten_dari_kode(k) or "Lainnya"
        nama_rs = ref_item.get("nama_ppk", r.get("Nama FKRTL", "")).strip()
        tipe = r.get("Nmtypeppk", ref_item.get("kelas_ppk", "RS")).strip()
        m = normalize_month(r.get("bulan", ""))

        try:
            capaian = float(r.get("Capaian Nilai", 0) or 0)
        except Exception:
            capaian = 0.0

        try:
            ops = int(float(r.get("Jumlah Jadwal Operasi", 0) or 0))
        except Exception:
            ops = 0

        is_met = capaian >= 100.0
        joined.append({
            "no": len(joined) + 1,
            "kode_ppk": k,
            "nama_ppk": nama_rs,
            "kabupaten": kab,
            "tipe_faskes": tipe,
            "kelas_ppk": ref_item.get("kelas_ppk", "RS"),
            "bulan": m,
            "bulan_indo": MONTH_INDO.get(m, m),
            "flag_target": r.get("Flagtarget", "TMO").strip(),
            "jadwal_operasi": ops,
            "jumlah_jadwal_operasi": ops,
            "capaian": capaian,
            "capaian_nilai": round(capaian * 0.05, 2),
            "is_met": is_met,
            "status": "Tercapai" if is_met else "Belum Tercapai"
        })

    all_kab = sorted(list(set(r["kabupaten"] for r in joined if r["kabupaten"])))
    all_bulan = [m for m in MONTH_ORDER if any(r["bulan"] == m for r in joined)]

    filtered = joined
    if kabupaten and kabupaten != "Semua Kabupaten":
        filtered = [r for r in filtered if r["kabupaten"].lower() == kabupaten.lower()]

    # Bulan aktif (bawaan: bulan terakhir). Opsi hanya dari bulan itu: faskes tanpa data tidak muncul (CEO 2026-11-30).
    active_b = bulan if (bulan and bulan != "Semua Bulan") else (all_bulan[-1] if all_bulan else None)
    opsi = [r for r in filtered if not active_b or r["bulan"] == active_b]
    avail_faskes = sorted(list(set(r["nama_ppk"] for r in opsi if r["nama_ppk"])))
    avail_tipe = sorted(list(set(r["tipe_faskes"] for r in opsi if r["tipe_faskes"])))

    if nama_ppk and nama_ppk != "Semua Faskes":
        filtered = [r for r in filtered if r["nama_ppk"].lower() == nama_ppk.lower()]
    if tipe_faskes and tipe_faskes != "Semua Tipe Faskes":
        filtered = [r for r in filtered if r["tipe_faskes"].lower() == tipe_faskes.lower()]

    display_rows = [r for r in filtered if r["bulan"] == active_b] if active_b else filtered

    total_f = len(display_rows)
    avg_c = round(sum(r["capaian"] for r in display_rows) / total_f, 2) if total_f else 0.0
    total_ops = sum(r["jumlah_jadwal_operasi"] for r in display_rows)
    tercapai_cnt = sum(1 for r in display_rows if r["capaian"] >= 100.0)

    # Monthly Trend
    by_month = {}
    for r in filtered:
        m = r["bulan"]
        if m not in by_month:
            by_month[m] = {"sum_c": 0.0, "count": 0, "met": 0, "ops": 0}
        by_month[m]["sum_c"] += r["capaian"]
        by_month[m]["ops"] += r["jumlah_jadwal_operasi"]
        by_month[m]["count"] += 1
        if r["capaian"] >= 100.0:
            by_month[m]["met"] += 1

    monthly_chart = []
    for m in all_bulan:
        if m in by_month:
            d = by_month[m]
            cnt = d["count"]
            monthly_chart.append({
                "bulan": m,
                "bulan_indo": MONTH_INDO.get(m, m),
                "short_name": MONTH_INDO.get(m, m).split()[0][:3],
                "avg_capaian": round(d["sum_c"] / cnt, 2) if cnt else 0.0,
                "total_operasi": d["ops"],
                "faskes_count": cnt,
                "met_count": d["met"]
            })

    display_rows.sort(key=lambda x: x["capaian"], reverse=True)

    return {
        "status": "success",
        "kpi": {
            "avg_capaian": avg_c,
            "bobot_persen": 5,
            "kontribusi_capaian": round(avg_c * 0.05, 2),
            "target_capaian": 100.0,
            "total_faskes": total_f,
            "total_jadwal_operasi": total_ops,
            "total_tercapai": tercapai_cnt,
            "total_belum_tercapai": total_f - tercapai_cnt,
            "persen_kepatuhan": round((tercapai_cnt / total_f * 100), 1) if total_f else 0.0
        },
        "monthly_chart": monthly_chart,
        "table_data": display_rows,
        "filter_options": {
            "kabupaten": ["Semua Kabupaten"] + all_kab,
            "nama_ppk": ["Semua Faskes"] + avail_faskes,
            "bulan": ["Semua Bulan"] + all_bulan,
            "tipe_faskes": ["Semua Tipe Faskes"] + avail_tipe
        },
        "active_filters": {
            "kabupaten": kabupaten or "Semua Kabupaten",
            "nama_ppk": nama_ppk or "Semua Faskes",
            "bulan": active_b or "Semua Bulan",
            "tipe_faskes": tipe_faskes or "Semua Tipe Faskes"
        }
    }

# ------------------------------------------------------------------------------
# 3. TAB 06: ANTREAN MJKN & WAKTU TUNGGU LAYANAN (WTL TASK 2-4)
# ------------------------------------------------------------------------------
def process_antrean_wtl_kepatuhan(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None
) -> Dict[str, Any]:
    raw = fetch_sheet_csv(ANTREAN_WTL_SPREADSHEET_ID, "ANTREAN_WTL_DATA")
    ref = get_ref_lookup()

    joined = []
    for r in raw:
        k = r.get("Kode FKTP", r.get("Kode FKRTL", "")).strip()
        if not k:
            continue
        ref_item = ref.get(k, {})
        kab = ref_item.get("kabupaten", "").strip() or kabupaten_dari_kode(k) or "Lainnya"
        nama_rs = ref_item.get("nama_ppk", r.get("Nama FKTP", r.get("Nama FKRTL", ""))).strip()
        # Nama seperti di BI: kolom nama di spreadsheet adalah salinan tabel BI.
        nama_bi = r.get("Nama FKTP", r.get("Nama FKRTL", "")).strip() or nama_rs
        tipe = r.get("Tipe Faskes", ref_item.get("kelas_ppk", "RS")).strip()
        m = normalize_month(r.get("bulan", ""))

        try:
            capaian = float(r.get("Capaian", 0) or 0)
        except Exception:
            capaian = 0.0

        try:
            mjkn = int(float(r.get("Kunjungan dengan MJKN", 0) or 0))
        except Exception:
            mjkn = 0

        try:
            antrol = int(float(r.get("Kunjungan dengan Antrean Online", 0) or 0))
        except Exception:
            antrol = 0

        target_nas = r.get("% Target Nasional", "30.00 %").strip()
        waktu_task = r.get("Rata-rata Waktu task 2-4", "00:00:00").strip()

        is_met = capaian >= 100.0
        persen_mjkn = round((mjkn / antrol * 100), 1) if antrol > 0 else 0.0
        joined.append({
            "no": len(joined) + 1,
            "kode_ppk": k,
            "nama_ppk": nama_rs,
            "fasilitas_kesehatan": f"{k} - {nama_bi}",
            "kabupaten": kab,
            "tipe_faskes": tipe,
            "kelas_ppk": ref_item.get("kelas_ppk", "RS"),
            "bulan": m,
            "bulan_indo": MONTH_INDO.get(m, m),
            "waktu_task_2_4": waktu_task,
            "total_antrol": antrol,
            "kunjungan_antrol": antrol,
            "total_mjkn": mjkn,
            "kunjungan_mjkn": mjkn,
            "persen_mjkn": persen_mjkn,
            "persen_target_nasional": target_nas,
            "capaian": capaian,
            "capaian_nilai": round(capaian * 0.20, 2),
            "is_met": is_met,
            "status": "Tercapai" if is_met else "Belum Tercapai"
        })

    all_kab = sorted(list(set(r["kabupaten"] for r in joined if r["kabupaten"])))
    all_bulan = [m for m in MONTH_ORDER if any(r["bulan"] == m for r in joined)]

    filtered = joined
    if kabupaten and kabupaten != "Semua Kabupaten":
        filtered = [r for r in filtered if r["kabupaten"].lower() == kabupaten.lower()]

    # Bulan aktif (bawaan: bulan terakhir). Opsi hanya dari bulan itu: faskes tanpa data tidak muncul (CEO 2026-11-30).
    active_b = bulan if (bulan and bulan != "Semua Bulan") else (all_bulan[-1] if all_bulan else None)
    opsi = [r for r in filtered if not active_b or r["bulan"] == active_b]
    avail_faskes = sorted(list(set(r["nama_ppk"] for r in opsi if r["nama_ppk"])))
    avail_tipe = sorted(list(set(r["tipe_faskes"] for r in opsi if r["tipe_faskes"])))

    if nama_ppk and nama_ppk != "Semua Faskes":
        filtered = [r for r in filtered if r["nama_ppk"].lower() == nama_ppk.lower()]
    if tipe_faskes and tipe_faskes != "Semua Tipe Faskes":
        filtered = [r for r in filtered if r["tipe_faskes"].lower() == tipe_faskes.lower()]

    display_rows = [r for r in filtered if r["bulan"] == active_b] if active_b else filtered

    total_f = len(display_rows)
    avg_c = round(sum(r["capaian"] for r in display_rows) / total_f, 2) if total_f else 0.0
    total_mjkn = sum(r["kunjungan_mjkn"] for r in display_rows)
    total_antrol = sum(r["kunjungan_antrol"] for r in display_rows)
    tercapai_cnt = sum(1 for r in display_rows if r["capaian"] >= 100.0)

    # Monthly Trend
    by_month = {}
    for r in filtered:
        m = r["bulan"]
        if m not in by_month:
            by_month[m] = {"sum_c": 0.0, "count": 0, "met": 0, "mjkn": 0, "antrol": 0}
        by_month[m]["sum_c"] += r["capaian"]
        by_month[m]["mjkn"] += r["kunjungan_mjkn"]
        by_month[m]["antrol"] += r["kunjungan_antrol"]
        by_month[m]["count"] += 1
        if r["capaian"] >= 100.0:
            by_month[m]["met"] += 1

    monthly_chart = []
    for m in all_bulan:
        if m in by_month:
            d = by_month[m]
            cnt = d["count"]
            monthly_chart.append({
                "bulan": m,
                "bulan_indo": MONTH_INDO.get(m, m),
                "short_name": MONTH_INDO.get(m, m).split()[0][:3],
                "avg_capaian": round(d["sum_c"] / cnt, 2) if cnt else 0.0,
                "total_mjkn": d["mjkn"],
                "total_antrol": d["antrol"],
                "faskes_count": cnt,
                "met_count": d["met"]
            })

    # Urutan seperti tabel BI: kode faskes naik.
    display_rows.sort(key=lambda x: x["kode_ppk"])

    return {
        "status": "success",
        "selected_period": active_b or "Semua Bulan",
        "kpi": {
            "avg_capaian": avg_c,
            "bobot_persen": 20,
            "kontribusi_capaian": round(avg_c * 0.20, 2),
            "target_capaian": 100.0,
            "target_nasional_persen": "30.00 %",
            "total_faskes": total_f,
            "total_mjkn": total_mjkn,
            "total_antrol": total_antrol,
            "rasio_mjkn_antrol": round((total_mjkn / total_antrol * 100), 1) if total_antrol else 0.0,
            "total_tercapai": tercapai_cnt,
            "total_belum_tercapai": total_f - tercapai_cnt,
            "persen_kepatuhan": round((tercapai_cnt / total_f * 100), 1) if total_f else 0.0
        },
        "monthly_chart": monthly_chart,
        "table_data": display_rows,
        "filter_options": {
            "kabupaten": ["Semua Kabupaten"] + all_kab,
            "nama_ppk": ["Semua Faskes"] + avail_faskes,
            "bulan": ["Semua Bulan"] + all_bulan,
            "tipe_faskes": ["Semua Tipe Faskes"] + avail_tipe
        },
        "active_filters": {
            "kabupaten": kabupaten or "Semua Kabupaten",
            "nama_ppk": nama_ppk or "Semua Faskes",
            "bulan": active_b or "Semua Bulan",
            "tipe_faskes": tipe_faskes or "Semua Tipe Faskes"
        }
    }

# ------------------------------------------------------------------------------
# 4. TAB 07: PENERBITAN SURAT KONTROL (SURKON TERBIT)
# ------------------------------------------------------------------------------
def process_surkon_kepatuhan(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None
) -> Dict[str, Any]:
    raw = fetch_sheet_csv(SURKON_SPREADSHEET_ID, "SURKON_DATA")
    ref = get_ref_lookup()

    joined = []
    for r in raw:
        k = r.get("Kode FKRTL", "").strip()
        if not k:
            continue
        ref_item = ref.get(k, {})
        kab = ref_item.get("kabupaten", "").strip() or kabupaten_dari_kode(k) or "Lainnya"
        nama_rs = ref_item.get("nama_ppk", r.get("Nama FKRTL", "")).strip()
        tipe = r.get("Tipe Faskes", ref_item.get("kelas_ppk", "RS")).strip()
        m = normalize_month(r.get("bulan", ""))

        try:
            capaian = float(r.get("Capaian", 0) or 0)
        except Exception:
            capaian = 0.0

        try:
            totalsep = int(float(r.get("Totalsep", 0) or 0))
        except Exception:
            totalsep = 0

        try:
            sesuai = int(float(r.get("Sesuai", 0) or 0))
        except Exception:
            sesuai = 0

        pct_str = r.get("Persentase", "0%").replace("%", "").strip()
        try:
            pct_val = float(pct_str or 0.0)
        except Exception:
            pct_val = 0.0

        is_met = capaian >= 100.0
        joined.append({
            "no": len(joined) + 1,
            "kode_ppk": k,
            "nama_ppk": nama_rs,
            "kabupaten": kab,
            "tipe_faskes": tipe,
            "kelas_ppk": ref_item.get("kelas_ppk", "RS"),
            "bulan": m,
            "bulan_indo": MONTH_INDO.get(m, m),
            "totalsep": totalsep,
            "total_sep": totalsep,
            "sesuai": sesuai,
            "total_sesuai": sesuai,
            "persentase": pct_val,
            "capaian": capaian,
            "capaian_nilai": round(capaian * 0.05, 2),
            "is_met": is_met,
            "status": "Tercapai" if is_met else "Belum Tercapai"
        })

    all_kab = sorted(list(set(r["kabupaten"] for r in joined if r["kabupaten"])))
    all_bulan = [m for m in MONTH_ORDER if any(r["bulan"] == m for r in joined)]

    filtered = joined
    if kabupaten and kabupaten != "Semua Kabupaten":
        filtered = [r for r in filtered if r["kabupaten"].lower() == kabupaten.lower()]

    # Bulan aktif (bawaan: bulan terakhir). Opsi hanya dari bulan itu: faskes tanpa data tidak muncul (CEO 2026-11-30).
    active_b = bulan if (bulan and bulan != "Semua Bulan") else (all_bulan[-1] if all_bulan else None)
    opsi = [r for r in filtered if not active_b or r["bulan"] == active_b]
    avail_faskes = sorted(list(set(r["nama_ppk"] for r in opsi if r["nama_ppk"])))
    avail_tipe = sorted(list(set(r["tipe_faskes"] for r in opsi if r["tipe_faskes"])))

    if nama_ppk and nama_ppk != "Semua Faskes":
        filtered = [r for r in filtered if r["nama_ppk"].lower() == nama_ppk.lower()]
    if tipe_faskes and tipe_faskes != "Semua Tipe Faskes":
        filtered = [r for r in filtered if r["tipe_faskes"].lower() == tipe_faskes.lower()]

    display_rows = [r for r in filtered if r["bulan"] == active_b] if active_b else filtered

    total_f = len(display_rows)
    avg_c = round(sum(r["capaian"] for r in display_rows) / total_f, 2) if total_f else 0.0
    total_sep_all = sum(r["totalsep"] for r in display_rows)
    total_sesuai_all = sum(r["sesuai"] for r in display_rows)
    tercapai_cnt = sum(1 for r in display_rows if r["capaian"] >= 100.0)

    # Monthly Trend
    by_month = {}
    for r in filtered:
        m = r["bulan"]
        if m not in by_month:
            by_month[m] = {"sum_c": 0.0, "count": 0, "met": 0, "sep": 0, "sesuai": 0}
        by_month[m]["sum_c"] += r["capaian"]
        by_month[m]["sep"] += r["totalsep"]
        by_month[m]["sesuai"] += r["sesuai"]
        by_month[m]["count"] += 1
        if r["capaian"] >= 100.0:
            by_month[m]["met"] += 1

    monthly_chart = []
    for m in all_bulan:
        if m in by_month:
            d = by_month[m]
            cnt = d["count"]
            monthly_chart.append({
                "bulan": m,
                "bulan_indo": MONTH_INDO.get(m, m),
                "short_name": MONTH_INDO.get(m, m).split()[0][:3],
                "avg_capaian": round(d["sum_c"] / cnt, 2) if cnt else 0.0,
                "total_sep": d["sep"],
                "total_sesuai": d["sesuai"],
                "faskes_count": cnt,
                "met_count": d["met"]
            })

    display_rows.sort(key=lambda x: x["capaian"], reverse=True)

    return {
        "status": "success",
        "kpi": {
            "avg_capaian": avg_c,
            "bobot_persen": 5,
            "kontribusi_capaian": round(avg_c * 0.05, 2),
            "target_capaian": 100.0,
            "target_persen": "≥ 90.0%",
            "total_faskes": total_f,
            "total_sep": total_sep_all,
            "total_sesuai": total_sesuai_all,
            "avg_persentase": round((total_sesuai_all / total_sep_all * 100), 2) if total_sep_all else 0.0,
            "total_tercapai": tercapai_cnt,
            "total_belum_tercapai": total_f - tercapai_cnt,
            "persen_kepatuhan": round((tercapai_cnt / total_f * 100), 1) if total_f else 0.0
        },
        "monthly_chart": monthly_chart,
        "table_data": display_rows,
        "filter_options": {
            "kabupaten": ["Semua Kabupaten"] + all_kab,
            "nama_ppk": ["Semua Faskes"] + avail_faskes,
            "bulan": ["Semua Bulan"] + all_bulan,
            "tipe_faskes": ["Semua Tipe Faskes"] + avail_tipe
        },
        "active_filters": {
            "kabupaten": kabupaten or "Semua Kabupaten",
            "nama_ppk": nama_ppk or "Semua Faskes",
            "bulan": active_b or "Semua Bulan",
            "tipe_faskes": tipe_faskes or "Semua Tipe Faskes"
        }
    }

# ------------------------------------------------------------------------------
# 5. TAB 08: REKAM MEDIS ELEKTRONIK (RME)
# ------------------------------------------------------------------------------
def process_rme_kepatuhan(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None
) -> Dict[str, Any]:
    raw = fetch_sheet_csv(RME_SPREADSHEET_ID, "RME_DATA")
    ref = get_ref_lookup()
    sembunyi_tanpa_sep = _kode_sembunyi_rme_tanpa_sep()

    joined = []
    for r in raw:
        k = r.get("kode FKRTL", "").strip()
        if not k:
            continue
        ref_item = ref.get(k, {})
        kab = ref_item.get("kabupaten", "").strip() or kabupaten_dari_kode(k) or "Lainnya"
        nama_rs = ref_item.get("nama_ppk", r.get("nama FKRTL", "")).strip()
        tipe = r.get("TIpe Faskes", ref_item.get("kelas_ppk", "RS")).strip()
        m = normalize_month(r.get("bulan", ""))

        try:
            capaian = float(r.get("Capaian", 0) or 0)
        except Exception:
            capaian = 0.0

        def parse_i(col):
            try:
                return int(float(r.get(col, 0) or 0))
            except Exception:
                return 0

        ritl_gt7 = parse_i("Jlh Sep Ritl > 7 hari")
        ritl_lt7 = parse_i("Jlh Sep Ritl < 7 hari")
        rjtl_gt7 = parse_i("Jlh Sep Rjtl > 7 hari")
        rjtl_lt7 = parse_i("Jlh Sep Rjtl < 7 hari")

        is_met = capaian >= 100.0
        tot_all = ritl_lt7 + ritl_gt7 + rjtl_lt7 + rjtl_gt7
        if tot_all == 0 and k in sembunyi_tanpa_sep:
            continue
        tot_lt7 = ritl_lt7 + rjtl_lt7
        persen_rme = round((tot_lt7 / tot_all * 100), 1) if tot_all > 0 else (100.0 if capaian >= 100 else capaian)
        joined.append({
            "no": len(joined) + 1,
            "kode_ppk": k,
            "nama_ppk": nama_rs,
            "kabupaten": kab,
            "tipe_faskes": tipe,
            "kelas_ppk": ref_item.get("kelas_ppk", "RS"),
            "bulan": m,
            "bulan_indo": MONTH_INDO.get(m, m),
            "ritl_lt7": ritl_lt7,
            "ritl_gt7": ritl_gt7,
            "rjtl_lt7": rjtl_lt7,
            "rjtl_gt7": rjtl_gt7,
            "persentase_rme": persen_rme,
            "capaian": capaian,
            "capaian_nilai": round(capaian * 0.05, 2),
            "is_met": is_met,
            "status": "Tercapai" if is_met else "Belum Tercapai"
        })

    all_kab = sorted(list(set(r["kabupaten"] for r in joined if r["kabupaten"])))
    all_bulan = [m for m in MONTH_ORDER if any(r["bulan"] == m for r in joined)]

    filtered = joined
    if kabupaten and kabupaten != "Semua Kabupaten":
        filtered = [r for r in filtered if r["kabupaten"].lower() == kabupaten.lower()]

    # Bulan aktif (bawaan: bulan terakhir). Opsi hanya dari bulan itu: faskes tanpa data tidak muncul (CEO 2026-11-30).
    active_b = bulan if (bulan and bulan != "Semua Bulan") else (all_bulan[-1] if all_bulan else None)
    opsi = [r for r in filtered if not active_b or r["bulan"] == active_b]
    avail_faskes = sorted(list(set(r["nama_ppk"] for r in opsi if r["nama_ppk"])))
    avail_tipe = sorted(list(set(r["tipe_faskes"] for r in opsi if r["tipe_faskes"])))

    if nama_ppk and nama_ppk != "Semua Faskes":
        filtered = [r for r in filtered if r["nama_ppk"].lower() == nama_ppk.lower()]
    if tipe_faskes and tipe_faskes != "Semua Tipe Faskes":
        filtered = [r for r in filtered if r["tipe_faskes"].lower() == tipe_faskes.lower()]

    display_rows = [r for r in filtered if r["bulan"] == active_b] if active_b else filtered

    total_f = len(display_rows)
    avg_c = round(sum(r["capaian"] for r in display_rows) / total_f, 2) if total_f else 0.0
    tot_ritl_lt7 = sum(r["ritl_lt7"] for r in display_rows)
    tot_ritl_gt7 = sum(r["ritl_gt7"] for r in display_rows)
    tot_rjtl_lt7 = sum(r["rjtl_lt7"] for r in display_rows)
    tot_rjtl_gt7 = sum(r["rjtl_gt7"] for r in display_rows)
    tercapai_cnt = sum(1 for r in display_rows if r["capaian"] >= 100.0)

    # Monthly Trend
    by_month = {}
    for r in filtered:
        m = r["bulan"]
        if m not in by_month:
            by_month[m] = {"sum_c": 0.0, "count": 0, "met": 0}
        by_month[m]["sum_c"] += r["capaian"]
        by_month[m]["count"] += 1
        if r["capaian"] >= 100.0:
            by_month[m]["met"] += 1

    monthly_chart = []
    for m in all_bulan:
        if m in by_month:
            d = by_month[m]
            cnt = d["count"]
            monthly_chart.append({
                "bulan": m,
                "bulan_indo": MONTH_INDO.get(m, m),
                "short_name": MONTH_INDO.get(m, m).split()[0][:3],
                "avg_capaian": round(d["sum_c"] / cnt, 2) if cnt else 0.0,
                "faskes_count": cnt,
                "met_count": d["met"]
            })

    display_rows.sort(key=lambda x: x["capaian"], reverse=True)

    return {
        "status": "success",
        "kpi": {
            "avg_capaian": avg_c,
            "bobot_persen": 5,
            "kontribusi_capaian": round(avg_c * 0.05, 2),
            "target_capaian": 100.0,
            "target_persen": "≥ 95.0%",
            "total_faskes": total_f,
            "total_ritl_lt7": tot_ritl_lt7,
            "total_ritl_gt7": tot_ritl_gt7,
            "total_rjtl_lt7": tot_rjtl_lt7,
            "total_rjtl_gt7": tot_rjtl_gt7,
            "total_tercapai": tercapai_cnt,
            "total_belum_tercapai": total_f - tercapai_cnt,
            "persen_kepatuhan": round((tercapai_cnt / total_f * 100), 1) if total_f else 0.0
        },
        "monthly_chart": monthly_chart,
        "table_data": display_rows,
        "filter_options": {
            "kabupaten": ["Semua Kabupaten"] + all_kab,
            "nama_ppk": ["Semua Faskes"] + avail_faskes,
            "bulan": ["Semua Bulan"] + all_bulan,
            "tipe_faskes": ["Semua Tipe Faskes"] + avail_tipe
        },
        "active_filters": {
            "kabupaten": kabupaten or "Semua Kabupaten",
            "nama_ppk": nama_ppk or "Semua Faskes",
            "bulan": active_b or "Semua Bulan",
            "tipe_faskes": tipe_faskes or "Semua Tipe Faskes"
        }
    }
