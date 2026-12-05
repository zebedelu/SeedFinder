"""API surface tests — run: python server/tests/test_api_surface.py

Covers what v1.6.0 added on top of /scan: the /GetStructures aliases, the
`version` allowlist, the biome routes and the +8 center offset for Trail Ruins
and Trial Chambers. The golden coordinates at the end were captured from
https://api.mineseedfinder.com so a local change that drifts from the hosted
API fails here.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from server.app import create_app  # noqa: E402
from server.app import native  # noqa: E402

app = create_app()

# Force the local build. Must run AFTER create_app() because the factory
# re-runs bootstrap_lib().
native.load_lib(r"build_server\seedfinder_lib.dll")

client = app.test_client()

SCAN = {"seed": "31415", "x": "0", "z": "0", "radius": "100",
        "max": "50", "types": "5,8,9"}


def get(path, **params):
    return client.get(path, query_string=params)


def test_alias_parity():
    base = get("/GetStructures", **SCAN).get_json()
    assert base["results"], "seed 31415 must find structures"
    for alias in ("/scan",):
        assert get(alias, **SCAN).get_json() == base, alias


def test_fixed_edition_aliases():
    bed = get("/GetStructures/bedrock", **SCAN).get_json()
    assert bed == get("/scan/bedrock", **SCAN).get_json()
    jav = get("/GetStructures/java", **SCAN).get_json()
    assert jav == get("/scan/java", **SCAN).get_json()
    assert bed != jav, "editions returned identical results"


def test_version_gate():
    ok = get("/GetStructures/java", **SCAN, version="1.20")
    assert ok.status_code == 200, ok.get_json()

    bad = get("/GetStructures/java", **SCAN, version="9.99")
    assert bad.status_code == 400, bad.status_code
    assert bad.get_json()["missing_or_invalid"] == ["version"]

    # Bedrock has no version labels: silently ignored, like the hosted API.
    ignored = get("/GetStructures/bedrock", **SCAN, version="9.99")
    assert ignored.status_code == 200, ignored.get_json()
    assert ignored.get_json() == get("/GetStructures/bedrock", **SCAN).get_json()


def test_negative_limits():
    for param in ("radius", "max"):
        r = get("/GetStructures", seed="1", types="5", **{param: "-1"})
        assert r.status_code == 400, (param, r.status_code)
        assert param in r.get_json()["missing_or_invalid"], r.get_json()


def test_form_post_parity():
    data = {k: v for k, v in SCAN.items()}
    r = client.post("/GetStructures", data=data,
                    content_type="application/x-www-form-urlencoded")
    assert r.status_code == 200, r.status_code
    assert r.get_json() == get("/GetStructures", **SCAN).get_json()


def test_biome_at():
    r = get("/GetBiomeAt", seed="31415", x="0", z="0")
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.mimetype == "text/plain"
    assert r.get_data(as_text=True) == "minecraft:river"


def test_biomes_formats():
    text = get("/GetBiomes", seed="31415", x="0", z="0", size="4",
               scale="16", outputformat="text")
    assert text.status_code == 200, text.get_data(as_text=True)
    rows = text.get_data(as_text=True).splitlines()
    assert len(rows) == 4 and all(len(row) == 4 for row in rows), rows

    js = get("/GetBiomes", seed="31415", x="0", z="0", size="2",
             scale="4", outputformat="json")
    assert js.status_code == 200, js.get_data(as_text=True)
    assert len(js.get_json()) == 2

    png = get("/GetBiomes", seed="31415", x="0", z="0", size="4", scale="16")
    assert png.status_code == 200, png.status_code
    assert png.mimetype == "image/png"
    assert png.get_data()[:8] == b"\x89PNG\r\n\x1a\n"


def test_biomes_guards():
    assert get("/GetBiomes", size="2", x="0", z="0").status_code == 400
    assert get("/GetBiomes", seed="1", x="0", z="0", scale="6").status_code == 400
    # spot sampling exists from 1.18 onward only
    old = get("/GetBiomes", seed="1", x="0", z="0", size="2", scale="16",
              version="1.13")
    assert old.status_code == 400, old.status_code


def test_seedcracker_removed():
    r = client.post("/seedcracker", json={})
    assert r.status_code == 404, r.status_code


# Captured from https://api.mineseedfinder.com/GetStructures/bedrock with the
# same query on 2026-12-05. The +8 center offset must keep matching it.
GOLDEN_2324_QUERY = {"seed": "8675309", "x": "0", "z": "0",
                     "radius": "50", "max": "100", "types": "23,24"}
GOLDEN_2324_RESULTS = [
    ("trial_chambers", 200, 184),
    ("trail_ruins", 120, 328),
    ("trial_chambers", -392, 56),
    ("trial_chambers", 264, -312),
    ("trial_chambers", 104, 584),
    ("trial_chambers", -488, -376),
    ("trial_chambers", -408, 632),
    ("trial_chambers", 776, 152),
]


def test_golden_trial_chambers_and_trail_ruins():
    r = get("/GetStructures/bedrock", **GOLDEN_2324_QUERY)
    assert r.status_code == 200, r.status_code
    got = [(s["name"], s["x"], s["z"]) for s in r.get_json()["results"]]
    assert got == GOLDEN_2324_RESULTS, got


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("API SURFACE TESTS OK")


if __name__ == "__main__":
    main()
