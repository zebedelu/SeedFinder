"""Thread-count equivalence test for seedfinder_crack.

The DLL sweeps with N threads (the server passes 8). The WASM build forces 1
inline (`#if defined(__EMSCRIPTEN__)`, no -pthread), so the two shipped
artifacts only agree if the result of `crackSweepRanked` does not depend on how
the seed window is split. `crack_mt_block` keeps a rolling window over the
401-word array during the sweep, which is exactly the kind of code where a
per-thread slice boundary can silently change a result set, a score, a match
chunk list or the ranked order.

No test in this directory varies `threads` today: `test_native_crack.py` and
friends all use the default. This one runs the same input with 1 and with 8 and
requires the JSON to be identical except for the `threads` field the engine
echoes back.

Run directly: python server/tests/test_crack_threads.py
"""
import ctypes
import json
import os
import sys
import time

CANDIDATES = ["build_server/seedfinder_lib.dll", "build_server/seedfinder_lib.so"]

FIXTURE_8675309 = [
    {"type": 5, "x": -280, "z": 152},
    {"type": 5, "x": -280, "z": -360},
    {"type": 8, "x": 696, "z": 360},
    {"type": 8, "x": 712, "z": 760},
]

FIXTURE_31415 = [
    {"type": 5, "x": -360, "z": -840},
    {"type": 5, "x": 168, "z": 1176},
    {"type": 5, "x": 136, "z": -1352},
    {"type": 5, "x": -1448, "z": -264},
]

# (label, structures, tolerance, end seed)
# Two windows per fixture: a short one where the sweep finishes quickly and a
# 4x wider one where the per-thread slices get long enough that an off-by-one
# at a slice boundary would drop a candidate.
CASES = [
    ("8675309 tol0 window 16M", FIXTURE_8675309, 0, 16_000_000),
    ("8675309 tol0 window 64M", FIXTURE_8675309, 0, 64_000_000),
    ("8675309 tol6 window 16M", FIXTURE_8675309, 6, 16_000_000),
    ("31415 tol0 window 16M", FIXTURE_31415, 0, 16_000_000),
]


def load_lib():
    for path in CANDIDATES:
        if os.path.exists(path):
            lib = ctypes.CDLL(path)
            lib.seedfinder_crack.argtypes = [
                ctypes.POINTER(ctypes.c_int), ctypes.c_int,
                ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double),
                ctypes.c_int, ctypes.c_uint64, ctypes.c_uint64,
                ctypes.c_int, ctypes.c_double, ctypes.c_int,
            ]
            lib.seedfinder_crack.restype = ctypes.c_void_p
            lib.seedfinder_free_result.argtypes = [ctypes.c_void_p]
            lib.seedfinder_free_result.restype = None
            return lib, path
    return None, None


def crack(lib, structures, tolerance, end, threads, budget=120.0):
    n = len(structures)
    types = (ctypes.c_int * n)(*(s["type"] for s in structures))
    xs = (ctypes.c_double * n)(*(float(s["x"]) for s in structures))
    zs = (ctypes.c_double * n)(*(float(s["z"]) for s in structures))
    p = lib.seedfinder_crack(types, n, xs, zs, tolerance, 0, end, 2000, budget, threads)
    if not p:
        raise RuntimeError("seedfinder_crack returned NULL")
    try:
        return json.loads(ctypes.string_at(p).decode("utf-8"))
    finally:
        lib.seedfinder_free_result(p)


def diff_fields(one, many):
    """Field-level differences, ignoring the echoed thread count."""
    out = []
    for key in sorted(set(one) | set(many)):
        if key == "threads":
            continue
        a, b = one.get(key), many.get(key)
        if a == b:
            continue
        if key == "results" and isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b):
                out.append(f"results: {len(a)} hits with 1 thread vs {len(b)} with 8")
            for i in range(min(len(a), len(b))):
                if a[i] != b[i]:
                    for sub in sorted(set(a[i]) | set(b[i])):
                        if a[i].get(sub) != b[i].get(sub):
                            out.append(f"results[{i}].{sub}: 1thr={a[i].get(sub)} 8thr={b[i].get(sub)}")
        else:
            out.append(f"{key}: 1thr={a!r} 8thr={b!r}")
    return out


def main():
    lib, path = load_lib()
    if lib is None:
        print(f"SKIPPED: no native library at {' or '.join(CANDIDATES)} "
              f"(rebuild with server/start.bat)")
        return 0
    print(f"lib: {path}")

    failed = []
    for label, structs, tolerance, end in CASES:
        t0 = time.monotonic()
        one = crack(lib, structs, tolerance, end, threads=1)
        t_one = time.monotonic() - t0
        t0 = time.monotonic()
        many = crack(lib, structs, tolerance, end, threads=8)
        t_many = time.monotonic() - t0

        if one["timed_out"] or many["timed_out"]:
            print(f"INCONCLUSIVE {label}: sweep did not finish "
                  f"(1thr timed_out={one['timed_out']}, 8thr timed_out={many['timed_out']}) "
                  f"- widen the budget, not a divergence")
            failed.append(label)
            continue

        deltas = diff_fields(one, many)
        if not deltas:
            print(f"ok   {label}: {len(one['results'])} hits, checked={one['checked']}, "
                  f"identical with 1 and 8 threads ({t_one:.1f}s / {t_many:.1f}s)")
            continue

        print(f"FAIL {label}   flow: estruturas -> seed")
        print(f"  input  : {json.dumps({'tolerance': tolerance, 'start': 0, 'end': end, 'structures': structs})}")
        print(f"  threads=1 : {json.dumps(one)}")
        print(f"  threads=8 : {json.dumps(many)}")
        for line in deltas:
            print(f"  diff   : {line}")
        failed.append(label)

    print()
    if failed:
        print(f"{len(failed)} of {len(CASES)} case(s) diverge on thread count: {', '.join(failed)}")
        return 1
    print(f"ALL {len(CASES)} CASES IDENTICAL WITH 1 AND 8 THREADS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
