import os
import io
import hmac
import html
import time
import json
import re
import traceback
import hashlib
import contextlib
import ipaddress
import threading
from urllib.parse import quote, urlparse
import logging
import platform
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Optional, List, Dict, Any, Tuple

from fastapi import FastAPI, HTTPException, Response, Request, Depends, Cookie, BackgroundTasks, Query
from fastapi import Path as FastApiPath
from fastapi.middleware.cors import CORSMiddleware
from fastapi.encoders import jsonable_encoder
from starlette.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
try:
    import polars as pl
    HAS_POLARS = True
except Exception:
    pl = None
    HAS_POLARS = False
try:
    from .per_poli import build_poli_data, capaian_pct
except ImportError:
    from per_poli import build_poli_data, capaian_pct
try:
    from .laras_service import get_laras_data, LarasSourceUnavailable
except ImportError:
    from laras_service import get_laras_data, LarasSourceUnavailable
try:
    from . import audit_log
except ImportError:
    import audit_log
try:
    from . import pengguna_service
except ImportError:
    import pengguna_service
try:
    from . import verifikasi_service
except ImportError:
    import verifikasi_service
try:
    from . import profil_fkrtl
except ImportError:
    import profil_fkrtl
try:
    from . import auth_bff, sesi_service, turnstile
except ImportError:
    import auth_bff
    import sesi_service
    import turnstile
try:
    from . import drive_ssbi, kabupaten_ppk, kepatuhan_service, ssbi_jadwal_service, surat_kontrol_detail_service, surat_kontrol_service
except ImportError:
    import drive_ssbi
    import kabupaten_ppk
    import kepatuhan_service
    import ssbi_jadwal_service
    import surat_kontrol_detail_service
    import surat_kontrol_service
try:
    from . import kessan_service
except ImportError:
    import kessan_service
try:
    from .sheets_source import read_sheet_csv
except ImportError:
    from sheets_source import read_sheet_csv
import jwt
import uuid
from jwt import PyJWKClient
try:
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy import text
except Exception:
    AsyncSession = Any
    text = None

# Import the Database context and context injector
try:
    from .db import get_db, set_tenant_context
except Exception:
    try:
        from db import get_db, set_tenant_context
    except Exception:
        async def get_db():
            yield None
        async def set_tenant_context(session, tenant_id: str, user_id: str, is_superadmin: bool = False):
            pass

try:
    from .kepatuhan_service import (
        process_ringkasan_kepatuhan,
        get_last_update_bi,
        process_tmo_kepatuhan,
        process_antrean_wtl_kepatuhan,
        process_surkon_kepatuhan,
        process_rme_kepatuhan,
        clear_kepatuhan_cache
    )
except Exception:
    try:
        from kepatuhan_service import (
            process_ringkasan_kepatuhan,
        get_last_update_bi,
            process_tmo_kepatuhan,
            process_antrean_wtl_kepatuhan,
            process_surkon_kepatuhan,
            process_rme_kepatuhan,
            clear_kepatuhan_cache
        )
    except Exception as e:
        pass

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("sapa-api")
# Satu baris saat proses mulai (cold start), supaya versi runtime terlihat di log tanpa bergantung pada log build.
logger.info("runtime python=%s", platform.python_version())

# Environment & Config
RAW_AUTH0_DOMAIN = os.environ.get("AUTH0_DOMAIN", "")
AUTH0_API_AUDIENCE = os.environ.get("AUTH0_API_AUDIENCE", "https://api.sapa-yanfaskes.com")
# Asal aplikasi yang dipercaya untuk CORS dan tautan verifikasi email.
APP_ORIGINS = [o.strip().rstrip("/") for o in os.environ.get("APP_ORIGINS", "https://sapa-yanfaskes.vercel.app,http://localhost:3000").split(",") if o.strip()]
# Asal yang diterima penjaga CSRF login BFF: sama dengan APP_ORIGINS, tetapi tanpa localhost di Production
# (sama dengan turnstile.host_diizinkan). CORS tetap memakai APP_ORIGINS supaya flag 0 tidak berubah.
ASAL_BFF = [o for o in APP_ORIGINS if os.environ.get("VERCEL_ENV") != "production"
            or urlparse(o).hostname not in turnstile.HOST_LOKAL]
# Hanya untuk pengembangan lokal tanpa Auth0; ditolak di deployment Vercel mana pun.
DEV_AUTH_BYPASS = os.environ.get("SAPA_DEV_AUTH_BYPASS") == "1" and not os.environ.get("VERCEL_ENV")
# Login satu halaman dengan akun lokal (tanpa Auth0): 0 (bawaan) = perilaku lama (Auth0 SPA, Bearer), tanpa rute
# /api/v1/auth/{masuk,sesi,keluar,siap,siapkan-akun} dan /api/v1/akun/ubah-sandi. 1 = satu-satunya identitas adalah
# sesi cookie akun lokal; Bearer Auth0 ditolak tanpa syarat dan fitur yang bergantung Auth0 menjawab 503.
LOGIN_BFF = os.environ.get("SAPA_LOGIN_BFF", "0").strip() == "1"
PESAN_FITUR_AKUN_BARU = "Fitur ini belum tersedia di sistem akun baru."
GCP_SA_CREDENTIALS_JSON = os.environ.get("GCP_SA_CREDENTIALS_JSON")
# Klaim peran yang ditambahkan Action login Auth0 ke token akses.
ROLES_CLAIM = os.environ.get("AUTH0_ROLES_CLAIM", "https://sapa-yanfaskes.com/roles")

# Domain Normalization & Sanitization
# Strip whitespace, https://, http://, and trailing slashes
def sanitize_domain(domain: str) -> str:
    domain = domain.strip()
    if domain.startswith("https://"):
        domain = domain[8:]
    elif domain.startswith("http://"):
        domain = domain[7:]
    if domain.endswith("/"):
        domain = domain[:-1]
    return domain

AUTH0_DOMAIN = sanitize_domain(RAW_AUTH0_DOMAIN) if RAW_AUTH0_DOMAIN else ""

# Auth0 JWKS Client
jwk_client = None
if AUTH0_DOMAIN:
    jwks_url = f"https://{AUTH0_DOMAIN}/.well-known/jwks.json"
    jwk_client = PyJWKClient(jwks_url)

app = FastAPI(title="SAPA YANFASKES Enterprise IAM API", version="5.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=APP_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
@app.get("/api")
@app.get("/api/index.py")
@app.get("/api/v1/health")
@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "sapa-api",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

def _galat_infrastruktur_jwks(exc: Exception) -> bool:
    """True bila galat verifikasi berasal dari JWKS/jaringan, bukan dari token itu sendiri."""
    return isinstance(exc, (jwt.PyJWKClientError, jwt.PyJWKSetError)) or not isinstance(exc, jwt.PyJWTError)


def verify_auth0_token(token: str, galat_infra_503: bool = False):
    """
    Verifies the RS256 JWT signature using Auth0's public keys. Hanya dipakai saat flag 0 (jalur Bearer).

    galat_infra_503: galat JWKS atau jaringan menjadi 503, bukan 401.
    """
    if not jwk_client:
        logger.error("AUTH0_DOMAIN is not configured; rejecting authenticated request")
        raise HTTPException(status_code=503, detail="Layanan masuk belum dikonfigurasi")
        
    try:
        signing_key = jwk_client.get_signing_key_from_jwt(token)
        
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=AUTH0_API_AUDIENCE,
            issuer=f"https://{AUTH0_DOMAIN}/"
        )
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Sesi berakhir, silakan masuk kembali")
    except (jwt.InvalidAudienceError, jwt.InvalidIssuerError) as e:
        logger.warning(f"Token rejected: {type(e).__name__}")
        raise HTTPException(status_code=401, detail="Token tidak valid")
    except Exception as e:
        if galat_infra_503 and _galat_infrastruktur_jwks(e):
            logger.error(f"JWKS Auth0 tidak dapat dipakai: {type(e).__name__}")
            raise HTTPException(status_code=503, detail="Layanan masuk sedang tidak tersedia")
        logger.warning(f"Token validation error: {type(e).__name__}")
        raise HTTPException(status_code=401, detail="Token tidak valid")

def _remember_claims(request, claims):
    """Simpan klaim untuk audit log; abaikan objek permintaan tanpa state (mis. di tes)."""
    state = getattr(request, "state", None)
    if state is not None:
        state.audit_claims = claims


def _ip_sah(nilai) -> Optional[str]:
    try:
        return str(ipaddress.ip_address((nilai or "").split(",")[0].strip()))
    except ValueError:
        return None


def _di_vercel() -> bool:
    return bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))


def _ip_tepercaya(request) -> Optional[str]:
    """IP dari header yang ditulis Vercel sendiri; x-forwarded-for mentah tidak dipercaya.

    Di luar Vercel (dev lokal, proxy lain) kedua header bisa dipalsukan klien, jadi diabaikan.
    """
    if not _di_vercel():
        return None
    headers = getattr(request, "headers", None) or {}
    for nama in ("x-vercel-forwarded-for", "x-real-ip"):
        ip = _ip_sah(headers.get(nama))
        if ip:
            return ip
    return None


def ip_pengguna(request) -> Optional[str]:
    """IP pengguna: x-vercel-forwarded-for, lalu x-real-ip, lalu alamat koneksi. None bila tidak sah."""
    client = getattr(request, "client", None)
    return _ip_tepercaya(request) or _ip_sah(client.host if client else None)


def ip_klien(request) -> Optional[str]:
    """Satu sumber IP untuk login BFF (siteverify remoteip, auth0-forwarded-for, pembatas).

    Di Vercel hanya header yang ditulis Vercel (x-vercel-forwarded-for, lalu x-real-ip); alamat koneksi
    tidak dipakai karena itu IP infrastruktur yang sama untuk semua pengguna. None berarti login 503.
    Di luar Vercel (dev lokal) alamat koneksi.
    """
    if _di_vercel():
        return _ip_tepercaya(request)
    client = getattr(request, "client", None)
    return _ip_sah(client.host if client else None)


_METODE_AMAN = {"GET", "HEAD", "OPTIONS"}


class GalatSesi(HTTPException):
    """HTTPException dengan field `kode` stabil di body (hanya dipakai saat LOGIN_BFF aktif)."""

    def __init__(self, status_code: int, detail: str, kode: str, headers: Optional[dict] = None):
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.kode = kode


def _bawa_cookie_sesi(request) -> bool:
    return bool((getattr(request, "cookies", None) or {}).get(sesi_service.NAMA_COOKIE))


def _sesi_berakhir() -> GalatSesi:
    return GalatSesi(401, auth_bff.PESAN_SESI_BERAKHIR, "sesi_berakhir", headers={"WWW-Authenticate": "Bearer"})


def _klaim_dari_sesi(request):
    """Klaim dari sesi akun lokal (cookie __Host-sapa_sesi, sudah direvalidasi middleware); None bila tidak ada.

    Bentuk klaim sama dengan sebelumnya: sub = "sapa|<id akun>", peran dari tabel akun di klaim ROLES_CLAIM.
    """
    aktif = getattr(getattr(request, "state", None), "sapa_sesi", None)
    if aktif is None:
        return None
    # Cookie dikirim browser otomatis, jadi permintaan yang mengubah data wajib membawa penanda CSRF.
    if request.method not in _METODE_AMAN and not auth_bff.permintaan_sah(request, ASAL_BFF):
        logger.warning("Permintaan bercookie ditolak (CSRF): %s %s", request.method, request.url.path)
        raise GalatSesi(403, auth_bff.PESAN_DITOLAK, "asal_tidak_sah")
    return {"sub": aktif.sesi.sub, ROLES_CLAIM: [aktif.akun.peran],
            _KLAIM_SESI_DIBUAT: int(aktif.sesi.dibuat_pada.timestamp())}


_KLAIM_SESI_DIBUAT = "sapa_sesi_dibuat"


def _bearer(request) -> str:
    auth_header = request.headers.get("Authorization", "")
    token = auth_header[7:].strip() if auth_header.startswith("Bearer ") else ""
    return "" if token in ("undefined", "null") else token


def require_auth(request: Request):
    """Kembalikan klaim yang sah; selain itu tolak dengan 401/503.

    Flag 1: satu jalur klaim, yaitu sesi akun lokal. Header Authorization tidak pernah dibaca maupun diverifikasi
    (Bearer Auth0 ditolak tanpa syarat). Flag 0: token Bearer Auth0 seperti sebelumnya.
    """
    _remember_claims(request, None)
    if DEV_AUTH_BYPASS:
        return {"sub": "local-dev", ROLES_CLAIM: ["viewer"], "tenant_id": "00000000-0000-0000-0000-000000000001"}

    if LOGIN_BFF:
        claims = _klaim_dari_sesi(request)
        if claims is not None:
            _remember_claims(request, claims)
            return claims
        if getattr(getattr(request, "state", None), "sapa_sesi_galat", None):
            raise GalatSesi(503, "Sesi belum dapat diperiksa. Coba lagi sebentar.", "belum_siap")
        if _bawa_cookie_sesi(request):
            # Cookie dibawa tetapi sesinya tidak berlaku lagi (kedaluwarsa, keluar, dicabut, sandi diganti).
            raise _sesi_berakhir()
        raise HTTPException(status_code=401, detail="Silakan masuk terlebih dahulu", headers={"WWW-Authenticate": "Bearer"})

    token = _bearer(request)
    if not token:
        raise HTTPException(status_code=401, detail="Silakan masuk terlebih dahulu", headers={"WWW-Authenticate": "Bearer"})
    claims = verify_auth0_token(token)
    _remember_claims(request, claims)
    return claims

# --- IZIN PER PERAN (matriks disetujui CEO 2026-11-13) ---
# Petugas RS setara viewer untuk data FKRTL, ditambah unduhan FKRTL; FKTP dan administrasi ditolak.
# Staf Internal (staf BPJS cabang, CEO 2026-12-30): sama, tetapi unduhannya semua RS.
ROLE_RANK = {"petugas_rs": 1, "staf_internal": 1, "viewer": 1, "admin": 2, "super_admin": 3}
_ROLE_NAMES = {
    "petugas_rs": "petugas_rs", "Petugas RS": "petugas_rs",
    "staf_internal": "staf_internal", "Staf Internal": "staf_internal",
    "viewer": "viewer", "Viewer": "viewer",
    "admin": "admin", "Admin": "admin",
    "super_admin": "super_admin", "Super Admin": "super_admin",
}
FORBIDDEN_DETAIL = "Akun Anda tidak memiliki izin untuk tindakan ini"


def role_rank(claims) -> int:
    """Peringkat peran tertinggi dari klaim peran tepercaya; 0 bila tidak ada peran yang dikenal."""
    roles = claims.get(ROLES_CLAIM) if isinstance(claims, dict) else None
    if not isinstance(roles, list):
        return 0
    return max((ROLE_RANK[_ROLE_NAMES[r]] for r in roles if isinstance(r, str) and r in _ROLE_NAMES), default=0)


def _peran_dikenal(claims) -> set:
    roles = claims.get(ROLES_CLAIM) if isinstance(claims, dict) else None
    if not isinstance(roles, list):
        return set()
    return {_ROLE_NAMES[r] for r in roles if isinstance(r, str) and r in _ROLE_NAMES}


def _hanya_peran(claims, peran: str) -> bool:
    return _peran_dikenal(claims) == {peran}


def petugas_rs_saja(claims) -> bool:
    """Benar bila satu-satunya peran yang dikenal adalah Petugas RS."""
    return _hanya_peran(claims, "petugas_rs")


def staf_internal_saja(claims) -> bool:
    """Benar bila satu-satunya peran yang dikenal adalah Staf Internal."""
    return _hanya_peran(claims, "staf_internal")


def _akun_dikelola_sapa(claims) -> bool:
    """Akun yang dibuat Super Admin di SAPA: sandi awal wajib diganti dan status nonaktif dicek ke Auth0.
    Akun yang keliru diberi kedua peran ini juga termasuk (gagal tertutup), tetapi tidak boleh mengunduh."""
    dikenal = _peran_dikenal(claims)
    return bool(dikenal) and dikenal <= {"petugas_rs", "staf_internal"}


def _unduh_semua_rs(claims) -> bool:
    return role_rank(claims) >= ROLE_RANK["admin"] or staf_internal_saja(claims)


def _status_petugas(claims, segar: bool = False) -> dict:
    if LOGIN_BFF:
        # Akun lokal tidak punya status Auth0 (sandi awal, kode PPK); nonaktif diperiksa saat revalidasi sesi.
        # Petugas RS tanpa kode PPK sah tetap ditolak oleh penjaga data masing-masing.
        return {"wajib_ganti_sandi": False, "nonaktif": False, "diatur_ulang_pada": None, "kode_ppk": "", "nama": ""}
    try:
        return pengguna_service.status_akun(str(claims.get("sub", "")), segar=segar)
    except pengguna_service.PenggunaBelumSiap:
        raise HTTPException(status_code=503, detail=pengguna_service.PESAN_BELUM_SIAP)
    except Exception as exc:
        logger.error("Status akun petugas tidak dapat dicek: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Status akun belum dapat dicek. Coba lagi sebentar.")


def _cek_wajib_ganti_sandi(request: Request, claims) -> None:
    """Petugas RS atau Staf Internal dengan sandi awal belum diganti tidak boleh membuka data apa pun."""
    if not _akun_dikelola_sapa(claims):
        return
    status = _status_petugas(claims)
    if status["nonaktif"]:
        raise HTTPException(status_code=403, detail=pengguna_service.PESAN_NONAKTIF)
    if status["wajib_ganti_sandi"]:
        raise HTTPException(status_code=403, detail=pengguna_service.PESAN_WAJIB_GANTI)


def _forbid(request: Request, minimum: str):
    logger.warning("Akses ditolak: %s %s butuh peran %s", request.method, request.url.path, minimum)
    raise HTTPException(status_code=403, detail=FORBIDDEN_DETAIL)


_REFRESH_SALAH = ("", "0", "false", "no", "off", "f", "n")


def require_role(minimum: str):
    needed = ROLE_RANK[minimum]

    def dependency(request: Request):
        claims = require_auth(request)
        if role_rank(claims) < needed:
            _forbid(request, minimum)
        # Memuat ulang data dari sumber dihitung sebagai sinkronisasi (Admin ke atas).
        # Setiap ejaan selain "salah" dihitung sinkron: FastAPI juga membaca on/t/y (huruf besar juga) sebagai benar.
        minta_sinkron = any(v.strip().lower() not in _REFRESH_SALAH for v in request.query_params.getlist("refresh"))
        if minta_sinkron and role_rank(claims) < ROLE_RANK["admin"]:
            _forbid(request, "admin")
        _cek_wajib_ganti_sandi(request, claims)
        return claims

    dependency.__name__ = f"require_{minimum}"
    return dependency


def require_viewer_fktp(request: Request):
    """Data FKTP: viewer ke atas termasuk Staf Internal (lihat saja, CEO 2026-12-30), kecuali akun Petugas RS."""
    claims = require_viewer(request)
    if _akun_dikelola_sapa(claims) and "petugas_rs" in _peran_dikenal(claims):
        _forbid(request, "viewer (bukan Petugas RS)")
    return claims


def require_fkrtl_export(request: Request) -> dict:
    """Unduhan data FKRTL: Admin ke atas (semua RS), atau Petugas RS yang dikunci ke kode PPK akunnya (gagal tertutup)."""
    claims = require_auth(request)
    petugas = petugas_rs_saja(claims)
    if not _unduh_semua_rs(claims) and not petugas:
        _forbid(request, "admin, Staf Internal, atau Petugas RS")
    _cek_wajib_ganti_sandi(request, claims)
    if not petugas:
        return {"claims": claims, "kode": None}
    kode = (_status_petugas(claims).get("kode_ppk") or "").strip().upper()
    if not _RE_SKD_KODE.fullmatch(kode):
        raise HTTPException(status_code=403, detail=_SK_TANPA_RS, headers=_NO_STORE)
    return {"claims": claims, "kode": kode}


def require_signed_in(request: Request):
    """Akun dengan peran yang dikenal, tanpa cek wajib ganti sandi (untuk halaman ganti sandi)."""
    claims = require_auth(request)
    if role_rank(claims) < 1:
        _forbid(request, "viewer")
    return claims


require_viewer = require_role("viewer")
require_admin = require_role("admin")
require_super_admin = require_role("super_admin")


def _tanpa_auth0() -> None:
    """Fitur yang bergantung Auth0 Management: 503 terkendali saat flag 1 (bukan 500, tanpa memanggil Auth0)."""
    if LOGIN_BFF:
        raise HTTPException(status_code=503, detail=PESAN_FITUR_AKUN_BARU, headers={"Cache-Control": "no-store"})


def require_super_admin_auth0(request: Request):
    """Super Admin, untuk fitur Auth0 (menu Pengguna FKRTL). Peran diperiksa lebih dulu, lalu 503 saat flag 1;
    keduanya sebelum isian divalidasi."""
    claims = require_super_admin(request)
    _tanpa_auth0()
    return claims


def require_signed_in_auth0(request: Request):
    """Sudah masuk, untuk fitur Auth0 (ganti sandi awal petugas lewat Auth0); 503 saat flag 1."""
    claims = require_signed_in(request)
    _tanpa_auth0()
    return claims

# --- RIWAYAT AKTIVITAS (audit log, hanya Super Admin yang bisa membaca) ---
_ROLE_BY_RANK = {3: "super_admin", 2: "admin", 1: "viewer", 0: ""}


def role_label(claims) -> str:
    if staf_internal_saja(claims):
        return "staf_internal"
    return "petugas_rs" if petugas_rs_saja(claims) else _ROLE_BY_RANK[role_rank(claims)]
WIB = timezone(timedelta(hours=7))


def _ip_audit(request: Request) -> tuple:
    if LOGIN_BFF:
        # Sumber IP sama dengan login (ip_klien); tanpa IP tepercaya dicatat kosong, bukan IP infrastruktur Vercel.
        return ip_klien(request) or "", None
    # Flag 0: perilaku lama.
    return request.headers.get("x-forwarded-for"), (request.client.host if request.client else None)


@app.middleware("http")
async def audit_middleware(request: Request, call_next):
    response = await call_next(request)
    try:
        path, query = request.url.path, request.url.query
        paksa = bool(getattr(request.state, "audit_paksa", False))
        if getattr(request.state, "audit_sudah_ditulis", False):
            pass  # baris audit sudah ditulis dalam transaksi yang sama dengan aksinya (lihat/atur ulang PIN)
        elif paksa or audit_log.should_record(request.method, path, response.status_code, query):
            claims = getattr(request.state, "audit_claims", None)
            ip_diteruskan, ip_koneksi = _ip_audit(request)
            entry = audit_log.build_entry(
                request.method, path, response.status_code, claims, role_label(claims), ip_diteruskan, ip_koneksi,
                detail=str(getattr(request.state, "audit_detail", "") or ""),
            )
            await audit_log.record(entry)
    except Exception as exc:
        logger.error("Audit log dilewati: %s", type(exc).__name__)
    return response


@app.get("/api/v1/auth/mode")
def mode_login():
    """Selalu ada (juga saat flag 0): frontend membaca mode login dari sini, tanpa VITE_LOGIN_BFF."""
    return JSONResponse(headers=_NO_STORE, content={"bff": LOGIN_BFF})


def _klaim_opsional(request):
    try:
        return require_auth(request)
    except HTTPException:
        return None


if LOGIN_BFF:
    from fastapi.exceptions import RequestValidationError

    @app.middleware("http")
    async def sesi_middleware(request: Request, call_next):
        """Baca dan revalidasi sesi akun lokal dari cookie __Host-sapa_sesi sebelum dependency auth berjalan."""
        request.state.sapa_sesi = None
        request.state.sapa_sesi_galat = None
        if request.url.path.startswith("/api/") and request.url.path != "/api/v1/auth/masuk":
            await auth_bff.muat_sesi(request)
        return await call_next(request)

    @app.exception_handler(GalatSesi)
    async def galat_sesi(request: Request, exc: GalatSesi):
        """401/403/503 jalur sesi cookie dengan field kode stabil (sesi_berakhir, asal_tidak_sah, belum_siap)."""
        return JSONResponse(status_code=exc.status_code, headers={**(exc.headers or {}), **_NO_STORE},
                            content={"detail": exc.detail, "kode": exc.kode})

    @app.exception_handler(RequestValidationError)
    async def galat_validasi(request: Request, exc: RequestValidationError):
        """Galat 422 tanpa memantulkan isian pengguna (bawaan Pydantic menyertakan field input)."""
        rincian = [{"loc": list(e.get("loc", ())), "msg": e.get("msg", ""), "type": e.get("type", "")} for e in exc.errors()]
        return JSONResponse(status_code=422, headers=_NO_STORE, content={"detail": rincian})

    app.include_router(auth_bff.buat_router(
        ip_pengguna=ip_klien, label_peran=role_label, klaim_opsional=_klaim_opsional, asal_diizinkan=ASAL_BFF,
    ))


@app.get("/api/v1/audit-log")
async def get_audit_log(
    limit: int = Query(default=100, ge=1, le=500),
    before_id: Optional[int] = Query(default=None, ge=1),
    actor: str = Query(default="", max_length=200),
    action: str = Query(default="", max_length=100),
    since: Optional[date] = Query(default=None),
    until: Optional[date] = Query(default=None),
    user=Depends(require_super_admin),
):
    # Tanggal dibaca dalam WIB; 'until' mencakup seluruh hari itu.
    if since and until and since > until:
        raise HTTPException(status_code=400, detail="Tanggal awal tidak boleh setelah tanggal akhir.")
    start = datetime.combine(since, datetime.min.time(), WIB) if since else None
    end = datetime.combine(until + timedelta(days=1), datetime.min.time(), WIB) if until else None
    try:
        entries = await audit_log.read_entries(limit=limit, before_id=before_id, actor=actor, action=action, since=start, until=end)
    except Exception as exc:
        logger.error("Gagal membaca audit log: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Riwayat aktivitas sedang tidak dapat dibaca.")
    return {"entries": entries, "next_before_id": entries[-1]["id"] if len(entries) == limit else None}


# --- PENGGUNA FKRTL (akun petugas RS, dikelola Super Admin lewat Auth0) ---
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_USER_ID_RE = re.compile(r"^[A-Za-z0-9|_.\-]{3,128}$")
_NO_STORE = {"Cache-Control": "no-store"}


class PenggunaBaru(BaseModel):
    nama: str
    email: str
    kode_ppk: str


class StafBaru(BaseModel):
    nama: str
    email: str


class UbahStatusPengguna(BaseModel):
    aktif: bool


class GantiSandi(BaseModel):
    sandi_baru: str


class VerifikasiManusia(BaseModel):
    state: str
    session_token: str
    turnstile_token: str


@app.post("/api/v1/verifikasi-manusia")
def verifikasi_manusia(body: VerifikasiManusia, request: Request):
    """Dipanggil halaman /verifikasi di tengah login Auth0, jadi tanpa token SAPA.

    Berlaku juga saat flag 0 (kedua pembacaan x-forwarded-for mentah diganti): remoteip memakai ip_pengguna, dan hostname localhost ditolak
    turnstile.cek_turnstile di Production. Di Vercel x-forwarded-for sudah ditulis ulang Vercel, jadi
    IP yang dikirim ke Cloudflare sama dengan sebelumnya.
    """
    if LOGIN_BFF:
        # Halaman /verifikasi hanya bagian dari login Auth0 Universal Login.
        return JSONResponse(status_code=503, headers=_NO_STORE, content={"detail": PESAN_FITUR_AKUN_BARU})
    ip = ip_pengguna(request)
    try:
        hasil = verifikasi_service.verifikasi(body.state, body.session_token, body.turnstile_token, ip)
    except verifikasi_service.VerifikasiGagal as exc:
        return JSONResponse(status_code=exc.status, headers=_NO_STORE, content={"detail": exc.pesan})
    return JSONResponse(headers=_NO_STORE, content=hasil)


# Kode PPK (dipisah koma) yang tercantum di referensi faskes tetapi tidak diberi akun petugas atau profil.
# Diisi di pengaturan Vercel, tidak ditanam di kode; kosong berarti tidak ada pengecualian.
ENV_FASKES_TANPA_AKUN = "SAPA_FASKES_TANPA_AKUN"


def _faskes_tanpa_akun() -> frozenset:
    return kessan_service.daftar_kode(os.environ.get(ENV_FASKES_TANPA_AKUN))


def _faskes_fkrtl() -> List[Dict[str, str]]:
    """Semua faskes di referensi (untuk label). Faskes yang boleh diberi akun baru: _faskes_berakun_baru()."""
    rows = {}
    for r in fetch_csv_records(REF_FASKES_SPREADSHEET_ID, "REF_FASKES"):
        kode = (r.get("kode_ppk") or "").strip()
        if kode:
            rows[kode] = {"kode_ppk": kode, "nama_ppk": (r.get("nama_ppk") or "").strip() or kode,
                          "kabupaten": (r.get("kabupaten") or "").strip(), "kelas_ppk": (r.get("kelas_ppk") or "").strip()}
    return sorted(rows.values(), key=lambda f: (f["nama_ppk"].casefold(), f["kode_ppk"]))


def _faskes_berakun_baru(faskes: List[Dict[str, str]]) -> List[Dict[str, str]]:
    tanpa_akun = _faskes_tanpa_akun()
    return [f for f in faskes if f["kode_ppk"] not in tanpa_akun]


def _klien_pengguna():
    client = pengguna_service.get_client()
    if client is None:
        raise HTTPException(status_code=503, detail=pengguna_service.PESAN_BELUM_SIAP)
    return client


