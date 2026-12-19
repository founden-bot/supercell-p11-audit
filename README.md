# p11-audit 1.0.0

Cite: Supercell Research (2026). p11-audit 1.0.0. DOI [10.7303/syn79168981.1](https://doi.org/10.7303/syn79168981.1). Audited data: DOI [10.7303/syn79158428](https://doi.org/10.7303/syn79158428).

An offline audit of the two Program 11 verdicts of the Supercell Open Clinical Oncology Benchmark. It uses only the published aggregate files. It needs Python 3.9 or later, uses the standard library only, and makes no network calls.

## Run

```
python3 release/p11_audit.py                 # full report; exit 0 when the files hold no contradiction
python3 release/p11_audit.py --json out.json # the same report as JSON
python3 release/p11_audit.py --trace 9/171   # every block where a number or count pair occurs, with what it measures
python3 release/p11_audit.py --self-test     # planted mix-ups and single-number changes, with what is caught
```

`release/` holds byte-identical copies of the Program 11 files of benchmark release 1.6.2 as served at https://supercell.im/open-benchmark/v1/ (checked against the bundled `manifest.json` and `SHA256SUMS`; the other 40 files of the release are not bundled). To audit the live copy, download the files named in `manifest.json` into a folder with `p11_audit.py` and run it there, or pass `--dir`.

## What it reads

| File | Role |
|---|---|
| `manifest.json`, `SHA256SUMS` | release index and digests |
| `p11_m1_preregistration.json`, `p11_m2_preregistration.json` | locked criteria and bars |
| `p11_m1_trial_precision_and_adoption.json`, `p11_m2_live_trial_screening_and_assay_rescue.json` | published aggregates |
| `p11_criteria.json` | which preregistered bar is judged on which published field, and why |
| `p11_claims.json` | headline figures as published, each with the field, pool and scope it claims |
| `p11_recorded_verdicts.json` | the verdicts Supercell recorded, in order |

## How it decides

- Bars are read from the hashed preregistration, never retyped. The report prints the SHA-256 of the criteria map it used. A reviewer who reads a criterion differently edits `p11_criteria.json` and runs the audit again.
- Each criterion gets one status. **PASS** means the public evidence meets the bar. **FAIL** means it misses the bar. **NOT_ESTABLISHED** means the public files cannot decide: the evidence is absent, a preregistered scenario is not reported, or bounds from unjudged or unrun items straddle the bar. Each status carries an evidence level: recomputed from counts, a reported number, a link or status, a bare assertion, or absent.
- The verdict follows the registered rule. Any FAIL refutes. Otherwise any NOT_ESTABLISHED makes the milestone inconclusive. Otherwise it is supported. Three readings are shown. **face** grades as reported. **strict** does not accept bare assertions and bounds any planned items that were not run. **estimand** is strict, and also reads raw P@10 bars as bars on precision with unjudged trials unknown. Milestone 1 is graded twice: on the preregistered arm, and on the variant shipped after unblinding.
- Identities tie each figure to its denominator. Examples: 36 cases x 5 = 180 ranked slots, and 180 minus 9 forced = 171 displayed. Domain, gene, topic and scenario rows sum to their totals. Rates equal count over denominator. Live-index blocks have eligible + excluded + irrelevant + unjudged = topics x 10, while the closed TrialGPT pool has no unjudged slots. Two blocks from different pools cannot hold identical per-topic rows.

## What it found on release 1.6.1

- **Milestone 2:** refuted under every reading, matching the recorded verdict.
- **Milestone 1:** refuted under every reading and both arm maps, while the recorded verdict was inconclusive. The record was corrected on 19 Dec 2026. `p11_audit_report_v1.6.1.json` keeps the report as it stood before the correction.
- **Unmodified files:** 0 arithmetic contradictions and 12 documented departures from the preregistrations.
- **Self-test:** 25/25 planted mix-ups caught. Changing any one of the 1,075 numeric fields on its own was caught 1,034 times. The fields not caught are listed in `p11_audit_selftest.json`. No published identity pins them down, so checking them needs the raw records.

## Licence and citation

Code: Apache-2.0. The Program 11 aggregate files are part of the Supercell Open Clinical Oncology Benchmark (CC-BY-4.0), DOI 10.7303/syn79158428. They hold aggregates only, with no case-level data.
