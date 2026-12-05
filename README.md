<p align="center">
  <img src="server/logo/logo.ico" height="140" alt="SeedFinder logo">
</p>

<h1 align="center">SeedFinder</h1>

<p align="center">
  <b>Find Minecraft Bedrock and Java structures - as a REST API, and as an overlay inside Flarial Client.</b>
</p>

<p align="center">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-blue">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Minecraft%20Bedrock%20%2B%20Java-4c1">
</p>

SeedFinder looks up nearby Minecraft **Bedrock Edition** and **Java Edition** structures - villages, buried treasure, ancient cities, ocean monuments, and so on - given a world seed and a player position. Under the hood it's a small C engine built on [cubiomes](https://github.com/Cubitect/cubiomes) (Java placement) plus Bedrock-specific structure overrides, exposed over HTTP, and hooked into an overlay module for [Flarial Client](https://flarial.xyz).

You can call the hosted API directly from any language, or drop the Lua module into Flarial and get structures listed in-game, sorted by distance, without touching a browser-based seed map.

![SeedFinder overlay showing nearby villages sorted by distance](screenshots/village1.png)

---

## Table of contents

- [Tech stack](#tech-stack)
- [Features](#features)
- [Live example](#live-example)
- [Two ways to use SeedFinder](#two-ways-to-use-seedfinder)
- [How it works](#how-it-works)
- [API reference](#api-reference)
- [Supported structures](#supported-structures)
- [Building from source](#building-from-source)
- [Benchmarks](#benchmarks)
- [Why SeedFinder?](#why-seedfinder)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [Credits](#credits)
- [License](#license)
- [Authors](#authors)

---

## Tech stack

| Component | Language | Role |
|---|---|---|
| `core/` | C (+ an experimental C++ bridge) | Wraps cubiomes and Bedrock/Java structure math into a shared library (`seedfinder_lib.dll` / `.so`) |
| `server/` | Python (Flask) | Loads that library with `ctypes`, exposes it over HTTP |
| `script/` | Lua | Runs inside Flarial Client, calls the API, draws the ImGui overlay |

Target platform is Minecraft Bedrock Edition (1.18 through the latest release) and Minecraft Java Edition (latest release - `/scan/java`, powered directly by cubiomes' Java placement). Most players just want the packaged Windows workflow (`SeedFinder.exe` + Lua script); the API underneath is plain HTTP and doesn't care what OS or language is calling it.

## Features

- **Native scan engine.** The actual search runs in compiled C against cubiomes, not Lua or Python, so it stays fast even at large radii - see [Benchmarks](#benchmarks) for real numbers.
- **Plain REST API.** Structure search as `/GetStructures` (or its original name `/scan`), plus biome lookups at `/GetBiomeAt` and `/GetBiomes`. Each takes **GET** (query string) and **POST** (JSON or form body, same keys). No SDK, no auth.
- **Bedrock and Java in one API.** The same 17 structure types are predicted for both editions; `/GetStructures` picks the edition with `mc=java`/`bedrock` (default `bedrock`), or use the fixed `/GetStructures/java` / `/GetStructures/bedrock` paths. The `version` parameter targets a Java game version.
- **Official site.** The pages live at `https://www.mineseedfinder.com` (documentation, console) and the JSON API at `https://api.mineseedfinder.com` - a free hosted instance you can call without building or running anything yourself.
- **In-game overlay for Flarial Client**, results sorted by distance, rendered with ImGui.
- **17 working structure types** - villages, temples, ocean structures, ancient cities, mansions, portals, and more. Full list [below](#supported-structures).
- **Multi-type queries** - ask for several structures in one request (`types=5,8,9`) instead of one call per type.
- **SeedCracker lives on the site.** The local executable no longer serves a crack route. The engine is still in `core/`; the browser console at [mineseedfinder.com/seedcracker](https://www.mineseedfinder.com/seedcracker) is the supported way to crack a seed.
- **No dependencies for players.** The packaged `.exe` bundles the server itself; no Python or pip needed on the player's machine.
- MIT, source available, and nothing in the code sends data anywhere except the request you made.

## Live example

No install, no local server - this hits the hosted API directly:

```bash
curl "https://api.mineseedfinder.com/GetStructures?seed=1234567890&x=0&z=0&radius=100&max=20&types=5"
```

```json
{
  "results": [
    { "name": "village", "x": 696, "z": 376, "distance": 48.8 }
  ]
}
```

`types=5` is Village. Try `14` for Buried Treasure, `13` for Ancient City, or a few at once with `types=5,8,9`. Full ID table is [below](#supported-structures).

## Two ways to use SeedFinder

**A. In Minecraft, through Flarial Client.** This is the packaged path most players want:

1. Download `SeedFinder.exe` and `SeedFinder.lua` from [Releases](../../releases).
2. Run `SeedFinder.exe` - it starts a local server on `http://127.0.0.1:7890`.
3. Copy `SeedFinder.lua` into `%localappdata%\Flarial\Client\Scripts\Modules`.
4. Open Minecraft with Flarial Client. SeedFinder shows up in your module list and talks to the local server automatically.

```bat
REM Optional: custom port/host
SeedFinder.exe --port 8080 --host 0.0.0.0
```

![SeedFinder overlay showing nearby Ancient Cities in the Deep Dark](screenshots/ancient_city1.png)

**B. As a plain HTTP API**, if you're building something of your own - a bot, a tool, a site. Point it at the hosted instance, or [run your own](#building-from-source):

```python
import requests

BASE = "https://api.mineseedfinder.com"

def scan(seed, x=0, z=0, radius=100, max_=20, types="5"):
    params = {"seed": seed, "x": x, "z": z, "radius": radius, "max": max_, "types": types}
    r = requests.get(f"{BASE}/GetStructures", params=params, timeout=15)
    r.raise_for_status()
    return r.json()

for s in scan(seed=31415, radius=100, max_=50, types="5,8,9")["results"]:
    print(f"{s['name']:<14} (x={s['x']}, z={s['z']}) dist={s['distance']}")
```

```javascript
// Node 18+, no dependencies
const BASE = "https://api.mineseedfinder.com";

async function scan(seed, x = 0, z = 0, radius = 100, max = 20, types = "5") {
  const url = new URL("/GetStructures", BASE);
  Object.entries({ seed, x, z, radius, max, types }).forEach(([k, v]) => url.searchParams.set(k, v));
  const res = await fetch(url, { signal: AbortSignal.timeout(15000) });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
```

```lua
-- Inside a Flarial Client module; `network` is a Flarial global
local BASE = "http://127.0.0.1:7890" -- or https://api.mineseedfinder.com
local function scan(seed, x, z, radius, maxResults, types)
  local url = string.format("%s/GetStructures?seed=%d&x=%d&z=%d&radius=%d&max=%d&types=%s",
    BASE, seed, x, z, radius, maxResults, types)
  local resp = network.get(url)
  if not resp or resp.code ~= 200 then return nil end
  return resp.body -- JSON string
end
```

## How it works

```
Flarial Lua Script  --HTTP-->  Flask server  --ctypes-->  seedfinder_lib (.so / .dll)  -->  cubiomes
   (in Minecraft)               (port 7890)                  (compiled from core/)
```

1. **C core** (`core/`) - `seedfinder_wrapper.c` links cubiomes statically and implements the shared scan loop (`scan_impl`) behind two exports: `seedfinder_scan()` (Bedrock) and `seedfinder_scan_java()` (Java). For each requested structure type it walks the relevant grid regions around the player within `radius`, checks biome viability, computes distance, sorts, caps at `max`, and returns a hand-built JSON string across the ABI boundary (freed afterward with `seedfinder_free_result`). A flag switches the placer - Bedrock's `getBedrockStructurePos` vs cubiomes' Java `getStructurePos` - and the matching biome gate: Bedrock checks the structure's own cell (`bedrockViableBiome` in `core/viability.c`), Java uses cubiomes' native `isViableStructurePos`.
2. **HTTP server** (`server/`) - a single Flask app package (`server/app/`) loads that shared library and exposes `/status`, the structure routes (`/GetStructures`, `/GetStructures/java`, `/GetStructures/bedrock`, plus the `/scan` aliases) and the biome routes (`/GetBiomeAt`, `/GetBiomes`). One codebase serves every deployment: `server/index.py` is the WSGI entry, the same file runs locally on Windows and Linux via `server/start.bat` / `server/start.sh`, and it's what gets frozen into `SeedFinder.exe` by `server/build_exe.py`.
3. **Flarial script** (`script/SeedFinder.lua`) - polls `/status`, calls `/GetStructures` with the player's live coordinates, and draws the results in an ImGui panel with a name-to-icon lookup. Leaving the Server URL field empty connects to the hosted API (https://api.mineseedfinder.com); entering a URL (e.g. the local `127.0.0.1:7890`) overrides it.

There's also an experimental fourth path in `core/SeedFinderBridge.cpp` / `.h`: a direct Lua↔C bridge meant to be compiled straight into the Flarial Client DLL, cutting out the HTTP hop entirely. It's set up in `CMakeLists.txt` but the shipped Lua script doesn't use it yet - see [Roadmap](#roadmap).

## SeedCracker

SeedCracker walks the other way: you describe a structure layout and it returns the seeds that generate it. It lives on the site at [mineseedfinder.com/seedcracker](https://www.mineseedfinder.com/seedcracker) and runs in your browser, so nothing is downloaded.

The local `/seedcracker` route is gone as of v1.6.0. The native engine is still in `core/` (`crack_mt.c`, `crack64.c`, `crack_java.c`, `crack_mitm.c`) and the module is still in `server/app/seedcracker.py`; it just is not registered in the local server anymore. Re-enabling it is a blueprint registration away.

## API reference

The hosted API has a rate limit of 60 requests per IP per minute. A local server (`http://127.0.0.1:7890`) has no such limit.

### `GET /status`

```json
{"status": "ok"}
```

### `GET|POST /GetStructures`, `/GetStructures/java`, `/GetStructures/bedrock`

`/GetStructures` is the public name; `/scan`, `/scan/java` and `/scan/bedrock` still answer with the exact same handlers. Every route accepts **GET** (query string) and **POST** (a JSON object or form data with the same keys).

| Endpoint | Edition |
|---|---|
| `/GetStructures` (alias `/scan`) | from the `mc` param - default `bedrock` |
| `/GetStructures/bedrock` (alias `/scan/bedrock`) | Bedrock, fixed |
| `/GetStructures/java` (alias `/scan/java`) | Java, fixed |

| Param | Type | Default | Notes |
|---|---|---|---|
| `seed` | integer | `0` | World seed. Negative values are accepted and folded into an unsigned 64-bit seed, the way Minecraft represents seeds internally. |
| `x` | float | `0` | Player X block position. |
| `z` | float | `0` | Player Z block position. |
| `radius` | integer | `100` | Search radius in **chunks**. Negative -> 400. |
| `max` | integer | `20` | Max results returned, sorted by distance ascending. Negative -> 400. |
| `types` | string | `"5"` | Comma-separated [structure IDs](#supported-structures), e.g. `"5,8,9"`. In JSON bodies it must be the same comma-separated **string** (not an array). |
| `mc` | string | `"bedrock"` | `java` or `bedrock`, resolved by the **first letter** (`j…` / `b…`, case-insensitive) - so a typo like `jova` still counts as Java. Any other first letter -> 400. Only used by the plain route; the fixed paths silently ignore it. |
| `version` | string | newest | Java game version: `1.21 WD`, `1.21.3`, `1.20`, `1.19.4`, `1.19.2`, `1.18`, `1.17`, `1.15`, `1.14` or `1.13`. Anything else -> 400. Ignored on Bedrock. |

```bash
# GET, Bedrock (default)
curl "https://api.mineseedfinder.com/GetStructures?seed=31415&x=0&z=0&radius=100&max=50&types=5,8,9"

# GET, Java, pinned to 1.20
curl "https://api.mineseedfinder.com/GetStructures/java?seed=31415&x=0&z=0&radius=100&max=50&types=5,8,9&version=1.20"

# POST, Java (JSON body, same keys)
curl -X POST "https://api.mineseedfinder.com/GetStructures" \
  -H "Content-Type: application/json" \
  -d '{"seed": 31415, "x": 0, "z": 0, "radius": 100, "max": 50, "types": "5,8,9", "mc": "java"}'
```

Response (identical shape for both editions):

```json
{
  "results": [
    { "name": "village", "x": 696, "z": 376, "distance": 48.8 }
  ]
}
```

`distance` is in chunks, rounded to one decimal. Trail Ruins and Trial Chambers report the **center** of the chunk footprint (the engine returns the corner, the route adds the 8-block offset), the same convention as the site.

Error responses:

```jsonc
// 400 - bad value, e.g. seed=abc  (also: mc starting with neither j nor b)
{ "error": "Invalid parameter: invalid value for 'seed': 'abc'", "missing_or_invalid": [] }

// 400 - version outside the allowlist (Java only)
{ "error": "Invalid parameter: invalid value for 'version': '9.99' (must be one of ...)", "missing_or_invalid": ["version"] }

// 400 - negative radius or max
{ "error": "radius must be at least 0", "missing_or_invalid": ["radius"] }

// 400 - POST body is neither a JSON object nor form data
{ "error": "Invalid parameter: POST body must be a JSON object or form data with the same keys as the query string", "missing_or_invalid": [] }

// 503 - native library failed to load
{ "error": "SeedFinder native library (.so) not loaded on this server.", "results": [] }

// 503 - /GetStructures/java against a library built before Java support
{ "error": "SeedFinder native library has no Java scan support.", "hint": "rebuild the native library - Java scan support missing", "results": [] }
```

Limits differ by deployment on purpose. The **hosted** API clamps `radius` and `max` to `500` and allows 60 requests per IP per minute. The **local** server clamps both to `1000` and has no rate limit. A `missing_or_invalid` array in error responses lists the params that were absent or empty and got their default value.

The local server also serves a small HTML page at `/` with the same examples.

### `GET /GetBiomeAt`

The biome at one block, as plain text (biomes are identical on Bedrock and Java):

```bash
curl "https://api.mineseedfinder.com/GetBiomeAt?seed=31415&x=0&z=0"
```

```
minecraft:river
```

`seed`, `x` and `z` are required, `version` is optional (same allowlist). A missing parameter is a 400.

### `GET /GetBiomes`

A square grid of biomes centered on X/Z:

| Param | Type | Default | Notes |
|---|---|---|---|
| `seed` | integer | required | World seed. |
| `x`, `z` | float | required | Center, in blocks. |
| `size` | integer | `1` | Samples per side, 1-100. |
| `scale` | integer | `4` | Blocks between samples: `4`, `8` or `16`. |
| `outputformat` | string | `image` | `text`, `json` or `image` (PNG, one pixel per sample). |
| `version` | string | newest | Same allowlist. Before 1.18 only `scale=4` works. |

Text and JSON emit one character per biome; the character table is in the [biome legend](https://www.mineseedfinder.com/documentation#biome-legend).

```bash
# PNG map
curl -o biomes.png "https://api.mineseedfinder.com/GetBiomes?seed=31415&x=0&z=0&size=32&scale=16"

# Text grid
curl "https://api.mineseedfinder.com/GetBiomes?seed=31415&x=0&z=0&size=8&scale=16&outputformat=text"
```

## Supported structures

Confirmed by calling `/scan` for every ID against a real seed at a large radius:

| ID | Structure | Status | ID | Structure | Status |
|----|-----------|:---:|----|-----------|:---:|
| 1 | Desert Pyramid | ✅ | 13 | Ancient City | ✅ |
| 2 | Jungle Temple | ✅ | 14 | Buried Treasure | ✅ |
| 3 | Swamp Hut | ✅ | 15 | Mineshaft | ✅ |
| 4 | Igloo | ✅ | 16 | Desert Well | ❌ not supported |
| 5 | Village | ✅ | 17 | Amethyst Geode | ❌ not supported |
| 6 | Ocean Ruin | ✅ | 23 | Trail Ruins | ✅ |
| 7 | Shipwreck | ✅ | 24 | Trial Chambers | ✅ |
| 8 | Ocean Monument | ✅ | | | |
| 9 | Woodland Mansion | ✅ | | | |
| 10 | Pillager Outpost | ✅ | | | |
| 11 | Ruined Portal | ✅ | | | |
| 12 | Ruined Portal (Nether) | ✅ | | | |

17 of the 19 listed IDs are supported. Desert Well (`16`) and Amethyst Geode (`17`) are **not supported**: those are per-chunk placement features, not region-based structures, and the engine has no Bedrock prediction for them - see [Roadmap](#roadmap).

The same 17 IDs apply to the Java edition (`/scan/java` and `/scan?mc=java`); the ID table is shared between editions.

Bastion Remnant, Nether Fortress, and End City aren't exposed under any ID yet, though their structure configs already exist in the engine - see [Roadmap](#roadmap).

## Building from source

**Prerequisites**

- Windows: [MSYS2](https://www.msys2.org/) with the MinGW64 toolchain (`gcc`, `g++`, `mingw32-make`)
- Linux: `cmake`, `make`, `gcc` (e.g. `sudo apt install cmake build-essential` on Debian/Ubuntu)
- Python 3.11+ with `pip install flask flask-cors`
- [Flarial Client](https://flarial.xyz), only needed to actually load the Lua module in-game

**Build + run**

```bash
# Windows
server\start.bat

# Linux
server/start.sh
```

Both scripts build `seedfinder_lib` via CMake into `build_server/`, then start the Flask server on port `7890`.

**Package into a Windows `.exe`**:

```bat
pip install pyinstaller
python server\build_exe.py
REM Output: server\dist\SeedFinder.exe
```

**Code-sign the exe** (recommended for releases — browsers/antiviruses treat unsigned, no-reputation downloads as suspicious):

```bat
REM Needs a purchased code-signing certificate (OV/EV, issued on a USB token
REM or cloud HSM since 2023) and signtool.exe from the Windows 10/11 SDK.
set SEEDFINDER_SIGN_THUMBPRINT=<SHA1 thumbprint do certificado>
python server\build_exe.py
REM Or with a PFX file: set SEEDFINDER_SIGN_PFX=C:\path\cert.pfx (+ SEEDFINDER_SIGN_PFX_PASSWORD)
```

**Install the Lua module** - see [`script/INSTALL.txt`](script/INSTALL.txt).

## Benchmarks

I ran these myself against the real compiled engine, not estimated:

- Timed with `curl -w "%{time_total}"` against `localhost`, so this is engine + Flask overhead, network latency excluded. There's no caching in the code, so every request does a full scan.
- Protocol: one server at a time (no CPU contention), 2 warm-up requests, then the **median of 9** timed runs per scenario.

### One table, three versions

Every row is the same request (seed `8675309` from player position `0, 0`):

| Structures | v1.0.0 | v1.2.2 (shipped) | Current (v1.3.0) |
|---|---:|---:|---:|
| Village - radius 100, type `5` | ~4.6 ms | 4.9 ms | 3.4 ms |
| Buried Treasure - radius 200, type `14` | ~152.6 ms | 124.7 ms | 49.6 ms |
| Ancient City - radius 500, type `13` | ~42.9 ms | 45.4 ms | 16.0 ms |
| Village + Monument + Mansion - radius 300, types `5,8,9` | ~132.6 ms | 94.2 ms | 37.4 ms |
| 5 types combined - radius 1000, types `5,14,13,9,10` | ~3.72 s | 3.075 s | 1.373 s |

**Machines:** v1.0.0 ran on a single-vCPU Intel Xeon @ 2.10 GHz container (Ubuntu 24.04.4, Python 3.12.3, Flask 3.1.3) - a different box, kept for history only. The other two columns were measured back to back on the same Intel Core i3-1305U laptop (6 threads, Windows 11, Python 3.13.12, Flask 3.1.3): v1.2.2 is the shipped `SeedFinder.exe` from the GitHub release, Current is HEAD built with the new `-O3` default.

**Correction to the earlier v1.2.0 numbers.** A previous revision of this section published a v1.2.0 column (e.g. 220.8 ms for Buried Treasure, 10.6 ms for Village, 1 result at radius 100). Re-measuring the shipped v1.2.2 binary - whose scan code is identical - reproduced none of it: materially lower times, and **9** villages, not 1. That run was not reproducible, so it has been replaced by the measured shipped values. The 9 villages are correct, not duplicates: the shipped binary returns them too, and they include `(-280, 152)` and `(-280, -360)`, the village anchors used elsewhere in this README.

**Where the current speedup comes from: compiler flags only.** The `/scan` C code is unchanged across these versions; the build used to compile at `-O0` because no `CMAKE_BUILD_TYPE` was ever set - not in `core/CMakeLists.txt`, not in `server/start.bat`, not in the CI workflow. Isolating the flag by building the *same* source both ways gives `-O0` → 118.7 / 44.7 / 85.9 / 3305 ms vs `-O3` → 49.6 / 16.0 / 37.4 / 1373 ms on the four compute-bound rows: **2.2-2.8x** (the radius-100 scan is overhead-bound and gains only ~1.4x).

The interesting part: cost tracks how often a structure's grid repeats, not just the radius. Buried Treasure has a small region spacing and gets checked almost every chunk pair, so radius 200 actually costs more than Ancient City at radius 500, since Ancient City's grid is much sparser - the table above shows the same ~3x cost ratio. If you're polling this from something latency-sensitive - an in-game overlay, say - smaller radii and fewer combined types will feel a lot snappier than cranking both up.

## Why SeedFinder?

Compared to opening a browser-based seed map like Chunkbase mid-game: same underlying structure math (it credits and builds on Chunkbase's ported algorithms), but the results land inside Flarial instead of needing you to alt-tab out.

Compared to a Lua- or Python-only structure finder: the search itself runs in compiled C against cubiomes, which is the whole reason a radius-1000, 5-type scan finishes in a few seconds instead of a lot longer.

Compared to needing your own backend: the hosted API is free and public, so a small tool or bot can integrate without anyone standing up infrastructure for it.

And the honest tradeoff: this is a Flarial-first project with a Windows-first packaged path and a web API. If you want a native desktop GUI rather than an HTTP API or an in-game overlay, [ChunkBiomesGUI](https://github.com/Nel-S/ChunkBiomes) or [cubiomes](https://github.com/Cubitect/cubiomes) directly might suit you better - SeedFinder is really this project's packaging of that same engine for Flarial users and API consumers.

## Roadmap

- **Direct Lua↔C bridge** (`core/SeedFinderBridge.cpp`) - compile the engine straight into the Flarial Client DLL and expose `seedfinder_bridge.scanStructures(...)` to Lua, removing the HTTP hop for the in-game path.
- **SeedCracker polish** - the structure-layout seed search ([section above](#seedcracker-bedrock-seed-search-by-structure-layout)) works and is documented; future work: more structure types and a tighter scoring model.
- **Amethyst Geode and Desert Well support** - IDs `17` and `16` are per-chunk placement features (not region structures) and are not available. Geode prediction would additionally require simulating cave air volume, which the engine doesn't model.
- **Nether/End structures** - Bastion, Fortress, and End City configs already exist internally but aren't wired into the public `types` list yet.

## Contributing

Bug reports, feature ideas, pull requests, and doc fixes are all welcome. For anything bigger, open an issue first so we can talk through the approach before you sink time into it.

## Credits

- Structure-finding algorithms: [Chunkbase](https://chunkbase.com) by Alexander Gundermann
- Biome generation: [Cubiomes](https://github.com/Cubitect/cubiomes) (Cubitect, MIT License)
- Bedrock GUI reference: [ChunkBiomesGUI](https://github.com/Nel-S/ChunkBiomes)

## License

[MIT License](LICENSE)

## Authors

[@zebedelu](https://github.com/zebedelu)

Contributors whose code is included in this project:

[@Nel-S](https://github.com/Nel-S)

[@Cubitect](https://github.com/Cubitect)
