import pandas as pd
from lrc import analyze


def _hm(rows):
    d = pd.DataFrame(rows, columns=["document_id", "bbl", "doc_type", "crfn", "recorded_datetime", "document_amt"])
    d["rec"] = pd.to_datetime(d.recorded_datetime)
    return d


def test_sat_cema_and_open():
    hm = _hm([
        ("m1", "3-00001-0001", "MTGE", "C1", "2006-01-01", "300000"),
        ("m2", "3-00001-0001", "MTGE", "C2", "2015-01-01", "400000"),
        ("m3", "3-00001-0001", "MTGE", "C3", "2019-01-01", "500000"),
        ("s2", "3-00001-0001", "SAT", "C4", "2019-02-01", "0"),
        ("a3", "3-00001-0001", "AGMT", "C5", "2025-03-01", "0"),
        ("d1", "3-00001-0001", "DEED", "C6", "2010-01-01", "650000"),
        ("r25", "3-00001-0001", "MTGE", "C7", "2025-03-01", "520000"),
    ])
    refs = pd.DataFrame([("s2", "C2", None), ("a3", None, "m3")], columns=["document_id", "reference_by_crfn_", "reference_by_doc_id"])
    mt = pd.DataFrame([dict(bbl="3-00001-0001", rec=pd.Timestamp("2025-03-01"), purchase="False")])
    pm, refi = analyze.classify(mt, {"3-00001-0001"}, hm, refs)
    st = dict(zip(pm.crfn, pm.status))
    assert st == {"C1": "open_no_release", "C2": "satisfied", "C3": "consolidated_into_2025_refi"}
    out, pm2 = analyze.stale_flags(pm, hm)
    flags = dict(zip(pm2.crfn, pm2.survived_sale))
    assert flags["C1"] and not flags["C3"]          # 2006 loan never released, lot sold in 2010
    assert out["lots_survived_sale"] == 1
