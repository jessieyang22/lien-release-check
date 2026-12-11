"""Classify every pre-refinance mortgage on the sampled lots and write aggregate results.

Data are as recorded through the dataset's good-through date (late November 2026).
Per-lot output stays in data/private (never committed). Only aggregates go to samples/.
"""
import json
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
PRIV, OUT = ROOT / "data" / "private", ROOT / "samples"
SAT_TYPES = {"SAT", "PSAT", "SATP", "SATM", "REL"}  # REL = release
CONSOL = {"AGMT", "M&CON"}  # consolidation, extension, and modification agreements


def load():
    mt = pd.read_csv(PRIV / "mortgages_2025.csv", dtype=str)
    samp = set(pd.read_csv(PRIV / "sample_lots.csv", dtype=str).iloc[:, 0])
    hm = pd.read_csv(PRIV / "history.csv.gz", dtype=str)
    r = pd.read_csv(PRIV / "references.csv.gz", dtype=str)
    for d in (mt, hm):
        d["rec"] = pd.to_datetime(d.recorded_datetime)
    return mt, samp, hm, r


def classify(mt, samp, hm, r):
    refi = mt[(mt.purchase == "False") & mt.bbl.isin(samp)].groupby("bbl").rec.min().rename("refi_rec")
    types = hm.drop_duplicates("document_id").set_index("document_id").doc_type
    recs = hm.drop_duplicates("document_id").set_index("document_id").rec
    r = r.copy()
    r["ref_type"] = r.document_id.map(types)
    r["ref_rec"] = r.document_id.map(recs)
    crfn_col = "reference_by_crfn_"
    # a reference points to an earlier document by CRFN or by ACRIS document id; map both to the CRFN
    crfn_by_doc = hm.drop_duplicates("document_id").set_index("document_id").crfn
    if "reference_by_doc_id" in r.columns:
        via_doc = r.reference_by_doc_id.map(crfn_by_doc)
        r[crfn_col] = r[crfn_col].where(r[crfn_col].notna() & (r[crfn_col] != "0"), via_doc)
    by_crfn = r[r[crfn_col].notna() & (r[crfn_col] != "0")]
    docid_col = next((c for c in r.columns if "doc_id" in c), None)
    # which crfns each AGMT references, to follow CEMA chains
    agmt_groups = by_crfn[by_crfn.ref_type.isin(CONSOL)].groupby("document_id")[crfn_col].apply(set)
    sat_crfns = set(by_crfn[by_crfn.ref_type.isin(SAT_TYPES)][crfn_col])
    sat_first = by_crfn[by_crfn.ref_type.isin(SAT_TYPES)].groupby(crfn_col).ref_rec.min()
    agmt_by_crfn = by_crfn[by_crfn.ref_type.isin(CONSOL)].groupby(crfn_col).document_id.apply(list)
    # crfn of the AGMT docs themselves, a SAT may reference the consolidation agreement
    crfn_of = hm.drop_duplicates("document_id").set_index("document_id").crfn

    prior = hm[(hm.doc_type == "MTGE") & hm.bbl.isin(refi.index)].drop_duplicates("document_id").copy()
    prior["refi_rec"] = prior.bbl.map(refi)
    prior = prior[(prior.rec >= "2003-01-01") & (prior.rec < prior.refi_rec - pd.Timedelta(days=1)) & prior.crfn.notna()]

    rows = []
    for p in prior.itertuples():
        c = p.crfn
        sat = c in sat_crfns
        agmts = agmt_by_crfn.get(c, [])
        cema_refi = any(recs.get(a) is not None and recs[a] >= p.refi_rec - pd.Timedelta(days=45) for a in agmts)
        chain_sat = False
        for a in agmts:  # released through a consolidation: SAT on any loan in the group, or on the agreement
            grp = agmt_groups.get(a, set()) | {crfn_of.get(a)}
            if grp & sat_crfns:
                chain_sat = True
        assigned = bool(by_crfn[(by_crfn[crfn_col] == c) & (by_crfn.ref_type == "ASST")].shape[0])
        if sat:
            status = "satisfied"
        elif chain_sat:
            status = "satisfied_via_consolidation"
        elif cema_refi:
            status = "consolidated_into_2025_refi"
        elif agmts:
            status = "consolidated_earlier_no_release"
        else:
            status = "open_no_release"
        rows.append(dict(bbl=p.bbl, crfn=c, mtge_rec=p.rec, refi_rec=p.refi_rec, status=status, assigned=assigned,
                         sat_rec=sat_first.get(c), naive_open=not sat, amount=pd.to_numeric(p.document_amt, errors="coerce")))
    return pd.DataFrame(rows), refi


