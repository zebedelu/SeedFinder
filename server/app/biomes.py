"""Biome API — /GetBiomeAt and /GetBiomes.

Biome data is the same for Java and Bedrock, so these routes take no edition
parameter; they do take the optional `version` label (same allowlist as /scan,
empty/absent = newest), because biomes change between game versions. All
sampling happens on the engine's native 4-block biome grid; `scale` only sets
the distance between samples. scale 8/16 go through the sparse sampler, which
only exists from 1.18 onward — older versions are refused there and only work
at scale 4.

Ported from the hosted API (private repo `mineseedfinder`, app/biomes.py). The
two copies are independent on purpose: this one runs in the Windows exe, the
other on Vercel. A fix in the sampling rules has to be applied in both.
"""

import ctypes
import json
import math
import struct
import string
import zlib

from flask import Blueprint, Response, jsonify, request

from . import native
from .api import VERSIONS

biomes_bp = Blueprint("biomes", __name__)

# --- input limits -----------------------------------------------------------
MIN_SIZE = 1
MAX_SIZE = 100
SCALES = (4, 8, 16)
GRID_SCALE = 4          # resolução nativa do bioma (4 blocos por célula)
Y_LEVEL = 79            # altura do motor em unidades 1:4 (319 >> 2)
COORD_LIMIT = 1_000_000_000

# Amostragem esparsa (seedfinder_biome_samples) só existe de 1.18 em diante: o
# cubiomes não inicializa o gerador de noise antes disso (é layer stack) e a
# chamada estoura. VERSIONS vai do mais novo para o mais antigo, então tudo
# depois de "1.18" é mais velho — aí só a grade (scale 4) responde.
_SPARSE_FROM = VERSIONS.index("1.18")

# 1h no browser, 1 dia na borda; a resposta é determinística por (seed, x, z,
# size, scale) e imutável.
CACHE_CONTROL = (
    "public, max-age=3600, s-maxage=86400, stale-while-revalidate=604800")


# --- engine access ----------------------------------------------------------
def _engine():
    if native.lib is None:
        return None
    grid = getattr(native.lib, "seedfinder_biome_grid", None)
    pal = getattr(native.lib, "seedfinder_biome_palette", None)
    if grid is None or pal is None:
        return None
    return grid, pal


_palette_cache = None


def _palette(pal_fn):
    """{'colors': [(r,g,b) x256], 'names': {id: name}} — estático, cacheado."""
    global _palette_cache
    if _palette_cache is None:
        ptr = pal_fn()
        if not ptr:
            raise RuntimeError("biome palette allocation failed")
        try:
            raw = ctypes.string_at(ptr).decode("utf-8")
        finally:
            native.lib.seedfinder_free_result(ptr)
        data = json.loads(raw)
        _palette_cache = {
            "colors": [tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
                       for c in data["colors"]],
            "names": {int(k): v for k, v in data["names"].items()},
        }
    return _palette_cache


def _grid(grid_fn, seed, x0, z0, sx, sz, version=None):
    """Buffer sx*sz (row-major, out[z*sx + x]) na resolução de 4 blocos."""
    buf = (ctypes.c_int * (sx * sz))()
    rc = grid_fn(ctypes.c_uint64(seed), x0, z0, sx, sz, GRID_SCALE, Y_LEVEL, buf,
                 ctypes.c_char_p(version.encode()) if version else None)
    if rc != 0:
        raise RuntimeError(f"biome grid failed (code {rc})")
    return buf


# --- caracteres estáveis para outputformat=text/json ------------------------
# 55 biomas modernos do Overworld, ordem crescente de ID do cubiomes.
# A tabela da documentação é gerada desta tupla — manter as duas em sincronia.
_BIOME_IDS = (
    0, 1, 2, 3, 4, 5, 6, 7,
    10, 11, 12, 14, 16, 21, 23, 24, 25, 26, 27, 29, 30, 32, 34, 35, 36, 37,
    38, 44, 45, 46, 47, 48, 49, 50, 129, 131, 132, 140, 155, 160, 163, 165,
    168, 174, 175, 177, 178, 179, 180, 181, 182, 183, 184, 185, 186,
)
_CHAR_POOL = string.ascii_uppercase + string.ascii_lowercase + string.digits
assert len(_BIOME_IDS) <= len(_CHAR_POOL), "char pool exhausted"
BIOME_CHARS = {bid: _CHAR_POOL[i] for i, bid in enumerate(_BIOME_IDS)}


