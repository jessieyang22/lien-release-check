"""NYC ACRIS (Real Property) on NYC Open Data via Socrata SoQL, with an on-disk cache.

Datasets: Master bnx9-e6tj (doc type, dates, amount), Legals 8h5j-fqxa (borough/block/lot),
References pwkr-dpni (which earlier document a document points to).
Note: Master.recorded_borough is the recording office, not where the property is. Use Legals.borough.
"""
import hashlib, json, time
from pathlib import Path
import requests

BASE = "https://data.cityofnewyork.us/resource/"
RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
MASTER, LEGALS, REFS = "bnx9-e6tj", "8h5j-fqxa", "pwkr-dpni"


def q(dataset, params, page=50000):
    """Run a SoQL query, paging until exhausted. Cached per (dataset, params, offset)."""
    RAW.mkdir(parents=True, exist_ok=True)
    out, off = [], 0
    while True:
        p = dict(params, **{"$limit": page, "$offset": off})
        key = hashlib.sha1((dataset + json.dumps(p, sort_keys=True)).encode()).hexdigest()[:16]
        f = RAW / f"{dataset}_{key}.json"
        if f.exists():
            rows = json.loads(f.read_text())
        else:
            for attempt in range(6):
                try:
                    r = requests.get(BASE + dataset + ".json", params=p, timeout=300)
                    if r.status_code == 200:
                        break
                except requests.RequestException:
                    pass
                time.sleep(3 * (attempt + 1))
            else:
                raise RuntimeError(f"query failed {dataset} {params}")
            rows = r.json()
            f.write_text(json.dumps(rows))
        out += rows
        if len(rows) < page:
            return out
        off += page


def chunks(xs, n):
    xs = list(xs)
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


def in_list(col, vals):
    return f"{col} in (" + ",".join("'" + v.replace("'", "") + "'" for v in vals) + ")"
