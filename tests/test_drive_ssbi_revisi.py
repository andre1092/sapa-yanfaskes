"""Revisi lama berkas detail Surat Kontrol dihapus setelah ditimpa (nomor SEP tidak bertahan 30 hari di riwayat Drive).

Sesi Drive diganti tiruan; ID palsu.
"""
import pytest

from api import drive_ssbi


class Jawab:
    def __init__(self, kode, data=None):
        self.status_code, self._data = kode, data or {}

    def json(self):
        return self._data


class SesiTiruan:
    def __init__(self, revisi, gagal=(), kepala=None):
        self.revisi, self.gagal, self.dihapus = list(revisi), set(gagal), []
        self.kepala = kepala if kepala is not None else (revisi[-1] if revisi else "")

    def get(self, url, params=None, timeout=None):
        if url.endswith("/revisions"):
            assert params["fields"] == "revisions(id)"
            return Jawab(200, {"revisions": [{"id": r} for r in self.revisi]})
        assert params["fields"] == "headRevisionId"
        return Jawab(200, {"headRevisionId": self.kepala} if self.kepala else {})

    def delete(self, url, params=None, timeout=None):
        rid = url.rsplit("/", 1)[1]
        if rid in self.gagal:
            return Jawab(403)
        self.dihapus.append(rid)
        return Jawab(204)


@pytest.fixture
def sesi(monkeypatch):
    monkeypatch.setenv(drive_ssbi.ENV_SURAT_KONTROL_DETAIL, "A" * 30)

    def pasang(*a, **kw):
        s = SesiTiruan(*a, **kw)
        monkeypatch.setattr(drive_ssbi, "_session", lambda jenis: s if jenis == "tulis" else pytest.fail("harus sesi tulis"))
        return s
    return pasang


def test_all_revisions_but_newest_are_deleted(sesi):
    s = sesi(["r1", "r2", "r3"])
    assert drive_ssbi.hapus_revisi_lama(drive_ssbi.ENV_SURAT_KONTROL_DETAIL) == 0
    assert s.dihapus == ["r1", "r2"]


def test_single_revision_needs_no_delete(sesi):
    s = sesi(["r1"])
    assert drive_ssbi.hapus_revisi_lama(drive_ssbi.ENV_SURAT_KONTROL_DETAIL) == 0 and s.dihapus == []


def test_failed_deletes_are_counted_not_raised(sesi):
    s = sesi(["r1", "r2", "r3"], gagal={"r1"})
    assert drive_ssbi.hapus_revisi_lama(drive_ssbi.ENV_SURAT_KONTROL_DETAIL) == 1
    assert s.dihapus == ["r2"]


def test_head_revision_is_kept_even_if_not_listed_last(sesi):
    s = sesi(["r1", "r2", "r3"], kepala="r2")
    assert drive_ssbi.hapus_revisi_lama(drive_ssbi.ENV_SURAT_KONTROL_DETAIL) == 0
    assert s.dihapus == ["r1", "r3"]


def test_unknown_head_revision_deletes_nothing(sesi):
    s = sesi(["r1", "r2"], kepala="")
    with pytest.raises(drive_ssbi.DriveGagal):
        drive_ssbi.hapus_revisi_lama(drive_ssbi.ENV_SURAT_KONTROL_DETAIL)
    assert s.dihapus == []


def test_list_failure_raises(sesi, monkeypatch):
    s = sesi(["r1", "r2"])
    monkeypatch.setattr(s, "get", lambda *a, **kw: Jawab(500))
    with pytest.raises(drive_ssbi.DriveGagal):
        drive_ssbi.hapus_revisi_lama(drive_ssbi.ENV_SURAT_KONTROL_DETAIL)