def summarize(pm, refi, asof):
    lots = refi.index
    res = {}
    res["sample_lots"] = int(len(lots))
    res["lots_with_prior_mortgage_2003plus"] = int(pm.bbl.nunique())
    res["prior_mortgages"] = int(len(pm))
    res["status_counts"] = pm.status.value_counts().to_dict()
    g = pm.groupby("bbl")
    naive = g.naive_open.any()
    real_open = g.status.apply(lambda s: s.isin(["open_no_release", "consolidated_earlier_no_release"]).any())
    res["lots_naive_open"] = int(naive.sum())
    res["lots_open_after_cema_and_chain"] = int(real_open.sum())
    # the loan the 2025 refi most likely paid off: latest prior mortgage on the lot
    last = pm.sort_values("mtge_rec").groupby("bbl").tail(1)
    res["latest_prior_status"] = last.status.value_counts().to_dict()
    s = last[last.status == "satisfied"]
    lag = (s.sat_rec - s.refi_rec).dt.days
    res["latest_prior_sat_lag_days"] = {"n": int(lag.notna().sum()), "median": float(lag.median()),
                                         "share_within_30": round(float((lag <= 30).mean()), 3),
                                         "share_within_90": round(float((lag <= 90).mean()), 3),
                                         "share_over_180": round(float((lag > 180).mean()), 3),
                                         "recorded_before_refi": int((lag < 0).sum())}
    days_since = (pd.Timestamp(asof) - last.refi_rec).dt.days
    lo = last[last.status == "open_no_release"]
    res["latest_prior_open_days_since_refi_median"] = float((pd.Timestamp(asof) - lo.refi_rec).dt.days.median()) if len(lo) else None
    # older mortgages left open: by decade recorded
    op = pm[pm.status == "open_no_release"]
    res["open_by_recorded_year"] = op.mtge_rec.dt.year.value_counts().sort_index().to_dict()
    res["open_assigned_share"] = round(float(op.assigned.mean()), 3) if len(op) else None
    # conservative stale-lien flags: an open mortgage that predates a later sale (deed >= $100k) on the lot,
    # or that predates a later mortgage which itself was satisfied. Either way the loan was almost surely paid.
    res["asof"] = asof
    return res, last


def stale_flags(pm, hm):
    h = hm.copy()
    h["amt"] = pd.to_numeric(h.document_amt, errors="coerce")
    sales = h[(h.doc_type == "DEED") & (h.amt >= 100000)].drop_duplicates("document_id")[["bbl", "rec"]].rename(columns={"rec": "sale_rec"})
    openm = pm[pm.status.isin(["open_no_release", "consolidated_earlier_no_release"])]
    x = openm.merge(sales, on="bbl")
    surv = set(x[(x.sale_rec > x.mtge_rec + pd.Timedelta(days=2)) & (x.sale_rec < x.refi_rec)].crfn)
    later = pm[["bbl", "mtge_rec", "status"]].rename(columns={"mtge_rec": "later_rec", "status": "later_status"})
    y = openm.merge(later, on="bbl")
    paid_later = set(y[(y.later_rec > y.mtge_rec) & (y.later_status == "satisfied")].crfn)
    pm = pm.assign(survived_sale=pm.crfn.isin(surv), older_than_paid_loan=pm.crfn.isin(paid_later))
    pm["stale"] = pm.survived_sale | pm.older_than_paid_loan
    lots = pm.bbl.nunique()
    st = pm[pm.stale]
    out = {"stale_mortgages": int(len(st)), "lots_with_stale": int(st.bbl.nunique()), "lots": int(lots),
           "share_lots_stale": round(st.bbl.nunique() / lots, 3),
           "survived_sale": int(pm.survived_sale.sum()), "lots_survived_sale": int(pm[pm.survived_sale].bbl.nunique()),
           "older_than_paid_loan": int(pm.older_than_paid_loan.sum()),
           "stale_by_recorded_year": st.mtge_rec.dt.year.value_counts().sort_index().to_dict(),
           "stale_median_age_years_at_refi": round(float(((st.refi_rec - st.mtge_rec).dt.days / 365.25).median()), 1),
           "stale_assigned_share": round(float(st.assigned.mean()), 3),
           "naive_vs_cema_note": None}
    return out, pm


def main():
    mt, samp, hm, r = load()
    asof = str(pd.to_datetime(hm.rec).max().date())
    pm, refi = classify(mt, samp, hm, r)
    res, last = summarize(pm, refi, asof)
    res["stale"], pm = stale_flags(pm, hm)
    pm.to_csv(PRIV / "prior_mortgages_classified.csv", index=False)
    OUT.mkdir(exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
