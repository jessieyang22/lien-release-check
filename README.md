# lien-release-check

Checks whether the mortgages behind Brooklyn homes that were refinanced in 2025 were ever released on the public record. It uses NYC's ACRIS property records on NYC Open Data.

This is an independent side project built only on public open data. It is not affiliated with Vestris or NYC. Results are published as aggregates only. Lot-level output stays local and is gitignored, because each row points at a private home.

## Why

[Vestris](https://www.ycombinator.com/companies/vestris) (YC Summer 2026, San Francisco) gives every property a title risk score, "like a credit score for homes," for lenders weighing title waivers on refinances. Its launch post names an unreleased mortgage from years earlier as the first example of a title problem that surfaces late and stalls a closing.

The hard part is telling a real defect apart from normal recording patterns. In New York, many refinances use a CEMA (a consolidation, extension, and modification agreement). The old loan is folded into the new one instead of being paid off, so it never gets a satisfaction. A naive "no satisfaction on record" rule flags those homes as open liens.

## What I built

A Python pipeline (`lrc/`) on three ACRIS datasets: Master (`bnx9-e6tj`), Legals (`8h5j-fqxa`), and References (`pwkr-dpni`).

1. **Cohort.** Every mortgage recorded in 2025 on a Brooklyn 1-3 family lot (Legals property type D1, D2, or D3). It is treated as a refinance when no deed was recorded on the lot from 90 days before through the mortgage's recording date. Note that `recorded_borough` in Master is the recording office, not where the property sits, so borough comes from Legals.
2. **Sample.** 2,000 of the 3,457 refinance lots, drawn at random (seed 7). Each lot's full document history is pulled, 53,641 documents in total.
3. **Link releases.** Each earlier mortgage (recorded 2003 or later, so links use CRFNs or document ids) is matched to anything that references it:
   - a satisfaction or release, which makes it **satisfied**
   - a consolidation agreement (AGMT or M&CON) in the 2025 refi, which makes it **consolidated into the refi** (CEMA)
   - a consolidation group that was later satisfied, which makes it **satisfied via consolidation**
   - an older consolidation with no release, or nothing at all, which makes it **open on record**
4. **Stale-lien flags.** These are deliberately conservative. A mortgage is flagged when it is open on record and the lot was later sold (deed of $100,000 or more) before the 2025 refi. A sale pays off the seller's loan, so a release should exist.

## Results (records through November 30, 2026)

Full aggregates are in `samples/summary.json`.

- Of the 2,000 sampled lots, 1,891 have at least one earlier mortgage from 2003 on, 7,315 mortgages in total.
- **Naive rule:** 1,420 of 1,891 lots (75%) show at least one mortgage with no satisfaction. That is far too many to be useful.
- **After CEMA and release chains:** 1,154 lots (61%). 313 lots had their old loan folded into the 2025 refi through a CEMA, and 120 mortgages were released through a consolidation that was later satisfied. Most of what remains is a live first or second mortgage, which public records can't tell apart from a refinanced one.
- **Stale flag:** 221 lots (11.7%) carry a mortgage with no release that is older than a later sale of the house. Those 318 mortgages were recorded between 2003 and 2023 (median 2006) and were a median 18.6 years old at the 2025 refi. 47% of them had been assigned at least once, so a servicer or MERS transfer is a likely place the release got lost.
- **When releases do get recorded, they come fast.** For lots where the most recent prior loan was satisfied, the median satisfaction was recorded 4 days after the refi. 89% were recorded no later than 30 days after it (315 of the 713 were already recorded before it), and 5.5% came more than 180 days later.

## How to run

```bash
python3 -m venv .venv && .venv/bin/pip install requests pandas pytest
.venv/bin/python -m lrc.build 2000     # about 40 minutes the first time, cached in data/raw/
.venv/bin/python -m lrc.analyze        # writes samples/summary.json, lot-level CSV in data/private/
.venv/bin/python -m pytest -q
```

## Limits

- Public records don't say whether a 2025 mortgage paid off the old loan or sat behind it (a home equity loan). So an open older mortgage is only flagged when a later sale makes payoff near certain. 697 lots whose most recent prior loan is still open after a median 507 days are left unflagged for that reason.
- Mortgages before 2003 are excluded because their references use reel and page numbers, which this version doesn't match.
- A deed of $100,000 or more is my proxy for a real sale. Family transfers with a stated price, or a buyer taking over the loan, would be false flags.
- This is one borough, one property class, and a 2,000-lot sample. Releases recorded against a different lot (for example, after a lot split) would be missed.