# --- erros / parsing --------------------------------------------------------
class _ParamError(Exception):
    def __init__(self, message, param):
        super().__init__(message)
        self.param = param


def _q(name):
    return (request.args.get(name) or "").strip()


def _seed():
    raw = _q("seed")
    if not raw:
        raise _ParamError("seed is required", "seed")
    try:
        # mesma máscara do /scan: seeds negativas do jogo viram uint64
        return int(raw) & 0xFFFFFFFFFFFFFFFF
    except ValueError:
        raise _ParamError(f"invalid value for 'seed': {raw!r}", "seed")


def _version():
    """Rótulo de versão (allowlist de app/api.py); vazio = mais recente."""
    raw = _q("version")
    if not raw:
        return None
    if raw not in VERSIONS:
        raise _ParamError(f"invalid value for 'version': {raw!r}", "version")
    return raw


def _block(name):
    raw = _q(name)
    if not raw:
        raise _ParamError(f"{name} is required", name)
    try:
        v = float(raw)
    except ValueError:
        raise _ParamError(f"invalid value for {name!r}: {raw!r}", name)
    if not math.isfinite(v) or abs(v) > COORD_LIMIT:
        raise _ParamError(
            f"{name} must be a finite coordinate within ±{COORD_LIMIT}", name)
    return int(math.floor(v))


def _error(message, status=400, params=None):
    body = {"error": message}
    if params:
        body["missing_or_invalid"] = params
    return jsonify(body), status


def _unavailable():
    return jsonify({
        "error": ("biome support is not available in this build of the "
                  "native library."),
        "hint": ("Replace seedfinder_lib.dll/.so with a build that exports "
                 "seedfinder_biome_grid / seedfinder_biome_palette."),
    }), 503


def _finish(resp):
    resp.headers["Cache-Control"] = CACHE_CONTROL
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    return resp


