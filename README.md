# p11-audit 1.2.0

Cite: Supercell Research (2026). p11-audit 1.2.0. DOI [10.7303/syn79168981.3](https://doi.org/10.7303/syn79168981.3) (1.1.0: [10.7303/syn79168981.2](https://doi.org/10.7303/syn79168981.2); 1.0.0: [10.7303/syn79168981.1](https://doi.org/10.7303/syn79168981.1)). Audited data: DOI [10.7303/syn79158428](https://doi.org/10.7303/syn79158428).

An offline audit of the two Program 11 verdicts of the Supercell Open Clinical Oncology Benchmark. It uses only the published aggregate files. It needs Python 3.9 or later, uses the standard library only, and makes no network calls.

## Run

```
python3 release/p11_audit.py                 # full report; exit 0 when the files hold no contradiction
python3 release/p11_audit.py --json out.json # the same report as JSON
python3 release/p11_audit.py --trace 9/171   # every block where a number or count pair occurs, with what it measures
python3 release/p11_audit.py --self-test     # planted mix-ups and single-number changes, with what is caught
```

`release/` holds byte-identical copies of the Program 11 files of benchmark release 1.6.4 as served at https://supercell.im/open-benchmark/v1/ (checked against the bundled `manifest.json` and `SHA256SUMS`; the other 40 files of the release are not bundled). These are the audited copies the pinned comparison uses. To audit the live copy, download the files named in `manifest.json` into a folder and pass it with `--dir`.

To check a later release against the files this version audited, keep this folder as it is and point the archived script at the new release:

```
python3 release/p11_audit.py --dir /path/to/new/release
```

The archived script then grades with its own criteria map and lists every value of the four Program 11 files that changed since the audit (`CHANGED_SINCE_AUDIT`, `REMOVED_SINCE_AUDIT`). A re-serialized preregistration whose content is unchanged is noted, not raised.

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
- Each criterion gets one status. **PASS** means the public evidence meets the bar. **FAIL** means it misses the bar. **NOT_ESTABLISHED** means the public files cannot decide: the evidence is absent, a preregistered scenario is not reported, or bounds from unjudged or unrun items straddle the bar. A deliverable the result says nothing about (no link, no status, no note) is NOT_ESTABLISHED; one it reports without a public link showing it done is FAIL. Each status carries an evidence level: recomputed from counts, a reported number, a link or status, a bare assertion, or absent.
- The verdict follows the registered rule. Any FAIL refutes. Otherwise any NOT_ESTABLISHED makes the milestone inconclusive. Otherwise it is supported. Three readings are shown. **face** grades as reported. **strict** does not accept bare assertions and bounds any planned items that were not run. **estimand** is strict, and also reads raw P@10 bars as bars on precision with unjudged trials unknown. Milestone 1 is graded twice: on the preregistered arm, and on the variant shipped after unblinding.
- Identities tie each figure to its denominator. Examples: 36 cases x 5 = 180 ranked slots, and 180 minus 9 forced = 171 displayed. Domain, gene, topic and scenario rows sum to their totals. Rates equal count over denominator. Live-index blocks have eligible + excluded + irrelevant + unjudged = topics x 10, while the closed TrialGPT pool has no unjudged slots. Two blocks from different pools cannot hold identical per-topic rows.

## What it found on release 1.6.1

- **Milestone 2:** refuted under every reading, matching the recorded verdict.
- **Milestone 1:** refuted under every reading and both arm maps, while the recorded verdict was inconclusive. The record was corrected on 19 Dec 2026. `p11_audit_report_v1.6.1.json` keeps the report as it stood before the correction.
- **Unmodified files:** 0 arithmetic contradictions and 12 documented departures from the preregistrations.
- **Self-test (in-sample):** 25/25 planted mix-ups caught. Changing any one of the 1,075 numeric fields on its own was caught 1,034 times. The fields not caught are listed in `p11_audit_selftest.json`. No published identity pins them down, so checking them needs the raw records. These mix-ups were written alongside the code, and the first honest run missed 2 of them, so 25/25 is not an independent figure.
- **Outside test:** a separate session that had not seen the code wrote 15 mix-ups and 3 harmless edits and ran version 1.0.0 as a black box. It flagged **9 of 15** and none of the 3 harmless edits. The six misses were consistent rewrites (a count changed together with everything that sums to it) and loosened preregistration bars shipped with a re-pointed digest. Version 1.1.0, run from an archived folder against the same 18 copies, flagged 15 of 15 and 0 of 3. That second figure is in-sample: its first run raised a false alarm on re-indented files, and the digest rule above was written after seeing it. Each case is in `p11_audit_outside_test.json`.
- **Second outside test:** another session wrote its expected status for 12 single-edit copies before running anything, to check whether the tool tells a failed criterion from one the evidence cannot establish. Version 1.1.0 matched **10 of 12**. The serious miss: with a deliverable's status note deleted, it said FAIL although the files said nothing. Version 1.2.0 grades that case NOT_ESTABLISHED and names the missing field, and matches 11 of 12. The remaining case is one the tester judged their own expectation arguably wrong, because the figure is still recomputable. That second figure is in-sample. On the unmodified files every grade and verdict is unchanged.

## Limits

- The pinned comparison only protects against changes made after the audit. A value that was already wrong when the audited copies were archived is as undetectable as before.
- 41 of the 1,075 numeric fields are tied by no published identity. A wrong value there is invisible without the raw records.
- The criteria map is a reading of the preregistrations. Where a reviewer reads a criterion differently, they edit `p11_criteria.json` and run again; the report prints which map it used.

## Licence and citation

Code: Apache-2.0. The Program 11 aggregate files are part of the Supercell Open Clinical Oncology Benchmark (CC-BY-4.0), DOI 10.7303/syn79158428. They hold aggregates only, with no case-level data.
