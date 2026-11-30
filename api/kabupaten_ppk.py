"""Kabupaten dari awalan kode PPK KC Jember, cadangan bila kode belum ada di referensi faskes (CEO 2026-11-30)."""

KABUPATEN_AWALAN = {"0188": "Lumajang", "1330": "Lumajang", "0189": "Jember", "1329": "Jember",
                    "0191": "Bondowoso", "1332": "Bondowoso"}


def kabupaten_dari_kode(kode) -> str:
    """"" bila awalan bukan KC Jember; pemanggil memakai label kosongnya sendiri."""
    return KABUPATEN_AWALAN.get(str(kode or "").strip()[:4], "")