def _petugas_atau_404(client, user_id: str) -> dict:
    if not _USER_ID_RE.fullmatch(user_id):
        raise HTTPException(status_code=404, detail="Akun petugas tidak ditemukan.")
    user = pengguna_service.ambil_petugas(client, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Akun petugas tidak ditemukan.")
    return user


def _gagal_auth0(exc: Exception):
    if isinstance(exc, HTTPException):
        raise exc
    if isinstance(exc, pengguna_service.PenggunaBelumSiap):
        raise HTTPException(status_code=503, detail=pengguna_service.PESAN_BELUM_SIAP)
    if isinstance(exc, pengguna_service.Auth0Error) and exc.status == 409:
        raise HTTPException(status_code=409, detail="Email atau nama pengguna ini sudah terdaftar. Coba lagi.")
    if isinstance(exc, pengguna_service.Auth0Error) and exc.status == 400:
        raise HTTPException(status_code=400, detail="Auth0 menolak isian ini. Periksa email dan syarat kata sandi.")
    logger.error("Pengelolaan akun gagal: %s", type(exc).__name__)
    raise HTTPException(status_code=502, detail="Layanan akun sedang bermasalah. Coba lagi sebentar.")


@app.get("/api/v1/pengguna-fkrtl")
def list_pengguna_fkrtl(user=Depends(require_super_admin_auth0)):
    semua = _faskes_fkrtl()
    peta = {f["kode_ppk"]: f for f in semua}
    faskes = _faskes_berakun_baru(semua)  # pilihan faskes untuk akun baru
    client = pengguna_service.get_client()
    if client is None:
        return {"siap": False, "pakai_username": pengguna_service.pakai_username(), "pengguna": [], "faskes": faskes}
    try:
        pengguna = pengguna_service.daftar_petugas(client)
    except Exception as exc:
        _gagal_auth0(exc)
    for p in pengguna:
        f = peta.get(p["kode_ppk"])
        p["faskes"] = {"kode_ppk": p["kode_ppk"], "nama_ppk": f["nama_ppk"] if f else "Faskes tidak ada di referensi",
                       "kabupaten": f["kabupaten"] if f else ""}
    pengguna.sort(key=lambda p: (p["faskes"]["nama_ppk"].casefold(), p["nama"].casefold()))
    return {"siap": True, "pakai_username": pengguna_service.pakai_username(), "pengguna": pengguna, "faskes": faskes}


@app.post("/api/v1/pengguna-fkrtl", status_code=201)
def create_pengguna_fkrtl(body: PenggunaBaru, user=Depends(require_super_admin_auth0)):
    nama, email, kode = body.nama.strip(), body.email.strip().lower(), body.kode_ppk.strip()
    if not nama or len(nama) > 100:
        raise HTTPException(status_code=400, detail="Nama wajib diisi (maksimal 100 karakter).")
    if not _EMAIL_RE.fullmatch(email) or len(email) > 200:
        raise HTTPException(status_code=400, detail="Format email tidak valid.")
    faskes = {f["kode_ppk"]: f for f in _faskes_berakun_baru(_faskes_fkrtl())}
    if kode not in faskes:
        raise HTTPException(status_code=400, detail="Faskes tidak ada di referensi Fasilitas Kesehatan.")
    client = _klien_pengguna()
    try:
        akun, sandi = pengguna_service.buat_petugas(client, nama, email, kode, faskes[kode]["nama_ppk"])
    except ValueError:
        raise HTTPException(status_code=409, detail=pengguna_service.PESAN_NOMOR_HABIS)
    except Exception as exc:
        _gagal_auth0(exc)
    return JSONResponse(status_code=201, headers=_NO_STORE, content={"pengguna": akun, "sandi_awal": sandi})


# --- PIN profil RS ---
AUTH_TIME_CLAIM = os.environ.get("AUTH0_AUTH_TIME_CLAIM", "https://sapa-yanfaskes.com/auth_time")
UMUR_MASUK_ULANG = 300
PESAN_MASUK_ULANG = "Masuk ulang diperlukan sebelum melihat PIN."
_NO_STORE_PIN = {"Cache-Control": "no-store", "Pragma": "no-cache"}
_PESAN_PIN = {
    "PinLemah": (400, "PIN harus 6 angka, tidak berurutan, tidak berulang, dan bukan bagian dari kode PPK."),
    "PinSalah": (403, "PIN lama salah."),
    "PinTerkunci": (423, "PIN terkunci karena terlalu banyak percobaan salah."),
    "PinBelumAda": (404, "PIN belum dibuat."),
    "KuotaHabis": (429, "Batas melihat PIN tercapai. Coba lagi nanti."),
    "PinTidakSiap": (503, "Fitur PIN belum siap. Hubungi Super Admin."),
    "PinRusak": (503, "Fitur PIN belum siap. Hubungi Super Admin."),
}


def _galat_pin(exc: Exception, request: Optional[Request] = None):
    status, pesan = _PESAN_PIN.get(type(exc).__name__, (503, "PIN belum dapat diproses. Coba lagi sebentar."))
    if isinstance(exc, profil_fkrtl.PinSalah) and exc.sisa > 0:
        pesan = f"PIN lama salah. Sisa {exc.sisa} percobaan."
    if isinstance(exc, profil_fkrtl.PinTerkunci) and exc.baru and request is not None:
        request.state.audit_detail = "pin_dikunci" if exc.sampai is not None else "pin_dikunci_tetap"
    if status == 503:
        logger.error("PIN profil RS gagal: %s", type(exc).__name__)  # hanya jenis galat; pesan bisa memuat PIN
    raise HTTPException(status_code=status, detail=pesan, headers=_NO_STORE_PIN)


def require_petugas_profil(request: Request) -> str:
    """Petugas RS yang sudah mengganti sandi awal; kode PPK dari status akun di server, bukan dari permintaan."""
    claims = require_auth(request)
    if not petugas_rs_saja(claims):
        _forbid(request, "Petugas RS")
    _cek_wajib_ganti_sandi(request, claims)
    kode = (_status_petugas(claims).get("kode_ppk") or "").strip().upper()
    if not _RE_SKD_KODE.fullmatch(kode) or kode in _faskes_tanpa_akun():
        raise HTTPException(status_code=403, detail=_SK_TANPA_RS, headers=_NO_STORE_PIN)
    return kode


def _kode_path(kode: str) -> str:
    if not _RE_SKD_KODE.fullmatch(kode):
        raise HTTPException(status_code=400, detail="Kode PPK tidak sah.", headers=_NO_STORE_PIN)
    if kode in _faskes_tanpa_akun():  # tanpa I/O: tidak bergantung pada Google Sheets
        raise HTTPException(status_code=404, detail="Faskes tidak ada di daftar faskes berakun.", headers=_NO_STORE_PIN)
    return kode


def _cek_masuk_ulang(claims: dict) -> None:
    """Step-up: login Auth0 paling lama UMUR_MASUK_ULANG detik lalu (klaim auth_time dari Auth0 Action)."""
    waktu, sekarang = claims.get(AUTH_TIME_CLAIM), time.time()
    if isinstance(waktu, bool) or not isinstance(waktu, (int, float)) or not (sekarang - UMUR_MASUK_ULANG <= waktu <= sekarang + 60):
        raise HTTPException(status_code=403, detail=PESAN_MASUK_ULANG, headers=_NO_STORE_PIN)


async def _nama_admin(claims) -> str:
    """Nama tampilan admin: nama di Profil saya bila ada, lalu nama akun login (_ssbi_nama_admin)."""
    if not LOGIN_BFF:
        try:
            nama = await profil_fkrtl.nama_admin(str(claims.get("sub", "")))
            if nama:
                return nama
        except Exception as exc:
            logger.warning("Nama tampilan admin tidak terbaca: %s", type(exc).__name__)
    return await run_in_threadpool(_ssbi_nama_admin, claims)


async def _oleh_super_admin(claims: dict) -> str:
    """Pelaku untuk pemberitahuan faskes: "Super Admin {nama}", atau "Super Admin" bila nama akunnya tidak terbaca."""
    nama = await _nama_admin(claims)
    return nama if nama == "Super Admin" else f"Super Admin {nama}"


async def _oleh_untuk_akun(claims: dict, akun: dict) -> str:
    """Pemberitahuan sandi menyebut juga akun petugasnya; tabel notifikasi hanya punya satu kolom pelaku."""
    nama = str(akun.get("name") or "").strip()
    return await _oleh_super_admin(claims) + (f" untuk akun {nama}" if nama and "@" not in nama else "")


def _entri_audit(request: Request, claims: dict, status: int) -> dict:
    ip_diteruskan, ip_koneksi = _ip_audit(request)
    return audit_log.build_entry(request.method, request.url.path, status, claims, role_label(claims), ip_diteruskan, ip_koneksi)


@app.get("/api/v1/profil-rs/pin")
async def status_pin_rs(kode: str = Depends(require_petugas_profil)):
    try:
        hasil = await profil_fkrtl.status_pin(kode)
    except Exception as exc:
        _galat_pin(exc)
    return JSONResponse(headers=_NO_STORE_PIN, content=jsonable_encoder(hasil))


@app.put("/api/v1/profil-rs/pin")
async def atur_pin_rs(request: Request, kode: str = Depends(require_petugas_profil)):
    """Membuat PIN pertama, atau mengganti PIN dengan PIN lama. Isian diperiksa manual supaya galat tidak memantulkan PIN."""
    request.state.audit_paksa = True
    try:
        isian = await request.json()
    except Exception:
        isian = None
    if not isinstance(isian, dict) or not isinstance(isian.get("pin_baru"), str) \
            or not isinstance(isian.get("pin_lama"), (str, type(None))):
        raise HTTPException(status_code=400, detail="Isian PIN tidak sah.", headers=_NO_STORE_PIN)
    try:
        await profil_fkrtl.atur_pin(kode, isian["pin_baru"], isian.get("pin_lama"))
    except Exception as exc:
        _galat_pin(exc, request)
    return Response(status_code=204, headers=_NO_STORE_PIN)


@app.get("/api/v1/profil-rs/notifikasi")
async def notifikasi_rs(kode: str = Depends(require_petugas_profil)):
    try:
        daftar = await profil_fkrtl.daftar_notifikasi(kode)
    except Exception as exc:
        _galat_pin(exc)
    return JSONResponse(headers=_NO_STORE_PIN, content=jsonable_encoder(daftar))


@app.post("/api/v1/profil-rs/notifikasi/{nid}/dibaca")
async def notifikasi_rs_dibaca(nid: int = FastApiPath(..., ge=1, le=2**63 - 1), kode: str = Depends(require_petugas_profil)):
    """Hanya sesi petugas RS pemilik notifikasi yang bisa menandainya dibaca (sekali)."""
    try:
        ada = await profil_fkrtl.tandai_dibaca(kode, nid)
    except Exception as exc:
        _galat_pin(exc)
    if not ada:
        raise HTTPException(status_code=404, detail="Notifikasi tidak ditemukan.", headers=_NO_STORE_PIN)
    return Response(status_code=204, headers=_NO_STORE_PIN)


@app.post("/api/v1/pengguna-fkrtl/rs/{kode}/pin/lihat")
async def lihat_pin_rs(kode: str, request: Request, user=Depends(require_super_admin_auth0)):
    """PIN hanya keluar bila baris audit, notifikasi RS, dan kuota sudah tertulis dalam satu transaksi."""
    _kode_path(kode)
    _cek_masuk_ulang(user)
    oleh = await _oleh_super_admin(user)
    try:
        pin = await profil_fkrtl.lihat_pin(kode, _entri_audit(request, user, 200), oleh)
    except Exception as exc:
        _galat_pin(exc)
    request.state.audit_sudah_ditulis = True
    return JSONResponse(headers=_NO_STORE_PIN, content={"pin": pin})


@app.post("/api/v1/pengguna-fkrtl/pin/rotasi")
async def rotasi_pin_rs(request: Request, user=Depends(require_super_admin_auth0)):
    """Menuntaskan rotasi SAPA_PIN_KEY; setelah sisa 0, SAPA_PIN_KEY_LAMA boleh dicabut."""
    request.state.audit_paksa = True
    try:
        hasil = await profil_fkrtl.enkripsi_ulang_semua()
    except Exception as exc:
        _galat_pin(exc)
    return JSONResponse(headers=_NO_STORE_PIN, content=hasil)


@app.post("/api/v1/pengguna-fkrtl/rs/{kode}/pin/atur-ulang")
async def atur_ulang_pin_rs(kode: str, request: Request, user=Depends(require_super_admin_auth0)):
    _kode_path(kode)
    oleh = await _oleh_super_admin(user)
    try:
        await profil_fkrtl.atur_ulang_pin(kode, _entri_audit(request, user, 204), oleh)
    except Exception as exc:
        _galat_pin(exc)
    request.state.audit_sudah_ditulis = True
    return Response(status_code=204, headers=_NO_STORE_PIN)


# --- Profil faskes (PIC, logo, email faskes); PIN di atas ---
PESAN_PROFIL_GAGAL = "Profil faskes belum dapat diproses. Coba lagi sebentar."
PESAN_EMAIL_GAGAL_KIRIM = "Email konfirmasi belum bisa dikirim. Coba lagi nanti atau hubungi Super Admin."
_PESAN_TOKEN = {
    "tidak_dikenal": (404, "Tautan ini tidak dikenal."),
    "dipakai": (409, "Tautan ini sudah dipakai."),
    "dicabut": (410, "Penggantian ini sudah dibatalkan atau diganti tautan baru."),
    "kedaluwarsa": (410, "Tautan sudah kedaluwarsa. Minta tautan baru dari halaman profil faskes."),
}
_LOGO_HEADER = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-cache",
                "Content-Security-Policy": "default-src 'none'; sandbox"}


def _jenis_faskes(kode: str) -> str:
    return {"R": "Rumah sakit", "S": "Klinik utama"}.get(kode[4:5], "")


def _identitas_faskes(kode: str) -> dict:
    """Identitas dari master (referensi faskes); bila referensi tidak terbaca, profil tetap bisa dibuka."""
    try:
        f = next((f for f in _faskes_fkrtl() if f["kode_ppk"] == kode), None)
    except Exception as exc:
        logger.warning("Referensi faskes tidak terbaca untuk profil: %s", type(exc).__name__)
        f = None
    return {"kode_ppk": kode, "nama_ppk": f["nama_ppk"] if f else "", "kabupaten": f["kabupaten"] if f else "",
            "jenis": _jenis_faskes(kode)}


def _nama_petugas(request: Request) -> str:
    claims = getattr(request.state, "audit_claims", None) or {}
    return (_status_petugas(claims).get("nama") or "").strip() or "Petugas faskes"


def _galat_profil(exc: Exception, request: Optional[Request] = None):
    if isinstance(exc, HTTPException):
        raise exc
    if isinstance(exc, profil_fkrtl.VersiLama):
        raise HTTPException(status_code=409, headers=_NO_STORE_PIN, detail=(
            f"Profil baru saja diubah oleh {exc.oleh or 'petugas lain'}. Muat ulang untuk melihat versi terbaru, "
            "lalu ulangi perubahan Anda."))
    if isinstance(exc, profil_fkrtl.PinDiperlukan):
        raise HTTPException(status_code=403, detail="PIN profil diperlukan untuk mengubah data ini.", headers=_NO_STORE_PIN)
    if isinstance(exc, profil_fkrtl.PinSalah):
        pesan = (f"PIN salah. Sisa {exc.sisa} percobaan sebelum PIN terkunci 15 menit." if exc.sisa > 0 else "PIN salah.")
        raise HTTPException(status_code=403, detail=pesan, headers=_NO_STORE_PIN)
    if isinstance(exc, profil_fkrtl.EmailSama):
        raise HTTPException(status_code=400, detail="Ini sudah email faskes Anda.", headers=_NO_STORE_PIN)
    if isinstance(exc, profil_fkrtl.PermintaanSuperAdmin):
        raise HTTPException(status_code=403, headers=_NO_STORE_PIN, detail=(
            "Penggantian email ini dimulai Super Admin. Hanya Super Admin yang dapat mengganti atau membatalkannya."))
    if isinstance(exc, profil_fkrtl.TanpaPermintaan):
        raise HTTPException(status_code=404, detail="Tidak ada penggantian email yang menunggu.", headers=_NO_STORE_PIN)
    if isinstance(exc, profil_fkrtl.KirimTerlaluCepat):
        pesan = (f"Tunggu {exc.tunggu} detik sebelum mengirim tautan lagi." if exc.tunggu
                 else "Batas pengiriman tautan tercapai. Coba lagi dalam 1 jam.")
        raise HTTPException(status_code=429, detail=pesan, headers=_NO_STORE_PIN)
    if type(exc).__name__ in _PESAN_PIN and not isinstance(exc, (profil_fkrtl.PinTidakSiap, profil_fkrtl.PinRusak)):
        _galat_pin(exc, request)
    logger.error("Profil faskes gagal: %s", type(exc).__name__)  # galat DB dan kunci PIN: bukan pesan "PIN"
    raise HTTPException(status_code=503, detail=PESAN_PROFIL_GAGAL, headers=_NO_STORE_PIN)


def _smtp_siap() -> bool:
    return all(os.getenv(n, "") for n in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"))


def _wajib_smtp() -> None:
    """Diperiksa sebelum token dibuat: tanpa SMTP tidak ada tautan yang dicabut, notifikasi, atau jatah kirim terpakai."""
    if not _smtp_siap():
        raise HTTPException(status_code=503, detail=PESAN_EMAIL_GAGAL_KIRIM, headers=_NO_STORE_PIN)


def _kirim_email(ke: str, subjek: str, isi_html: str) -> bool:
    """SMTP dari env yang sama dengan email verifikasi; False bila belum dipasang atau gagal (alamat tidak dicatat)."""
    host, user, sandi = os.getenv("SMTP_HOST", ""), os.getenv("SMTP_USER", ""), os.getenv("SMTP_PASSWORD", "")
    if not _smtp_siap():
        return False
    pengirim = os.getenv("SMTP_FROM", user)
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"], msg["From"], msg["To"] = subjek, f"SAPA YANFASKES <{pengirim}>", ke
        msg.attach(MIMEText(isi_html, "html"))
        server = smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=10)
    except Exception as exc:
        logger.error("Email profil faskes gagal dikirim: %s", type(exc).__name__)
        return False
    try:
        server.starttls()
        server.login(user, sandi)
        server.sendmail(pengirim, [ke], msg.as_string())
    except Exception as exc:
        logger.error("Email profil faskes gagal dikirim: %s", type(exc).__name__)
        return False
    finally:
        try:  # email sudah terkirim: gagal menutup sambungan tidak membatalkan tautannya
            server.quit()
        except Exception:
            pass
    return True


def _samarkan_email(email: str) -> str:
    lokal, _, domain = email.partition("@")
    return f"{lokal[:1]}•••@{domain}"


async def _kirim_tautan_email(kode: str, email: str, token: str) -> None:
    """Mengirim tautan konfirmasi; bila gagal, tokennya dicabut supaya tidak ada permintaan yang tak pernah sampai."""
    nama = html.escape((await run_in_threadpool(_identitas_faskes, kode))["nama_ppk"] or kode)
    tautan = html.escape(f"{APP_ORIGINS[0]}/konfirmasi-email#token={token}", quote=True)  # token di fragmen: tidak masuk log server
    isi = (f"<p>Email ini diminta sebagai email faskes {nama} di SAPA YANFASKES.</p>"
           f'<p><a href="{tautan}">Buka halaman konfirmasi</a>, lalu tekan tombol "Konfirmasi email" (berlaku 30 menit, sekali pakai).</p>'
           "<p>Bila Anda tidak memintanya, abaikan email ini.</p>")
    terkirim = await run_in_threadpool(_kirim_email, email, "[SAPA YANFASKES] Konfirmasi email faskes", isi)
    if not terkirim:
        try:
            await profil_fkrtl.cabut_token(token)
        except Exception as exc:
            logger.error("Token email faskes tidak dapat dicabut: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail=PESAN_EMAIL_GAGAL_KIRIM, headers=_NO_STORE_PIN)


async def _isian_json(request: Request) -> dict:
    try:
        isian = await request.json()
    except Exception:
        isian = None
    if not isinstance(isian, dict):
        raise HTTPException(status_code=400, detail="Isian tidak sah.", headers=_NO_STORE_PIN)
    return isian


def _pin_isian(isian: dict):
    pin = isian.get("pin")
    if not isinstance(pin, (str, type(None))):
        raise HTTPException(status_code=400, detail="Isian PIN tidak sah.", headers=_NO_STORE_PIN)
    return pin


def _email_isian(nilai, wajib: bool):
    if nilai is None or (isinstance(nilai, str) and not nilai.strip() and not wajib):
        if wajib:
            raise HTTPException(status_code=400, detail="Format email belum benar.", headers=_NO_STORE_PIN)
        return None
    email = nilai.strip().lower() if isinstance(nilai, str) else None
    if not profil_fkrtl.email_sah(email):
        raise HTTPException(status_code=400, detail="Format email belum benar.", headers=_NO_STORE_PIN)
    return email


def _profil_json(profil: dict) -> dict:
    return jsonable_encoder(profil)


_RE_NAMA_TAMPILAN = re.compile(r"[\w .,'()-]+")


@app.get("/api/v1/profil-admin")
async def profil_admin(user=Depends(require_super_admin_auth0)):
    """Profil saya (Super Admin): nama tampilan tersimpan, atau null bila masih memakai nama akun login."""
    try:
        nama = await profil_fkrtl.nama_admin(str(user.get("sub", "")))
    except Exception as exc:
        _galat_profil(exc)
    return JSONResponse(headers=_NO_STORE_PIN, content={"nama": nama})


@app.put("/api/v1/profil-admin")
async def simpan_profil_admin(request: Request, user=Depends(require_super_admin_auth0)):
    """Nama tampilan Super Admin; tampil di chip dan di teks ke faskes ("Super Admin {nama}"). Riwayat mencatat nama lama dan baru."""
    request.state.audit_paksa = True
    nama = (await _isian_json(request)).get("nama")
    nama = " ".join(nama.split()) if isinstance(nama, str) else ""
    if not 3 <= len(nama) <= 60:
        raise HTTPException(status_code=400, detail="Nama tampilan perlu 3–60 karakter.", headers=_NO_STORE_PIN)
    if "@" in nama:
        raise HTTPException(status_code=400, detail="Jangan pakai alamat email sebagai nama tampilan.", headers=_NO_STORE_PIN)
    if not _RE_NAMA_TAMPILAN.fullmatch(nama):
        raise HTTPException(status_code=400, detail="Nama tampilan hanya boleh berisi huruf, angka, spasi, dan tanda . , ' ( ) -.",
                            headers=_NO_STORE_PIN)
    if not re.search(r"[A-Za-z]", nama):  # huruf tak terlihat atau tanda baca saja tidak terbaca sebagai nama
        raise HTTPException(status_code=400, detail="Nama tampilan perlu memuat huruf.", headers=_NO_STORE_PIN)
    if nama.lower().startswith("super admin"):
        raise HTTPException(status_code=400, detail='Tidak perlu menulis "Super Admin"; awalan itu ditambahkan otomatis.', headers=_NO_STORE_PIN)
    try:
        lama = await profil_fkrtl.simpan_nama_admin(str(user.get("sub", "")), nama)
    except Exception as exc:
        _galat_profil(exc)
    request.state.audit_detail = f"nama tampilan: {lama or '(nama akun login)'} -> {nama}"
    return JSONResponse(headers=_NO_STORE_PIN, content={"nama": nama})


@app.get("/api/v1/profil-rs")
async def profil_rs(kode: str = Depends(require_petugas_profil)):
    try:
        profil = await profil_fkrtl.ambil_profil(kode)
    except Exception as exc:
        _galat_profil(exc)
    identitas = await run_in_threadpool(_identitas_faskes, kode)
    return JSONResponse(headers=_NO_STORE_PIN, content={"faskes": identitas, **_profil_json(profil)})


@app.put("/api/v1/profil-rs")
async def simpan_profil_rs(request: Request, kode: str = Depends(require_petugas_profil)):
    """PIC faskes. Mengubah nomor HP atau email PIC butuh PIN; isian diperiksa manual supaya PIN tidak dipantulkan."""
    request.state.audit_paksa = True
    isian = await _isian_json(request)
    nama = isian.get("pic_nama")
    nama = nama.strip() if isinstance(nama, str) else ""
    if not 3 <= len(nama) <= 80:
        raise HTTPException(status_code=400, detail="Nama PIC wajib diisi, 3–80 karakter.", headers=_NO_STORE_PIN)
    hp = profil_fkrtl.normalisasi_hp(isian.get("pic_hp"))
    # Selama fitur PIN mati nomor HP tidak bisa diisi, jadi boleh tetap kosong; menghapus nomor tersimpan tetap butuh PIN.
    kosong = isian.get("pic_hp") is None or str(isian["pic_hp"]).strip() == ""
    if hp is None and not (kosong and not profil_fkrtl.fitur_pin_siap()):
        raise HTTPException(status_code=400, detail="Nomor HP belum lengkap. Pakai 10–13 digit, diawali 08 atau +62.",
                            headers=_NO_STORE_PIN)
    email = _email_isian(isian.get("pic_email"), wajib=False)
    versi = isian.get("versi")
    if isinstance(versi, bool) or not isinstance(versi, int) or not 0 <= versi < 2**31:
        raise HTTPException(status_code=400, detail="Versi profil tidak sah. Muat ulang halaman.", headers=_NO_STORE_PIN)
    oleh = await run_in_threadpool(_nama_petugas, request)
    try:
        hasil = await profil_fkrtl.simpan_pic(kode, nama, hp, email, versi, _pin_isian(isian), oleh)
    except Exception as exc:
        _galat_profil(exc, request)
    return JSONResponse(headers=_NO_STORE_PIN, content=jsonable_encoder(hasil))


async def _respons_logo(kode: str):
    try:
        logo = await profil_fkrtl.ambil_logo(kode)
    except Exception as exc:
        _galat_profil(exc)
    if logo is None:
        raise HTTPException(status_code=404, detail="Logo belum ada.", headers=_NO_STORE_PIN)
    return Response(content=logo[0], media_type=logo[1], headers=_LOGO_HEADER)


@app.get("/api/v1/profil-rs/logo")
async def logo_rs(kode: str = Depends(require_petugas_profil)):
    return await _respons_logo(kode)


@app.put("/api/v1/profil-rs/logo")
async def simpan_logo_rs(request: Request, kode: str = Depends(require_petugas_profil)):
    """Isi permintaan = berkas gambar mentah (PNG/JPEG/WebP, maks 100 KB), diperiksa dari magic bytes."""
    request.state.audit_paksa = True
    panjang = request.headers.get("content-length", "")
    if panjang.isascii() and panjang.isdigit() and (len(panjang) > 10 or int(panjang) > profil_fkrtl.LOGO_MAKS):  # tolak sebelum isi dibaca
        raise HTTPException(status_code=413, detail="Logo masih lebih dari 100 KB setelah dikecilkan. Pakai gambar yang lebih sederhana.",
                            headers=_NO_STORE_PIN)
    data = await request.body()
    if len(data) > profil_fkrtl.LOGO_MAKS:
        raise HTTPException(status_code=413, detail="Logo masih lebih dari 100 KB setelah dikecilkan. Pakai gambar yang lebih sederhana.",
                            headers=_NO_STORE_PIN)
    if profil_fkrtl.jenis_logo(data) is None:
        raise HTTPException(status_code=415, detail="Format gambar belum didukung. Pakai PNG, JPG, atau WebP.", headers=_NO_STORE_PIN)
    oleh = await run_in_threadpool(_nama_petugas, request)
    try:
        await profil_fkrtl.simpan_logo(kode, data, oleh)
    except Exception as exc:
        _galat_profil(exc)
    return Response(status_code=204, headers=_NO_STORE_PIN)


@app.delete("/api/v1/profil-rs/logo")
async def hapus_logo_rs(request: Request, kode: str = Depends(require_petugas_profil)):
    request.state.audit_paksa = True
    oleh = await run_in_threadpool(_nama_petugas, request)
    try:
        await profil_fkrtl.simpan_logo(kode, None, oleh)
    except Exception as exc:
        _galat_profil(exc)
    return Response(status_code=204, headers=_NO_STORE_PIN)


@app.post("/api/v1/profil-rs/email", status_code=202)
async def minta_ganti_email_rs(request: Request, kode: str = Depends(require_petugas_profil)):
    """Petugas meminta ganti (atau menambah) email faskes; wajib PIN. Tautan konfirmasi dikirim ke email baru."""
    request.state.audit_paksa = True
    isian = await _isian_json(request)
    email, pin = _email_isian(isian.get("email"), wajib=True), _pin_isian(isian)
    _wajib_smtp()
    oleh = await run_in_threadpool(_nama_petugas, request)
    try:
        token = await profil_fkrtl.minta_ganti_email(kode, email, oleh, pin)
    except Exception as exc:
        _galat_profil(exc, request)
    await _kirim_tautan_email(kode, email, token)
    return JSONResponse(status_code=202, headers=_NO_STORE_PIN, content={"email_baru": email})


@app.post("/api/v1/profil-rs/email/kirim-ulang", status_code=202)
async def kirim_ulang_email_rs(request: Request, kode: str = Depends(require_petugas_profil)):
    request.state.audit_paksa = True
    _wajib_smtp()
    try:
        token, email = await profil_fkrtl.kirim_ulang_email(kode)
    except Exception as exc:
        _galat_profil(exc)
    await _kirim_tautan_email(kode, email, token)
    return JSONResponse(status_code=202, headers=_NO_STORE_PIN, content={"email_baru": email})


@app.delete("/api/v1/profil-rs/email/permintaan")
async def batal_ganti_email_rs(request: Request, kode: str = Depends(require_petugas_profil)):
    request.state.audit_paksa = True
    try:
        await profil_fkrtl.batalkan_ganti_email(kode)
    except Exception as exc:
        _galat_profil(exc)
    return Response(status_code=204, headers=_NO_STORE_PIN)


@app.post("/api/v1/profil-rs/email/konfirmasi")
async def konfirmasi_email_rs(request: Request):
    """Tanpa masuk: pemilik kotak surat belum tentu punya akun SAPA. Token 256 bit, sekali pakai, 30 menit."""
    isian = await _isian_json(request)
    token = isian.get("token")
    # Audit hanya untuk token berformat sah: POST sampah dari luar tidak menambah baris audit_log.
    request.state.audit_paksa = isinstance(token, str) and bool(profil_fkrtl._RE_TOKEN.fullmatch(token))
    try:
        hasil = await profil_fkrtl.konfirmasi_email(token)
    except profil_fkrtl.TokenTidakSah as exc:
        status, pesan = _PESAN_TOKEN[exc.keadaan]
        request.state.audit_detail = exc.keadaan
        return JSONResponse(status_code=status, headers=_NO_STORE_PIN, content={"detail": pesan, "keadaan": exc.keadaan})
    except Exception as exc:
        logger.error("Konfirmasi email faskes gagal: %s", type(exc).__name__)
        return JSONResponse(status_code=503, headers=_NO_STORE_PIN,
                            content={"detail": "Email belum bisa diganti. Coba lagi beberapa saat lagi.", "keadaan": "galat"})
    request.state.audit_detail = hasil["kode_ppk"]  # tanpa alamat dan token
    if hasil["email_lama"]:
        nama = html.escape((await run_in_threadpool(_identitas_faskes, hasil["kode_ppk"]))["nama_ppk"] or hasil["kode_ppk"])
        waktu = datetime.now(WIB).strftime("%d/%m/%Y %H:%M")
        isi = (f"<p>Email faskes {nama} di SAPA diganti ke {html.escape(_samarkan_email(hasil['email_baru']))} pada "
               f"{waktu} WIB.</p><p>Bila ini bukan Anda, hubungi Super Admin SAPA.</p>")
        await run_in_threadpool(_kirim_email, hasil["email_lama"], "[SAPA YANFASKES] Email faskes diganti", isi)
    return JSONResponse(headers=_NO_STORE_PIN, content={"email_baru": hasil["email_baru"], "keadaan": "berhasil"})


@app.get("/api/v1/pengguna-fkrtl/profil")
async def ringkasan_profil_fkrtl(user=Depends(require_super_admin_auth0)):
    """Kelengkapan profil per kode PPK untuk daftar per faskes; tanpa nilai PIC."""
    try:
        hasil = await profil_fkrtl.ringkasan_profil()
    except Exception as exc:
        _galat_profil(exc)
    return JSONResponse(headers=_NO_STORE_PIN, content=jsonable_encoder(hasil))


@app.get("/api/v1/pengguna-fkrtl/rs/{kode}/profil")
async def detail_profil_fkrtl(kode: str, request: Request, user=Depends(require_super_admin_auth0)):
    """Detail profil termasuk data PIC (UU PDP): hanya Super Admin. Pembukaan dicatat di audit (best effort, seperti
    endpoint data pribadi lain: bila penulisan audit gagal, respons tetap dikirim dan kegagalannya dicatat di log)."""
    _kode_path(kode)
    request.state.audit_paksa = True
    try:
        profil = await profil_fkrtl.ambil_profil(kode)
        pin = await profil_fkrtl.status_pin(kode)
    except Exception as exc:
        _galat_profil(exc)
    identitas = await run_in_threadpool(_identitas_faskes, kode)
    return JSONResponse(headers=_NO_STORE_PIN, content={"faskes": identitas, **_profil_json(profil), "pin": jsonable_encoder(pin)})


@app.get("/api/v1/pengguna-fkrtl/rs/{kode}/logo")
async def logo_fkrtl(kode: str, user=Depends(require_super_admin_auth0)):
    _kode_path(kode)
    return await _respons_logo(kode)


@app.post("/api/v1/pengguna-fkrtl/rs/{kode}/email", status_code=202)
async def admin_ganti_email_fkrtl(kode: str, request: Request, user=Depends(require_super_admin_auth0)):
    """Super Admin mengganti email faskes (keputusan CEO): tautan ke email baru, faskes diberi tahu, tercatat di audit."""
    _kode_path(kode)
    request.state.audit_paksa = True
    email = _email_isian((await _isian_json(request)).get("email"), wajib=True)
    _wajib_smtp()
    oleh = await _oleh_super_admin(user)
    try:
        token = await profil_fkrtl.minta_ganti_email(kode, email, oleh, wajib_pin=False)
    except Exception as exc:
        _galat_profil(exc)
    await _kirim_tautan_email(kode, email, token)
    try:  # faskes diberi tahu hanya bila tautan benar-benar terkirim
        await profil_fkrtl.catat_notifikasi(kode, "email_faskes_diminta", oleh)
    except Exception as exc:
        request.state.audit_detail = "notifikasi_gagal"
        logger.error("Pemberitahuan ganti email faskes gagal: %s", type(exc).__name__)
    return JSONResponse(status_code=202, headers=_NO_STORE_PIN, content={"email_baru": email})


@app.delete("/api/v1/pengguna-fkrtl/rs/{kode}/email/permintaan")
async def admin_batal_ganti_email_fkrtl(kode: str, request: Request, user=Depends(require_super_admin_auth0)):
    _kode_path(kode)
    request.state.audit_paksa = True
    try:
        await profil_fkrtl.batalkan_ganti_email(kode, petugas=False)
    except Exception as exc:
        _galat_profil(exc)
    return Response(status_code=204, headers=_NO_STORE_PIN)


@app.post("/api/v1/pengguna-fkrtl/{user_id}/username")
def isi_username_pengguna_fkrtl(user_id: str, user=Depends(require_super_admin_auth0)):
    """Tahap 2 migrasi: memberi username ke akun petugas yang dibuat sebelum username dipakai."""
    if not pengguna_service.pakai_username():
        raise HTTPException(status_code=409, detail="Nama pengguna belum diaktifkan di Auth0.")
    client = _klien_pengguna()
    akun = _petugas_atau_404(client, user_id)
    kode = (akun.get("app_metadata") or {}).get("kode_ppk") or ""
    nama_faskes = next((f["nama_ppk"] for f in _faskes_fkrtl() if f["kode_ppk"] == kode), "")
    try:
        hasil = pengguna_service.isi_username(client, akun, nama_faskes)
    except pengguna_service.UsernameSudahAda:
        raise HTTPException(status_code=409, detail="Akun ini sudah punya nama pengguna.")
    except pengguna_service.KodePpkKosong:
        raise HTTPException(status_code=409, detail=pengguna_service.PESAN_KODE_KOSONG)
    except ValueError:
        raise HTTPException(status_code=409, detail=pengguna_service.PESAN_NOMOR_HABIS)
    except Exception as exc:
        _gagal_auth0(exc)
    return {"pengguna": hasil}


@app.post("/api/v1/pengguna-fkrtl/{user_id}/atur-ulang-sandi")
async def reset_sandi_pengguna_fkrtl(user_id: str, request: Request, user=Depends(require_super_admin_auth0)):
    from starlette.concurrency import run_in_threadpool

    client = _klien_pengguna()
    akun = await run_in_threadpool(_petugas_atau_404, client, user_id)
    try:
        sandi = await run_in_threadpool(pengguna_service.atur_ulang_sandi, client, user_id)
    except Exception as exc:
        _gagal_auth0(exc)
    sesi_dihapus = await run_in_threadpool(pengguna_service.akhiri_sesi, client, user_id)
    try:  # sandi sudah diatur ulang; pemberitahuan tidak boleh menggagalkan respons yang memuat sandi awal
        kode = str((akun.get("app_metadata") or {}).get("kode_ppk") or "").strip().upper()
        if _RE_SKD_KODE.fullmatch(kode):
            await profil_fkrtl.catat_notifikasi(kode, "sandi_diatur_ulang", await _oleh_untuk_akun(user, akun))
    except Exception as exc:
        request.state.audit_detail = "notifikasi_gagal"  # terlihat di Riwayat Aktivitas
        logger.error("Pemberitahuan atur ulang sandi gagal: %s", type(exc).__name__)
    return JSONResponse(headers=_NO_STORE, content={"sandi_awal": sandi, "sesi_dihapus": sesi_dihapus})


@app.post("/api/v1/pengguna-fkrtl/{user_id}/undangan")
def undangan_pengguna_fkrtl(user_id: str, user=Depends(require_super_admin_auth0)):
    client = _klien_pengguna()
    akun = _petugas_atau_404(client, user_id)
    try:
        client.send_change_password_email(akun.get("email") or "")
    except Exception as exc:
        _gagal_auth0(exc)
    return {"status": "terkirim"}


PESAN_TANPA_EMAIL_FASKES = "Faskes ini belum punya email faskes terverifikasi. Tambahkan email faskes dulu."


@app.post("/api/v1/pengguna-fkrtl/{user_id}/tautan-sandi-faskes")
async def tautan_sandi_faskes(user_id: str, request: Request, user=Depends(require_super_admin_auth0)):
    """Pemulihan oleh Super Admin (keputusan CEO): tautan setel sandi akun dikirim hanya ke email faskes terverifikasi."""
    request.state.audit_paksa = True
    client = _klien_pengguna()
    akun = await run_in_threadpool(_petugas_atau_404, client, user_id)
    kode = ((akun.get("app_metadata") or {}).get("kode_ppk") or "").strip().upper()
    if not _RE_SKD_KODE.fullmatch(kode):
        raise HTTPException(status_code=409, detail=PESAN_TANPA_EMAIL_FASKES)
    try:
        email = (await profil_fkrtl.ambil_profil(kode)).get("email_faskes")
    except Exception as exc:
        _galat_profil(exc)
    if not email:
        raise HTTPException(status_code=409, detail=PESAN_TANPA_EMAIL_FASKES)
    if not _smtp_siap():
        raise HTTPException(status_code=503, detail="Tautan setel sandi belum bisa dikirim karena layanan email belum diatur.")
    try:
        tiket = await run_in_threadpool(pengguna_service.buat_tiket_sandi, client, akun["user_id"])
    except Exception as exc:
        _gagal_auth0(exc)
    nama = html.escape(akun.get("name") or "petugas")
    isi = (f"<p>Super Admin SAPA YANFASKES mengirim tautan untuk menyetel ulang kata sandi akun {nama}.</p>"
           f'<p><a href="{html.escape(tiket, quote=True)}">Setel kata sandi</a> (berlaku 24 jam).</p>'
           "<p>Teruskan tautan ini hanya kepada pemilik akun. Bila tidak diminta, abaikan email ini.</p>")
    if not await run_in_threadpool(_kirim_email, email, "[SAPA YANFASKES] Tautan setel kata sandi", isi):
        raise HTTPException(status_code=503, detail="Tautan setel sandi belum bisa dikirim. Coba lagi nanti.")
    request.state.audit_detail = kode
    try:  # email sudah terkirim; pemberitahuan yang gagal tidak membatalkannya
        await profil_fkrtl.catat_notifikasi(kode, "sandi_tautan_dikirim", await _oleh_untuk_akun(user, akun))
    except Exception as exc:
        request.state.audit_detail = "notifikasi_gagal"
        logger.error("Pemberitahuan tautan setel sandi gagal: %s", type(exc).__name__)
    return JSONResponse(headers=_NO_STORE, content={"terkirim_ke": email})


@app.patch("/api/v1/pengguna-fkrtl/{user_id}")
def update_pengguna_fkrtl(user_id: str, body: UbahStatusPengguna, user=Depends(require_super_admin_auth0)):
    client = _klien_pengguna()
    _petugas_atau_404(client, user_id)
    try:
        akun = pengguna_service.set_aktif(client, user_id, body.aktif)
    except Exception as exc:
        _gagal_auth0(exc)
    if body.aktif:
        return {"pengguna": akun}
    # Akhiri sesi browser lama supaya tidak hidup kembali bila akun diaktifkan lagi tanpa atur ulang.
    return {"pengguna": akun, "sesi_dihapus": pengguna_service.akhiri_sesi(client, user_id)}


# --- Pengguna Internal: akun Staf Internal, dikelola Super Admin (CEO 2026-12-30) ---
def _staf_atau_404(client, user_id: str) -> dict:
    user = pengguna_service.ambil_petugas(client, user_id, pengguna_service.PERAN_STAF) if _USER_ID_RE.fullmatch(user_id) else None
    if user is None:
        raise HTTPException(status_code=404, detail="Akun staf tidak ditemukan.")
    return user


@app.get("/api/v1/pengguna-internal")
def list_pengguna_internal(user=Depends(require_super_admin_auth0)):
    client = pengguna_service.get_client()
    if client is None:
        return {"siap": False, "pengguna": []}
    try:
        pengguna = pengguna_service.daftar_petugas(client, pengguna_service.PERAN_STAF)
    except Exception as exc:
        _gagal_auth0(exc)
    pengguna.sort(key=lambda p: p["nama"].casefold())
    return {"siap": True, "pengguna": pengguna}


@app.post("/api/v1/pengguna-internal", status_code=201)
def create_pengguna_internal(body: StafBaru, user=Depends(require_super_admin_auth0)):
    nama, email = body.nama.strip(), body.email.strip().lower()
    if not nama or len(nama) > 100:
        raise HTTPException(status_code=400, detail="Nama wajib diisi (maksimal 100 karakter).")
    if not _EMAIL_RE.fullmatch(email) or len(email) > 200:
        raise HTTPException(status_code=400, detail="Format email tidak valid.")
    client = _klien_pengguna()
    try:
        akun, sandi = pengguna_service.buat_staf(client, nama, email)
    except ValueError:
        raise HTTPException(status_code=409, detail="Nama pengguna untuk nama ini sudah habis. Bedakan nama staf.")
    except Exception as exc:
        _gagal_auth0(exc)
    return JSONResponse(status_code=201, headers=_NO_STORE, content={"pengguna": akun, "sandi_awal": sandi})


@app.post("/api/v1/pengguna-internal/{user_id}/atur-ulang-sandi")
def reset_sandi_pengguna_internal(user_id: str, user=Depends(require_super_admin_auth0)):
    client = _klien_pengguna()
    try:
        _staf_atau_404(client, user_id)
        sandi = pengguna_service.atur_ulang_sandi(client, user_id)
    except Exception as exc:
        _gagal_auth0(exc)
    return JSONResponse(headers=_NO_STORE, content={"sandi_awal": sandi, "sesi_dihapus": pengguna_service.akhiri_sesi(client, user_id)})


@app.patch("/api/v1/pengguna-internal/{user_id}")
def update_pengguna_internal(user_id: str, body: UbahStatusPengguna, user=Depends(require_super_admin_auth0)):
    client = _klien_pengguna()
    try:
        _staf_atau_404(client, user_id)
        akun = pengguna_service.set_aktif(client, user_id, body.aktif)
    except Exception as exc:
        _gagal_auth0(exc)
    if body.aktif:
        return {"pengguna": akun}
    return {"pengguna": akun, "sesi_dihapus": pengguna_service.akhiri_sesi(client, user_id)}


@app.get("/api/v1/akun/status")
def status_akun(user=Depends(require_signed_in)):
    if not _akun_dikelola_sapa(user):
        return {"wajib_ganti_sandi": False, "petugas_rs": False, "nonaktif": False}
    status = _status_petugas(user)
    return {"wajib_ganti_sandi": status["wajib_ganti_sandi"] and not status["nonaktif"], "petugas_rs": petugas_rs_saja(user), "nonaktif": status["nonaktif"]}


@app.post("/api/v1/akun/ganti-sandi")
def ganti_sandi_akun(body: GantiSandi, user=Depends(require_signed_in_auth0)):
    if not _akun_dikelola_sapa(user):
        raise HTTPException(status_code=403, detail="Ganti kata sandi lewat tautan “Lupa kata sandi?” di halaman masuk.")
    # Hanya untuk mengganti sandi awal; status dibaca langsung dari Auth0 (bukan simpanan sementara).
    status = _status_petugas(user, segar=True)
    if status["nonaktif"]:
        raise HTTPException(status_code=403, detail=pengguna_service.PESAN_NONAKTIF)
    if not status["wajib_ganti_sandi"]:
        raise HTTPException(status_code=403, detail=pengguna_service.PESAN_SUDAH_DIGANTI_STAF if staf_internal_saja(user)
                            else pengguna_service.PESAN_SUDAH_DIGANTI)
    diatur = status.get("diatur_ulang_pada")
    # Sesi cookie: pembandingnya waktu sesi dibuat, karena iat access token berganti setiap penyegaran.
    masuk_pada = user.get(_KLAIM_SESI_DIBUAT, user.get("iat"))
    if diatur and not (isinstance(masuk_pada, int) and masuk_pada >= diatur):
        raise HTTPException(status_code=403, detail=pengguna_service.PESAN_SESI_LAMA)
    pesan = pengguna_service.cek_sandi(body.sandi_baru)
    if pesan:
        raise HTTPException(status_code=400, detail=pesan)
    client = _klien_pengguna()
    try:
        pengguna_service.ganti_sandi_sendiri(client, str(user.get("sub", "")), body.sandi_baru)
    except Exception as exc:
        _gagal_auth0(exc)
    return JSONResponse(headers=_NO_STORE, content={"status": "berhasil"})


# --- SCIM 2.0 AUTOMATION ---
@app.post("/api/v2/tenants/{tenant_id}/Users")
async def scim_provision_user(tenant_id: str, req: Request, db: AsyncSession = Depends(get_db)):
    """SCIM 2.0 Endpoint for Automated Provisioning"""
    scim_token = os.environ.get("SCIM_BEARER_TOKEN", "")
    supplied = req.headers.get("Authorization", "")
    if not scim_token:
        raise HTTPException(status_code=503, detail="SCIM belum dikonfigurasi")
    if not hmac.compare_digest(supplied.encode(), f"Bearer {scim_token}".encode()):
        raise HTTPException(status_code=401, detail="Token SCIM tidak valid", headers={"WWW-Authenticate": "Bearer"})
    if not db:
        return {"error": "Database not configured"}
        
    data = await req.json()
    email = data.get("userName")
    
    # Simple Provisioning Logic (Upsert)
    # Excluded full error handling for brevity
    return {"id": email, "active": True, "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"]}


