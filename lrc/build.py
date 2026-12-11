"""Brooklyn 1-3 family refinances recorded in 2025: is the mortgage they replaced released on record?

Steps
1. 2025 mortgages (Master MTGE) on Brooklyn 1-3 family lots (Legals borough 3, property type D1/D2/D3).
2. Refinance = no deed on the same lot from 90 days before the mortgage through its recording.
3. Random sample of refinance lots (seed 7). Pull each lot's full document history from Legals.
4. Master rows (type, CRFN, dates) and References (what each SAT/AGMT/ASST points to) for that history.
5. For every earlier mortgage on the lot (recorded 2003 or later, so references use CRFNs), find:
   SAT  -> satisfied (released),  AGMT -> consolidated/modified (a NY CEMA refi folds the old loan in),
   ASST -> assigned only (sold, still a lien), nothing -> open on record.
"""
import sys, random
from pathlib import Path
import pandas as pd
from . import acris as A

ROOT = Path(__file__).resolve().parent.parent
PRIV = ROOT / "data" / "private"   # per-lot files, never committed
SAMPLE = int(sys.argv[1]) if len(sys.argv) > 1 else 2000


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def step1():
    leg = pd.DataFrame(A.q(A.LEGALS, {"$where": "borough='3' AND document_id between '2024100100000000' and '2025123199999999'",
                                      "$select": "document_id,borough,block,lot,property_type"}))
    m = pd.DataFrame(A.q(A.MASTER, {"$where": "document_id between '2024100100000000' and '2025123199999999' AND doc_type in ('MTGE','DEED')",
                                    "$select": "document_id,doc_type,crfn,document_amt,recorded_datetime,document_date"}))
    x = leg.merge(m, on="document_id")
    x["bbl"] = x.borough + "-" + x.block.str.zfill(5) + "-" + x.lot.str.zfill(4)
    x["rec"] = pd.to_datetime(x.recorded_datetime)
    res = x[x.property_type.isin(["D1", "D2", "D3"])]
    mt = res[(res.doc_type == "MTGE") & (res.rec >= "2025-01-01") & (res.rec < "2026-01-01")].copy()
    deeds = x[x.doc_type == "DEED"][["bbl", "rec"]].rename(columns={"rec": "deed_rec"})
    j = mt.merge(deeds, on="bbl", how="left")
    j["purchase"] = (j.deed_rec >= j.rec - pd.Timedelta(days=90)) & (j.deed_rec <= j.rec + pd.Timedelta(days=1))
    flag = j.groupby("document_id").purchase.any()
    mt["purchase"] = mt.document_id.map(flag)
    log("2025 BK 1-3 family mortgages", len(mt), "lots", mt.bbl.nunique(), "purchase", int(mt.purchase.sum()))
    return mt


def history(bbls):
    rows = []
    for i, ch in enumerate(A.chunks(sorted(bbls), 60)):
        cond = " OR ".join(f"(block='{int(b.split('-')[1])}' AND lot='{int(b.split('-')[2])}')" for b in ch)
        rows += A.q(A.LEGALS, {"$where": f"borough='3' AND ({cond})", "$select": "document_id,borough,block,lot"})
        if i % 5 == 0:
            log("history chunk", i, len(rows))
    h = pd.DataFrame(rows).drop_duplicates()
    h["bbl"] = h.borough + "-" + h.block.str.zfill(5) + "-" + h.lot.str.zfill(4)
    return h[h.bbl.isin(bbls)]


def master_for(ids):
    rows = []
    for i, ch in enumerate(A.chunks(sorted(ids), 250)):
        rows += A.q(A.MASTER, {"$where": A.in_list("document_id", ch),
                               "$select": "document_id,doc_type,crfn,document_amt,recorded_datetime"})
        if i % 20 == 0:
            log("master chunk", i, len(rows))
    return pd.DataFrame(rows)


def refs_for(ids):
    rows = []
    for i, ch in enumerate(A.chunks(sorted(ids), 250)):
        rows += A.q(A.REFS, {"$where": A.in_list("document_id", ch)})
        if i % 20 == 0:
            log("refs chunk", i, len(rows))
    return pd.DataFrame(rows)


def main():
    PRIV.mkdir(parents=True, exist_ok=True)
    mt = step1()
    refi = mt[~mt.purchase]
    lots = sorted(refi.bbl.unique())
    random.seed(7)
    samp = sorted(random.sample(lots, min(SAMPLE, len(lots))))
    log("refi lots", len(lots), "sampled", len(samp))
    h = history(samp)
    log("history docs", len(h))
    m = master_for(h.document_id.unique())
    hm = h.merge(m, on="document_id")
    rel = hm[hm.doc_type.isin(["SAT", "AGMT", "ASST", "PSAT", "SATP"])].document_id.unique()
    r = refs_for(rel)
    mt.to_csv(PRIV / "mortgages_2025.csv", index=False)
    pd.Series(samp).to_csv(PRIV / "sample_lots.csv", index=False)
    hm.to_csv(PRIV / "history.csv.gz", index=False)
    r.to_csv(PRIV / "references.csv.gz", index=False)
    log("done", len(hm), len(r))


if __name__ == "__main__":
    main()