# --- rotas ------------------------------------------------------------------
@biomes_bp.route("/GetBiomeAt")
def get_biome_at():
    try:
        seed, x, z = _seed(), _block("x"), _block("z")
        version = _version()
    except _ParamError as e:
        return _error(str(e), 400, [e.param])

    engine = _engine()
    if engine is None:
        return _unavailable()
    grid_fn, pal_fn = engine

    try:
        x0 = (x // GRID_SCALE) * GRID_SCALE   # floor também p/ negativos
        z0 = (z // GRID_SCALE) * GRID_SCALE
        biome_id = _grid(grid_fn, seed, x0, z0, 1, 1, version)[0]
        name = _palette(pal_fn)["names"].get(biome_id, f"unknown_{biome_id}")
    except Exception as e:
        return _error(f"biome lookup failed: {e}", 500)

    return _finish(Response(f"minecraft:{name}", mimetype="text/plain"))


def _int_param(name, default, low, high, message):
    raw = _q(name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise _ParamError(f"invalid value for {name!r}: {raw!r}", name)
    if value < low or value > high:
        raise _ParamError(message, name)
    return value


def _sample_rows_points(fn, seed, x, z, size, scale, version=None):
    """Amostra só os size*size pontos pedidos (uma chamada ao motor)."""
    half = size // 2
    n = size * size
    xs = (ctypes.c_int * n)()
    zs = (ctypes.c_int * n)()
    out = (ctypes.c_int * n)()
    k = 0
    for j in range(size):
        pz = z + (j - half) * scale
        for i in range(size):
            xs[k] = x + (i - half) * scale
            zs[k] = pz
            k += 1
    rc = fn(ctypes.c_uint64(seed), xs, zs, n, Y_LEVEL, out,
            ctypes.c_char_p(version.encode()) if version else None)
    if rc != 0:
        raise RuntimeError(f"biome samples failed (code {rc})")
    return [list(out[j * size:(j + 1) * size]) for j in range(size)]


def _sample_rows_grid(grid_fn, seed, x, z, size, scale, version=None):
    """Caminho antigo: gera a grade de 4 blocos que cobre a bbox."""
    half = size // 2
    min_x = x - half * scale
    min_z = z - half * scale
    last_x = min_x + (size - 1) * scale
    last_z = min_z + (size - 1) * scale
    cx0, cz0 = min_x // GRID_SCALE, min_z // GRID_SCALE
    cx1, cz1 = last_x // GRID_SCALE, last_z // GRID_SCALE
    sx, sz = cx1 - cx0 + 1, cz1 - cz0 + 1
    buf = _grid(grid_fn, seed, cx0 * GRID_SCALE, cz0 * GRID_SCALE, sx, sz,
                version)
    rows = []
    for j in range(size):
        pz = min_z + j * scale
        base = (pz // GRID_SCALE - cz0) * sx
        rows.append([
            buf[base + (min_x + i * scale) // GRID_SCALE - cx0]
            for i in range(size)
        ])
    return rows


def _sample_rows(grid_fn, seed, x, z, size, scale, version=None):
    """Usa a amostragem esparsa quando o binário a exporta; senão, a grade.

    Só vale a pena em scale 8/16: em scale 4 a grade já gera exatamente
    size² células, e montar os arrays de pontos no Python custa ~6 ms a mais.
    O samples recusa versão anterior a 1.18 — a rota barra antes (400), então
    um rc != 0 aqui é erro de verdade, nunca "cai para o mais novo".
    """
    fn = getattr(native.lib, "seedfinder_biome_samples", None)
    if fn is not None and scale > GRID_SCALE:
        return _sample_rows_points(fn, seed, x, z, size, scale, version)
    return _sample_rows_grid(grid_fn, seed, x, z, size, scale, version)


def _char_rows(rows):
    return ["".join(BIOME_CHARS.get(v, "?") for v in row) for row in rows]


@biomes_bp.route("/GetBiomes")
def get_biomes():
    try:
        seed = _seed()
        x, z = _block("x"), _block("z")
        size = _int_param("size", 1, MIN_SIZE, MAX_SIZE,
                          f"size must be between {MIN_SIZE} and {MAX_SIZE}")
        scale = _int_param("scale", 4, min(SCALES), max(SCALES),
                           "scale must be 4, 8 or 16")
        if scale not in SCALES:
            raise _ParamError("scale must be 4, 8 or 16", "scale")
        version = _version()
        # scale 8/16 vão pelo samples (só de 1.18 em diante); nas versões mais
        # velhas a grade (scale 4) é o único caminho que existe.
        if version and scale > GRID_SCALE and VERSIONS.index(version) > _SPARSE_FROM:
            raise _ParamError(
                f"version {version!r} only supports scale {GRID_SCALE}: spot "
                "sampling (scale 8 or 16) exists from 1.18 onward", "version")
    except _ParamError as e:
        return _error(str(e), 400, [e.param])

    fmt = (_q("outputformat") or "image").lower()
    if fmt not in ("text", "json", "image"):
        return _error("outputformat must be text, json or image", 400,
                      ["outputformat"])

    engine = _engine()
    if engine is None:
        return _unavailable()
    grid_fn, pal_fn = engine

    try:
        rows = _sample_rows(grid_fn, seed, x, z, size, scale, version)
        chars = _char_rows(rows)
        if fmt == "image":
            palette = _palette(pal_fn)
            return _finish(Response(_png(rows, palette["colors"]),
                                    mimetype="image/png"))
    except Exception as e:
        return _error(f"biome grid failed: {e}", 500)

    if fmt == "text":
        return _finish(Response("\n".join(chars), mimetype="text/plain"))

    body = "[\n" + ",\n".join(json.dumps(row) for row in chars) + "\n]"
    return _finish(Response(body, mimetype="application/json"))


def _png(rows, colors):
    """PNG indexado (color type 3), 1 pixel por amostra, sem dependências."""
    height = len(rows)
    width = len(rows[0])
    raw = bytearray()
    for row in rows:
        raw.append(0)                    # filtro "None" por linha
        raw.extend(row)                  # ids de bioma 0..255 = índices
    plte = b"".join(bytes(colors[i]) for i in range(256))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"PLTE", plte)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))