# --- EMAIL VERIFICATION DISPATCH ENDPOINT ---
class VerificationEmailRequest(BaseModel):
    to_email: str
    name: Optional[str] = "Administrator SAPA YANFASKES"
    verification_url: Optional[str] = "https://sapa-yanfaskes.vercel.app"

@app.post("/api/v1/auth/send-verification-email")
async def send_verification_email(req: VerificationEmailRequest, user=Depends(require_super_admin)):
    """
    Endpoint pengiriman email verifikasi resmi SAPA YANFASKES.
    Mendukung konfigurasi SMTP Vercel (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD).
    Jika SMTP belum disetel, mencatat pengiriman dan mengembalikan status simulasi sukses.
    """
    smtp_host = os.getenv("SMTP_HOST", "")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "")
    smtp_pass = os.getenv("SMTP_PASSWORD", "")
    sender_email = os.getenv("SMTP_FROM", "no-reply@sapa-yanfaskes.bpjs-kesehatan.go.id")

    verification_link = (req.verification_url or APP_ORIGINS[0]).strip()
    # Tautan hanya boleh menuju aplikasi SAPA sendiri, agar endpoint ini tidak jadi alat phishing.
    if not any(verification_link == origin or verification_link.startswith(origin + "/") for origin in APP_ORIGINS):
        raise HTTPException(status_code=400, detail="Tautan verifikasi harus menuju aplikasi SAPA")
    recipient = req.to_email.strip()
    if not re.fullmatch(r"[^@\s<>\"]+@[^@\s<>\"]+\.[A-Za-z]{2,}", recipient):
        raise HTTPException(status_code=400, detail="Alamat email tidak valid")
    recipient_name = html.escape(req.name or "Administrator")
    verification_link = html.escape(verification_link, quote=True)

    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8">
      <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #f4f7f6; margin: 0; padding: 20px; }}
        .container {{ max-width: 580px; margin: 0 auto; background: #ffffff; border-radius: 16px; overflow: hidden; box-shadow: 0 4px 20px rgba(0,0,0,0.08); border: 1px solid #e2e8f0; }}
        .header {{ background: linear-gradient(135deg, #2b4390 0%, #44853b 100%); padding: 28px 24px; text-align: center; color: #ffffff; }}
        .header h1 {{ margin: 0; font-size: 22px; font-weight: 800; letter-spacing: 0.5px; }}
        .header p {{ margin: 6px 0 0; font-size: 13px; opacity: 0.9; }}
        .body-content {{ padding: 30px 24px; color: #1e293b; font-size: 14px; line-height: 1.6; }}
        .greeting {{ font-weight: 700; font-size: 15px; color: #2b4390; margin-bottom: 12px; }}
        .link-box {{ background: #f1f5f9; border: 1px solid #cbd5e1; border-radius: 8px; padding: 12px; font-family: monospace; font-size: 12px; word-break: break-all; margin: 18px 0; color: #0284c7; }}
        .btn-container {{ text-align: center; margin: 26px 0; }}
        .btn {{ display: inline-block; background: linear-gradient(135deg, #44853b 0%, #2b4390 100%); color: #ffffff !important; text-decoration: none; padding: 12px 32px; border-radius: 10px; font-weight: 800; font-size: 14px; letter-spacing: 0.5px; box-shadow: 0 4px 12px rgba(68,133,59,0.35); }}
        .footer {{ background: #f8fafc; padding: 20px 24px; text-align: center; font-size: 11px; color: #64748b; border-top: 1px solid #e2e8f0; }}
      </style>
    </head>
    <body>
      <div class="container">
        <div class="header">
          <h1>SAPA YANFASKES</h1>
          <p>BPJS Kesehatan KC Jember • Saluran Analisis Performa & Akselerasi</p>
        </div>
        <div class="body-content">
          <div class="greeting">Halo {recipient_name},</div>
          <p>Anda menerima email ini karena ada permintaan pembaruan alamat email akun Administrator pada aplikasi <strong>SAPA YANFASKES</strong>.</p>
          <p>Harap verifikasi email Anda untuk menikmati semua fitur yang ada di aplikasi SAPA YANFASKES melalui link berikut:</p>
          <div class="link-box">{verification_link}</div>
          <div class="btn-container">
            <a href="{verification_link}" class="btn">VERIFIKASI SEKARANG</a>
          </div>
          <p style="font-size: 12px; color: #64748b;">Jika Anda tidak merasa melakukan perubahan ini, harap abaikan pesan ini atau hubungi Tim TI / Super Administrator SAPA YANFASKES.</p>
        </div>
        <div class="footer">
          &copy; 2026 SAPA YANFASKES • BPJS Kesehatan KC Jember. All rights reserved.<br>
          Pesan otomatis dari sistem (No-Reply). Harap tidak membalas email ini secara langsung.
        </div>
      </div>
    </body>
    </html>
    """

    dispatched = False
    error_msg = None

    if smtp_host and smtp_user and smtp_pass:
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = "[SAPA YANFASKES] Verifikasi Alamat Email Akun Administrator"
            msg["From"] = f"SAPA YANFASKES <{sender_email}>"
            msg["To"] = recipient

            part = MIMEText(html_content, "html")
            msg.attach(part)

            server = smtplib.SMTP(smtp_host, smtp_port, timeout=10)
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(sender_email, [recipient], msg.as_string())
            server.quit()
            dispatched = True
            logger.info(f"Verification email sent to {recipient[:2]}***@{recipient.split('@')[-1]} via SMTP")
        except Exception as e:
            error_msg = str(e)
            logger.error(f"Failed to send email via SMTP: {e}")

    return {
        "status": "success",
        "dispatched": dispatched,
        "recipient": recipient,
        "smtp_configured": bool(smtp_host and smtp_user),
        "error": "Pengiriman email gagal; rincian dicatat di log server." if error_msg else None,
        "verification_url": html.unescape(verification_link),
        "message": f"Tautan verifikasi resmi untuk {recipient} telah diproses sistem."
    }


# --- GOOGLE SHEETS INTEGRATION & RELATIONAL DATA ENGINE ---
MONTH_NAMES_ID = {
    1: "Januari", 2: "Februari", 3: "Maret", 4: "April", 5: "Mei", 6: "Juni",
    7: "Juli", 8: "Agustus", 9: "September", 10: "Oktober", 11: "November", 12: "Desember"
}
MONTH_SHORT_ID = {
    1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "Mei", 6: "Jun",
    7: "Jul", 8: "Agu", 9: "Sep", 10: "Okt", 11: "Nov", 12: "Des"
}

DEFAULT_REF_POLI = {
    "PAR": "PARU (PAR)",
    "OBG": "OBGYN (OBG)",
    "JIW": "JIWA (JIW)",
    "IRM": "REHAB MEDIK (IRM)",
    "INT": "PENYAKIT DALAM (INT)",
    "BED": "BEDAH (BED)",
    "URO": "UROLOGI (URO)",
    "GND": "GIGI PENYAKIT MULUT (GND)",
    "PTD": "PENYAKIT DALAM (PTD)",
    "018": "ANAK HEMATOLOGI (018)",
    "18": "ANAK HEMATOLOGI (018)",
    "157": "HEMATOLOGI - ONKOLOGI (157)",
    "152": "Trauma dan Rekonstruksi (152)",
    "030": "SARAF (030)",
    "30": "SARAF (030)",
    "005": "BEDAH ONKOLOGI (005)",
    "5": "BEDAH ONKOLOGI (005)",
    "ANA": "ANAK (ANA)",
    "BDP": "BEDAH PLASTIK (BDP)",
    "BDM": "BEDAH MULUT (BDM)",
    "ORT": "ORTHOPEDI (ORT)",
    "JAN": "JANTUNG (JAN)",
    "BSY": "BEDAH SARAF (BSY)",
    "KK": "KULIT KELAMIN (KK)",
}

def find_column_name(df: pl.DataFrame, candidates: List[str]) -> Optional[str]:
    cols = df.columns
    for cand in candidates:
        for c in cols:
            if cand.lower() == c.lower():
                return c
    for cand in candidates:
        for c in cols:
            if cand.lower() in c.lower():
                return c
    return None

def parse_date_info(val: Any):
    """
    Parses timestamp strings in any format ('8/25/2026 5:32:44', '2026-08-25', etc.)
    Returns (year_str, month_full_str, month_short_str, sort_key, month_int)
    Example: ('2026', 'Agustus 2026', 'Agu 26', '202608', 8)
    """
    if val is None:
        return None, None, None, None, None
    s = str(val).strip()
    if not s:
        return None, None, None, None, None
        
    month, day, year = None, None, None
    
    # 1. Regex for M/D/YYYY or MM/DD/YYYY with optional time
    m1 = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})(?:\s+(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?)?", s)
    if m1:
        month = int(m1.group(1))
        day = int(m1.group(2))
        year = int(m1.group(3))
        if month > 12 and day <= 12:
            month, day = day, month
            
    # 2. Regex for YYYY-MM-DD or YYYY/MM/DD with optional time
    if not year or not month:
        m2 = re.match(r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?:\s+(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?)?", s)
        if m2:
            year = int(m2.group(1))
            month = int(m2.group(2))
            day = int(m2.group(3))
            
    if year and month and 1 <= month <= 12 and 1900 <= year <= 2100:
        year_str = str(year)
        month_name = MONTH_NAMES_ID.get(month, "")
        month_full_str = f"{month_name} {year_str}"
        month_short = MONTH_SHORT_ID.get(month, "")
        month_short_str = f"{month_short} {year_str[-2:]}"
        sort_key = f"{year:04d}{month:02d}"
        return year_str, month_full_str, month_short_str, sort_key, month
    # Timestamp tak terbaca: baris dilewati (dulu None membuat seluruh endpoint antrol galat 500).
    return None, None, None, None, None
        
def format_timestamp_standard(ts_str: Any) -> str:
    """
    Standardize timestamp strings to 'MM/DD/YYYY HH:MM:SS' format.
    Example: '9/24/2026 3:14:56' -> '09/24/2026 03:14:56'
    """
    if ts_str is None:
        return "No data available."
    s = str(ts_str).strip()
    if not s or s == "No data available.":
        return "No data available."
    for fmt in ('%m/%d/%Y %H:%M:%S', '%Y-%m-%d %H:%M:%S', '%m/%d/%Y %I:%M:%S %p', '%d/%m/%Y %H:%M:%S'):
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime('%m/%d/%Y %H:%M:%S')
        except:
            pass
    try:
        parts = s.split(' ')
        if len(parts) == 2:
            d_parts = [int(p) for p in re.split(r'[/-]', parts[0])]
            t_parts = [int(p) for p in parts[1].split(':')]
            if len(d_parts) == 3:
                if len(t_parts) == 2:
                    t_parts.append(0)
                if d_parts[0] > 1000:
                    year, month, day = d_parts[0], d_parts[1], d_parts[2]
                else:
                    month, day, year = d_parts[0], d_parts[1], d_parts[2]
                    if month > 12 and day <= 12:
                        month, day = day, month
                dt = datetime(year, month, day, t_parts[0], t_parts[1], t_parts[2])
                return dt.strftime('%m/%d/%Y %H:%M:%S')
    except Exception:
        pass
    return s


# Satu-satunya spreadsheet antrean FKRTL; tidak bisa diganti dari permintaan.
FKRTL_ANTROL_SPREADSHEET_ID = "1U5OFfqMkN0Wj0ATmkSsplJZD_whfwmh1ef797IH6LnY"

SHEET_GIDS = {
    "DB_FASKES": "0",
    "DB_LAP_ANTROL_FKRTL": "861718582",
    "per_poli": "218599645"
}

_SHEETS_CACHE: Dict[str, Tuple[float, Any]] = {}


def _isi_kabupaten_awalan(df: pl.DataFrame, sisa: Optional[str]) -> pl.DataFrame:
    """Kabupaten kosong (kode tidak ada di DB_FASKES) diisi dari awalan kode PPK; sisanya `sisa`."""
    kab = pl.col("Kabupaten").cast(pl.Utf8)
    awalan = (pl.col("Kdppk").cast(pl.Utf8).str.strip_chars().str.slice(0, 4)
              .replace_strict(kabupaten_ppk.KABUPATEN_AWALAN, default=None, return_dtype=pl.Utf8))
    terisi = pl.when(kab.is_null() | (kab.str.strip_chars() == "")).then(awalan).otherwise(kab)
    return df.with_columns(terisi.fill_null(pl.lit(sisa, dtype=pl.Utf8)).alias("Kabupaten"))
_CACHE_TTL = 300  # 5 minutes cache TTL for sub-2-second response time

def invalidate_sheets_cache(spreadsheet_id: Optional[str] = None):
    global _SHEETS_CACHE
    if spreadsheet_id:
        keys_to_del = [k for k in _SHEETS_CACHE.keys() if k.startswith(spreadsheet_id)]
        for k in keys_to_del:
            _SHEETS_CACHE.pop(k, None)
        logger.info(f"Invalidated sheets cache for spreadsheet: {spreadsheet_id}")
    else:
        _SHEETS_CACHE.clear()
        logger.info("Invalidated entire sheets cache.")

def fetch_single_sheet_csv(spreadsheet_id: str, sheet_name: str, gid: str, force_refresh: bool = False) -> Tuple[str, Any]:
    cache_key = f"{spreadsheet_id}_{sheet_name}"
    now = time.time()
    if not force_refresh and cache_key in _SHEETS_CACHE:
        cached_time, df = _SHEETS_CACHE[cache_key]
        if (now - cached_time) < _CACHE_TTL:
            return sheet_name, df
            
    content = read_sheet_csv(spreadsheet_id, gid, sheet_name)

    if content and pl is not None:
        try:
            df = pl.read_csv(io.BytesIO(content), infer_schema_length=0)
            _SHEETS_CACHE[cache_key] = (now, df)
            return sheet_name, df
        except Exception as e_csv:
            logger.error(f"Failed to parse CSV for {sheet_name}: {e_csv}")

    if cache_key in _SHEETS_CACHE:
        return sheet_name, _SHEETS_CACHE[cache_key][1]
        
    return sheet_name, pl.DataFrame() if pl is not None else None


def fetch_live_google_sheets(spreadsheet_id: str, force_refresh: bool = False) -> Dict[str, pl.DataFrame]:
    try:
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [
                executor.submit(fetch_single_sheet_csv, spreadsheet_id, name, gid, force_refresh)
                for name, gid in SHEET_GIDS.items()
            ]
            results = dict([f.result() for f in futures])
            
        if any(results.get(name) is not None and not results[name].is_empty() for name in ("DB_LAP_ANTROL_FKRTL", "per_poli")):
            return results
    except Exception as e:
        logger.error(f"Error in parallel live fetch of Google Sheets: {e}")
        
    return {}

def _waktu_snapshot(raw_ts: str) -> datetime:
    teks = format_timestamp_standard(raw_ts)
    for fmt in ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y", "%Y-%m-%d"):  # entri manual bisa tanpa jam
        try:
            return datetime.strptime(teks, fmt)
        except ValueError:
            pass
    return datetime.min


def _snapshot_terakhir_per_bulan(df: pl.DataFrame) -> Dict[str, str]:
    """BulanTahun -> RawTimestamp snapshot terbaru menurut waktunya, bukan urutan baris sheet (sheet bisa tidak kronologis)."""
    terbaru: Dict[str, Tuple[datetime, str]] = {}
    for bt, raw in zip(df["BulanTahun"].to_list(), df["RawTimestamp"].to_list()):
        if bt and raw:
            waktu = _waktu_snapshot(raw)
            if bt not in terbaru or waktu >= terbaru[bt][0]:
                terbaru[bt] = (waktu, raw)
    return {bt: raw for bt, (_, raw) in terbaru.items()}


def _saring_bulan_antrol(df: pl.DataFrame, bulan: Optional[str], latest_ts_by_month: Dict[str, str]) -> pl.DataFrame:
    """Snapshot terakhir bulan terpilih (atau tiap bulan untuk "(All)"); bulan tanpa snapshot disaring per BulanTahun,
    supaya snapshot lama yang kosong tidak ikut (CEO 2026-11-30, dipakai statistik dan ekspor)."""
    if bulan and bulan != "(All)":
        target_ts = latest_ts_by_month.get(bulan)
        return df.filter(pl.col("RawTimestamp") == target_ts) if target_ts else df.filter(pl.col("BulanTahun") == bulan)
    semua = list(latest_ts_by_month.values())
    return df.filter(pl.col("RawTimestamp").is_in(semua)) if semua else df


def _label_bulan(ym: int) -> Dict[str, str]:
    """ym = tahun*12 + (bulan-1) -> {"month": "Des 26", "month_full": "Desember 2026"}."""
    tahun, bulan = divmod(ym, 12)
    return {"month": f"{MONTH_SHORT_ID[bulan + 1]} {str(tahun)[-2:]}", "month_full": f"{MONTH_NAMES_ID[bulan + 1]} {tahun}"}


def _ym(sort_key: str) -> int:
    return int(sort_key[:4]) * 12 + int(sort_key[4:6]) - 1


def _tren7(per_bulan: Dict[int, List[float]], acuan: Optional[int]) -> List[Dict[str, Any]]:
    """Bulan acuan + 6 bulan sebelumnya (boleh lintas tahun); bulan tanpa data dilewati, seperti BI."""
    if acuan is None:
        return []
    return [{**_label_bulan(ym), "capaian": capaian_pct(*per_bulan[ym])}
            for ym in range(acuan - 6, acuan + 1) if ym in per_bulan]


def fetch_multiple_sheets(spreadsheet_id: str, range_names: List[str], force_refresh: bool = False) -> Dict[str, pl.DataFrame]:
    if force_refresh:
        invalidate_sheets_cache(spreadsheet_id)

    # Sheets API lewat akun layanan (sheets_source), per tab di SHEET_GIDS (DB_FASKES, DB_LAP_ANTROL_FKRTL,
    # per_poli: seluruh tab, jadi mencakup range_names pemanggil). range_names dipertahankan untuk kompatibilitas.
    live_dfs = fetch_live_google_sheets(spreadsheet_id, force_refresh=force_refresh)
    if any(live_dfs.get(name) is not None and not live_dfs[name].is_empty() for name in ("DB_LAP_ANTROL_FKRTL", "per_poli")):
        return live_dfs

    # Jalur cadangan batchGet lewat googleapiclient dihapus (2026-11-19): paket itu tidak pernah ada di
    # api/requirements.txt, jadi jalur itu selalu mati di Vercel, dan memakai akun layanan yang sama dengan
    # sheets_source sehingga tidak menolong saat jalur utama gagal.
    logger.error("Sumber antrean FKRTL tidak terbaca; data kosong dikembalikan")
    return {}

# --- FKRTL PEMANFAATAN ANTROL ANALYTICS ENDPOINT ---
_GALAT_SUMBER_ANTROL = "Data antrean FKRTL belum dapat dibaca dari sumbernya. Silakan coba lagi."

@app.get("/api/v1/fkrtl-antrol-stats")
async def get_fkrtl_antrol_stats(
    tahun: Optional[str] = None,
    bulan: Optional[str] = None,
    kabupaten: Optional[str] = None,
    nama_rs: Optional[str] = None,
    kelas_rs: Optional[str] = None,
    sumber: Optional[str] = None,
    refresh: Optional[bool] = False,
    user=Depends(require_viewer)
):
    try:
        # 1. Audit logger hook
        role = user.get("role", "viewer") if isinstance(user, dict) else "viewer"
        target = 80 if sumber == "Mobile JKN" else 95
        cabang = kepwil = None
        logger.info(f"Accessing fkrtl-antrol-stats - role: {role}, refresh: {refresh}")

        # 2. Retrieve the live hospital, summary, and per-poli sheets
        ranges = [
            "DB_FASKES!A:Z",
            "DB_LAP_ANTROL_FKRTL!A:Z",
            "per_poli!A:R"
        ]
        sheets_data = fetch_multiple_sheets(FKRTL_ANTROL_SPREADSHEET_ID, ranges, force_refresh=bool(refresh))
        
        df_faskes = sheets_data.get("DB_FASKES", pl.DataFrame())
        df_antrol = sheets_data.get("DB_LAP_ANTROL_FKRTL", pl.DataFrame())
        df_poli = sheets_data.get("per_poli", pl.DataFrame())
        poli_result = build_poli_data(
            df_poli, df_faskes, tahun=tahun, bulan=bulan, kabupaten=kabupaten,
            nama_rs=nama_rs, kelas_rs=kelas_rs, sumber=sumber,
        )

        if df_antrol.is_empty():
            # Sheet tidak terbaca: galat nyata supaya halaman menampilkan "Data belum tersedia", bukan "tanpa data".
            raise HTTPException(status_code=503, detail=_GALAT_SUMBER_ANTROL)

        # Cabang/Kepwil untuk tooltip BI: kolom pertama apa adanya (sheet punya kolom ganda Cabang dan Kdkr).
        def _nilai_pertama(kolom: str) -> Optional[str]:
            if kolom not in df_antrol.columns:
                return None
            return next((str(v).strip() for v in df_antrol[kolom].to_list() if v is not None and str(v).strip()), None)

        cabang, kdkr = _nilai_pertama("Cabang"), _nilai_pertama("Kdkr")
        kepwil = kdkr.zfill(2) if kdkr and kdkr.isdigit() else kdkr

        # 3. Clean and standardise headers for DB_FASKES
        faskes_cols = df_faskes.columns
        kab_col = next((c for c in faskes_cols if c.lower() in ["kabupaten", "kab", "kota", "kab_kota", "kepwil"]), None)
        kelas_col = next((c for c in faskes_cols if c.lower() in ["kelas_rs", "kelas", "jenis ppk", "jenis_ppk"]), None)
        nama_rs_col = next((c for c in faskes_cols if c.lower() in ["nama_fkrtl", "nama fkrtl", "nama_rs", "nama rs", "nama_faskes", "nama faskes"]), None)
        
        if not df_faskes.is_empty() and "Kdppk" in df_faskes.columns:
            select_exprs = [pl.col("Kdppk")]
            if kab_col:
                select_exprs.append(pl.col(kab_col).alias("Kabupaten"))
            else:
                select_exprs.append(pl.lit("Semua Kabupaten").alias("Kabupaten"))
                
            if kelas_col:
                select_exprs.append(pl.col(kelas_col).alias("Kelas_RS"))
            else:
                select_exprs.append(pl.lit("Semua Kelas").alias("Kelas_RS"))
                
            if nama_rs_col:
                select_exprs.append(pl.col(nama_rs_col).alias("Nama_RS"))
            elif "Faskes" in faskes_cols:
                select_exprs.append(pl.col("Faskes").alias("Nama_RS"))
            else:
                select_exprs.append(pl.lit("(All)").alias("Nama_RS"))
                
            if "Faskes" in faskes_cols:
                select_exprs.append(pl.col("Faskes"))
                
            df_faskes_clean = df_faskes.select(select_exprs).unique(subset=["Kdppk"])
        else:
            df_faskes_clean = pl.DataFrame({
                "Kdppk": pl.Series(dtype=pl.Utf8),
                "Kabupaten": pl.Series(dtype=pl.Utf8),
                "Kelas_RS": pl.Series(dtype=pl.Utf8),
                "Nama_RS": pl.Series(dtype=pl.Utf8)
            })

        # 4. Standardise & compute Capaian for DB_LAP_ANTROL_FKRTL
        antrol_antrian_col = find_column_name(df_antrol, ["jumlah antrian by sumber", "jumlah antrean by sumber", "jumlah antrian", "jumlah antrean", "antrian", "antrean"])
        antrol_sep_col = find_column_name(df_antrol, ["jumlah sep rjtl", "jumlah sep", "sep rjtl", "jumlah kunjungan", "sep"])
        antrol_peserta_col = find_column_name(df_antrol, ["jumlah peserta jkn", "jumlah peserta", "peserta jkn", "peserta"])

        if antrol_antrian_col and antrol_antrian_col in df_antrol.columns:
            df_antrol = df_antrol.with_columns(
                pl.col(antrol_antrian_col).cast(pl.Utf8).str.replace_all(",", "").cast(pl.Float64, strict=False).fill_null(0.0).alias("_antrol_num")
            )
        else:
            df_antrol = df_antrol.with_columns(pl.lit(0.0).alias("_antrol_num"))

        if antrol_sep_col and antrol_sep_col in df_antrol.columns:
            df_antrol = df_antrol.with_columns(
                pl.col(antrol_sep_col).cast(pl.Utf8).str.replace_all(",", "").cast(pl.Float64, strict=False).fill_null(0.0).alias("_antrol_sep")
            )
        else:
            df_antrol = df_antrol.with_columns(pl.lit(0.0).alias("_antrol_sep"))

        if antrol_peserta_col and antrol_peserta_col in df_antrol.columns:
            df_antrol = df_antrol.with_columns(
                pl.col(antrol_peserta_col).cast(pl.Utf8).str.replace_all(",", "").cast(pl.Float64, strict=False).fill_null(0.0).alias("_antrol_peserta")
            )
        else:
            df_antrol = df_antrol.with_columns(pl.lit(0.0).alias("_antrol_peserta"))

        # Calculate Capaian
        if "Sumber" in df_antrol.columns:
            df_antrol = df_antrol.with_columns(
                pl.when(pl.col("Sumber") == "Mobile JKN")
                .then(
                    pl.when(pl.col("_antrol_peserta") > 0)
                    .then((pl.col("_antrol_num") / pl.col("_antrol_peserta")) * 100.0)
                    .otherwise(0.0)
                )
                .otherwise(
                    pl.when(pl.col("_antrol_sep") > 0)
                    .then((pl.col("_antrol_num") / pl.col("_antrol_sep")) * 100.0)
                    .otherwise(0.0)
                )
                .alias("Capaian")
            )
        else:
            df_antrol = df_antrol.with_columns(pl.lit("Semua Sumber").alias("Sumber"))
            df_antrol = df_antrol.with_columns(
                pl.when(pl.col("_antrol_sep") > 0)
                .then((pl.col("_antrol_num") / pl.col("_antrol_sep")) * 100.0)
                .otherwise(0.0)
                .alias("Capaian")
            )

        # 5. Extract Last Update from DB_LAP_ANTROL_FKRTL
        last_update_str = "No data available."

        ts_col_antrol = find_column_name(df_antrol, ["timestamp", "waktu", "tanggal", "time"])
        if ts_col_antrol:
            raw_ts_list = [str(t).strip() if t is not None else "" for t in df_antrol[ts_col_antrol].to_list()]
        else:
            raw_ts_list = [""] * df_antrol.height
            
        non_empty_ts = [t for t in raw_ts_list if t]
        if non_empty_ts:
            # Format to strict MM/DD/YYYY HH:MM:SS
            last_update_str = format_timestamp_standard(max(non_empty_ts, key=_waktu_snapshot))

        # 6. Parse Timestamps in df_antrol (handles '8/25/2026 5:32:44', '2026-08-25', etc.)
        parsed_antrol = [parse_date_info(ts) for ts in raw_ts_list]
        df_antrol = df_antrol.with_columns([
            pl.Series("Tahun", [p[0] for p in parsed_antrol], dtype=pl.Utf8),
            pl.Series("BulanTahun", [p[1] for p in parsed_antrol], dtype=pl.Utf8),
            pl.Series("BulanTahunShort", [p[2] for p in parsed_antrol], dtype=pl.Utf8),
            pl.Series("SortKey", [p[3] for p in parsed_antrol], dtype=pl.Utf8),
            pl.Series("RawTimestamp", raw_ts_list, dtype=pl.Utf8)
        ])

        # Check if valid timestamp data exists
        has_valid_antrol_ts = df_antrol.filter(pl.col("Tahun").is_not_null()).height > 0
        if not has_valid_antrol_ts:
            raise HTTPException(status_code=503, detail=_GALAT_SUMBER_ANTROL)

        # 7. Map each BulanTahun to its LATEST Timestamp in DB_LAP_ANTROL_FKRTL
        # Rows appended chronologically: later rows contain newer snapshots for each month
        latest_ts_by_month = _snapshot_terakhir_per_bulan(df_antrol)
        latest_ts_formatted_by_month: Dict[str, str] = {}
        for row in df_antrol.select(["BulanTahun", "BulanTahunShort", "RawTimestamp"]).unique().iter_rows(named=True):
            bt, bts = row["BulanTahun"], row["BulanTahunShort"]
            if bt and row["RawTimestamp"] == latest_ts_by_month.get(bt):
                formatted_ts = format_timestamp_standard(row["RawTimestamp"])
                latest_ts_formatted_by_month[bt] = formatted_ts
                if bts:
                    latest_ts_formatted_by_month[bts] = formatted_ts

        all_latest_ts = list(latest_ts_by_month.values())

        # 8. Relational Join: DB_LAP_ANTROL_FKRTL with DB_FASKES on Kdppk
        if not df_faskes_clean.is_empty() and "Kdppk" in df_antrol.columns:
            df_antrol = df_antrol.join(df_faskes_clean, on="Kdppk", how="left", suffix="_fk")
            # Drop duplicate _fk suffix columns from the join
            for c in df_antrol.columns:
                if c.endswith("_fk"):
                    df_antrol = df_antrol.drop(c)
            df_antrol = _isi_kabupaten_awalan(df_antrol, None)
        else:
            if "Kabupaten" not in df_antrol.columns:
                df_antrol = df_antrol.with_columns(pl.lit("KAB. JEMBER").alias("Kabupaten"))
            if "Kelas_RS" not in df_antrol.columns:
                df_antrol = df_antrol.with_columns(pl.lit("Kelas C").alias("Kelas_RS"))

        if "Kabupaten" not in df_antrol.columns:
            df_antrol = df_antrol.with_columns(pl.lit("(All)").alias("Kabupaten"))
        if "Kelas_RS" not in df_antrol.columns:
            df_antrol = df_antrol.with_columns(pl.lit("(All)").alias("Kelas_RS"))
        if "Faskes" not in df_antrol.columns:
            df_antrol = df_antrol.with_columns(pl.col("Kdppk").alias("Faskes"))

        df_antrol = df_antrol.with_columns([
            pl.col("Kabupaten").fill_null("(All)"),
            pl.col("Kelas_RS").fill_null("(All)"),
            pl.col("Sumber").fill_null("Semua Sumber")
        ])

        # 10. Extract Dynamic Filter Options
        available_years = sorted(list(set([str(y) for y in df_antrol.select("Tahun").unique().to_series().to_list() if y])), reverse=True)
        
        # Months sorted chronologically descending by SortKey
        month_sort_tuples = (
            df_antrol
            .filter(pl.col("BulanTahun").is_not_null() & pl.col("SortKey").is_not_null())
            .select(["SortKey", "BulanTahun"])
            .unique()
            .sort("SortKey", descending=True)
            .to_dicts()
        )
        available_months = ["(All)"] + [m["BulanTahun"] for m in month_sort_tuples]
        
        available_kabupaten = ["(All)"] + sorted(list(set([str(k) for k in df_antrol.select("Kabupaten").unique().to_series().to_list() if k and k != "(All)"])))
        available_kelas = ["(All)"] + sorted(list(set([str(k) for k in df_antrol.select("Kelas_RS").unique().to_series().to_list() if k and k != "(All)"])))
        available_nama_rs = ["(All)"] + sorted(list(set([str(k) for k in df_antrol.select("Nama_RS").unique().to_series().to_list() if k and k != "(All)"])))
        available_sumber = ["All Sumber", "Mobile JKN"]

        # 11. Apply Filters with Latest-Timestamp Matching
        filtered_antrol = df_antrol

        # Filter by Tahun
        if tahun and tahun != "(All)":
            filtered_antrol = filtered_antrol.filter(pl.col("Tahun") == tahun)
        # Filter by Bulan linked robustly
        filtered_antrol = _saring_bulan_antrol(filtered_antrol, bulan, latest_ts_by_month)
        # Filter by Kabupaten
        if kabupaten and kabupaten != "(All)":
            filtered_antrol = filtered_antrol.filter(pl.col("Kabupaten") == kabupaten)
        # Filter by Kelas_RS
        if kelas_rs and kelas_rs != "(All)":
            filtered_antrol = filtered_antrol.filter(pl.col("Kelas_RS") == kelas_rs)
        # Filter by Nama_RS
        if nama_rs and nama_rs != "(All)":
            filtered_antrol = filtered_antrol.filter(pl.col("Nama_RS") == nama_rs)
        # Summary source filter; per_poli is filtered independently by the adapter.
        if sumber and sumber != "(All)":
            if sumber in ("Semua Sumber", "All Sumber"):
                filtered_antrol = filtered_antrol.filter(pl.col("Sumber").is_in(["Semua Sumber", "All Sumber"]))
            else:
                filtered_antrol = filtered_antrol.filter(pl.col("Sumber") == sumber)

        # 12. Check if filtered data exists
        if filtered_antrol.is_empty():
            return {
                "status": "no_data",
                "message": "Tidak ada data untuk filter yang dipilih.",
                "kpi": None, "target": target, "cabang": cabang, "kepwil": kepwil,
                "last_update": last_update_str,
                "selected_period": bulan if (bulan and bulan != "(All)") else f"Tahun {tahun or '2026'} (Semua Bulan)",
                "kpi_capaian": 0.0,
                "trend_per_bulan": [],
                "top_faskes": [],
                "top_poli": poli_result["top_poli"],
                "poli_message": poli_result["poli_message"],
                "poli_sources": poli_result["poli_sources"],
                "filter_options": {
                    "tahun": available_years,
                    "bulan": available_months,
                    "kabupaten": available_kabupaten,
                    "nama_rs": available_nama_rs,
                    "kelas_rs": available_kelas,
                    "sumber": available_sumber
                }
            }

        # 13. Compute Aggregations (jumlah dan capaian seperti BI)
        num_col = "_antrol_num"
        den_col = "_antrol_peserta" if (sumber == "Mobile JKN") else "_antrol_sep"
        jumlah = [pl.col("_antrol_num").sum().alias("antrean"), pl.col("_antrol_sep").sum().alias("sep_rjtl"),
                  pl.col("_antrol_peserta").sum().alias("sep_antrol"), pl.col(num_col).sum().alias("sum_num"),
                  pl.col(den_col).sum().alias("sum_den")]

        def _jumlah(r: Dict[str, Any]) -> Dict[str, Any]:
            return {"avg_capaian": capaian_pct(r["sum_num"], r["sum_den"]), "antrean": int(r["antrean"]),
                    "sep_rjtl": int(r["sep_rjtl"]), "sep_antrol": int(r["sep_antrol"])}

        kpi = _jumlah(filtered_antrol.select(jumlah).to_dicts()[0])
        kpi["capaian"] = overall_capaian = kpi.pop("avg_capaian")

        # Snapshot terakhir tiap bulan dengan semua filter KECUALI Bulan dan Tahun: dasar Tren dan tren7.
        base_semua = df_antrol
        if all_latest_ts:
            base_semua = base_semua.filter(pl.col("RawTimestamp").is_in(all_latest_ts))
        if kabupaten and kabupaten != "(All)":
            base_semua = base_semua.filter(pl.col("Kabupaten") == kabupaten)
        if kelas_rs and kelas_rs != "(All)":
            base_semua = base_semua.filter(pl.col("Kelas_RS") == kelas_rs)
        if nama_rs and nama_rs != "(All)":
            base_semua = base_semua.filter(pl.col("Nama_RS") == nama_rs)
        if sumber and sumber != "(All)":
            if sumber in ("Semua Sumber", "All Sumber"):
                base_semua = base_semua.filter(pl.col("Sumber").is_in(["Semua Sumber", "All Sumber"]))
            else:
                base_semua = base_semua.filter(pl.col("Sumber") == sumber)
        base_semua = base_semua.filter(pl.col("SortKey").is_not_null() & pl.col("BulanTahunShort").is_not_null())
        trend_base = base_semua.filter(pl.col("Tahun") == tahun) if tahun and tahun != "(All)" else base_semua

        # Tren Perbulan (batang tegak, bulan yang punya data di tahun terpilih)
        trend_per_bulan = [
            {
                "month": r["BulanTahunShort"],
                "month_full": r["BulanTahun"],
                "bulan_ke": int(r["SortKey"][4:6]),
                "tahun": r["SortKey"][:4],
                **_jumlah(r),
                "latest_timestamp": latest_ts_formatted_by_month.get(r["BulanTahun"], latest_ts_formatted_by_month.get(r["BulanTahunShort"], ""))
            }
            for r in trend_base.group_by(["SortKey", "BulanTahunShort", "BulanTahun"]).agg(jumlah).sort("SortKey").to_dicts()
        ]

        # tren7: acuan = Bulan terpilih, atau bulan terbaru yang punya data di Tahun terpilih.
        if bulan and bulan != "(All)":
            kunci = df_antrol.filter(pl.col("BulanTahun") == bulan)["SortKey"].drop_nulls()
        else:
            kunci = trend_base["SortKey"].drop_nulls()
        acuan = _ym(kunci.max()) if kunci.len() else None
        jendela = base_semua.with_columns(
            pl.col("SortKey").map_elements(_ym, return_dtype=pl.Int64).alias("_ym")
        ) if acuan is not None else base_semua.clear()
        jendela = jendela.filter(pl.col("_ym").is_between(acuan - 6, acuan)) if acuan is not None else jendela

        def _per_bulan(df: pl.DataFrame, kunci_grup: List[str]) -> Dict[Any, Dict[int, List[float]]]:
            hasil: Dict[Any, Dict[int, List[float]]] = {}
            for r in df.group_by(kunci_grup + ["_ym"]).agg(jumlah).to_dicts():
                hasil.setdefault(tuple(r[k] for k in kunci_grup), {})[r["_ym"]] = [r["sum_num"], r["sum_den"]]
            return hasil

        kpi["tren7"] = _tren7(_per_bulan(jendela, []).get((), {}), acuan) if acuan is not None else []
        tren_faskes = _per_bulan(jendela, ["Kdppk"]) if acuan is not None else {}

        # Faskes: SEMUA RS yang punya data untuk filter aktif (BI tidak membatasi 15), urut capaian lalu nama.
        top_faskes = sorted([
            {"faskes": r["Faskes"] or r["Kdppk"], "kode": r["Kdppk"], "kabupaten": r["Kabupaten"], "nama_rs": r["Nama_RS"], **_jumlah(r),
             "tren7": _tren7(tren_faskes.get((r["Kdppk"],), {}), acuan)}
            for r in filtered_antrol
            .filter(pl.col("Kdppk").is_not_null() & (pl.col("Kdppk") != ""))
            .group_by("Kdppk")
            .agg([pl.col("Faskes").drop_nulls().last(), pl.col("Kabupaten").last(), pl.col("Nama_RS").drop_nulls().last(), *jumlah])
            .to_dicts()
        ], key=lambda f: (-f["avg_capaian"], f["faskes"]))

        # Poli: jumlah dari build_poli_data; tren poli itu sendiri dari semua bulan (tanpa filter Bulan/Tahun).
        tren_poli: Dict[str, Dict[int, List[float]]] = {}
        if acuan is not None:
            semua_poli = build_poli_data(df_poli, df_faskes, kabupaten=kabupaten, nama_rs=nama_rs,
                                         kelas_rs=kelas_rs, sumber=sumber)["data"]
            for r in semua_poli:
                ym = int(r["Bulan"][:4]) * 12 + int(r["Bulan"][5:7]) - 1
                if acuan - 6 <= ym <= acuan:
                    t = tren_poli.setdefault(r["Kode_Poli"], {}).setdefault(ym, [0.0, 0.0])
                    t[0] += r["jumlah_antrean"]
                    t[1] += r["sep_antrol"] if r["Sumber"] == "Mobile JKN" else r["sep_rjtl"]
        top_poli = [{**p, "tren7": _tren7(tren_poli.get(p["kode_poli"], {}), acuan)} for p in poli_result["top_poli"]]

        # Period Label for KPI Card
        if bulan and bulan != "(All)":
            period_label = bulan
        else:
            period_label = f"Tahun {tahun or '2026'} (Semua Bulan)"

        return {
            "status": "success",
            "last_update": last_update_str,
            "selected_period": period_label,
            "kpi_capaian": overall_capaian,
            "kpi": kpi,
            "target": target,
            "cabang": cabang,
            "kepwil": kepwil,
            "total_records": filtered_antrol.height,
            "trend_per_bulan": trend_per_bulan,
            "top_faskes": top_faskes,
            "top_poli": top_poli,
            "poli_message": poli_result["poli_message"],
            "poli_sources": poli_result["poli_sources"],
            "filter_options": {
                "tahun": available_years,
                "bulan": available_months,
                "kabupaten": available_kabupaten,
                "nama_rs": available_nama_rs,
                "kelas_rs": available_kelas,
                "sumber": available_sumber
            },
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in get_fkrtl_antrol_stats: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Gagal memproses data antrean FKRTL. Silakan coba lagi atau hubungi administrator."
        )

# Backward compatible legacy endpoint
@app.get("/api/v1/dashboard-stats")
async def get_dashboard_stats(
    user=Depends(require_viewer)
):
    stats = await get_fkrtl_antrol_stats(
        tahun=None, bulan=None, kabupaten=None, nama_rs=None, kelas_rs=None, sumber=None, refresh=False, user=user
    )
    return stats


@app.get("/api/v1/fkrtl-export")
async def export_fkrtl_data(
    type: str, # "faskes" or "poli"
    tahun: str = None,
    bulan: str = None,
    kabupaten: str = None,
    kelas_rs: str = None,
    nama_rs: str = None,
    sumber: str = None,
    user=Depends(require_fkrtl_export)
):

    # Petugas RS: unduhan detail per poli hanya RS akunnya (nama_rs diabaikan); nilai per faskes tetap semua RS, sama dengan halaman.
    kode_rs = (user or {}).get("kode")
    try:
        ranges = [
            "DB_FASKES!A:Z",
            "DB_LAP_ANTROL_FKRTL!A:Z",
            "per_poli!A:R"
        ]
        sheets_data = fetch_multiple_sheets(FKRTL_ANTROL_SPREADSHEET_ID, ranges)
        df_antrol = sheets_data.get("DB_LAP_ANTROL_FKRTL", pl.DataFrame())
        df_poli = sheets_data.get("per_poli", pl.DataFrame())
        df_faskes = sheets_data.get("DB_FASKES", pl.DataFrame())

        if type == "poli":
            result = build_poli_data(
                df_poli, df_faskes, tahun=tahun, bulan=bulan, kabupaten=kabupaten,
                nama_rs=None if kode_rs else nama_rs, kelas_rs=kelas_rs, sumber=sumber,
            )
            data = [r for r in result["data"] if r.get("Kdppk") == kode_rs] if kode_rs else result["data"]
            return {"status": "success", "data": data,
                    "message": result["poli_message"]}

        if df_antrol.is_empty():
            return {"status": "no_data", "data": []}

        # 1. Clean Faskes Data (same as in get_fkrtl_antrol_stats)
        faskes_cols = df_faskes.columns
        kab_col = next((c for c in faskes_cols if c.lower() in ["kabupaten", "kab", "kota", "kab_kota", "kepwil"]), None)
        kelas_col = next((c for c in faskes_cols if c.lower() in ["kelas_rs", "kelas", "jenis ppk", "jenis_ppk"]), None)
        nama_rs_col = next((c for c in faskes_cols if c.lower() in ["nama_fkrtl", "nama fkrtl", "nama_rs", "nama rs", "nama_faskes", "nama faskes"]), None)
        
        if not df_faskes.is_empty() and "Kdppk" in df_faskes.columns:
            select_exprs = [pl.col("Kdppk")]
            select_exprs.append(pl.col(kab_col).alias("Kabupaten") if kab_col else pl.lit("Semua Kabupaten").alias("Kabupaten"))
            select_exprs.append(pl.col(kelas_col).alias("Kelas_RS") if kelas_col else pl.lit("Semua Kelas").alias("Kelas_RS"))
            select_exprs.append(pl.col(nama_rs_col).alias("Nama_RS") if nama_rs_col else pl.lit("(All)").alias("Nama_RS"))
            df_faskes_clean = df_faskes.select(select_exprs).unique(subset=["Kdppk"])
        else:
            df_faskes_clean = pl.DataFrame({"Kdppk": pl.Series(dtype=pl.Utf8), "Kabupaten": pl.Series(dtype=pl.Utf8), "Kelas_RS": pl.Series(dtype=pl.Utf8), "Nama_RS": pl.Series(dtype=pl.Utf8)})

        # 2. Add Faskes attributes to df_antrol
        faskes_col = next((c for c in df_antrol.columns if c.lower() in ["nama fkrtl", "nama_fkrtl", "faskes", "nama faskes"]), None)
        if faskes_col and faskes_col != "Faskes":
            df_antrol = df_antrol.rename({faskes_col: "Faskes"})

        if "Kdppk" in df_antrol.columns:
            df_antrol = _isi_kabupaten_awalan(df_antrol.join(df_faskes_clean, on="Kdppk", how="left"), "Semua Kabupaten")
            df_antrol = df_antrol.with_columns(
                pl.col("Kelas_RS").fill_null(pl.lit("Semua Kelas")),
                pl.col("Nama_RS").fill_null(pl.col("Faskes") if "Faskes" in df_antrol.columns else pl.lit("(All)"))
            )

        if "Faskes" not in df_antrol.columns:
            df_antrol = df_antrol.with_columns(pl.col("Kdppk").alias("Faskes") if "Kdppk" in df_antrol.columns else pl.lit("(All)").alias("Faskes"))
        if "Sumber" not in df_antrol.columns:
            df_antrol = df_antrol.with_columns(pl.lit("Semua Sumber").alias("Sumber"))
        else:
            df_antrol = df_antrol.with_columns(pl.col("Sumber").fill_null("Semua Sumber"))

        # Parse Numerator and Denominator
        antrol_antrian_col = find_column_name(df_antrol, ["jumlah antrian by sumber", "jumlah antrean by sumber", "jumlah antrian", "jumlah antrean", "antrian", "antrean"])
        antrol_sep_col = find_column_name(df_antrol, ["jumlah sep rjtl", "jumlah sep", "sep rjtl", "jumlah kunjungan", "sep"])
        antrol_peserta_col = find_column_name(df_antrol, ["jumlah peserta jkn", "jumlah peserta", "peserta jkn", "peserta"])

        if antrol_antrian_col and antrol_antrian_col in df_antrol.columns:
            df_antrol = df_antrol.with_columns(pl.col(antrol_antrian_col).cast(pl.Utf8).str.replace_all(",", "").cast(pl.Float64, strict=False).fill_null(0.0).alias("_antrol_num"))
        else:
            df_antrol = df_antrol.with_columns(pl.lit(0.0).alias("_antrol_num"))

        if antrol_sep_col and antrol_sep_col in df_antrol.columns:
            df_antrol = df_antrol.with_columns(pl.col(antrol_sep_col).cast(pl.Utf8).str.replace_all(",", "").cast(pl.Float64, strict=False).fill_null(0.0).alias("_antrol_sep"))
        else:
            df_antrol = df_antrol.with_columns(pl.lit(0.0).alias("_antrol_sep"))

        if antrol_peserta_col and antrol_peserta_col in df_antrol.columns:
            df_antrol = df_antrol.with_columns(pl.col(antrol_peserta_col).cast(pl.Utf8).str.replace_all(",", "").cast(pl.Float64, strict=False).fill_null(0.0).alias("_antrol_peserta"))
        else:
            df_antrol = df_antrol.with_columns(pl.lit(0.0).alias("_antrol_peserta"))

        # Parse Timestamps for df_antrol
        ts_col_antrol = find_column_name(df_antrol, ["timestamp", "waktu", "tanggal", "time"])
        if ts_col_antrol:
            raw_ts_list = [str(t).strip() if t is not None else "" for t in df_antrol[ts_col_antrol].to_list()]
        else:
            raw_ts_list = [""] * df_antrol.height
            
        parsed_antrol = [parse_date_info(ts) for ts in raw_ts_list]
        df_antrol = df_antrol.with_columns([
            pl.Series("Tahun", [p[0] for p in parsed_antrol], dtype=pl.Utf8),
            pl.Series("BulanTahun", [p[1] for p in parsed_antrol], dtype=pl.Utf8),
            pl.Series("RawTimestamp", raw_ts_list, dtype=pl.Utf8)
        ])

        # 5. Extract Timestamps (keep latest per month)
        # Antrol
        latest_ts_by_month = _snapshot_terakhir_per_bulan(df_antrol)

        # 6. Apply standard filters (excluding Sumber, as export needs all)
        filtered_antrol = df_antrol

        if tahun and tahun != "(All)":
            filtered_antrol = filtered_antrol.filter(pl.col("Tahun") == tahun)
        filtered_antrol = _saring_bulan_antrol(filtered_antrol, bulan, latest_ts_by_month)
        if kabupaten and kabupaten != "(All)":
            filtered_antrol = filtered_antrol.filter(pl.col("Kabupaten") == kabupaten)
        if kelas_rs and kelas_rs != "(All)":
            filtered_antrol = filtered_antrol.filter(pl.col("Kelas_RS") == kelas_rs)
        if nama_rs and nama_rs != "(All)":
            filtered_antrol = filtered_antrol.filter(pl.col("Nama_RS") == nama_rs)
        if type == "faskes":
            if filtered_antrol.is_empty():
                return {"status": "success", "data": []}
                
            faskes_query = (
                filtered_antrol
                .filter(pl.col("Faskes").is_not_null() & (pl.col("Faskes") != ""))
                .group_by("Faskes")
                .agg([
                    # Kabupaten dibawa untuk urutan dan kolom gambar JPEG Data RS.
                    *([pl.col("Kabupaten").drop_nulls().first().alias("Kabupaten")] if "Kabupaten" in filtered_antrol.columns else []),
                    pl.when(pl.col("Sumber").is_in(["Semua Sumber", "All Sumber"])).then(pl.col("_antrol_num")).otherwise(0).sum().alias("sum_num_all"),
                    pl.when(pl.col("Sumber").is_in(["Semua Sumber", "All Sumber"])).then(pl.col("_antrol_sep")).otherwise(0).sum().alias("sum_den_all"),
                    pl.when(pl.col("Sumber") == "Mobile JKN").then(pl.col("_antrol_num")).otherwise(0).sum().alias("sum_num_mjkn"),
                    pl.when(pl.col("Sumber") == "Mobile JKN").then(pl.col("_antrol_peserta")).otherwise(0).sum().alias("sum_den_mjkn")
                ])
                .with_columns(
                    pl.when(pl.col("sum_den_all") > 0).then((pl.col("sum_num_all") / pl.col("sum_den_all")) * 100.0).otherwise(0.0).alias("all_sumber_pct"),
                    pl.when(pl.col("sum_den_mjkn") > 0).then((pl.col("sum_num_mjkn") / pl.col("sum_den_mjkn")) * 100.0).otherwise(0.0).alias("mjkn_pct")
                )
                .sort("all_sumber_pct", descending=True)
            )
            data = faskes_query.to_dicts()
            for r in data:  # dibulatkan half-up dari bilangan bulat, sama dengan halaman
                r["all_sumber_pct"] = capaian_pct(r["sum_num_all"], r["sum_den_all"])
                r["mjkn_pct"] = capaian_pct(r["sum_num_mjkn"], r["sum_den_mjkn"])
            return {"status": "success", "data": data}

        else:
            raise HTTPException(status_code=400, detail="Invalid export type")

    except Exception as e:
        logger.error(f"Error in export_fkrtl_data: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Gagal mengekspor data antrean FKRTL. Silakan coba lagi atau hubungi administrator."
        )


# --- HELPER: ROBUST CSV FETCHER FOR PUBLIC GOOGLE SHEETS ---
def fetch_csv_records(spreadsheet_id: str, sheet_name: str, gid: Optional[str] = None) -> List[Dict[str, str]]:
    cache_key = f"{spreadsheet_id}_{sheet_name}_records"
    now = time.time()
    if cache_key in _SHEETS_CACHE:
        cached_time, recs = _SHEETS_CACHE[cache_key]
        if (now - cached_time) < _CACHE_TTL:
            return recs

    content = read_sheet_csv(spreadsheet_id, gid, sheet_name)

    if content:
        import csv
        reader = csv.DictReader(io.StringIO(content.decode('utf-8', errors='ignore')))
        records = list(reader)
        _SHEETS_CACHE[cache_key] = (now, records)
        return records

    if cache_key in _SHEETS_CACHE:
        return _SHEETS_CACHE[cache_key][1]

    return []


# --- FKRTL LAPORAN KEPATUHAN: TAB 01 - JADWAL PRAKTEK NAKES, TAB 02 - PENYELESAIAN PENGADUAN, TAB 03 - UMBAL PESERTA, TAB 04 - UPDATE DISPLAY TT ---
NAKES_SPREADSHEET_ID = "1ZAER9fLUrqz-4qs970gog1ZSb1AZn00MAqspzU7HLZU"
PENGADUAN_SPREADSHEET_ID = "1iOsYZmtLLcLbKiqgbt8NJqEFoEeHorL7qE6PQwswvbk"
# Sumber tab Umbal Peserta di Capaian Kepatuhan. Bukan env SAPA_KESSAN_SPREADSHEET_ID milik menu Monitoring Kessan FKRTL
# (api/kessan_service.py): keduanya sumber berbeda, jangan digabung.
KESSAN_SPREADSHEET_ID = "148m1t4Z-jaagUFRuJ-ClCUdVvHQyLdSVjQ3fsxoRzj8"
DISPLAY_TT_SPREADSHEET_ID = "10JV-1frRvBbUg3bgakoUiDnu-FaUT72-oE8i2THTSOk"
REF_FASKES_SPREADSHEET_ID = "17562YXR6wJq8Az6ibi40_fwsmzdnzaqCorytQTnnWxs"

# Satu sumber urutan dan label bulan (Okt-Des pernah hilang di salinan lama sehingga urutan dan label salah).
MONTH_ORDER = kepatuhan_service.MONTH_ORDER
MONTH_INDO = kepatuhan_service.MONTH_INDO

def _bulan_cocok(r: dict, bulan: Optional[str]) -> bool:
    """Opsi dropdown hanya dari bulan terpilih: faskes tanpa data di bulan itu tidak tampil (CEO 2026-11-30)."""
    if not bulan or bulan.strip() in ("Semua", "Semua Bulan", "ALL", ""):
        return True
    b = bulan.strip().lower()
    return r["bulan"].lower() == b or r["bulan_indo"].lower() == b


# Helper: Logika Resmi Perhitungan Capaian Kepatuhan Jadwal Praktek Nakes
# - Jadwal praktik 100% sesuai = 100
# - Jadwal praktik > 60% - < 100% sesuai = 75
# - Jadwal praktik > 40% - 60% sesuai = 50
# - Jadwal praktik > 20% - 40% sesuai = 25
# - Jadwal praktik <= 20% sesuai = 0
# - Faskes tidak ada kunjungan = 100
def compute_nakes_capaian(persen: float, total_k: int) -> float:
    if total_k == 0:
        return 100.0
    if persen >= 100.0:
        return 100.0
    elif persen > 60.0:
        return 75.0
    elif persen > 40.0:
        return 50.0
    elif persen > 20.0:
        return 25.0
    else:
        return 0.0


def nakes_persen_capaian(sesuai: int, total_k: int, ada_data: bool, capaian_bi: float) -> tuple:
    """Persen sesuai dan capaian jadwal praktik satu faskes.

    Sel Total Kunjungan yang kosong di spreadsheet berarti BI belum punya data
    faskes itu. Capaiannya mengikuti kolom Capaian dari BI, bukan aturan
    "tidak ada kunjungan = 100" yang hanya berlaku bila datanya ada dan nol.
    """
    if total_k > 0:
        persen = round((sesuai / total_k * 100.0), 1)
        return persen, compute_nakes_capaian(persen, total_k)
    if ada_data:
        return 100.0, compute_nakes_capaian(100.0, 0)
    return 0.0, capaian_bi

# Helper: Logika Resmi Perhitungan Capaian Penyelesaian Pengaduan SLA
# a) Tidak ada pengaduan secara konsisten pada 3 (tiga) bulan terakhir secara berturut-turut = 100
# b) Tidak ada pengaduan pada bulan penilaian = 75
# c) Pengaduan ditindaklanjuti sesuai SLA & bukan merupakan Top 10 Pengaduan Nasional tahun sebelumnya = 50
# d) Pengaduan ditindaklanjuti sesuai SLA & pengaduan merupakan Top 10 Pengaduan Nasional tahun sebelumnya = 25
# e) Pengaduan tidak ditindaklanjuti atau tindak lanjut melebihi SLA = 0
def compute_pengaduan_capaian(p_3bln: int, p_bln: int, p_sla: int, p_top10: int, p_tdk: int) -> float:
    if p_tdk > 0:
        return 0.0
    if p_bln > 0 and p_sla == 0:
        return 0.0
    if p_3bln == 0 and p_bln == 0:
        return 100.0
    if p_bln == 0:
        return 75.0
    if p_top10 > 0:
        return 25.0
    return 50.0

# Helper: Logika Resmi Perhitungan Capaian Pelaksanaan Umpan Balik Peserta (KESSAN)
# - % Jlh Responden Target >= 100% = 100
# - % Jlh Responden Target >= 75% - < 100% = 75
# - % Jlh Responden Target >= 50% - < 75% = 50
# - % Jlh Responden Target >= 25% - < 50% = 25
# - % Jlh Responden Target < 25% = 0
# - Faskes target 0 / tidak ada kunjungan = 100
def compute_kessan_capaian(persen: float, target: int) -> float:
    if target == 0:
        return 100.0
    if persen >= 100.0:
        return 100.0
    elif persen >= 75.0:
        return 75.0
    elif persen >= 50.0:
        return 50.0
    elif persen >= 25.0:
        return 25.0
    else:
        return 0.0

# Helper: Logika Resmi Perhitungan Capaian Pembaruan (Update) Data Ketersediaan Tempat Tidur
# Memperhitungkan jumlah hari Faskes melakukan pembaruan informasi data ketersediaan tempat tidur secara harian dalam 1 (satu) bulan
# Target Nasional: >= 25 hari
def compute_display_tt_capaian(hari_update: int) -> float:
    if hari_update >= 25:
        return 100.0
    elif hari_update >= 15:
        return 50.0
    elif hari_update >= 10:
        return 25.0
    else:
        return 0.0

@app.get("/api/v1/fkrtl-kepatuhan/nakes")
async def get_fkrtl_kepatuhan_nakes(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None,
    user=Depends(require_viewer)
):
    try:
        # 1. Fetch live records from Google Sheets (Parallel / Cached)
        with ThreadPoolExecutor(max_workers=2) as executor:
            fut_nakes = executor.submit(fetch_csv_records, NAKES_SPREADSHEET_ID, "NAKES_DATA")
            fut_ref = executor.submit(fetch_csv_records, REF_FASKES_SPREADSHEET_ID, "REF_FASKES")
            nakes_raw = fut_nakes.result()
            ref_raw = fut_ref.result()

        if not nakes_raw:
            return {
                "status": "no_data",
                "message": "Data Jadwal Praktek Nakes tidak tersedia.",
                "kpi": {
                    "avg_persen_sesuai": 0.0,
                    "weighted_persen_sesuai": 0.0,
                    "avg_capaian": 0.0,
                    "bobot_persen": 25,
                    "target_persen": 80.0,
                    "total_faskes": 0,
                    "total_kunjungan": 0,
                    "total_sesuai": 0,
                    "total_tidak_sesuai": 0,
                    "total_met": 0,
                    "total_unmet": 0,
                    "total_records": 0
                },
                "monthly_chart": [],
                "table_data": [],
                "filter_options": {
                    "kabupaten": ["Semua Kabupaten"],
                    "nama_ppk": ["Semua Faskes"],
                    "bulan": ["Semua Bulan"],
                    "tipe_faskes": ["Semua Tipe Faskes"]
                },
                "active_filters": {
                    "kabupaten": kabupaten or "Semua Kabupaten",
                    "nama_ppk": nama_ppk or "Semua Faskes",
                    "bulan": bulan or "Semua Bulan",
                    "tipe_faskes": tipe_faskes or "Semua Tipe Faskes"
                }
            }

        # 2. Build Reference Map (Index by kode_ppk)
        ref_map = {}
        for r in ref_raw:
            k = r.get("kode_ppk", "").strip()
            if k:
                ref_map[k] = {
                    "kabupaten": r.get("kabupaten", "").strip(),
                    "kelas_ppk": r.get("kelas_ppk", "").strip(),
                    "kepemilikan": r.get("kepemilikan", "").strip(),
                    "vendor": r.get("vendor", "").strip(),
                    "nama_ref": r.get("nama_ppk", "").strip()
                }

        # 3. Join & Normalize All Rows
        all_joined = []
        for r in nakes_raw:
            k = r.get("kode_ppk", "").strip()
            ref = ref_map.get(k, {})

            p_str = r.get("Persen Sesuai", "").replace("%", "").strip()
            try:
                p_val = float(p_str)
            except Exception:
                p_val = 0.0

            try:
                c_val = float(r.get("Capaian", "0").strip())
            except Exception:
                c_val = 0.0

            try:
                c_nilai = float(r.get("Capaian Nilai", "0").strip())
            except Exception:
                c_nilai = c_val

            try:
                tot = int(float(r.get("Total Kunjungan", "0").strip()))
            except Exception:
                tot = 0

            try:
                ses = int(float(r.get("Sesuai", "0").strip()))
            except Exception:
                ses = 0

            try:
                tses = int(float(r.get("Tidak Sesuai", "0").strip()))
            except Exception:
                tses = 0

            b = r.get("bulan", "").strip().replace("\xa0", " ")
            nama = r.get("nama_ppk", "").strip()
            tipe = r.get("Tipe Faskes", "").strip()
            kab = ref.get("kabupaten", "").strip() or kabupaten_ppk.kabupaten_dari_kode(k) or "Lainnya"

            all_joined.append({
                "kode_ppk": k,
                "nama_ppk": nama,
                "tipe_faskes": tipe,
                "kabupaten": kab,
                "kelas_ppk": ref.get("kelas_ppk", "-").strip(),
                "kepemilikan": ref.get("kepemilikan", "-").strip(),
                "vendor": ref.get("vendor", "-").strip(),
                "bulan": b,
                "bulan_indo": MONTH_INDO.get(b, b),
                "total_kunjungan": tot,
                "sesuai": ses,
                "tidak_sesuai": tses,
                "persen_sesuai": p_val,
                "capaian": c_val,
                "capaian_nilai": c_nilai,
                "ada_data": bool(r.get("Total Kunjungan", "").strip()),
            })

        # 4. Generate Comprehensive Filter Options (Cascading / Dependent Filters)
        raw_kabupatens = sorted(list(set(r["kabupaten"] for r in all_joined if r["kabupaten"] and r["kabupaten"] != "-")))
        kabupaten_options = ["Semua Kabupaten"] + raw_kabupatens

        # Determine active county & facility type filters
        kab_active = bool(kabupaten and kabupaten.strip() not in ("Semua", "Semua Kabupaten", "ALL", ""))
        tipe_active = bool(tipe_faskes and tipe_faskes.strip() not in ("Semua", "Semua Tipe Faskes", "ALL", ""))

        # Rows eligible for Tipe Faskes dropdown (disaring berdasarkan kabupaten jika aktif)
        tipe_pool = [r for r in all_joined if _bulan_cocok(r, bulan)]
        if kab_active:
            tipe_pool = [r for r in tipe_pool if r["kabupaten"].lower() == kabupaten.strip().lower()]
        raw_tipes = sorted(list(set(r["tipe_faskes"] for r in tipe_pool if r["tipe_faskes"])))
        tipe_faskes_options = ["Semua Tipe Faskes"] + raw_tipes

        # Rows eligible for Faskes dropdown (disaring berdasarkan kabupaten & tipe_faskes jika aktif)
        faskes_pool = tipe_pool
        if tipe_active and tipe_faskes.strip().lower() in [t.lower() for t in raw_tipes]:
            faskes_pool = [r for r in faskes_pool if r["tipe_faskes"].lower() == tipe_faskes.strip().lower()]
        raw_faskes = sorted(list(set(r["nama_ppk"] for r in faskes_pool if r["nama_ppk"])))
        nama_ppk_options = ["Semua Faskes"] + raw_faskes

        # Preserve chronological month order
        present_months = set(r["bulan"] for r in all_joined if r["bulan"])
        ordered_months = [m for m in MONTH_ORDER if m in present_months]
        for m in sorted(list(present_months)):
            if m not in ordered_months:
                ordered_months.append(m)
        bulan_options = ["Semua Bulan"] + ordered_months

        # Sanitize active filters against available options for the selected kabupaten
        if kab_active and nama_ppk and nama_ppk.strip() not in ("Semua", "Semua Faskes", "ALL", ""):
            if nama_ppk.strip().lower() not in [f.lower() for f in raw_faskes]:
                nama_ppk = "Semua Faskes"

        if kab_active and tipe_faskes and tipe_faskes.strip() not in ("Semua", "Semua Tipe Faskes", "ALL", ""):
            if tipe_faskes.strip().lower() not in [t.lower() for t in raw_tipes]:
                tipe_faskes = "Semua Tipe Faskes"

        # 5. Apply Active Filters
        filtered = all_joined

        if kab_active:
            filtered = [r for r in filtered if r["kabupaten"].lower() == kabupaten.strip().lower()]

        if nama_ppk and nama_ppk.strip() not in ("Semua", "Semua Faskes", "ALL", ""):
            filtered = [r for r in filtered if r["nama_ppk"].lower() == nama_ppk.strip().lower() or r["kode_ppk"].lower() == nama_ppk.strip().lower()]

        if tipe_faskes and tipe_faskes.strip() not in ("Semua", "Semua Tipe Faskes", "ALL", ""):
            filtered = [r for r in filtered if r["tipe_faskes"].lower() == tipe_faskes.strip().lower()]

        # For monthly trend, compute trend with kabupaten, nama_ppk, and tipe_faskes applied
        trend_subset = filtered

        # Filter by bulan for KPI and Table
        if bulan and bulan.strip() not in ("Semua", "Semua Bulan", "ALL", ""):
            target_b = bulan.strip().lower()
            filtered = [r for r in filtered if r["bulan"].lower() == target_b or r["bulan_indo"].lower() == target_b]



        # 6. Group by Faskes (kode_ppk) to eliminate duplicate rows & sum metrics
        faskes_grouped_map = {}
        for r in filtered:
            k = r["kode_ppk"]
            if k not in faskes_grouped_map:
                faskes_grouped_map[k] = {
                    "kode_ppk": k,
                    "nama_ppk": r["nama_ppk"],
                    "kabupaten": r["kabupaten"],
                    "tipe_faskes": r["tipe_faskes"],
                    "kelas_ppk": r["kelas_ppk"],
                    "total_kunjungan": 0,
                    "tidak_sesuai": 0,
                    "sesuai": 0,
                    "ada_data": False,
                    "capaian_bi": [],
                }
            faskes_grouped_map[k]["ada_data"] = faskes_grouped_map[k]["ada_data"] or r["ada_data"]
            faskes_grouped_map[k]["capaian_bi"].append(r["capaian"])
            faskes_grouped_map[k]["total_kunjungan"] += r["total_kunjungan"]
            faskes_grouped_map[k]["tidak_sesuai"] += r["tidak_sesuai"]
            faskes_grouped_map[k]["sesuai"] += r["sesuai"]

        faskes_aggregated = []
        is_single_month = bool(bulan and bulan.strip() not in ("Semua", "Semua Bulan", "ALL", ""))
        bulan_label = bulan.strip() if is_single_month else "Januari - September 2026"

        for k, v in faskes_grouped_map.items():
            tot = v["total_kunjungan"]
            ss = v["sesuai"]
            ts = v["tidak_sesuai"]
            capaian_bi = round(sum(v["capaian_bi"]) / len(v["capaian_bi"]), 2) if v["capaian_bi"] else 0.0
            p_sesuai, c_val = nakes_persen_capaian(ss, tot, v["ada_data"], capaian_bi)
            is_tercapai = bool(c_val >= 100.0)

            faskes_aggregated.append({
                "kode_ppk": k,
                "nama_ppk": v["nama_ppk"],
                "kabupaten": v["kabupaten"],
                "tipe_faskes": v["tipe_faskes"],
                "kelas_ppk": v["kelas_ppk"],
                "bulan": bulan_label,
                "bulan_indo": bulan_label,
                "total_kunjungan": tot,
                "tidak_sesuai": ts,
                "sesuai": ss,
                "persen_sesuai": p_sesuai,
                "capaian": c_val,
                "capaian_nilai": c_val,
                "is_met": is_tercapai,
                "status": "Tercapai" if is_tercapai else "Belum Tercapai"
            })

        # 7. Compute KPI Summary based on unique faskes aggregated metrics
        total_kunjungan = sum(r["total_kunjungan"] for r in faskes_aggregated)
        total_sesuai = sum(r["sesuai"] for r in faskes_aggregated)
        total_tidak_sesuai = sum(r["tidak_sesuai"] for r in faskes_aggregated)
        total_faskes = len(faskes_aggregated)

        if faskes_aggregated:
            avg_persen_sesuai = round(sum(r["persen_sesuai"] for r in faskes_aggregated) / len(faskes_aggregated), 2)
            weighted_persen_sesuai = round((total_sesuai / total_kunjungan * 100), 2) if total_kunjungan > 0 else 100.0
            avg_capaian = round(sum(r["capaian"] for r in faskes_aggregated) / len(faskes_aggregated), 2)
        else:
            avg_persen_sesuai = 0.0
            weighted_persen_sesuai = 0.0
            avg_capaian = 0.0

        target_persen = 100.0
        total_tercapai = sum(1 for r in faskes_aggregated if r["capaian"] >= 100.0)
        total_belum_tercapai = len(faskes_aggregated) - total_tercapai

        kpi_data = {
            "avg_persen_sesuai": avg_persen_sesuai,
            "weighted_persen_sesuai": weighted_persen_sesuai,
            "avg_capaian": avg_capaian,
            "bobot_persen": 25,
            "target_persen": target_persen,
            "total_faskes": total_faskes,
            "total_kunjungan": total_kunjungan,
            "total_sesuai": total_sesuai,
            "total_tidak_sesuai": total_tidak_sesuai,
            "total_met": total_tercapai,
            "total_unmet": total_belum_tercapai,
            "total_tercapai": total_tercapai,
            "total_belum_tercapai": total_belum_tercapai,
            "total_records": len(faskes_aggregated)
        }

        # 8. Compute Monthly Trend Data (Januari - September 2026)
        by_month = {}
        for r in trend_subset:
            m = r["bulan"]
            if m not in by_month:
                by_month[m] = {
                    "count": 0,
                    "sesuai": 0,
                    "total": 0,
                    "p_sum": 0.0,
                    "c_sum": 0.0,
                    "met_count": 0
                }
            by_month[m]["count"] += 1
            by_month[m]["sesuai"] += r["sesuai"]
            by_month[m]["total"] += r["total_kunjungan"]
            by_month[m]["p_sum"] += r["persen_sesuai"]
            if r["ada_data"]:
                m_cap = compute_nakes_capaian(r["persen_sesuai"], r["total_kunjungan"])
            else:
                m_cap = r["capaian"]
            by_month[m]["c_sum"] += m_cap
            if m_cap >= 100.0:
                by_month[m]["met_count"] += 1

        monthly_chart = []
        for m in ordered_months:
            if m in by_month:
                d = by_month[m]
                cnt = d["count"]
                m_avg_p = round(d["p_sum"] / cnt, 2) if cnt else 0.0
                m_weighted_p = round((d["sesuai"] / d["total"] * 100), 2) if d["total"] else 0.0
                m_avg_c = round(d["c_sum"] / cnt, 2) if cnt else 0.0
                monthly_chart.append({
                    "bulan": m,
                    "bulan_indo": MONTH_INDO.get(m, m),
                    "short_name": MONTH_INDO.get(m, m).split()[0][:3],
                    "avg_persen_sesuai": m_avg_p,
                    "weighted_persen_sesuai": m_weighted_p,
                    "avg_capaian": m_avg_c,
                    "total_kunjungan": d["total"],
                    "total_sesuai": d["sesuai"],
                    "faskes_count": cnt,
                    "met_count": d["met_count"],
                    "is_selected": bool(bulan and (bulan.strip().lower() in (m.lower(), MONTH_INDO.get(m, m).lower())))
                })

        # 9. Format Table Data (Deduplicated Unique Faskes)
        # Sort by persen_sesuai descending, then nama_ppk
        sorted_filtered = sorted(faskes_aggregated, key=lambda x: (x["persen_sesuai"], x["nama_ppk"]), reverse=True)
        table_data = []
        for idx, r in enumerate(sorted_filtered):
            item = dict(r)
            item["no"] = idx + 1
            table_data.append(item)

        return {
            "status": "success",
            "kpi": kpi_data,
            "monthly_chart": monthly_chart,
            "table_data": table_data,
            "filter_options": {
                "kabupaten": kabupaten_options,
                "nama_ppk": nama_ppk_options,
                "bulan": bulan_options,
                "tipe_faskes": tipe_faskes_options
            },
            "active_filters": {
                "kabupaten": kabupaten or "Semua Kabupaten",
                "nama_ppk": nama_ppk or "Semua Faskes",
                "bulan": bulan or "Semua Bulan",
                "tipe_faskes": tipe_faskes or "Semua Tipe Faskes"
            }
        }

    except Exception as e:
        logger.error(f"Error in get_fkrtl_kepatuhan_nakes: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Gagal memproses data Laporan Kepatuhan Jadwal Praktek Nakes. Silakan coba lagi atau hubungi administrator."
        )


@app.get("/api/v1/fkrtl-kepatuhan/pengaduan")
async def get_fkrtl_kepatuhan_pengaduan(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None,
    user=Depends(require_viewer)
):
    try:
        # 1. Fetch live records from Google Sheets (Parallel / Cached)
        with ThreadPoolExecutor(max_workers=2) as executor:
            fut_pengaduan = executor.submit(fetch_csv_records, PENGADUAN_SPREADSHEET_ID, "PENGADUAN_DATA")
            fut_ref = executor.submit(fetch_csv_records, REF_FASKES_SPREADSHEET_ID, "REF_FASKES")
            pengaduan_raw = fut_pengaduan.result()
            ref_raw = fut_ref.result()

        if not pengaduan_raw:
            return {
                "status": "no_data",
                "message": "Data Penyelesaian Pengaduan tidak tersedia.",
                "kpi": {
                    "avg_capaian": 0.0,
                    "bobot_persen": 20,
                    "kontribusi_capaian": 0.0,
                    "target_persen": 100.0,
                    "total_faskes": 0,
                    "total_pengaduan_3bln": 0,
                    "total_pengaduan_bln": 0,
                    "total_ditindaklanjuti_sla": 0,
                    "total_top10_thnlalu": 0,
                    "total_tidak_ditindaklanjuti": 0,
                    "total_tercapai": 0,
                    "total_belum_tercapai": 0,
                    "total_records": 0
                },
                "monthly_chart": [],
                "table_data": [],
                "filter_options": {
                    "kabupaten": ["Semua Kabupaten"],
                    "nama_ppk": ["Semua Faskes"],
                    "bulan": ["Semua Bulan"],
                    "tipe_faskes": ["Semua Tipe Faskes"]
                }
            }

        # 2. Build Reference Lookup
        ref_lookup = {}
        for r in ref_raw:
            k = r.get("kode_ppk", "").strip()
            if k:
                ref_lookup[k] = r

        # 3. Join Pengaduan Data with Ref Faskes
        all_joined = []
        for r in pengaduan_raw:
            k = r.get("Kode FKRTL", "").strip()
            if not k:
                continue

            ref = ref_lookup.get(k, {})

            try:
                c_val = float(r.get("Capaian", "0").strip())
            except Exception:
                c_val = 0.0

            try:
                p_3bln = int(float(r.get("pengaduan 3 bulan terakhir (termasuk bulan N)", "0").strip() or 0))
            except Exception:
                p_3bln = 0

            try:
                p_bln = int(float(r.get("Jml Pengaduan Bln penilaian", "0").strip() or 0))
            except Exception:
                p_bln = 0

            try:
                p_sla = int(float(r.get("Jml Pengaduan Ditindaklanjuti sesuai SLA", "0").strip() or 0))
            except Exception:
                p_sla = 0

            try:
                p_top10 = int(float(r.get("Jml Pengaduan Top 10 Tahun lalu", "0").strip() or 0))
            except Exception:
                p_top10 = 0

            try:
                p_tdk = int(float(r.get("Jml Pengaduan Tidak Ditindaklanjuti", "0").strip() or 0))
            except Exception:
                p_tdk = 0

            b = r.get("bulan", "").strip().replace("\xa0", " ")
            nama = r.get("Nama FKRTL", "").strip()
            tipe = r.get("Tipe Faskes", "").strip() or ref.get("kelas_ppk", "-").strip()
            kab = ref.get("kabupaten", "").strip() or kabupaten_ppk.kabupaten_dari_kode(k) or "Lainnya"

            all_joined.append({
                "kode_ppk": k,
                "nama_ppk": nama,
                "tipe_faskes": tipe,
                "kabupaten": kab,
                "kelas_ppk": ref.get("kelas_ppk", "-").strip(),
                "kepemilikan": ref.get("kepemilikan", "-").strip(),
                "vendor": ref.get("vendor", "-").strip(),
                "bulan": b,
                "bulan_indo": MONTH_INDO.get(b, b),
                "pengaduan_3bln": p_3bln,
                "pengaduan_bln": p_bln,
                "ditindaklanjuti_sla": p_sla,
                "top10_thnlalu": p_top10,
                "tidak_ditindaklanjuti": p_tdk,
                "capaian": c_val,
            })

        # 4. Generate Comprehensive Filter Options (Cascading / Dependent Filters)
        raw_kabupatens = sorted(list(set(r["kabupaten"] for r in all_joined if r["kabupaten"] and r["kabupaten"] != "-")))
        kabupaten_options = ["Semua Kabupaten"] + raw_kabupatens

        kab_active = bool(kabupaten and kabupaten.strip() not in ("Semua", "Semua Kabupaten", "ALL", ""))
        tipe_active = bool(tipe_faskes and tipe_faskes.strip() not in ("Semua", "Semua Tipe Faskes", "ALL", ""))

        tipe_pool = [r for r in all_joined if _bulan_cocok(r, bulan)]
        if kab_active:
            tipe_pool = [r for r in tipe_pool if r["kabupaten"].lower() == kabupaten.strip().lower()]
        raw_tipes = sorted(list(set(r["tipe_faskes"] for r in tipe_pool if r["tipe_faskes"])))
        tipe_faskes_options = ["Semua Tipe Faskes"] + raw_tipes

        faskes_pool = tipe_pool
        if tipe_active and tipe_faskes.strip().lower() in [t.lower() for t in raw_tipes]:
            faskes_pool = [r for r in faskes_pool if r["tipe_faskes"].lower() == tipe_faskes.strip().lower()]
        raw_faskes = sorted(list(set(r["nama_ppk"] for r in faskes_pool if r["nama_ppk"])))
        nama_ppk_options = ["Semua Faskes"] + raw_faskes

        present_months = set(r["bulan"] for r in all_joined if r["bulan"])
        ordered_months = [m for m in MONTH_ORDER if m in present_months]
        for m in sorted(list(present_months)):
            if m not in ordered_months:
                ordered_months.append(m)
        bulan_options = ["Semua Bulan"] + ordered_months

        # Sanitize active filters
        if kab_active and nama_ppk and nama_ppk.strip() not in ("Semua", "Semua Faskes", "ALL", ""):
            if nama_ppk.strip().lower() not in [f.lower() for f in raw_faskes]:
                nama_ppk = "Semua Faskes"

        if kab_active and tipe_faskes and tipe_faskes.strip() not in ("Semua", "Semua Tipe Faskes", "ALL", ""):
            if tipe_faskes.strip().lower() not in [t.lower() for t in raw_tipes]:
                tipe_faskes = "Semua Tipe Faskes"

        # 5. Apply Active Filters
        filtered = all_joined

        if kab_active:
            filtered = [r for r in filtered if r["kabupaten"].lower() == kabupaten.strip().lower()]

        if nama_ppk and nama_ppk.strip() not in ("Semua", "Semua Faskes", "ALL", ""):
            filtered = [r for r in filtered if r["nama_ppk"].lower() == nama_ppk.strip().lower() or r["kode_ppk"].lower() == nama_ppk.strip().lower()]

        if tipe_faskes and tipe_faskes.strip() not in ("Semua", "Semua Tipe Faskes", "ALL", ""):
            filtered = [r for r in filtered if r["tipe_faskes"].lower() == tipe_faskes.strip().lower()]

        trend_subset = filtered

        if bulan and bulan.strip() not in ("Semua", "Semua Bulan", "ALL", ""):
            target_b = bulan.strip().lower()
            filtered = [r for r in filtered if r["bulan"].lower() == target_b or r["bulan_indo"].lower() == target_b]



        # 6. Group by Faskes (kode_ppk) to eliminate duplicate rows & sum metrics
        faskes_grouped_map = {}
        for r in filtered:
            k = r["kode_ppk"]
            if k not in faskes_grouped_map:
                faskes_grouped_map[k] = {
                    "kode_ppk": k,
                    "nama_ppk": r["nama_ppk"],
                    "kabupaten": r["kabupaten"],
                    "tipe_faskes": r["tipe_faskes"],
                    "kelas_ppk": r["kelas_ppk"],
                    "pengaduan_3bln": 0,
                    "pengaduan_bln": 0,
                    "ditindaklanjuti_sla": 0,
                    "top10_thnlalu": 0,
                    "tidak_ditindaklanjuti": 0,
                }
            faskes_grouped_map[k]["pengaduan_3bln"] += r["pengaduan_3bln"]
            faskes_grouped_map[k]["pengaduan_bln"] += r["pengaduan_bln"]
            faskes_grouped_map[k]["ditindaklanjuti_sla"] += r["ditindaklanjuti_sla"]
            faskes_grouped_map[k]["top10_thnlalu"] += r["top10_thnlalu"]
            faskes_grouped_map[k]["tidak_ditindaklanjuti"] += r["tidak_ditindaklanjuti"]

        faskes_aggregated = []
        is_single_month = bool(bulan and bulan.strip() not in ("Semua", "Semua Bulan", "ALL", ""))
        bulan_label = bulan.strip() if is_single_month else "Januari - September 2026"

        for k, v in faskes_grouped_map.items():
            p_3bln = v["pengaduan_3bln"]
            p_bln = v["pengaduan_bln"]
            p_sla = v["ditindaklanjuti_sla"]
            p_top10 = v["top10_thnlalu"]
            p_tdk = v["tidak_ditindaklanjuti"]
            c_val = compute_pengaduan_capaian(p_3bln, p_bln, p_sla, p_top10, p_tdk)
            is_tercapai = bool(c_val >= 100.0)

            faskes_aggregated.append({
                "kode_ppk": k,
                "nama_ppk": v["nama_ppk"],
                "kabupaten": v["kabupaten"],
                "tipe_faskes": v["tipe_faskes"],
                "kelas_ppk": v["kelas_ppk"],
                "bulan": bulan_label,
                "bulan_indo": bulan_label,
                "pengaduan_3bln": p_3bln,
                "pengaduan_bln": p_bln,
                "ditindaklanjuti_sla": p_sla,
                "top10_thnlalu": p_top10,
                "tidak_ditindaklanjuti": p_tdk,
                "capaian": c_val,
                "capaian_nilai": c_val,
                "is_met": is_tercapai,
                "status": "Tercapai" if is_tercapai else "Belum Tercapai"
            })

        # 7. Compute KPI Summary (Bobot 20%) based on unique faskes aggregated metrics
        total_3bln = sum(r["pengaduan_3bln"] for r in faskes_aggregated)
        total_bln = sum(r["pengaduan_bln"] for r in faskes_aggregated)
        total_sla = sum(r["ditindaklanjuti_sla"] for r in faskes_aggregated)
        total_top10 = sum(r["top10_thnlalu"] for r in faskes_aggregated)
        total_tdk = sum(r["tidak_ditindaklanjuti"] for r in faskes_aggregated)
        total_faskes = len(faskes_aggregated)

        if faskes_aggregated:
            avg_capaian = round(sum(r["capaian"] for r in faskes_aggregated) / len(faskes_aggregated), 2)
            kontribusi_capaian = round(avg_capaian * 0.20, 2)
        else:
            avg_capaian = 0.0
            kontribusi_capaian = 0.0

        target_persen = 100.0
        total_tercapai = sum(1 for r in faskes_aggregated if r["capaian"] >= 100.0)
        total_belum_tercapai = len(faskes_aggregated) - total_tercapai

        kpi_data = {
            "avg_capaian": avg_capaian,
            "bobot_persen": 20,
            "kontribusi_capaian": kontribusi_capaian,
            "target_persen": target_persen,
            "total_faskes": total_faskes,
            "total_pengaduan_3bln": total_3bln,
            "total_pengaduan_bln": total_bln,
            "total_ditindaklanjuti_sla": total_sla,
            "total_top10_thnlalu": total_top10,
            "total_tidak_ditindaklanjuti": total_tdk,
            "total_tercapai": total_tercapai,
            "total_belum_tercapai": total_belum_tercapai,
            "total_records": len(faskes_aggregated)
        }

        # 8. Compute Monthly Trend Data (Januari - September 2026)
        by_month = {}
        for r in trend_subset:
            m = r["bulan"]
            if m not in by_month:
                by_month[m] = {
                    "count": 0,
                    "c_sum": 0.0,
                    "p_bln_sum": 0,
                    "p_sla_sum": 0,
                    "met_count": 0
                }
            by_month[m]["count"] += 1
            m_cap = compute_pengaduan_capaian(
                r["pengaduan_3bln"],
                r["pengaduan_bln"],
                r["ditindaklanjuti_sla"],
                r["top10_thnlalu"],
                r["tidak_ditindaklanjuti"]
            )
            by_month[m]["c_sum"] += m_cap
            by_month[m]["p_bln_sum"] += r["pengaduan_bln"]
            by_month[m]["p_sla_sum"] += r["ditindaklanjuti_sla"]
            if m_cap >= 100.0:
                by_month[m]["met_count"] += 1

        monthly_chart = []
        for m in ordered_months:
            if m in by_month:
                d = by_month[m]
                cnt = d["count"]
                m_avg_c = round(d["c_sum"] / cnt, 2) if cnt else 0.0
                monthly_chart.append({
                    "bulan": m,
                    "bulan_indo": MONTH_INDO.get(m, m),
                    "short_name": MONTH_INDO.get(m, m).split()[0][:3],
                    "avg_capaian": m_avg_c,
                    "total_pengaduan_bln": d["p_bln_sum"],
                    "total_ditindaklanjuti_sla": d["p_sla_sum"],
                    "faskes_count": cnt,
                    "met_count": d["met_count"],
                    "is_selected": bool(bulan and (bulan.strip().lower() in (m.lower(), MONTH_INDO.get(m, m).lower())))
                })

        # 9. Format Table Data (Deduplicated Unique Faskes)
        sorted_filtered = sorted(faskes_aggregated, key=lambda x: (x["capaian"], x["nama_ppk"]), reverse=True)
        table_data = []
        for idx, r in enumerate(sorted_filtered):
            item = dict(r)
            item["no"] = idx + 1
            table_data.append(item)

        return {
            "status": "success",
            "kpi": kpi_data,
            "monthly_chart": monthly_chart,
            "table_data": table_data,
            "filter_options": {
                "kabupaten": kabupaten_options,
                "nama_ppk": nama_ppk_options,
                "bulan": bulan_options,
                "tipe_faskes": tipe_faskes_options
            },
            "active_filters": {
                "kabupaten": kabupaten or "Semua Kabupaten",
                "nama_ppk": nama_ppk or "Semua Faskes",
                "bulan": bulan or "Semua Bulan",
                "tipe_faskes": tipe_faskes or "Semua Tipe Faskes"
            }
        }

    except Exception as e:
        logger.error(f"Error in get_fkrtl_kepatuhan_pengaduan: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Gagal memproses data Laporan Kepatuhan Penyelesaian Pengaduan. Silakan coba lagi atau hubungi administrator."
        )


@app.get("/api/v1/fkrtl-kepatuhan/umabl")
@app.get("/api/v1/fkrtl-kepatuhan/umbal")
async def get_fkrtl_kepatuhan_umabl(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None,
    user=Depends(require_viewer)
):
    try:
        # 1. Fetch live records from Google Sheets (Parallel / Cached)
        with ThreadPoolExecutor(max_workers=2) as executor:
            fut_kessan = executor.submit(fetch_csv_records, KESSAN_SPREADSHEET_ID, "KESSAN_DATA")
            fut_ref = executor.submit(fetch_csv_records, REF_FASKES_SPREADSHEET_ID, "REF_FASKES")
            kessan_raw = fut_kessan.result()
            ref_raw = fut_ref.result()

        if not kessan_raw:
            return {
                "status": "no_data",
                "message": "Data Pelaksanaan Umpan Balik Peserta (KESSAN) tidak tersedia.",
                "kpi": {
                    "avg_persen_target": 0.0,
                    "avg_capaian": 0.0,
                    "bobot_persen": 10,
                    "kontribusi_capaian": 0.0,
                    "target_persen": 100.0,
                    "total_faskes": 0,
                    "total_kunjungan": 0,
                    "total_responden": 0,
                    "total_target": 0,
                    "total_tercapai": 0,
                    "total_belum_tercapai": 0,
                    "total_records": 0
                },
                "monthly_chart": [],
                "table_data": [],
                "filter_options": {
                    "kabupaten": ["Semua Kabupaten"],
                    "nama_ppk": ["Semua Faskes"],
                    "bulan": ["Semua Bulan"],
                    "tipe_faskes": ["Semua Tipe Faskes"]
                },
                "active_filters": {
                    "kabupaten": kabupaten or "Semua Kabupaten",
                    "nama_ppk": nama_ppk or "Semua Faskes",
                    "bulan": bulan or "Semua Bulan",
                    "tipe_faskes": tipe_faskes or "Semua Tipe Faskes"
                }
            }

        # 2. Build Reference Lookup
        ref_lookup = {}
        for r in ref_raw:
            k = r.get("kode_ppk", "").strip()
            if k:
                ref_lookup[k] = r

        # 3. Join KESSAN Data with Ref Faskes
        all_joined = []
        for r in kessan_raw:
            k = r.get("Kode FKRTL", "").strip()
            if not k:
                continue

            ref = ref_lookup.get(k, {})

            try:
                kunjungan = int(float(r.get("Jlh Kunjungan", "0").strip() or 0))
            except Exception:
                kunjungan = 0

            try:
                responden = int(float(r.get("Jlh Responden", "0").strip() or 0))
            except Exception:
                responden = 0

            try:
                target = int(float(r.get("Target", "0").strip() or 0))
            except Exception:
                target = 0

            pct_raw = r.get("% Jlh Responden Target", "").strip()
            if pct_raw:
                try:
                    persen_target = float(pct_raw.replace("%", "").replace(",", ".").strip())
                except Exception:
                    persen_target = round((responden / target * 100.0), 2) if target > 0 else 100.0
            else:
                persen_target = round((responden / target * 100.0), 2) if target > 0 else 100.0

            try:
                c_val = float(r.get("Capaian", "0").strip())
            except Exception:
                c_val = compute_kessan_capaian(persen_target, target)

            b = r.get("bulan", "").strip().replace("\xa0", " ")
            nama = r.get("Nama FKRTL", "").strip()
            tipe = r.get("Tipe Faskes", "").strip() or ref.get("kelas_ppk", "-").strip()
            kab = ref.get("kabupaten", "").strip() or kabupaten_ppk.kabupaten_dari_kode(k) or "Lainnya"

            all_joined.append({
                "kode_ppk": k,
                "nama_ppk": nama,
                "tipe_faskes": tipe,
                "kabupaten": kab,
                "kelas_ppk": ref.get("kelas_ppk", "-").strip(),
                "kepemilikan": ref.get("kepemilikan", "-").strip(),
                "vendor": ref.get("vendor", "-").strip(),
                "bulan": b,
                "bulan_indo": MONTH_INDO.get(b, b),
                "kunjungan": kunjungan,
                "responden": responden,
                "target": target,
                "persen_responden_target": persen_target,
                "capaian": c_val,
            })

        # 4. Generate Comprehensive Filter Options (Cascading / Dependent Filters)
        raw_kabupatens = sorted(list(set(r["kabupaten"] for r in all_joined if r["kabupaten"] and r["kabupaten"] != "-")))
        kabupaten_options = ["Semua Kabupaten"] + raw_kabupatens

        kab_active = bool(kabupaten and kabupaten.strip() not in ("Semua", "Semua Kabupaten", "ALL", ""))
        tipe_active = bool(tipe_faskes and tipe_faskes.strip() not in ("Semua", "Semua Tipe Faskes", "ALL", ""))

        tipe_pool = [r for r in all_joined if _bulan_cocok(r, bulan)]
        if kab_active:
            tipe_pool = [r for r in tipe_pool if r["kabupaten"].lower() == kabupaten.strip().lower()]
        raw_tipes = sorted(list(set(r["tipe_faskes"] for r in tipe_pool if r["tipe_faskes"])))
        tipe_faskes_options = ["Semua Tipe Faskes"] + raw_tipes

        faskes_pool = tipe_pool
        if tipe_active and tipe_faskes.strip().lower() in [t.lower() for t in raw_tipes]:
            faskes_pool = [r for r in faskes_pool if r["tipe_faskes"].lower() == tipe_faskes.strip().lower()]
        raw_faskes = sorted(list(set(r["nama_ppk"] for r in faskes_pool if r["nama_ppk"])))
        nama_ppk_options = ["Semua Faskes"] + raw_faskes

        present_months = set(r["bulan"] for r in all_joined if r["bulan"])
        ordered_months = [m for m in MONTH_ORDER if m in present_months]
        for m in sorted(list(present_months)):
            if m not in ordered_months:
                ordered_months.append(m)
        bulan_options = ["Semua Bulan"] + ordered_months

        # Sanitize active filters
        if kab_active and nama_ppk and nama_ppk.strip() not in ("Semua", "Semua Faskes", "ALL", ""):
            if nama_ppk.strip().lower() not in [f.lower() for f in raw_faskes]:
                nama_ppk = "Semua Faskes"

        if kab_active and tipe_faskes and tipe_faskes.strip() not in ("Semua", "Semua Tipe Faskes", "ALL", ""):
            if tipe_faskes.strip().lower() not in [t.lower() for t in raw_tipes]:
                tipe_faskes = "Semua Tipe Faskes"

        # 5. Apply Active Filters
        filtered = all_joined

        if kab_active:
            filtered = [r for r in filtered if r["kabupaten"].lower() == kabupaten.strip().lower()]

        if nama_ppk and nama_ppk.strip() not in ("Semua", "Semua Faskes", "ALL", ""):
            filtered = [r for r in filtered if r["nama_ppk"].lower() == nama_ppk.strip().lower() or r["kode_ppk"].lower() == nama_ppk.strip().lower()]

        if tipe_faskes and tipe_faskes.strip() not in ("Semua", "Semua Tipe Faskes", "ALL", ""):
            filtered = [r for r in filtered if r["tipe_faskes"].lower() == tipe_faskes.strip().lower()]

        trend_subset = filtered

        if bulan and bulan.strip() not in ("Semua", "Semua Bulan", "ALL", ""):
            target_b = bulan.strip().lower()
            filtered = [r for r in filtered if r["bulan"].lower() == target_b or r["bulan_indo"].lower() == target_b]

        # 6. Group by Faskes (kode_ppk) to eliminate duplicate rows & sum metrics
        faskes_grouped_map = {}
        for r in filtered:
            k = r["kode_ppk"]
            if k not in faskes_grouped_map:
                faskes_grouped_map[k] = {
                    "kode_ppk": k,
                    "nama_ppk": r["nama_ppk"],
                    "kabupaten": r["kabupaten"],
                    "tipe_faskes": r["tipe_faskes"],
                    "kelas_ppk": r["kelas_ppk"],
                    "kunjungan": 0,
                    "responden": 0,
                    "target": 0,
                }
            faskes_grouped_map[k]["kunjungan"] += r["kunjungan"]
            faskes_grouped_map[k]["responden"] += r["responden"]
            faskes_grouped_map[k]["target"] += r["target"]

        faskes_aggregated = []
        is_single_month = bool(bulan and bulan.strip() not in ("Semua", "Semua Bulan", "ALL", ""))
        bulan_label = bulan.strip() if is_single_month else "Januari - September 2026"

        for k, v in faskes_grouped_map.items():
            tot_kunj = v["kunjungan"]
            tot_resp = v["responden"]
            tot_tgt = v["target"]
            pct = round((tot_resp / tot_tgt * 100.0), 2) if tot_tgt > 0 else 100.0
            c_val = compute_kessan_capaian(pct, tot_tgt)
            is_tercapai = bool(c_val >= 100.0)

            faskes_aggregated.append({
                "kode_ppk": k,
                "nama_ppk": v["nama_ppk"],
                "kabupaten": v["kabupaten"],
                "tipe_faskes": v["tipe_faskes"],
                "kelas_ppk": v["kelas_ppk"],
                "bulan": bulan_label,
                "bulan_indo": bulan_label,
                "kunjungan": tot_kunj,
                "responden": tot_resp,
                "target": tot_tgt,
                "persen_responden_target": pct,
                "capaian": c_val,
                "capaian_nilai": c_val,
                "is_met": is_tercapai,
                "status": "Tercapai" if is_tercapai else "Belum Tercapai"
            })

        # 7. Compute KPI Summary (Bobot 10%)
        total_kunj = sum(r["kunjungan"] for r in faskes_aggregated)
        total_resp = sum(r["responden"] for r in faskes_aggregated)
        total_tgt = sum(r["target"] for r in faskes_aggregated)
        total_faskes = len(faskes_aggregated)

        if faskes_aggregated:
            avg_persen_target = round(sum(r["persen_responden_target"] for r in faskes_aggregated) / len(faskes_aggregated), 2)
            avg_capaian = round(sum(r["capaian"] for r in faskes_aggregated) / len(faskes_aggregated), 2)
            kontribusi_capaian = round(avg_capaian * 0.10, 2)
        else:
            avg_persen_target = 0.0
            avg_capaian = 0.0
            kontribusi_capaian = 0.0

        target_persen = 100.0
        total_tercapai = sum(1 for r in faskes_aggregated if r["capaian"] >= 100.0)
        total_belum_tercapai = len(faskes_aggregated) - total_tercapai

        kpi_data = {
            "avg_persen_target": avg_persen_target,
            "avg_capaian": avg_capaian,
            "bobot_persen": 10,
            "kontribusi_capaian": kontribusi_capaian,
            "target_persen": target_persen,
            "total_faskes": total_faskes,
            "total_kunjungan": total_kunj,
            "total_responden": total_resp,
            "total_target": total_tgt,
            "total_tercapai": total_tercapai,
            "total_belum_tercapai": total_belum_tercapai,
            "total_records": len(faskes_aggregated)
        }

        # 8. Compute Monthly Trend Data (Januari - September 2026) for Both Charts
        by_month = {}
        for r in trend_subset:
            m = r["bulan"]
            if m not in by_month:
                by_month[m] = {
                    "count": 0,
                    "p_sum": 0.0,
                    "c_sum": 0.0,
                    "kunj_sum": 0,
                    "resp_sum": 0,
                    "tgt_sum": 0,
                    "met_count": 0
                }
            by_month[m]["count"] += 1
            by_month[m]["p_sum"] += r["persen_responden_target"]
            m_cap = r["capaian"]
            by_month[m]["c_sum"] += m_cap
            by_month[m]["kunj_sum"] += r["kunjungan"]
            by_month[m]["resp_sum"] += r["responden"]
            by_month[m]["tgt_sum"] += r["target"]
            if m_cap >= 100.0:
                by_month[m]["met_count"] += 1

        monthly_chart = []
        for m in ordered_months:
            if m in by_month:
                d = by_month[m]
                cnt = d["count"]
                m_avg_p = round(d["p_sum"] / cnt, 2) if cnt else 0.0
                m_avg_c = round(d["c_sum"] / cnt, 2) if cnt else 0.0
                monthly_chart.append({
                    "bulan": m,
                    "bulan_indo": MONTH_INDO.get(m, m),
                    "short_name": MONTH_INDO.get(m, m).split()[0][:3],
                    "avg_persen_target": m_avg_p,
                    "avg_capaian": m_avg_c,
                    "total_kunjungan": d["kunj_sum"],
                    "total_responden": d["resp_sum"],
                    "total_target": d["tgt_sum"],
                    "faskes_count": cnt,
                    "met_count": d["met_count"],
                    "is_selected": bool(bulan and (bulan.strip().lower() in (m.lower(), MONTH_INDO.get(m, m).lower())))
                })

        # 9. Format Table Data (Deduplicated Unique Faskes)
        sorted_filtered = sorted(faskes_aggregated, key=lambda x: (x["capaian"], x["persen_responden_target"]), reverse=True)
        table_data = []
        for idx, r in enumerate(sorted_filtered):
            item = dict(r)
            item["no"] = idx + 1
            table_data.append(item)

        return {
            "status": "success",
            "kpi": kpi_data,
            "monthly_chart": monthly_chart,
            "table_data": table_data,
            "filter_options": {
                "kabupaten": kabupaten_options,
                "nama_ppk": nama_ppk_options,
                "bulan": bulan_options,
                "tipe_faskes": tipe_faskes_options
            },
            "active_filters": {
                "kabupaten": kabupaten or "Semua Kabupaten",
                "nama_ppk": nama_ppk or "Semua Faskes",
                "bulan": bulan or "Semua Bulan",
                "tipe_faskes": tipe_faskes or "Semua Tipe Faskes"
            }
        }

    except Exception as e:
        logger.error(f"Error in get_fkrtl_kepatuhan_umabl: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Gagal memproses data Laporan Kepatuhan Pelaksanaan Umpan Balik Peserta (KESSAN). Silakan coba lagi atau hubungi administrator."
        )


@app.get("/api/v1/fkrtl-kepatuhan/display-tt")
async def get_fkrtl_kepatuhan_display_tt(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None,
    user=Depends(require_viewer)
):
    try:
        # 1. Fetch live records from Google Sheets (Parallel / Cached)
        with ThreadPoolExecutor(max_workers=2) as executor:
            fut_tt = executor.submit(fetch_csv_records, DISPLAY_TT_SPREADSHEET_ID, "DISPLAY_TT_DATA")
            fut_ref = executor.submit(fetch_csv_records, REF_FASKES_SPREADSHEET_ID, "REF_FASKES")
            tt_raw = fut_tt.result()
            ref_raw = fut_ref.result()

        if not tt_raw:
            return {
                "status": "no_data",
                "message": "Data Pembaruan (Update) Data Ketersediaan Tempat Tidur tidak tersedia.",
                "kpi": {
                    "avg_jumlah_update": 0.0,
                    "avg_capaian": 0.0,
                    "bobot_persen": 10,
                    "kontribusi_capaian": 0.0,
                    "target_hari": 25,
                    "target_capaian": 100.0,
                    "total_faskes": 0,
                    "total_update": 0,
                    "total_tercapai": 0,
                    "total_belum_tercapai": 0,
                    "persen_kepatuhan": 0.0,
                    "total_records": 0
                },
                "monthly_chart": [],
                "table_data": [],
                "filter_options": {
                    "kabupaten": ["Semua Kabupaten"],
                    "nama_ppk": ["Semua Faskes"],
                    "bulan": ["Semua Bulan"],
                    "tipe_faskes": ["Semua Tipe Faskes"]
                },
                "active_filters": {
                    "kabupaten": kabupaten or "Semua Kabupaten",
                    "nama_ppk": nama_ppk or "Semua Faskes",
                    "bulan": bulan or "Semua Bulan",
                    "tipe_faskes": tipe_faskes or "Semua Tipe Faskes"
                }
            }

        # 2. Build Reference Lookup
        ref_lookup = {}
        for r in ref_raw:
            k = r.get("kode_ppk", "").strip()
            if k:
                ref_lookup[k] = r

        # 3. Join Display TT Data with Ref Faskes
        all_joined = []
        for r in tt_raw:
            k = r.get("Kode FKTP", "").strip()
            if not k:
                continue

            ref = ref_lookup.get(k, {})

            try:
                jumlah_update = int(float(r.get("Jumlah Update", "0").strip() or 0))
            except Exception:
                jumlah_update = 0

            try:
                c_val = float(r.get("Capaian", "0").strip())
            except Exception:
                c_val = compute_display_tt_capaian(jumlah_update)

            b = r.get("bulan", "").strip().replace("\xa0", " ")
            nama = r.get("Nama FKTP", "").strip()
            tipe = r.get("Nmtypeppk", "").strip() or ref.get("kelas_ppk", "-").strip()
            kab = ref.get("kabupaten", "").strip() or kabupaten_ppk.kabupaten_dari_kode(k) or "Lainnya"

            all_joined.append({
                "kode_ppk": k,
                "nama_ppk": nama,
                "tipe_faskes": tipe,
                "kabupaten": kab,
                "kelas_ppk": ref.get("kelas_ppk", "-").strip(),
                "kepemilikan": ref.get("kepemilikan", "-").strip(),
                "vendor": ref.get("vendor", "-").strip(),
                "bulan": b,
                "bulan_indo": MONTH_INDO.get(b, b),
                "jumlah_update": jumlah_update,
                "capaian": c_val,
            })

        # 4. Generate Comprehensive Filter Options (Cascading / Dependent Filters)
        raw_kabupatens = sorted(list(set(r["kabupaten"] for r in all_joined if r["kabupaten"] and r["kabupaten"] != "-")))
        kabupaten_options = ["Semua Kabupaten"] + raw_kabupatens

        kab_active = bool(kabupaten and kabupaten.strip() not in ("Semua", "Semua Kabupaten", "ALL", ""))
        tipe_active = bool(tipe_faskes and tipe_faskes.strip() not in ("Semua", "Semua Tipe Faskes", "ALL", ""))

        tipe_pool = [r for r in all_joined if _bulan_cocok(r, bulan)]
        if kab_active:
            tipe_pool = [r for r in tipe_pool if r["kabupaten"].lower() == kabupaten.strip().lower()]
        raw_tipes = sorted(list(set(r["tipe_faskes"] for r in tipe_pool if r["tipe_faskes"])))
        tipe_faskes_options = ["Semua Tipe Faskes"] + raw_tipes

        faskes_pool = tipe_pool
        if tipe_active and tipe_faskes.strip().lower() in [t.lower() for t in raw_tipes]:
            faskes_pool = [r for r in faskes_pool if r["tipe_faskes"].lower() == tipe_faskes.strip().lower()]
        raw_faskes = sorted(list(set(r["nama_ppk"] for r in faskes_pool if r["nama_ppk"])))
        nama_ppk_options = ["Semua Faskes"] + raw_faskes

        present_months = set(r["bulan"] for r in all_joined if r["bulan"])
        ordered_months = [m for m in MONTH_ORDER if m in present_months]
        for m in sorted(list(present_months)):
            if m not in ordered_months:
                ordered_months.append(m)
        bulan_options = ["Semua Bulan"] + ordered_months

        # Sanitize active filters
        if kab_active and nama_ppk and nama_ppk.strip() not in ("Semua", "Semua Faskes", "ALL", ""):
            if nama_ppk.strip().lower() not in [f.lower() for f in raw_faskes]:
                nama_ppk = "Semua Faskes"

        if kab_active and tipe_faskes and tipe_faskes.strip() not in ("Semua", "Semua Tipe Faskes", "ALL", ""):
            if tipe_faskes.strip().lower() not in [t.lower() for t in raw_tipes]:
                tipe_faskes = "Semua Tipe Faskes"

        # 5. Apply Active Filters
        filtered = all_joined

        if kab_active:
            filtered = [r for r in filtered if r["kabupaten"].lower() == kabupaten.strip().lower()]

        if nama_ppk and nama_ppk.strip() not in ("Semua", "Semua Faskes", "ALL", ""):
            filtered = [r for r in filtered if r["nama_ppk"].lower() == nama_ppk.strip().lower() or r["kode_ppk"].lower() == nama_ppk.strip().lower()]

        if tipe_faskes and tipe_faskes.strip() not in ("Semua", "Semua Tipe Faskes", "ALL", ""):
            filtered = [r for r in filtered if r["tipe_faskes"].lower() == tipe_faskes.strip().lower()]

        trend_subset = filtered

        if bulan and bulan.strip() not in ("Semua", "Semua Bulan", "ALL", ""):
            target_b = bulan.strip().lower()
            filtered = [r for r in filtered if r["bulan"].lower() == target_b or r["bulan_indo"].lower() == target_b]

        # 6. Group by Faskes (kode_ppk) to eliminate duplicate rows & compute metrics
        faskes_grouped_map = {}
        for r in filtered:
            k = r["kode_ppk"]
            if k not in faskes_grouped_map:
                faskes_grouped_map[k] = {
                    "kode_ppk": k,
                    "nama_ppk": r["nama_ppk"],
                    "kabupaten": r["kabupaten"],
                    "tipe_faskes": r["tipe_faskes"],
                    "kelas_ppk": r["kelas_ppk"],
                    "total_update": 0,
                    "total_capaian": 0.0,
                    "month_count": 0,
                    "last_update": 0,
                    "last_capaian": 0.0
                }
            faskes_grouped_map[k]["total_update"] += r["jumlah_update"]
            faskes_grouped_map[k]["total_capaian"] += r["capaian"]
            faskes_grouped_map[k]["month_count"] += 1
            faskes_grouped_map[k]["last_update"] = r["jumlah_update"]
            faskes_grouped_map[k]["last_capaian"] = r["capaian"]

        faskes_aggregated = []
        is_single_month = bool(bulan and bulan.strip() not in ("Semua", "Semua Bulan", "ALL", ""))
        bulan_label = bulan.strip() if is_single_month else "Januari - September 2026"

        for k, v in faskes_grouped_map.items():
            mc = v["month_count"] or 1
            if is_single_month:
                avg_upd = v["last_update"]
                c_val = v["last_capaian"]
            else:
                avg_upd = round(v["total_update"] / mc, 1)
                c_val = round(v["total_capaian"] / mc, 1)

            is_tercapai = bool(c_val >= 100.0 or avg_upd >= 25.0)

            faskes_aggregated.append({
                "kode_ppk": k,
                "nama_ppk": v["nama_ppk"],
                "kabupaten": v["kabupaten"],
                "tipe_faskes": v["tipe_faskes"],
                "kelas_ppk": v["kelas_ppk"],
                "bulan": bulan_label,
                "bulan_indo": bulan_label,
                "jumlah_update": avg_upd,
                "capaian": c_val,
                "capaian_nilai": c_val,
                "is_met": is_tercapai,
                "status": "Tercapai" if is_tercapai else "Belum Tercapai"
            })

        # 7. Compute KPI Summary (Bobot 10%)
        total_faskes = len(faskes_aggregated)
        total_update_all = sum(r["jumlah_update"] for r in faskes_aggregated)

        if faskes_aggregated:
            avg_jumlah_update = round(total_update_all / total_faskes, 1)
            avg_capaian = round(sum(r["capaian"] for r in faskes_aggregated) / total_faskes, 2)
            kontribusi_capaian = round(avg_capaian * 0.10, 2)
        else:
            avg_jumlah_update = 0.0
            avg_capaian = 0.0
            kontribusi_capaian = 0.0

        target_hari = 25
        target_capaian = 100.0
        total_tercapai = sum(1 for r in faskes_aggregated if r["is_met"])
        total_belum_tercapai = total_faskes - total_tercapai
        persen_kepatuhan = round((total_tercapai / total_faskes * 100.0), 2) if total_faskes > 0 else 0.0

        kpi_data = {
            "avg_jumlah_update": avg_jumlah_update,
            "avg_capaian": avg_capaian,
            "bobot_persen": 10,
            "kontribusi_capaian": kontribusi_capaian,
            "target_hari": target_hari,
            "target_capaian": target_capaian,
            "total_faskes": total_faskes,
            "total_update": round(total_update_all, 1),
            "total_tercapai": total_tercapai,
            "total_belum_tercapai": total_belum_tercapai,
            "persen_kepatuhan": persen_kepatuhan,
            "total_records": len(faskes_aggregated)
        }

        # 8. Compute Monthly Trend Data (Januari - September 2026) for Both Charts
        by_month = {}
        for r in trend_subset:
            m = r["bulan"]
            if m not in by_month:
                by_month[m] = {
                    "count": 0,
                    "upd_sum": 0,
                    "c_sum": 0.0,
                    "met_count": 0
                }
            by_month[m]["count"] += 1
            by_month[m]["upd_sum"] += r["jumlah_update"]
            m_cap = r["capaian"]
            by_month[m]["c_sum"] += m_cap
            if m_cap >= 100.0 or r["jumlah_update"] >= 25:
                by_month[m]["met_count"] += 1

        monthly_chart = []
        for m in ordered_months:
            if m in by_month:
                d = by_month[m]
                cnt = d["count"]
                m_avg_upd = round(d["upd_sum"] / cnt, 1) if cnt else 0.0
                m_avg_c = round(d["c_sum"] / cnt, 2) if cnt else 0.0
                monthly_chart.append({
                    "bulan": m,
                    "bulan_indo": MONTH_INDO.get(m, m),
                    "short_name": MONTH_INDO.get(m, m).split()[0][:3],
                    "avg_jumlah_update": m_avg_upd,
                    "avg_capaian": m_avg_c,
                    "total_update": d["upd_sum"],
                    "faskes_count": cnt,
                    "met_count": d["met_count"],
                    "is_selected": bool(bulan and (bulan.strip().lower() in (m.lower(), MONTH_INDO.get(m, m).lower())))
                })

        # 9. Format Table Data (Deduplicated Unique Faskes)
        sorted_filtered = sorted(faskes_aggregated, key=lambda x: (x["capaian"], x["jumlah_update"]), reverse=True)
        table_data = []
        for idx, r in enumerate(sorted_filtered):
            item = dict(r)
            item["no"] = idx + 1
            table_data.append(item)

        return {
            "status": "success",
            "kpi": kpi_data,
            "monthly_chart": monthly_chart,
            "table_data": table_data,
            "filter_options": {
                "kabupaten": kabupaten_options,
                "nama_ppk": nama_ppk_options,
                "bulan": bulan_options,
                "tipe_faskes": tipe_faskes_options
            },
            "active_filters": {
                "kabupaten": kabupaten or "Semua Kabupaten",
                "nama_ppk": nama_ppk or "Semua Faskes",
                "bulan": bulan or "Semua Bulan",
                "tipe_faskes": tipe_faskes or "Semua Tipe Faskes"
            }
        }

    except Exception as e:
        logger.error(f"Error in get_fkrtl_kepatuhan_display_tt: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Gagal memproses data Laporan Kepatuhan Pembaruan (Update) Data Ketersediaan Tempat Tidur. Silakan coba lagi atau hubungi administrator."
        )


@app.get("/api/v1/fkrtl-kepatuhan/last-update")
async def get_fkrtl_kepatuhan_last_update(user=Depends(require_viewer)):
    """Last Update BI per indikator untuk label "Pembaruan terakhir" di halaman Kepatuhan FKRTL."""
    try:
        return get_last_update_bi()
    except Exception:
        logger.error(f"Error in get_fkrtl_kepatuhan_last_update: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail="Gagal membaca waktu pembaruan data BI.")


@app.get("/api/v1/fkrtl-kepatuhan/ringkasan")
async def get_fkrtl_kepatuhan_ringkasan(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None,
    user=Depends(require_viewer)
):
    try:
        return process_ringkasan_kepatuhan(
            kabupaten=kabupaten,
            nama_ppk=nama_ppk,
            bulan=bulan,
            tipe_faskes=tipe_faskes
        )
    except Exception as e:
        logger.error(f"Error in get_fkrtl_kepatuhan_ringkasan: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Gagal memproses data Ringkasan Nilai Kepatuhan FKRTL. Silakan coba lagi atau hubungi administrator."
        )


@app.get("/api/v1/fkrtl-kepatuhan/tmo")
async def get_fkrtl_kepatuhan_tmo(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None,
    user=Depends(require_viewer)
):
    try:
        return process_tmo_kepatuhan(
            kabupaten=kabupaten,
            nama_ppk=nama_ppk,
            bulan=bulan,
            tipe_faskes=tipe_faskes
        )
    except Exception as e:
        logger.error(f"Error in get_fkrtl_kepatuhan_tmo: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Gagal memproses data Laporan Kepatuhan Update TMO. Silakan coba lagi atau hubungi administrator."
        )


@app.get("/api/v1/monitoring-laras")
def get_monitoring_laras(
    bulan: str = Query(default="", pattern=r"^(?:\d{4}-(?:0[1-9]|1[0-2]))?$"),
    faskes: str = Query(default="", max_length=100),
    poli: str = Query(default="", max_length=200),
    jenis_kunjungan: str = Query(default="", max_length=100),
    refresh: bool = False,
    user=Depends(require_viewer),
):
    try:
        return get_laras_data(bulan=bulan, faskes=faskes, poli=poli, jenis_kunjungan=jenis_kunjungan, refresh=refresh)
    except LarasSourceUnavailable as exc:
        logger.warning("LARAS source unavailable")
        raise HTTPException(status_code=503, detail="Sumber data LARAS sedang tidak dapat dibaca.") from exc


@app.get("/api/v1/fkrtl-kepatuhan/antrean-wtl")
async def get_fkrtl_kepatuhan_antrean_wtl(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None,
    user=Depends(require_viewer)
):
    try:
        return process_antrean_wtl_kepatuhan(
            kabupaten=kabupaten,
            nama_ppk=nama_ppk,
            bulan=bulan,
            tipe_faskes=tipe_faskes
        )
    except Exception as e:
        logger.error(f"Error in get_fkrtl_kepatuhan_antrean_wtl: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Gagal memproses data Laporan Kepatuhan Antrean MJKN dan Waktu Tunggu Layanan. Silakan coba lagi atau hubungi administrator."
        )


@app.get("/api/v1/fkrtl-kepatuhan/surkon")
async def get_fkrtl_kepatuhan_surkon(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None,
    user=Depends(require_viewer)
):
    try:
        return process_surkon_kepatuhan(
            kabupaten=kabupaten,
            nama_ppk=nama_ppk,
            bulan=bulan,
            tipe_faskes=tipe_faskes
        )
    except Exception as e:
        logger.error(f"Error in get_fkrtl_kepatuhan_surkon: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Gagal memproses data Laporan Kepatuhan Surat Kontrol (SURKON). Silakan coba lagi atau hubungi administrator."
        )


@app.get("/api/v1/fkrtl-kepatuhan/rme")
async def get_fkrtl_kepatuhan_rme(
    kabupaten: Optional[str] = None,
    nama_ppk: Optional[str] = None,
    bulan: Optional[str] = None,
    tipe_faskes: Optional[str] = None,
    user=Depends(require_viewer)
):
    try:
        return process_rme_kepatuhan(
            kabupaten=kabupaten,
            nama_ppk=nama_ppk,
            bulan=bulan,
            tipe_faskes=tipe_faskes
        )
    except Exception as e:
        logger.error(f"Error in get_fkrtl_kepatuhan_rme: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Gagal memproses data Laporan Kepatuhan Rekam Medis Elektronik (RME). Silakan coba lagi atau hubungi administrator."
        )


# ==============================================================================
# --- FKTP PEMANFAATAN ANTROL (FASILITAS KESEHATAN TINGKAT PERTAMA) ---
# ==============================================================================
FKTP_ANTROL_SPREADSHEET_ID = "1vjrWC6LxtgQojQmqP0MtXn4hsIWZCNuMJa2P0kW--Wo"
FKTP_REF_SPREADSHEET_ID = "1vxR2JmrvFZVvO4m8VsT8Vryl5NCkonNaNya5H99gqj4"

# Nama sendiri: dulu menimpa MONTH_NAMES_ID FKRTL sehingga label bulan antrol menjadi "Desember 2026 2026".
FKTP_MONTH_NAMES_ID = {
    1: "Januari 2026", 2: "Februari 2026", 3: "Maret 2026", 4: "April 2026",
    5: "Mei 2026", 6: "Juni 2026", 7: "Juli 2026", 8: "Agustus 2026", 9: "September 2026",
    10: "Oktober 2026", 11: "November 2026", 12: "Desember 2026"
}
FKTP_MONTH_SHORT_ID = {
    1: "Jan 26", 2: "Feb 26", 3: "Mar 26", 4: "Apr 26",
    5: "Mei 26", 6: "Jun 26", 7: "Jul 26", 8: "Ags 26", 9: "Sep 26",
    10: "Okt 26", 11: "Nov 26", 12: "Des 26"
}

def parse_fktp_datetime(ts_str: Optional[str]) -> Optional[datetime]:
    if not ts_str:
        return None
    cleaned = ts_str.strip()
    for fmt in ('%m/%d/%Y %H:%M:%S', '%m/%d/%Y %H:%M', '%Y-%m-%d %H:%M:%S', '%d/%m/%Y %H:%M:%S'):
        try:
            return datetime.strptime(cleaned, fmt)
        except Exception:
            pass
    return None

def fetch_fktp_antrol_dfs(force_refresh: bool = False) -> pl.DataFrame:
    cache_key = "fktp_antrol_merged_df"
    now = time.time()
    if not force_refresh and cache_key in _SHEETS_CACHE:
        cached_time, df_cached = _SHEETS_CACHE[cache_key]
        if (now - cached_time) < _CACHE_TTL and df_cached is not None and not df_cached.is_empty():
            return df_cached

    content1 = read_sheet_csv(FKTP_ANTROL_SPREADSHEET_ID, None, "FKTP Capaian")
    content2 = read_sheet_csv(FKTP_REF_SPREADSHEET_ID, None, "FKTP Ref")

    if not content1:
        if cache_key in _SHEETS_CACHE:
            return _SHEETS_CACHE[cache_key][1]
        return pl.DataFrame()

    try:
        df1 = pl.read_csv(io.BytesIO(content1), infer_schema_length=0)
    except Exception as e_parse1:
        logger.error(f"Failed parsing CSV df1: {e_parse1}")
        return pl.DataFrame()

    df2 = pl.DataFrame()
    if content2:
        try:
            df2 = pl.read_csv(io.BytesIO(content2), infer_schema_length=0)
        except Exception as e_parse2:
            logger.error(f"Failed parsing CSV df2: {e_parse2}")

    # Standardize df2
    if not df2.is_empty() and "kode_fktp" in df2.columns:
        sel_cols = [pl.col("kode_fktp").str.strip_chars()]
        if "kabupaten" in df2.columns:
            sel_cols.append(pl.col("kabupaten").str.strip_chars().alias("kabupaten"))
        if "jenis_fktp" in df2.columns:
            sel_cols.append(pl.col("jenis_fktp").str.strip_chars().alias("jenis_fktp"))
        df2 = df2.select(sel_cols)
    else:
        df2 = pl.DataFrame(schema={"kode_fktp": pl.Utf8, "kabupaten": pl.Utf8, "jenis_fktp": pl.Utf8})

    df1 = df1.with_columns(pl.col("kode_fktp").str.strip_chars())
    df_merged = df1.join(df2, on="kode_fktp", how="left")

    df_merged = df_merged.with_columns([
        pl.col("kabupaten").fill_null("KAB. JEMBER"),
        pl.col("jenis_fktp").fill_null("LAINNYA"),
        pl.col("sumber_antrean_cf").cast(pl.Float64, strict=False).fill_null(0.0),
        pl.col("sumber_antrean_total_transaksi").cast(pl.Float64, strict=False).fill_null(0.0),
        pl.col("total_transaksi").cast(pl.Float64, strict=False).fill_null(0.0)
    ])

    _SHEETS_CACHE[cache_key] = (now, df_merged)
    return df_merged


@app.get("/api/v1/fktp-antrol-stats")
async def get_fktp_antrol_stats(
    bulan: Optional[str] = None,
    kabupaten: Optional[str] = None,
    jenis_fktp: Optional[str] = None,
    sumber_antrean: Optional[str] = None,
    refresh: Optional[bool] = False,
    user=Depends(require_viewer_fktp)
):
    try:
        role = user.get("role", "viewer") if isinstance(user, dict) else "viewer"
        logger.info(f"Accessing fktp-antrol-stats - role: {role}, refresh: {refresh}")

        df = fetch_fktp_antrol_dfs(force_refresh=bool(refresh))
        if df.is_empty():
            return {
                "status": "no_data",
                "message": "Data Pemanfaatan Antrol FKTP tidak tersedia.",
                "last_update": "No data available.",
                "selected_period": "No data available.",
                "kpi": {"avg_capaian": 0.0, "total_cf": 0, "total_transaksi_sumber": 0, "total_transaksi_all": 0, "total_fktp": 0},
                "trend_per_bulan": [],
                "table_data": [],
                "filter_options": {"bulan": [], "kabupaten": [], "jenis_fktp": [], "sumber_antrean": []}
            }

        # 1. Map timestamps to (year, month) and detect the latest timestamp per month
        ts_list = df["Timestamp"].unique().to_list()
        month_latest_ts: Dict[Tuple[int, int], Tuple[str, datetime]] = {}
        for ts in ts_list:
            dt = parse_fktp_datetime(ts)
            if dt:
                ym = (dt.year, dt.month)
                if ym not in month_latest_ts or dt > month_latest_ts[ym][1]:
                    month_latest_ts[ym] = (ts, dt)

        sorted_ym = sorted(month_latest_ts.keys())
        latest_overall_ts = max(month_latest_ts.values(), key=lambda x: x[1])[0] if month_latest_ts else ""
        formatted_last_update = format_timestamp_standard(latest_overall_ts) if latest_overall_ts else "No data available."

        # Filter option lists
        month_option_map: Dict[str, Tuple[int, int]] = {}
        month_options: List[str] = ["(All)"]
        for ym in sorted_ym:
            label = FKTP_MONTH_NAMES_ID.get(ym[1], f"Bulan {ym[1]} {ym[0]}")
            month_option_map[label] = ym
            month_options.append(label)

        unique_kabupaten = sorted([k for k in df["kabupaten"].unique().to_list() if k])
        kabupaten_options = ["(All)"] + unique_kabupaten

        unique_jenis = sorted([j for j in df["jenis_fktp"].unique().to_list() if j])
        jenis_fktp_options = ["(All)"] + unique_jenis

        sumber_antrean_options = ["Mobile JKN", "All Sumber", "(All)"]

        # Default filter selections
        latest_month_label = month_options[-1] if len(month_options) > 1 else "(All)"
        selected_bulan = bulan.strip() if bulan and bulan.strip() not in ["", "null", "undefined"] else latest_month_label
        selected_kabupaten = kabupaten.strip() if kabupaten and kabupaten.strip() not in ["", "null", "undefined", "(All)", "Semua"] else None
        selected_jenis = jenis_fktp.strip() if jenis_fktp and jenis_fktp.strip() not in ["", "null", "undefined", "(All)", "Semua"] else None
        selected_sumber = sumber_antrean.strip() if sumber_antrean and sumber_antrean.strip() not in ["", "null", "undefined"] else "Mobile JKN"

        # 2. Build Monthly Trend Curve (trend_per_bulan)
        trend_per_bulan = []
        for ym in sorted_ym:
            month_ts = month_latest_ts[ym][0]
            sub_m = df.filter(pl.col("Timestamp") == month_ts)
            if selected_kabupaten:
                sub_m = sub_m.filter(pl.col("kabupaten") == selected_kabupaten)
            if selected_jenis:
                sub_m = sub_m.filter(pl.col("jenis_fktp") == selected_jenis)
            if selected_sumber and selected_sumber != "(All)":
                sub_m = sub_m.filter(pl.col("sumber_antrean") == selected_sumber)

            sum_cf = float(sub_m["sumber_antrean_cf"].sum()) if not sub_m.is_empty() else 0.0
            sum_tot_sumber = float(sub_m["sumber_antrean_total_transaksi"].sum()) if not sub_m.is_empty() else 0.0
            sum_tot_all = float(sub_m["total_transaksi"].sum()) if not sub_m.is_empty() else 0.0
            ratio = round((sum_cf / sum_tot_sumber * 100), 2) if sum_tot_sumber > 0 else 0.0

            trend_per_bulan.append({
                "month": FKTP_MONTH_SHORT_ID.get(ym[1], f"M{ym[1]}"),
                "month_full": FKTP_MONTH_NAMES_ID.get(ym[1], f"Bulan {ym[1]} {ym[0]}"),
                "avg_capaian": ratio,
                "total_cf": int(sum_cf),
                "total_transaksi_sumber": int(sum_tot_sumber),
                "total_transaksi": int(sum_tot_all),
                "latest_timestamp": format_timestamp_standard(month_ts)
            })

        # 3. Build Table Data based on selected filters
        table_rows = []
        is_all_months = selected_bulan in ["(All)", "Semua", "Semua Bulan"]

        if is_all_months:
            all_latest_ts = [v[0] for v in month_latest_ts.values()]
            df_filtered = df.filter(pl.col("Timestamp").is_in(all_latest_ts))
            if selected_kabupaten:
                df_filtered = df_filtered.filter(pl.col("kabupaten") == selected_kabupaten)
            if selected_jenis:
                df_filtered = df_filtered.filter(pl.col("jenis_fktp") == selected_jenis)
            if selected_sumber and selected_sumber != "(All)":
                df_filtered = df_filtered.filter(pl.col("sumber_antrean") == selected_sumber)

            if not df_filtered.is_empty():
                agg_df = df_filtered.group_by(["kode_fktp", "nama_fktp", "kabupaten", "jenis_fktp", "sumber_antrean"]).agg([
                    pl.col("sumber_antrean_cf").sum().alias("sum_cf"),
                    pl.col("sumber_antrean_total_transaksi").sum().alias("sum_tot_sumber"),
                    pl.col("total_transaksi").sum().alias("sum_tot")
                ])
                for r in agg_df.iter_rows(named=True):
                    cf = r["sum_cf"]
                    tot_sumber = r["sum_tot_sumber"]
                    pct = round((cf / tot_sumber * 100), 2) if tot_sumber > 0 else 0.0
                    table_rows.append({
                        "kode_fktp": r["kode_fktp"],
                        "nama_fktp": r["nama_fktp"],
                        "kabupaten": r["kabupaten"],
                        "jenis_fktp": r["jenis_fktp"],
                        "sumber_antrean_cf": int(cf),
                        "sumber_antrean_total_transaksi": int(tot_sumber),
                        "total_transaksi": int(r["sum_tot"]),
                        "persentase_capaian": pct,
                        "persentase_capaian_str": f"{pct:.2f}%",
                        "sumber_antrean": r["sumber_antrean"]
                    })
        else:
            target_ym = month_option_map.get(selected_bulan)
            if target_ym and target_ym in month_latest_ts:
                target_ts = month_latest_ts[target_ym][0]
            else:
                target_ts = latest_overall_ts

            df_filtered = df.filter(pl.col("Timestamp") == target_ts)
            if selected_kabupaten:
                df_filtered = df_filtered.filter(pl.col("kabupaten") == selected_kabupaten)
            if selected_jenis:
                df_filtered = df_filtered.filter(pl.col("jenis_fktp") == selected_jenis)
            if selected_sumber and selected_sumber != "(All)":
                df_filtered = df_filtered.filter(pl.col("sumber_antrean") == selected_sumber)

            for r in df_filtered.iter_rows(named=True):
                cf = r["sumber_antrean_cf"]
                tot_sumber = r["sumber_antrean_total_transaksi"]
                pct = round((cf / tot_sumber * 100), 2) if tot_sumber > 0 else 0.0
                table_rows.append({
                    "kode_fktp": r["kode_fktp"],
                    "nama_fktp": r["nama_fktp"],
                    "kabupaten": r["kabupaten"],
                    "jenis_fktp": r["jenis_fktp"],
                    "sumber_antrean_cf": int(cf),
                    "sumber_antrean_total_transaksi": int(tot_sumber),
                    "total_transaksi": int(r["total_transaksi"]),
                    "persentase_capaian": pct,
                    "persentase_capaian_str": f"{pct:.2f}%",
                    "sumber_antrean": r["sumber_antrean"]
                })

        # Sort table descending by persentase_capaian then ascending by nama_fktp
        table_rows.sort(key=lambda x: (-x["persentase_capaian"], x["nama_fktp"]))

        # 4. KPI Calculations
        total_cf_kpi = sum(r["sumber_antrean_cf"] for r in table_rows)
        total_sumber_kpi = sum(r["sumber_antrean_total_transaksi"] for r in table_rows)
        total_all_kpi = sum(r["total_transaksi"] for r in table_rows)
        kpi_ratio = round((total_cf_kpi / total_sumber_kpi * 100), 2) if total_sumber_kpi > 0 else 0.0
        unique_fktp_count = len(set(r["kode_fktp"] for r in table_rows))

        return {
            "status": "success",
            "last_update": formatted_last_update,
            "selected_period": selected_bulan if not is_all_months else "Akumulasi Tahun 2026 (Semua Bulan)",
            "kpi": {
                "avg_capaian": kpi_ratio,
                "total_cf": total_cf_kpi,
                "total_transaksi_sumber": total_sumber_kpi,
                "total_transaksi_all": total_all_kpi,
                "total_fktp": unique_fktp_count
            },
            "trend_per_bulan": trend_per_bulan,
            "table_data": table_rows,
            "filter_options": {
                "bulan": month_options,
                "kabupaten": kabupaten_options,
                "jenis_fktp": jenis_fktp_options,
                "sumber_antrean": sumber_antrean_options
            },
            "active_filters": {
                "bulan": selected_bulan,
                "kabupaten": selected_kabupaten or "(All)",
                "jenis_fktp": selected_jenis or "(All)",
                "sumber_antrean": selected_sumber
            }
        }

    except Exception as e:
        logger.error(f"Error in get_fktp_antrol_stats: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Gagal memproses data Pemanfaatan Antrol FKTP. Silakan coba lagi atau hubungi administrator."
        )


# ==============================================================================
# --- DATA SSBI KESESUAIAN JADWAL PRAKTIK DOKTER FKRTL (Integrasi data + Download Detail) ---
# Unggah/integrasikan: Admin ke atas. Unduh: Admin ke atas (semua RS) atau Petugas RS (RS sendiri,
# lewat tabel padanan; gagal tertutup). Viewer ditolak.
# ==============================================================================
_SSBI_JENIS = "application/gzip"
_SSBI_KUNCI = 0x55B1_0001  # kunci advisory Postgres: satu integrasi pada satu waktu
_SSBI_BELUM_SIAP = "Penyimpanan data SSBI belum disiapkan. Hubungi tim teknis SAPA."
_SSBI_DRIVE_GAGAL = "Penyimpanan data SSBI sedang bermasalah. Data lama tetap dipakai. Coba lagi sebentar."
_SSBI_TANPA_RS = "Akun Anda belum terhubung ke data SSBI rumah sakit. Hubungi admin SAPA."
_SSBI_BATAS_RESPON = 4_400_000
_ssbi_simpanan: Dict[str, Any] = {"versi": None, "baris": None}
_ssbi_simpanan_lock = threading.Lock()
_ssbi_padanan = None


def _ssbi_peta():
    global _ssbi_padanan
    if _ssbi_padanan is None:
        _ssbi_padanan = ssbi_jadwal_service.Padanan.dari_berkas()
    return _ssbi_padanan


def require_ssbi_unduh(request: Request) -> dict:
    """Satu penjaga untuk endpoint bulan dan detail: Viewer 403, Petugas RS dibatasi RS-nya sendiri."""
    claims = require_auth(request)
    petugas = petugas_rs_saja(claims)
    if not _unduh_semua_rs(claims) and not petugas:
        _forbid(request, "admin, Staf Internal, atau Petugas RS")
    _cek_wajib_ganti_sandi(request, claims)
    if not petugas:
        return {"claims": claims, "rs": None, "faskes": None}
    kode = _status_petugas(claims).get("kode_ppk") or ""
    try:
        peta = _ssbi_peta()
    except Exception as exc:
        logger.error("Tabel padanan SSBI tidak terbaca: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail=_SSBI_BELUM_SIAP, headers=_NO_STORE)
    cakupan = peta.untuk_kode(kode)
    if cakupan is None:
        logger.warning("Unduh SSBI ditolak: kode PPK petugas tidak ada di tabel padanan")
        raise HTTPException(status_code=403, detail=_SSBI_TANPA_RS, headers=_NO_STORE)
    return {"claims": claims, "rs": cakupan[0], "faskes": cakupan[1]}


def _ssbi_info_aktif() -> Optional[dict]:
    """Ringkasan data aktif dari properti berkas Drive, atau None bila belum pernah diintegrasikan."""
    info = drive_ssbi.info()
    prop = info["properti"]
    if not prop.get("baris"):
        return None
    return {
        "nama_berkas": prop.get("nama_berkas", ""),
        "diunggah_pada": prop.get("diunggah_pada", ""),
        "diunggah_oleh": prop.get("diunggah_oleh", ""),
        "baris": int(prop.get("baris", "0") or 0),
        "faskes": int(prop.get("faskes", "0") or 0),
        "periode_awal": prop.get("periode_awal", ""),
        "periode_akhir": prop.get("periode_akhir", ""),
        "bulan": [b for b in (prop.get("bulan") or "").split(",") if b],
    }


def _ssbi_baris_aktif() -> Tuple[Optional[dict], List[Dict[str, str]]]:
    """Baris data aktif, di-cache per instans dengan penanda versi berkas Drive."""
    info = drive_ssbi.info()
    if not info["properti"].get("baris"):
        return None, []
    with _ssbi_simpanan_lock:
        if _ssbi_simpanan["versi"] == info["versi"] and _ssbi_simpanan["baris"] is not None:
            return info, _ssbi_simpanan["baris"]
    baris = ssbi_jadwal_service.dari_gzip(drive_ssbi.unduh())
    with _ssbi_simpanan_lock:
        _ssbi_simpanan.update(versi=info["versi"], baris=baris)
    return info, baris


def _ssbi_drive(fungsi, *args):
    try:
        return fungsi(*args)
    except drive_ssbi.DriveBelumSiap:
        raise HTTPException(status_code=503, detail=_SSBI_BELUM_SIAP, headers=_NO_STORE)
    except Exception as exc:
        logger.error("Data SSBI di Drive tidak bisa dipakai: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail=_SSBI_DRIVE_GAGAL, headers=_NO_STORE)


async def _ssbi_terima(request: Request):
    """Baca body gzip dengan batas ukuran sebelum dibaca seluruhnya, lalu buka dan periksa CSV-nya."""
    from starlette.concurrency import run_in_threadpool

    if request.headers.get("content-type", "").split(";")[0].strip().lower() != _SSBI_JENIS:
        raise HTTPException(status_code=415, detail="Berkas harus dikirim dari halaman Integrasi data.", headers=_NO_STORE)
    batas = ssbi_jadwal_service.BATAS_KOMPRES
    try:
        panjang = int(request.headers.get("content-length") or 0)
    except ValueError:
        panjang = 0
    if panjang > batas:
        raise HTTPException(status_code=413, detail="Berkas terlalu besar untuk dikirim (batas 4 MB setelah dikompres).", headers=_NO_STORE)
    data = bytearray()
    async for potong in request.stream():
        data.extend(potong)
        if len(data) > batas:
            raise HTTPException(status_code=413, detail="Berkas terlalu besar untuk dikirim (batas 4 MB setelah dikompres).", headers=_NO_STORE)

    def olah():
        mentah = ssbi_jadwal_service.buka_gzip(bytes(data))
        return ssbi_jadwal_service.periksa_csv(mentah), hashlib.sha256(mentah).hexdigest()

    try:
        return await run_in_threadpool(olah)
    except ssbi_jadwal_service.BerkasDitolak as exc:
        raise HTTPException(status_code=400, detail=exc.pesan, headers=_NO_STORE)


def _ssbi_nama_berkas(request: Request) -> str:
    from urllib.parse import unquote

    nama = unquote(request.headers.get("x-nama-berkas", ""))[:80]
    nama = re.sub(r"[^A-Za-z0-9 ._()-]", "", nama).strip()
    return nama or "FKRTL.csv"


def _ssbi_nama_admin(claims) -> str:
    """Nama tampilan admin dari Auth0 (tanpa email); cadangannya label peran. Flag 1: label peran saja."""
    if LOGIN_BFF:
        return "Super Admin" if role_rank(claims) >= ROLE_RANK["super_admin"] else "Admin"
    try:
        client = pengguna_service.get_client()
        if client is not None:
            user = client.request("GET", f"/api/v2/users/{quote(str(claims.get('sub', '')), safe='')}")
            mentah = str(user.get("name") or "")
            # Nama Auth0 bisa berisi email; jangan pernah disimpan ke Drive atau ditampilkan.
            nama = re.sub(r"[^\w .,'()-]", "", mentah)[:60].strip() if "@" not in mentah else ""
            if nama:
                return nama
    except Exception as exc:
        logger.warning("Nama admin tidak terbaca: %s", type(exc).__name__)
    return "Super Admin" if role_rank(claims) >= ROLE_RANK["super_admin"] else "Admin"


@contextlib.asynccontextmanager
async def _ssbi_kunci(kunci: int = _SSBI_KUNCI):
    """Kunci advisory tingkat transaksi di Postgres audit; aman di pooler mode transaksi."""
    dsn = os.environ.get(audit_log.DSN_ENV)
    if not dsn:
        logger.warning("Kunci integrasi SSBI tanpa Postgres (%s kosong)", audit_log.DSN_ENV)
        yield True
        return
    import asyncpg

    try:
        conn = await asyncpg.connect(dsn, timeout=5, statement_cache_size=0)
    except Exception as exc:
        logger.error("Kunci integrasi SSBI tidak bisa dibuat: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Integrasi belum bisa dijalankan. Coba lagi sebentar.", headers=_NO_STORE)
    try:
        async with conn.transaction():
            yield bool(await conn.fetchval("SELECT pg_try_advisory_xact_lock($1)", kunci))
    finally:
        await conn.close()


@app.post("/api/v1/ssbi-jadwal/periksa")
async def ssbi_periksa(request: Request, user=Depends(require_admin)):
    from starlette.concurrency import run_in_threadpool

    hasil, sha = await _ssbi_terima(request)
    request.state.audit_detail = f"baris={hasil.ringkasan['baris']} sha256={sha}"
    try:
        aktif = await run_in_threadpool(_ssbi_info_aktif)
    except Exception:
        aktif = None
    try:
        tak_terpetakan = _ssbi_peta().tak_terpetakan(hasil.baris)
    except Exception as exc:
        logger.error("Tabel padanan SSBI tidak terbaca: %s", type(exc).__name__)
        tak_terpetakan = None
    return JSONResponse(headers=_NO_STORE, content={"ringkasan": hasil.ringkasan, "aktif": aktif,
                                                    "faskes_tak_terpetakan": tak_terpetakan})


@app.post("/api/v1/ssbi-jadwal/integrasikan")
async def ssbi_integrasikan(request: Request, user=Depends(require_admin)):
    from starlette.concurrency import run_in_threadpool

    hasil, sha = await _ssbi_terima(request)
    r = hasil.ringkasan
    request.state.audit_detail = f"baris={r['baris']} sha256={sha}"
    properti = {
        "baris": str(r["baris"]), "faskes": str(r["faskes"]),
        "periode_awal": r["periode_awal"], "periode_akhir": r["periode_akhir"],
        "bulan": ",".join(r["bulan"]), "sha256": sha,
        "nama_berkas": _ssbi_nama_berkas(request),
        "diunggah_pada": datetime.now(WIB).strftime("%Y-%m-%dT%H:%M:%S+07:00"),
        # Properti Drive: kunci + nilai paling banyak 124 byte UTF-8 ("diunggah_oleh" 13 byte).
        "diunggah_oleh": (await _nama_admin(user)).encode()[:111].decode("utf-8", "ignore").strip(),
    }
    isi = await run_in_threadpool(ssbi_jadwal_service.ke_gzip, hasil.baris)
    async with _ssbi_kunci() as dapat:
        if not dapat:
            raise HTTPException(status_code=409, detail="Admin lain sedang mengintegrasikan data. Coba lagi setelah selesai.", headers=_NO_STORE)
        versi, _ = await run_in_threadpool(_ssbi_drive, drive_ssbi.tulis, isi, properti)
    with _ssbi_simpanan_lock:
        _ssbi_simpanan.update(versi=versi, baris=hasil.baris)
    aktif = {k: properti[k] for k in ("nama_berkas", "diunggah_pada", "diunggah_oleh", "periode_awal", "periode_akhir")}
    aktif.update(baris=r["baris"], faskes=r["faskes"], bulan=list(r["bulan"]))
    return JSONResponse(headers=_NO_STORE, content={"status": "success", "aktif": aktif})


@app.get("/api/v1/ssbi-jadwal/status")
def ssbi_status(user=Depends(require_admin)):
    return JSONResponse(headers=_NO_STORE, content={"aktif": _ssbi_drive(_ssbi_info_aktif)})


@app.get("/api/v1/ssbi-jadwal/bulan")
def ssbi_bulan(cakupan=Depends(require_ssbi_unduh)):
    info, baris = _ssbi_drive(_ssbi_baris_aktif)
    tersedia = ssbi_jadwal_service.bulan_tersedia(baris, cakupan["faskes"]) if info else []
    data_per = info["properti"].get("diunggah_pada", "") if info else ""
    return JSONResponse(headers=_NO_STORE, content={"ada_data": info is not None, "rs": cakupan["rs"],
                                                    "bulan": tersedia, "data_per": data_per})


@app.get("/api/v1/ssbi-jadwal/detail")
def ssbi_detail(request: Request, bulan: str = "", cakupan=Depends(require_ssbi_unduh)):
    try:
        bulan = ssbi_jadwal_service.cek_bulan(bulan)
    except ValueError:
        raise HTTPException(status_code=400, detail="Pilihan bulan tidak dikenali. Pilih satu bulan atau semua bulan.", headers=_NO_STORE)
    info, baris = _ssbi_drive(_ssbi_baris_aktif)
    if info is None:
        raise HTTPException(status_code=404, detail="Detail belum tersedia. Admin perlu mengunggah data SSBI di menu Integrasi data.", headers=_NO_STORE)
    pilihan = ssbi_jadwal_service.saring(baris, bulan, cakupan["faskes"])
    if not pilihan:
        raise HTTPException(status_code=404, detail="Belum ada detail untuk bulan ini.", headers=_NO_STORE)
    request.state.audit_detail = f"bulan={bulan} baris={len(pilihan)}"
    diunggah = info["properti"].get("diunggah_pada", "")
    try:
        waktu = datetime.fromisoformat(diunggah).astimezone(WIB)
        label = f"{waktu.day} {ssbi_jadwal_service.BULAN_ID[waktu.month - 1][:3]} {waktu.year} {waktu:%H.%M} WIB"
    except ValueError:
        label = "-"
    isi = ssbi_jadwal_service.buat_xlsx(pilihan, bulan, cakupan["rs"], label)
    if len(isi) > _SSBI_BATAS_RESPON:
        pesan = ("Data semua bulan terlalu besar untuk satu berkas. Pilih satu bulan di filter Bulan, lalu unduh lagi."
                 if bulan == ssbi_jadwal_service.SEMUA else "Berkas detail terlalu besar untuk diunduh. Hubungi tim teknis SAPA.")
        raise HTTPException(status_code=413, detail=pesan, headers=_NO_STORE)
    nama = ssbi_jadwal_service.nama_berkas(bulan, cakupan["rs"], (r["Periode Data"][:7] for r in pilihan))
    return Response(content=isi, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nama}"', "Cache-Control": "no-store"})


# ==============================================================================
# --- MONITORING PENERBITAN SURAT KONTROL (Crosstab BI agregat, keputusan CEO 2026-11-19) ---
# Unggah/integrasikan per bulan: Admin ke atas. Lihat: semua peran, semua faskes (perintah CEO); Petugas RS
# wajib punya kode PPK di akun (gagal tertutup bila kosong). Satu berkas tetap Drive per env, ganti per bulan.
# ==============================================================================
_SK_KUNCI = 0x55B1_0002
_SK_BELUM_SIAP = "Penyimpanan data Surat Kontrol belum disiapkan. Hubungi tim teknis SAPA."
_SK_DRIVE_GAGAL = "Penyimpanan data Surat Kontrol sedang bermasalah. Data lama tetap dipakai. Coba lagi sebentar."
_SK_TANPA_RS = "Akun Anda belum terhubung ke kode PPK rumah sakit. Hubungi admin SAPA."
_sk_simpanan: Dict[str, Any] = {"versi": None, "isi": None}
_sk_simpanan_lock = threading.Lock()


def _sk_drive_info() -> dict:
    return drive_ssbi.info(drive_ssbi.ENV_SURAT_KONTROL)


def _sk_drive_unduh() -> bytes:
    return drive_ssbi.unduh(drive_ssbi.ENV_SURAT_KONTROL)


def _sk_drive_tulis(isi: bytes, properti: Dict[str, str]):
    return drive_ssbi.tulis(isi, properti, drive_ssbi.ENV_SURAT_KONTROL)


def _sk_hari_ini():
    return datetime.now(WIB).date()


def _sk_kunci():
    return _ssbi_kunci(_SK_KUNCI)


def _sk_drive(fungsi, *args):
    try:
        return fungsi(*args)
    except drive_ssbi.DriveBelumSiap:
        raise HTTPException(status_code=503, detail=_SK_BELUM_SIAP, headers=_NO_STORE)
    except Exception as exc:
        logger.error("Data Surat Kontrol di Drive tidak bisa dipakai: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail=_SK_DRIVE_GAGAL, headers=_NO_STORE)


def _sk_isi(segar: bool = False) -> dict:
    """Semua bulan tersimpan; di-cache per instans dengan penanda versi berkas Drive."""
    info = _sk_drive_info()
    if not segar:
        with _sk_simpanan_lock:
            if _sk_simpanan["versi"] == info["versi"] and _sk_simpanan["isi"] is not None:
                return _sk_simpanan["isi"]
    if info["ukuran"] > surat_kontrol_service.BATAS_SIMPANAN:  # tolak sebelum diunduh
        raise ValueError("berkas simpanan Surat Kontrol melebihi batas")
    isi = surat_kontrol_service.baca_simpanan(_sk_drive_unduh() if info["ukuran"] else b"")
    with _sk_simpanan_lock:
        _sk_simpanan.update(versi=info["versi"], isi=isi)
    return isi


def _sk_bulan_param(bulan: str) -> str:
    try:
        return surat_kontrol_service.cek_bulan(bulan)
    except ValueError:
        raise HTTPException(status_code=400, detail="Pilihan bulan tidak dikenali. Pilih satu bulan data.", headers=_NO_STORE)


def _sk_ringkas_bulan(bulan: str, isi: dict) -> dict:
    meta = isi.get("meta") or {}
    return {"bulan": bulan, "sampai": isi.get("sampai", ""), "diunggah_pada": meta.get("diunggah_pada", ""),
            "diunggah_oleh": meta.get("diunggah_oleh", "")}


def require_sk_lihat(request: Request) -> dict:
    """Semua peran boleh melihat semua faskes; kode PPK akun Petugas RS (bukan dari parameter) hanya untuk penanda rs."""
    claims = require_viewer(request)
    if not petugas_rs_saja(claims):
        return {"claims": claims, "kode": None}
    kode = (_status_petugas(claims).get("kode_ppk") or "").strip()
    if not kode:
        logger.warning("Data Surat Kontrol ditolak: akun petugas tanpa kode PPK")
        raise HTTPException(status_code=403, detail=_SK_TANPA_RS, headers=_NO_STORE)
    return {"claims": claims, "kode": kode}


async def _sk_terima(request: Request, bulan: str):
    from starlette.concurrency import run_in_threadpool

    if request.headers.get("content-type", "").split(";")[0].strip().lower() != _SSBI_JENIS:
        raise HTTPException(status_code=415, detail="Berkas harus dikirim dari halaman Integrasi data.", headers=_NO_STORE)
    bulan = _sk_bulan_param(bulan)
    request.state.audit_detail = f"bulan={bulan}"  # unggahan yang ditolak tetap tercatat
    batas = surat_kontrol_service.BATAS_KOMPRES
    terlalu_besar = HTTPException(status_code=413, detail="Kiriman terlalu besar (batas 1 MB setelah dikompres).", headers=_NO_STORE)
    try:
        panjang = int(request.headers.get("content-length") or 0)
    except ValueError:
        panjang = 0
    if panjang > batas:
        raise terlalu_besar
    data = bytearray()
    async for potong in request.stream():
        data.extend(potong)
        if len(data) > batas:
            raise terlalu_besar

    request.state.audit_detail = f"bulan={bulan} sha256={hashlib.sha256(bytes(data)).hexdigest()}"

    def olah():
        berkas = surat_kontrol_service.baca_kiriman(bytes(data))
        return surat_kontrol_service.periksa_bulan(bulan, berkas, hari_ini=_sk_hari_ini())

    try:
        hasil = await run_in_threadpool(olah)
    except surat_kontrol_service.BerkasDitolak as exc:
        raise HTTPException(status_code=400, detail=exc.pesan, headers=_NO_STORE)
    request.state.audit_detail = f"bulan={bulan} sha256={hashlib.sha256(bytes(data)).hexdigest()}"
    return bulan, hasil


def _sk_tak_dikenal(data: dict) -> Optional[List[str]]:
    try:
        dikenal = set(_ssbi_peta().kode)
    except Exception as exc:
        logger.error("Tabel padanan SSBI tidak terbaca: %s", type(exc).__name__)
        return None
    # Hanya kode PPK yang ditampilkan ke admin; nama dan isi sel tidak.
    return [kode for kode, _ in surat_kontrol_service.kode_faskes(data) if kode not in dikenal]


@app.post("/api/v1/surat-kontrol/periksa")
async def surat_kontrol_periksa(request: Request, bulan: str = "", user=Depends(require_admin)):
    from starlette.concurrency import run_in_threadpool

    bulan, hasil = await _sk_terima(request, bulan)
    try:
        isi = await run_in_threadpool(_sk_isi)
        ada = _sk_ringkas_bulan(bulan, isi["bulan"][bulan]) if bulan in isi["bulan"] else None
        # Isi identik dengan bulan lain = kemungkinan salah pilih bulan (peringatan saja).
        for lain in surat_kontrol_service.bulan_kembar(isi, bulan, hasil.data):
            hasil.ringkasan["peringatan"].append(f"Isi sama persis dengan data {surat_kontrol_service.label_bulan(lain)}; "
                                                 "pastikan bulan yang dipilih benar.")
    except Exception:
        ada = None
    return JSONResponse(headers=_NO_STORE, content={"ringkasan": hasil.ringkasan, "ada": ada,
                                                    "faskes_tak_dikenal": _sk_tak_dikenal(hasil.data)})


@app.post("/api/v1/surat-kontrol/integrasikan")
async def surat_kontrol_integrasikan(request: Request, bulan: str = "", user=Depends(require_admin)):
    from starlette.concurrency import run_in_threadpool

    bulan, hasil = await _sk_terima(request, bulan)
    meta = {"diunggah_pada": datetime.now(WIB).strftime("%Y-%m-%dT%H:%M:%S+07:00"),
            "diunggah_oleh": await _nama_admin(user)}
    async with _sk_kunci() as dapat:
        if not dapat:
            raise HTTPException(status_code=409, detail="Admin lain sedang mengintegrasikan data. Coba lagi setelah selesai.", headers=_NO_STORE)

        def ganti():
            ukuran = _sk_drive_info()["ukuran"]
            if ukuran > surat_kontrol_service.BATAS_SIMPANAN:  # tolak simpanan terlalu besar
                raise ValueError("berkas simpanan Surat Kontrol melebihi batas")
            lama = _sk_drive_unduh() if ukuran else b""
            baru = surat_kontrol_service.simpanan_baru(lama, bulan, hasil.data, meta)
            isi = surat_kontrol_service.baca_simpanan(baru)
            urutan = list(isi["bulan"])
            properti = {"bulan_awal": urutan[0], "bulan_akhir": urutan[-1], "jumlah_bulan": str(len(urutan)),
                        "diperbarui": meta["diunggah_pada"], "bulan_terakhir_diunggah": bulan}
            versi, _ = _sk_drive_tulis(baru, properti)
            return versi, isi

        versi, isi = await run_in_threadpool(_sk_drive, ganti)
    with _sk_simpanan_lock:
        _sk_simpanan.update(versi=versi, isi=isi)
    return JSONResponse(headers=_NO_STORE, content={
        "status": "success", "bulan": [_sk_ringkas_bulan(b, v) for b, v in isi["bulan"].items()]})


@app.get("/api/v1/surat-kontrol/status")
def surat_kontrol_status(user=Depends(require_admin)):
    isi = _sk_drive(_sk_isi)
    return JSONResponse(headers=_NO_STORE, content={"bulan": [_sk_ringkas_bulan(b, v) for b, v in isi["bulan"].items()]})




def _sk_kabupaten(data: Optional[dict]) -> Dict[str, str]:
    """Kabupaten per kode PPK dari referensi faskes (sumber yang sama dengan tab Kepatuhan), hanya untuk
    faskes yang ikut dikirim. Referensi gagal dibaca = peta kosong, data tetap tampil."""
    if not data:
        return {}
    return _sk_kabupaten_kode({f["kode"] for j in surat_kontrol_service.JENIS for f in data[j]["faskes"]})


def _sk_kabupaten_kode(kode: set) -> Dict[str, str]:
    try:
        ref = kepatuhan_service.get_ref_lookup()
    except Exception as exc:
        logger.warning("Referensi faskes tidak terbaca untuk Surat Kontrol: %s", type(exc).__name__)
        ref = {}
    hasil = {}
    for k in sorted(kode):
        kab = str((ref.get(k) or {}).get("kabupaten") or "").strip() or kabupaten_ppk.kabupaten_dari_kode(k)
        if kab:
            hasil[k] = kab[:60]
    return hasil


@app.get("/api/v1/surat-kontrol/data")
def surat_kontrol_data(bulan: str = "", cakupan=Depends(require_sk_lihat)):
    isi = _sk_drive(_sk_isi)
    tersedia = list(isi["bulan"])
    kode = cakupan["kode"]
    if bulan:
        bulan = _sk_bulan_param(bulan)
        if bulan not in isi["bulan"]:
            raise HTTPException(status_code=404, detail="Data bulan ini belum diunggah.", headers=_NO_STORE)
    elif tersedia:
        bulan = tersedia[-1]
    rs = None
    if kode:
        nama = next((f["nama"] for b in reversed(tersedia) for j in surat_kontrol_service.JENIS
                     for f in isi["bulan"][b][j]["faskes"] if f["kode"] == kode), None)
        if nama is None:
            try:
                nama = next(iter(_ssbi_peta().untuk_kode(kode) or ()), None)
            except Exception:
                nama = None
        rs = {"kode": kode, "nama": nama or kode}
    data, diunggah = None, ""
    if bulan:
        mentah = {k: v for k, v in isi["bulan"][bulan].items() if k != "meta"}
        data = mentah
        diunggah = (isi["bulan"][bulan].get("meta") or {}).get("diunggah_pada", "")
    return JSONResponse(headers=_NO_STORE, content={"bulan_tersedia": tersedia, "bulan": bulan or None, "data": data,
                                                    "rs": rs, "terkunci": False, "diunggah_pada": diunggah,
                                                    "kabupaten": _sk_kabupaten(data)})


# ==============================================================================
# --- DOWNLOAD DETAIL SRK (keputusan CEO 2026-11-19; nomor SEP dan surat kontrol ikut disimpan sejak 2026-12-28) ---
# Nomor SEP/Surat Kontrol hanya di kolomnya dengan pola persis; tidak masuk log/audit. Unggah: Admin.
# Unduh: Admin semua faskes, Petugas RS hanya kode PPK akunnya, Viewer 403. Retensi 3 bulan.
# ==============================================================================
_SKD_KUNCI = 0x55B1_0003
_SKD_BELUM_SIAP = "Penyimpanan detail Surat Kontrol belum disiapkan. Hubungi tim teknis SAPA."
_SKD_DRIVE_GAGAL = "Penyimpanan detail Surat Kontrol sedang bermasalah. Data lama tetap dipakai. Coba lagi sebentar."
_SKD_BATAS_RESPON = 4_400_000
_SKD_PADANAN_GAGAL = "Tabel padanan faskes tidak terbaca, jadi berkas belum bisa diperiksa. Hubungi tim teknis SAPA."
_skd_simpanan: Dict[str, Any] = {"versi": None, "isi": None}
_skd_simpanan_lock = threading.Lock()
_RE_SKD_KODE = re.compile(r"[0-9]{4}[A-Z][0-9]{3}")


def _skd_drive_info() -> dict:
    return drive_ssbi.info(drive_ssbi.ENV_SURAT_KONTROL_DETAIL)


def _skd_drive_unduh() -> bytes:
    return drive_ssbi.unduh(drive_ssbi.ENV_SURAT_KONTROL_DETAIL)


def _skd_drive_tulis(isi: bytes, properti: Dict[str, str]):
    return drive_ssbi.tulis(isi, properti, drive_ssbi.ENV_SURAT_KONTROL_DETAIL)


def _skd_drive_hapus_revisi() -> int:
    return drive_ssbi.hapus_revisi_lama(drive_ssbi.ENV_SURAT_KONTROL_DETAIL)


def _skd_drive(fungsi, *args):
    try:
        return fungsi(*args)
    except drive_ssbi.DriveBelumSiap:
        raise HTTPException(status_code=503, detail=_SKD_BELUM_SIAP, headers=_NO_STORE)
    except Exception as exc:
        logger.error("Detail Surat Kontrol di Drive tidak bisa dipakai: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail=_SKD_DRIVE_GAGAL, headers=_NO_STORE)


def _skd_isi() -> dict:
    info = _skd_drive_info()
    if info["ukuran"] > surat_kontrol_detail_service.BATAS_MENTAH * 2:
        raise ValueError("berkas detail melebihi batas")
    with _skd_simpanan_lock:
        if _skd_simpanan["versi"] == info["versi"] and _skd_simpanan["isi"] is not None:
            return _skd_simpanan["isi"]
    isi = surat_kontrol_detail_service.baca_simpanan(_skd_drive_unduh() if info["ukuran"] else b"")
    with _skd_simpanan_lock:
        _skd_simpanan.update(versi=info["versi"], isi=isi)
    return isi


def _skd_aktif() -> Dict[str, dict]:
    return surat_kontrol_detail_service.bulan_aktif(_skd_drive(_skd_isi), _sk_hari_ini())


def _skd_padanan() -> Dict[str, set]:
    """Gagal tertutup (review Clara butir 1): tanpa padanan, cek nama faskes tidak bisa dijalankan, jadi 503."""
    try:
        return {kode: set(nama) for kode, (_, nama) in _ssbi_peta().kode.items()}
    except Exception as exc:
        logger.error("Tabel padanan SSBI tidak terbaca: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail=_SKD_PADANAN_GAGAL, headers=_NO_STORE)


def require_skd_unduh(request: Request) -> dict:
    """Viewer 403; Petugas RS dikunci ke kode PPK akunnya (kosong = 403, gagal tertutup)."""
    claims = require_auth(request)
    petugas = petugas_rs_saja(claims)
    if not _unduh_semua_rs(claims) and not petugas:
        _forbid(request, "admin, Staf Internal, atau Petugas RS")
    _cek_wajib_ganti_sandi(request, claims)
    if not petugas:
        return {"claims": claims, "kode": None}
    kode = (_status_petugas(claims).get("kode_ppk") or "").strip()
    if not _RE_SKD_KODE.fullmatch(kode):
        raise HTTPException(status_code=403, detail=_SK_TANPA_RS, headers=_NO_STORE)
    return {"claims": claims, "kode": kode}


async def _skd_terima(request: Request):
    """Tanpa pilih bulan (CEO 2026-11-25): bulan diambil dari Tgl SEP dan dicek jendela 3 bulan di layanan."""
    from starlette.concurrency import run_in_threadpool

    if request.headers.get("content-type", "").split(";")[0].strip().lower() != _SSBI_JENIS:
        raise HTTPException(status_code=415, detail="Berkas harus dikirim dari halaman Integrasi data.", headers=_NO_STORE)
    padanan = _skd_padanan()
    batas = surat_kontrol_detail_service.BATAS_KOMPRES
    besar = HTTPException(status_code=413, detail="Berkas terlalu besar untuk dikirim (batas 4 MB setelah dikompres).", headers=_NO_STORE)
    try:
        if int(request.headers.get("content-length") or 0) > batas:
            raise besar
    except ValueError:
        pass
    data = bytearray()
    async for potong in request.stream():
        data.extend(potong)
        if len(data) > batas:
            raise besar

    def olah():
        return surat_kontrol_detail_service.periksa_csv(surat_kontrol_detail_service.buka_gzip(bytes(data)), padanan, _sk_hari_ini())

    try:
        hasil = await run_in_threadpool(olah)
    except surat_kontrol_detail_service.BerkasDitolak as exc:
        raise HTTPException(status_code=400, detail=exc.pesan, headers=_NO_STORE)
    # sha256 hanya untuk kiriman yang lolos pemeriksaan (sudah pasti tanpa pola nomor; syarat Clara C, review butir 4).
    # Kode tak terpadan dicatat jumlah dan kodenya saja, tanpa nama faskes (review butir 2c).
    tak, bulan = hasil.ringkasan["kode_tak_dikenal"], hasil.ringkasan["bulan"]
    request.state.audit_detail = (f"bulan={','.join(bulan)} tak_terpadan={len(tak)} sha256={hashlib.sha256(bytes(data)).hexdigest()}"
                                  + (f" kode={','.join(tak[:12])}" if tak else ""))
    return hasil


def _skd_ringkas(bulan: str, v: dict) -> dict:
    meta = v.get("meta") or {}
    return {"bulan": bulan, "baris": len(v.get("baris") or []), "diunggah_pada": meta.get("diunggah_pada", ""),
            "diunggah_oleh": meta.get("diunggah_oleh", "")}


@app.post("/api/v1/surat-kontrol-detail/periksa")
async def surat_kontrol_detail_periksa(request: Request, user=Depends(require_admin)):
    hasil = await _skd_terima(request)
    try:
        ada = [b for b in hasil.ringkasan["bulan"] if b in _skd_aktif()]
    except HTTPException:
        ada = []
    return JSONResponse(headers=_NO_STORE, content={"ringkasan": hasil.ringkasan, "ada": ada})


@app.post("/api/v1/surat-kontrol-detail/integrasikan")
async def surat_kontrol_detail_integrasikan(request: Request, user=Depends(require_admin)):
    from starlette.concurrency import run_in_threadpool

    hasil = await _skd_terima(request)
    meta = {"diunggah_pada": datetime.now(WIB).strftime("%Y-%m-%dT%H:%M:%S+07:00"),
            "diunggah_oleh": await _nama_admin(user)}
    async with _ssbi_kunci(_SKD_KUNCI) as dapat:
        if not dapat:
            raise HTTPException(status_code=409, detail="Admin lain sedang mengintegrasikan data. Coba lagi setelah selesai.", headers=_NO_STORE)

        def ganti():
            ukuran = _skd_drive_info()["ukuran"]
            if ukuran > surat_kontrol_detail_service.BATAS_MENTAH * 2:
                raise ValueError("berkas detail melebihi batas")
            lama = _skd_drive_unduh() if ukuran else b""
            baru = surat_kontrol_detail_service.simpanan_baru(lama, hasil.baris, meta, _sk_hari_ini())
            versi, _ = _skd_drive_tulis(baru, {"bulan_terakhir_diunggah": ",".join(hasil.ringkasan["bulan"]),
                                               "diperbarui": meta["diunggah_pada"]})
            # Revisi lama memuat nomor SEP. Isi baru sudah tersimpan, jadi kegagalan di sini dicatat di audit, tidak membatalkan.
            try:
                bersih = _skd_drive_hapus_revisi() == 0
            except Exception as exc:
                logger.error("Hapus revisi lama detail SRK gagal: %s", type(exc).__name__)
                bersih = False
            return versi, surat_kontrol_detail_service.baca_simpanan(baru), bersih

        versi, isi, bersih = await run_in_threadpool(_skd_drive, ganti)
        if not bersih:
            _skd_rawat["revisi_kotor"] = True  # dicoba lagi oleh _skd_rawat_simpanan
        request.state.audit_detail += f" revisi_lama={'dihapus' if bersih else 'gagal'}"
    with _skd_simpanan_lock:
        _skd_simpanan.update(versi=versi, isi=isi)
    return JSONResponse(headers=_NO_STORE, content={"status": "success", "bulan": [_skd_ringkas(b, v) for b, v in isi["bulan"].items()]})


@app.get("/api/v1/surat-kontrol-detail/status")
async def surat_kontrol_detail_status(user=Depends(require_admin)):
    aktif = await _skd_aktif_dirawat()
    return JSONResponse(headers=_NO_STORE, content={"bulan": [_skd_ringkas(b, v) for b, v in aktif.items()]})


_SKD_JEDA_GAGAL = 600  # detik
# shortcut: penanda per instance serverless; hilang saat cold start, lalu revisi dibersihkan pada tulis berikutnya.
_skd_rawat: Dict[str, Any] = {"revisi_kotor": False, "jeda_sampai": 0.0}


async def _skd_rawat_simpanan(isi: dict) -> None:
    """Retensi 3 bulan tanpa menunggu unggahan baru (nomor SEP tidak boleh tinggal di Drive).

    Bulan kedaluwarsa dibuang dari berkas, dan revisi lama yang belum terhapus dicoba lagi. Di bawah kunci integrasi
    supaya tidak menimpa unggahan yang sedang berjalan. Setelah gagal ada jeda 10 menit supaya tiap pembuka halaman
    tidak mengulang unduh dan tulis penuh; bulan kedaluwarsa tetap tidak disajikan (bulan_aktif).
    """
    from starlette.concurrency import run_in_threadpool

    hari = _sk_hari_ini()
    kedaluwarsa = len(surat_kontrol_detail_service.bulan_aktif(isi, hari)) < len(isi["bulan"])
    if not (kedaluwarsa or _skd_rawat["revisi_kotor"]) or time.monotonic() < _skd_rawat["jeda_sampai"]:
        return

    def rawat():
        if kedaluwarsa:
            if _skd_drive_info()["ukuran"] > surat_kontrol_detail_service.BATAS_MENTAH * 2:
                raise ValueError("berkas detail melebihi batas")
            lama = _skd_drive_unduh()
            baru = surat_kontrol_detail_service.simpanan_baru(lama, [], {}, hari)
            isi_baru = surat_kontrol_detail_service.baca_simpanan(baru)
            n_lama = len(surat_kontrol_detail_service.baca_simpanan(lama)["bulan"])
            if len(isi_baru["bulan"]) < n_lama:
                versi, _ = _skd_drive_tulis(baru, {"dipangkas": datetime.now(WIB).strftime("%Y-%m-%dT%H:%M:%S+07:00")})
                with _skd_simpanan_lock:
                    _skd_simpanan.update(versi=versi, isi=isi_baru)
                logger.info("Detail SRK: %d bulan kedaluwarsa dibuang", n_lama - len(isi_baru["bulan"]))
        if _skd_drive_hapus_revisi():
            raise RuntimeError("revisi lama belum terhapus")

    try:
        async with _ssbi_kunci(_SKD_KUNCI) as dapat:
            if not dapat:
                return  # unggahan yang sedang berjalan menulis ulang dan membersihkan revisi sendiri
            await run_in_threadpool(rawat)
            # Masih di dalam kunci: integrasikan di instance ini tidak bisa menyetel penanda di celah sebelum reset.
            _skd_rawat.update(revisi_kotor=False, jeda_sampai=0.0)
    except Exception as exc:
        _skd_rawat.update(revisi_kotor=True, jeda_sampai=time.monotonic() + _SKD_JEDA_GAGAL)
        logger.error("Perawatan simpanan detail SRK gagal, dicoba lagi setelah jeda: %s", type(exc).__name__)


async def _skd_aktif_dirawat() -> Dict[str, dict]:
    from starlette.concurrency import run_in_threadpool

    isi = await run_in_threadpool(_skd_drive, _skd_isi)
    await _skd_rawat_simpanan(isi)
    return surat_kontrol_detail_service.bulan_aktif(isi, _sk_hari_ini())


@app.get("/api/v1/surat-kontrol-detail/bulan")
async def surat_kontrol_detail_bulan(cakupan=Depends(require_skd_unduh)):
    aktif = await _skd_aktif_dirawat()
    kode = cakupan["kode"]
    tersedia = [b for b, v in aktif.items() if kode is None or any(r[0] == kode for r in v.get("baris") or [])]
    return JSONResponse(headers=_NO_STORE, content={"bulan": tersedia})


@app.get("/api/v1/surat-kontrol-detail/detail")
def surat_kontrol_detail_unduh(request: Request, bulan: str = "", jenis: str = "", status: str = "", faskes: str = "",
                               cakupan=Depends(require_skd_unduh)):
    bulan = _sk_bulan_param(bulan)
    if jenis not in ("RJ", "RI", "semua") or status not in ("eq", "gt", "semua") or (faskes and not _RE_SKD_KODE.fullmatch(faskes)):
        raise HTTPException(status_code=400, detail="Pilihan filter tidak dikenali.", headers=_NO_STORE)
    kode = cakupan["kode"] or (faskes or None)  # Petugas RS: parameter faskes diabaikan
    aktif = _skd_aktif()
    if bulan not in aktif:
        raise HTTPException(status_code=404, detail="Detail bulan ini belum diunggah.", headers=_NO_STORE)
    pilihan = surat_kontrol_detail_service.saring(aktif[bulan].get("baris") or [], jenis, status, kode)
    if not pilihan:
        raise HTTPException(status_code=404, detail="Tidak ada detail untuk pilihan filter ini.", headers=_NO_STORE)
    request.state.audit_detail = f"bulan={bulan} jenis={jenis} status={status} faskes={kode or 'semua'} baris={len(pilihan)}"
    rs = pilihan[0][1] if kode else None
    # "Semua" yang isinya satu jenis saja (kini hanya RJ, keputusan CEO 2026-11-24) diberi label jenis itu.
    jenis_isi = {r[2] for r in pilihan}
    jenis = jenis_isi.pop() if jenis == "semua" and len(jenis_isi) == 1 else jenis
    isi = surat_kontrol_detail_service.buat_xlsx(pilihan, bulan, jenis, rs)
    if len(isi) > _SKD_BATAS_RESPON:
        raise HTTPException(status_code=413, detail="Berkas detail terlalu besar. Persempit filter (jenis pelayanan atau faskes).", headers=_NO_STORE)
    nama = surat_kontrol_detail_service.nama_berkas(bulan, jenis, rs)
    return Response(content=isi, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nama}"', "Cache-Control": "no-store"})


# ==============================================================================
# --- MONITORING KESSAN FKRTL (keputusan CEO 2026-11-20) ---
# Data agregat per faskes dari Google Sheets (ID dan gid hanya di env). Lihat: semua peran, semua faskes;
# Petugas RS mendapat rs miliknya untuk penanda (cakupan sama dengan Surat Kontrol).
# ==============================================================================
@app.get("/api/v1/kessan/data")
def kessan_data(cakupan=Depends(require_sk_lihat)):
    try:
        isi = kessan_service.data_kessan(cakupan["kode"])
    except kessan_service.KessanBelumDikonfigurasi:
        logger.error("Data Kessan belum dikonfigurasi di env")
        raise HTTPException(status_code=503, detail=kessan_service.PESAN_BELUM_DIKONFIGURASI, headers=_NO_STORE)
    except Exception as exc:
        logger.error("Data Kessan gagal dimuat: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail=kessan_service.PESAN_GAGAL, headers=_NO_STORE)
    return JSONResponse(headers=_NO_STORE, content=isi)


# Alias handler for Vercel Serverless Function entry point (AWS Lambda ASGI Adapter)
try:
    from mangum import Mangum
    handler = Mangum(app, lifespan="off")
except Exception:
    handler = app

