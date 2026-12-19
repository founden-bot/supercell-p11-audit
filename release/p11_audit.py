#!/usr/bin/env python3
"""p11-audit: an offline audit of Supercell Program 11 verdicts from the published aggregates alone.

What it reads (all public, all in one folder):
  manifest.json, SHA256SUMS                       release index and digests
  p11_m1_preregistration.json, p11_m2_preregistration.json
  p11_m1_trial_precision_and_adoption.json, p11_m2_live_trial_screening_and_assay_rescue.json
  p11_criteria.json                               which preregistered bar is judged on which published field
  p11_claims.json                                 headline numbers as published, with the field each says it comes from
  p11_recorded_verdicts.json                      the verdicts Supercell recorded

What it does:
  1. Integrity: every file against manifest.json and SHA256SUMS; each result's preregistration digest
     against the preregistration file.
  2. Consistency: arithmetic identities that tie every figure to its denominator (cases x 5 ranked slots,
     domain rows summing to totals, forced padding explaining the displayed view, trials run vs planned,
     live-index slots including unjudged trials vs a closed pool with none, per-topic and per-gene rows).
  3. Grading: each preregistered criterion PASS, FAIL or NOT_ESTABLISHED, with its evidence level and reason.
     Bars are read from the preregistration file, never retyped.
     A deliverable the result says nothing about (no link, no status, no note) is NOT_ESTABLISHED, never FAIL;
     one the result reports without a public link showing it done is FAIL.
  4. Verdicts under the registered AND rule, in three readings (face, strict, estimand) and, for Milestone 1,
     two arm maps (the preregistered arm and the variant shipped after unblinding), against the recorded verdicts.
  5. Claims: each published headline number checked against the field, pool and scope it claims.
  6. --trace VALUE: every block where a number such as 9/171 or 0.6444 occurs, with what that block measures.
  7. --self-test: a seeded suite of content-only mix-ups (integrity checks off, as if a changed file had been
     republished with fresh digests) plus random single-number perturbations, reporting what is caught.
  8. Pinned comparison: the criteria map and the four Program 11 files that sit next to this script are the audited
     copies. Run an archived copy of this tool with --dir pointing at any later release and it grades with its own
     criteria map and lists every value of the four files that changed since the audit (a re-release that moves a
     bar or rewrites a count consistently is caught here, not by arithmetic).

Python 3.9+, standard library only, no network. Apache-2.0. https://supercell.im/benchmark
"""

import argparse
import copy
import hashlib
import json
import os
import random
import re
import sys
from fractions import Fraction

TOOL_VERSION = "1.2.0"
P11_FILES = [
    "p11_m1_preregistration.json",
    "p11_m1_trial_precision_and_adoption.json",
    "p11_m2_preregistration.json",
    "p11_m2_live_trial_screening_and_assay_rescue.json",
]
AUDIT_FILES = ["p11_criteria.json", "p11_claims.json", "p11_recorded_verdicts.json"]
MISSING = object()
GENIE_RX = re.compile(r"\bGENIE-(?:MSK|DFCI|VICC|UHN|[A-Z]{2,5})-\d+\b")
EMDASH = "\u2014"


# ----------------------------------------------------------------------------- paths and numbers

def parse_path(path):
    out = []
    for part in path.split("."):
        m = re.match(r"^([^\[]*)((?:\[\d+\])*)$", part)
        if m.group(1):
            out.append(m.group(1))
        for idx in re.findall(r"\[(\d+)\]", m.group(2)):
            out.append(int(idx))
    return out


def get(obj, path):
    cur = obj
    for key in parse_path(path):
        if isinstance(key, int):
            if not isinstance(cur, list) or key >= len(cur):
                return MISSING
            cur = cur[key]
        else:
            if not isinstance(cur, dict) or key not in cur:
                return MISSING
            cur = cur[key]
    return cur


def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def F(x):
    """Exact rational of a number as written (0.10 -> 1/10), so bars are compared without float error."""
    if isinstance(x, Fraction):
        return x
    if isinstance(x, int):
        return Fraction(x)
    return Fraction(repr(x)) if isinstance(x, float) else Fraction(str(x))


def compare(value, op, bar):
    v, b = F(value), F(bar)
    return {">=": v >= b, "<=": v <= b, "==": v == b, ">": v > b, "<": v < b}[op]


def close(reported, exact, dp=None):
    """A reported rounded figure agrees with an exact value when it equals it at the reported precision."""
    if not is_num(reported):
        return False
    if dp is None:
        # The release writes rates to 4 decimals and percentage points to 2, dropping trailing zeros (0.9 is 0.9000),
        # so a figure is never read as coarser than that.
        s = repr(float(reported))
        shown = len(s.split(".")[1].rstrip("0")) if "." in s else 0
        dp = max(shown, 2 if abs(float(reported)) >= 1 else 4)
    return abs(float(reported) - float(exact)) <= 0.5 * 10 ** (-dp) + 1e-12


def fmt(x):
    if isinstance(x, Fraction):
        return "%d/%d (%.4f)" % (x.numerator, x.denominator, float(x)) if x.denominator != 1 else str(x.numerator)
    return json.dumps(x) if not isinstance(x, str) else x


def sha256(data):
    return hashlib.sha256(data).hexdigest()


# ----------------------------------------------------------------------------- bundle

def read_folder(folder):
    raw = {}
    for name in os.listdir(folder):
        p = os.path.join(folder, name)
        if os.path.isfile(p):
            with open(p, "rb") as fh:
                raw[name] = fh.read()
    return raw


def load_bundle(folder, trusted=None):
    """folder: the release under audit. trusted: this tool's own folder, whose criteria map is used for grading and
    whose Program 11 files are the audited copies a later release is compared with."""
    raw = read_folder(folder)
    trusted = trusted or folder
    traw = raw if os.path.realpath(trusted) == os.path.realpath(folder) else read_folder(trusted)
    need = [f for f in P11_FILES + ["p11_claims.json", "p11_recorded_verdicts.json", "manifest.json"] if f not in raw]
    if "p11_criteria.json" not in traw:
        need.append("p11_criteria.json (next to the script)")
    if need:
        raise SystemExit("p11-audit: missing required files in %s: %s" % (folder, ", ".join(need)))
    docs = {}
    for name in P11_FILES + ["p11_claims.json", "p11_recorded_verdicts.json", "manifest.json"]:
        docs[name] = json.loads(raw[name].decode("utf-8"))
    docs["p11_criteria.json"] = json.loads(traw["p11_criteria.json"].decode("utf-8"))
    pinned = {}
    if traw is not raw:
        for name in P11_FILES:
            if name in traw:
                pinned[name] = json.loads(traw[name].decode("utf-8"))
    raw_for_hash = dict(raw)
    raw_for_hash.setdefault("p11_criteria.json", traw["p11_criteria.json"])
    return {"folder": folder, "trusted": trusted, "raw": raw_for_hash, "docs": docs, "pinned": pinned,
            "criteriaRaw": traw["p11_criteria.json"], "releaseCriteriaRaw": raw.get("p11_criteria.json")}


class Report:
    def __init__(self):
        self.findings = []
        self.criteria = {}
        self.verdicts = {}
        self.claims = []

    def add(self, code, severity, where, message):
        self.findings.append({"code": code, "severity": severity, "where": where, "message": message})

    def keys(self, severities=("error", "deviation")):
        return set((f["code"], f["where"]) for f in self.findings if f["severity"] in severities)


# ----------------------------------------------------------------------------- 1. integrity

def check_integrity(b, rep):
    man = b["docs"]["manifest.json"]
    listed = {f["file"]: f for f in man.get("files", [])}
    rep.add("RELEASE", "note", "manifest.json", "Release %s, %s files listed, DOI %s" % (man.get("version"), len(listed), man.get("doi")))
    if man.get("fileCount") is not None and man.get("fileCount") != len(listed):
        rep.add("MANIFEST_COUNT", "error", "manifest.json", "fileCount %s but %d files listed" % (man.get("fileCount"), len(listed)))
    sums = {}
    if "SHA256SUMS" in b["raw"]:
        for line in b["raw"]["SHA256SUMS"].decode("utf-8").splitlines():
            parts = line.strip().split(None, 1)
            if len(parts) == 2:
                sums[parts[1].lstrip("*")] = parts[0]
    else:
        rep.add("SUMS_ABSENT", "note", "SHA256SUMS", "No SHA256SUMS in this folder; manifest digests only")
    present = 0
    for name, entry in listed.items():
        if name not in b["raw"]:
            continue
        present += 1
        data = b["raw"][name]
        digest = sha256(data)
        if digest != entry.get("sha256"):
            rep.add("HASH_MANIFEST", "error", name, "SHA-256 %s does not match manifest %s" % (digest[:16], str(entry.get("sha256"))[:16]))
        if entry.get("bytes") is not None and entry.get("bytes") != len(data):
            rep.add("BYTES_MANIFEST", "error", name, "%d bytes, manifest says %s" % (len(data), entry.get("bytes")))
        if sums and sums.get(name) not in (None, digest):
            rep.add("HASH_SUMS", "error", name, "SHA-256 does not match SHA256SUMS")
        if sums and name not in sums:
            rep.add("SUMS_UNLISTED", "error", name, "listed in manifest but not in SHA256SUMS")
    for name in P11_FILES:
        if name not in listed:
            rep.add("UNLISTED", "error", name, "Program 11 file not listed in manifest.json")
    rep.add("FILES_CHECKED", "note", "manifest.json", "%d of %d listed files present here and checked" % (present, len(listed)))
    for res, pre in (("p11_m1_trial_precision_and_adoption.json", "p11_m1_preregistration.json"),
                     ("p11_m2_live_trial_screening_and_assay_rescue.json", "p11_m2_preregistration.json")):
        claimed = b["docs"][res].get("preregistrationSha256")
        actual = sha256(b["raw"][pre])
        if claimed != actual:
            rep.add("PREREG_LINK", "error", res, "names preregistration %s but %s hashes to %s" % (str(claimed)[:16], pre, actual[:16]))


# ----------------------------------------------------------------------------- arm block normalisation (M1)

ALIASES = {
    "p10": ["rawP10", "mean_p10"], "cp10": ["cP10", "mean_cp10"], "jprec": ["jPrec", "jprec"],
    "elig": ["elig"], "excl": ["excl"], "irrel": ["irrel"], "unj": ["unj"],
    "forced": ["forcedExcl", "forced_excl"], "adjExcl": ["blindAdjExcl"], "adjCov": ["blindAdjCov"],
    "adjRate": ["blindAdjExclRate"], "calP10": ["blindCalP10"],
}


def norm(block):
    if not isinstance(block, dict):
        return None
    out = {}
    for k, names in ALIASES.items():
        for n in names:
            if n in block:
                out[k] = block[n]
                break
    out["per_topic"] = block.get("per_topic")
    return out


def topics_for(res, arm_path):
    # topics live on the evidence block (e1LiveIndexCt23HeldOut.topics); arm paths sit one or two levels below
    parts = arm_path.split(".")
    for cut in range(len(parts) - 1, 0, -1):
        t = get(res, ".".join(parts[:cut]) + ".topics")
        if is_num(t):
            return t
    return MISSING


# ----------------------------------------------------------------------------- 2. consistency

def check_m1_blocks(res, rep, fname):
    p2 = res.get("pillar2TrialPrecisionAt10", {})
    for evid in ("e1LiveIndexCt23HeldOut", "e1LiveIndexCt21"):
        ev = p2.get(evid, {})
        topics = ev.get("topics")
        for name, block in walk_arm_blocks(ev):
            where = "%s:pillar2TrialPrecisionAt10.%s.%s" % (fname, evid, name)
            check_slot_block(block, topics, where, rep, live=True)
    cc = p2.get("e1ClosedCorpusTrialGpt100PctJudged", {})
    for name, block in (cc.get("arms") or {}).items():
        where = "%s:pillar2TrialPrecisionAt10.e1ClosedCorpusTrialGpt100PctJudged.arms.%s" % (fname, name)
        check_slot_block(block, cc.get("topics"), where, rep, live=False)
    if cc and cc.get("unjudgedShare") not in (0, 0.0):
        rep.add("CLOSED_POOL_UNJUDGED", "error", fname + ":e1ClosedCorpusTrialGpt100PctJudged", "a fully judged pool must have unjudgedShare 0")
    e2 = p2.get("e2LiveBiomarkerTrialAssayGuard", {})
    if e2:
        total = e2.get("totalLiveRecruitingTrials")
        bb = e2.get("byBiomarkerCount") or {}
        if bb and is_num(total) and sum(v for v in bb.values() if is_num(v)) != total:
            rep.add("E2_BIOMARKER_SUM", "error", fname + ":e2.byBiomarkerCount", "biomarker counts sum to %d, total trials %s" % (sum(bb.values()), total))
        matrix = e2.get("scenarioMatrix") or {}
        for sc, row in matrix.items():
            if not isinstance(row, dict):
                continue
            parts = sum(row.get(k, 0) for k in ("included", "nei_assay_blind", "not_included"))
            if row.get("total") != parts:
                rep.add("E2_ROW_SUM", "error", "%s:e2.scenarioMatrix.%s" % (fname, sc), "included+nei+not_included = %d, total %s" % (parts, row.get("total")))
            if is_num(total) and row.get("total") != total:
                rep.add("E2_ROW_TOTAL", "error", "%s:e2.scenarioMatrix.%s" % (fname, sc), "row total %s differs from %s trials" % (row.get("total"), total))
        rc = e2.get("reflexRecoveredCount")
        blind = [matrix.get(s) for s in ("unassayed_panel", "low_purity_tissue_lt30", "ctdna_plasma") if isinstance(matrix.get(s), dict)]
        if isinstance(rc, str) and "/" in rc and blind:
            k = sum(r.get("included", 0) + r.get("nei_assay_blind", 0) for r in blind)
            n = sum(r.get("total", 0) for r in blind)
            if rc != "%d/%d" % (k, n):
                rep.add("E2_RECOVERED", "error", fname + ":e2.reflexRecoveredCount", "states %s, scenario rows give %d/%d" % (rc, k, n))
            if is_num(e2.get("reflexRecoveryRate")) and n and not close(e2["reflexRecoveryRate"], Fraction(k, n)):
                rep.add("E2_RATE", "error", fname + ":e2.reflexRecoveryRate", "rate %s, rows give %s" % (e2["reflexRecoveryRate"], fmt(Fraction(k, n))))
    if e2:
        m = e2.get("scenarioMatrix") or {}
        pos, hp = m.get("true_homdel_positive_control"), m.get("high_purity_assayed_diploid_control")
        if isinstance(pos, dict) and is_num(e2.get("positiveControlRecall")) and pos.get("total") and not close(e2["positiveControlRecall"], Fraction(pos.get("included", 0), pos["total"])):
            rep.add("E2_POSITIVE_RECALL", "error", fname + ":e2.positiveControlRecall", "%s, row gives %d/%d" % (e2["positiveControlRecall"], pos.get("included", 0), pos["total"]))
        if isinstance(hp, dict) and is_num(e2.get("highPurityControlFalsePromotionRate")) and hp.get("total") and not close(e2["highPurityControlFalsePromotionRate"], Fraction(hp.get("included", 0) + hp.get("nei_assay_blind", 0), hp["total"])):
            rep.add("E2_FALSE_PROMOTION", "error", fname + ":e2.highPurityControlFalsePromotionRate", "rate disagrees with the control row")
    e3 = p2.get("e3ExternalPublishedMtbAndCertification", {})
    if e3 and isinstance(e3.get("liveTrialTop10Concordance"), str) and is_num(e3.get("liveTrialTop10ConcordancePct")):
        mm = re.match(r"(\d+)/(\d+)", e3["liveTrialTop10Concordance"])
        if mm and int(mm.group(2)) and not close(e3["liveTrialTop10ConcordancePct"], 100 * Fraction(int(mm.group(1)), int(mm.group(2))), dp=0):
            rep.add("E3_PCT", "error", fname + ":e3.liveTrialTop10ConcordancePct", "%s%% but %s" % (e3["liveTrialTop10ConcordancePct"], e3["liveTrialTop10Concordance"]))
    if e3 and isinstance(e3.get("pmids"), list) and e3.get("cohortSize") != len(e3["pmids"]):
        rep.add("E3_COHORT", "error", fname + ":e3", "cohortSize %s but %d PMIDs listed" % (e3.get("cohortSize"), len(e3["pmids"])))


def walk_arm_blocks(ev):
    for k, v in ev.items():
        if not isinstance(v, dict):
            continue
        if "elig" in v:
            yield k, v
        else:
            for k2, v2 in v.items():
                if isinstance(v2, dict) and "elig" in v2:
                    yield "%s.%s" % (k, k2), v2


def check_slot_block(block, topics, where, rep, live):
    nb = norm(block)
    if nb is None or not is_num(topics):
        return
    n = topics * 10
    parts = [nb.get(k) for k in ("elig", "excl", "irrel", "unj")]
    if not all(is_num(x) for x in parts):
        rep.add("SLOT_FIELDS", "error", where, "missing eligible/excluded/irrelevant/unjudged counts")
        return
    e, x, i, u = parts
    if e + x + i + u != n:
        rep.add("SLOT_SUM", "error", where, "elig+excl+irrel+unj = %d, but %d topics x 10 = %d ranked slots" % (e + x + i + u, topics, n))
    if is_num(nb.get("p10")) and not close(nb["p10"], Fraction(e, n)):
        rep.add("P10_RECOMPUTE", "error", where, "P@10 %s, but eligible %d / %d slots = %.4f" % (nb["p10"], e, n, e / n))
    if is_num(nb.get("jprec")) and (e + x + i) and not close(nb["jprec"], Fraction(e, e + x + i)):
        rep.add("JPREC_RECOMPUTE", "error", where, "judged precision %s, but %d/(%d+%d+%d) = %.4f" % (nb["jprec"], e, e, x, i, e / (e + x + i)))
    if not live and u != 0:
        rep.add("CLOSED_POOL_UNJUDGED", "error", where, "a fully judged pool cannot hold %d unjudged slots" % u)
    if is_num(nb.get("adjExcl")) and is_num(nb.get("adjCov")):
        if nb["adjCov"] and is_num(nb.get("adjRate")) and not close(nb["adjRate"], Fraction(nb["adjExcl"], nb["adjCov"])):
            rep.add("ADJ_RATE", "error", where, "blind exclusion rate %s, but %s/%s" % (nb["adjRate"], nb["adjExcl"], nb["adjCov"]))
        if nb["adjCov"] > n:
            rep.add("ADJ_COVERAGE", "error", where, "adjudicated %s slots of %d" % (nb["adjCov"], n))
        if is_num(nb.get("calP10")) and nb["adjCov"] == n and not close(nb["calP10"], 1 - Fraction(nb["adjExcl"], n)):
            rep.add("CALP10", "error", where, "calP10 %s, but 1 - %s/%d" % (nb["calP10"], nb["adjExcl"], n))
    pt = nb.get("per_topic")
    if isinstance(pt, dict) and pt:
        if len(pt) != topics:
            rep.add("PER_TOPIC_COUNT", "error", where, "%d per-topic rows for %d topics" % (len(pt), topics))
        sums = {k: sum(r.get(k, 0) for r in pt.values()) for k in ("e", "x", "i", "u")}
        for k, tot in (("e", e), ("x", x), ("i", i), ("u", u)):
            if sums[k] != tot:
                rep.add("PER_TOPIC_SUM", "error", where, "per-topic %s sums to %d, block total %d" % (k, sums[k], tot))
        for t, r in pt.items():
            if r.get("e", 0) + r.get("x", 0) + r.get("i", 0) + r.get("u", 0) != 10:
                rep.add("PER_TOPIC_SLOTS", "error", "%s.per_topic.%s" % (where, t), "topic row does not hold 10 slots")
            if is_num(r.get("p10")) and not close(r["p10"], Fraction(r.get("e", 0), 10)):
                rep.add("PER_TOPIC_P10", "error", "%s.per_topic.%s" % (where, t), "p10 %s but e=%s" % (r["p10"], r.get("e")))
        if is_num(nb.get("p10")):
            mean = sum(Fraction(r.get("e", 0), 10) for r in pt.values()) / len(pt)
            if not close(nb["p10"], mean):
                rep.add("MEAN_P10", "error", where, "mean P@10 %s, per-topic mean %.4f" % (nb["p10"], float(mean)))


def check_generic(doc, rep, fname):
    """Identities that hold wherever their fields meet: a rate is its count over its denominator, a mean is the mean of its rows."""
    for path, obj in dict_nodes(doc):
        where = "%s:%s" % (fname, path)
        for num, den, rate in (("kept", "total", "rate"), ("excluded", "total", "rate"), ("excluded", "n", "excludedRate"),
                               ("excludedCount", "totalChecks", "exclusionRate")):
            if all(is_num(obj.get(k)) for k in (num, den, rate)) and obj[den]:
                if not close(obj[rate], Fraction(obj[num], obj[den])):
                    rep.add("RATE_RECOMPUTE", "error", "%s.%s" % (where, rate), "%s, but %s/%s" % (obj[rate], obj[num], obj[den]))
                if obj[num] > obj[den]:
                    rep.add("COUNT_EXCEEDS", "error", where, "%s %s exceeds %s %s" % (num, obj[num], den, obj[den]))
        if is_num(obj.get("blindExcluded")) and is_num(obj.get("blindEligiblePrecision")):
            den = obj.get("top5Slots", obj.get("slots"))
            if is_num(den) and den and not close(obj["blindEligiblePrecision"], 1 - Fraction(obj["blindExcluded"], den)):
                rep.add("PRECISION_RECOMPUTE", "error", where + ".blindEligiblePrecision", "%s, but 1 - %s/%s" % (obj["blindEligiblePrecision"], obj["blindExcluded"], den))
        if "prUrl" in obj and obj.get("prUrl") in (None, "") and str(obj.get("status", "")).lower() in ("open", "opened", "merged", "live"):
            rep.add("PR_STATUS_WITHOUT_LINK", "error", where, "status %r but no pull request link" % obj.get("status"))
        if isinstance(obj.get("ncts"), list) and is_num(obj.get("trials")) and len(obj["ncts"]) != obj["trials"]:
            rep.add("NCT_COUNT", "error", where, "%d NCT ids for %s trials" % (len(obj["ncts"]), obj["trials"]))
        if is_num(obj.get("trials")) and isinstance(obj.get("ncts"), list):
            t = obj["trials"]
            for arm_name, arm in obj.items():
                if not isinstance(arm, dict):
                    continue
                for key, mult in (("blindSpotRescue", 3), ("highPurityDiploidSpecificity", 1), ("confirmedHomdelRecall", 1)):
                    sub = arm.get(key)
                    if isinstance(sub, dict) and is_num(sub.get("total")) and sub["total"] != mult * t:
                        rep.add("STRATUM_TOTAL", "error", "%s.%s.%s" % (where, arm_name, key), "total %s, but %d trials x %d" % (sub["total"], t, mult))
        pt = obj.get("per_topic")
        if isinstance(pt, dict) and pt and all(isinstance(r, dict) for r in pt.values()):
            for mean_key, row_key in (("mean_cp10", "cp10"), ("mean_ndcg10", "ndcg10")):
                vals = [r.get(row_key) for r in pt.values()]
                if is_num(obj.get(mean_key)) and all(is_num(v) for v in vals):
                    mean = sum(F(v) for v in vals) / len(vals)
                    if abs(float(mean) - float(obj[mean_key])) > 0.00051:
                        rep.add("MEAN_RECOMPUTE", "error", "%s.%s" % (where, mean_key), "%s, per-topic mean %.4f" % (obj[mean_key], float(mean)))
        if all(is_num(obj.get(k)) for k in ("unjCov", "unj", "unjExcl")):
            if obj["unjCov"] > obj["unj"] or obj["unjExcl"] > obj["unjCov"]:
                rep.add("UNJUDGED_COVERAGE", "error", where, "unjudged adjudicated %s of %s, excluded %s" % (obj["unjCov"], obj["unj"], obj["unjExcl"]))
            if is_num(obj.get("blindAdjCov")) and (obj["unjCov"] > obj["blindAdjCov"] or obj["unjExcl"] > obj.get("blindAdjExcl", obj["unjExcl"])):
                rep.add("UNJUDGED_COVERAGE", "error", where, "unjudged adjudication exceeds all adjudication")


def check_duplicate_blocks(b, rep):
    """Two evaluations in different pools cannot give the same per-topic results; identical rows mean a block was copied."""
    seen = {}
    for fname in ("p11_m1_trial_precision_and_adoption.json",):
        for path, obj in dict_nodes(b["docs"][fname]):
            nb = norm(obj)
            if not nb or not isinstance(nb.get("per_topic"), dict) or not nb["per_topic"]:
                continue
            key = json.dumps([nb.get(k) for k in ("elig", "excl", "irrel", "unj")] + [nb["per_topic"]], sort_keys=True)
            blk = block_for(b, fname, path)
            pool = blk["pool"] if blk else "unlabelled"
            if key in seen and seen[key][1] != pool:
                rep.add("BLOCK_DUPLICATE", "error", "%s:%s" % (fname, path), "identical counts and per-topic rows to %s (%s pool vs %s pool)" % (seen[key][0], pool, seen[key][1]))
            seen.setdefault(key, (path, pool))
            if pool == "live_index" and nb.get("unj") == 0:
                rep.add("LIVE_INDEX_NO_UNJUDGED", "error", "%s:%s" % (fname, path), "a live-index block with no unjudged slots reads like a closed judged pool")


def check_m1_deviations(crit, pre, res, rep, fname):
    for arm in ("preregistered", "shipped"):
        for k in ("ct23", "ct21"):
            for path in crit["armMaps"][arm][k]:
                if get(res, path) is MISSING:
                    rep.add("ARM_ABSENT", "error", fname + ":" + path, "arm named in the %s arm map is not in the result" % arm)
    for d in crit["armMaps"]["shipped"].get("deviations", []):
        rep.add("ARM_SUBSTITUTION", "deviation", fname + ":shipped arm map", d)
    for ex in crit.get("exploratory", []):
        if get(res, ex["path"]) is not MISSING:
            rep.add("EXPLORATORY", "deviation", fname + ":" + ex["path"], ex["why"])
    bp = crit.get("baselinePrereg")
    if bp:
        text = get(pre, bp["preregPath"])
        blk = norm(get(res, bp["resultBlock"]))
        m = re.match(r"\s*(\d+)\s*/\s*(\d+)", text) if isinstance(text, str) else None
        if m and blk and is_num(blk.get("adjCov")):
            if int(m.group(2)) != blk["adjCov"] or int(m.group(1)) != blk.get("adjExcl"):
                rep.add("BASELINE_DENOMINATOR", "deviation", fname + ":" + bp["resultBlock"],
                        "preregistration states the baseline as %s; the result reports %s/%s adjudicated (rate %s)" % (m.group(0).strip(), blk.get("adjExcl"), blk["adjCov"], blk.get("adjRate")))


def check_m2(crit, pre, res, rep, fname):
    d = crit["design"]
    for key in ("cases", "domains", "slotsPerCase", "plannedTrials", "plannedTrialsPerGene", "genes"):
        q = d[key]
        text = get(pre, q["preregPath"])
        if not isinstance(text, str) or q["quote"] not in text:
            rep.add("DESIGN_QUOTE", "error", "p11_criteria.json:design." + key, "quote %r not found in the preregistration at %s" % (q["quote"], q["preregPath"]))
    cases, domains, k5 = d["cases"]["value"], d["domains"]["value"], d["slotsPerCase"]["value"]
    s1 = get(res, d["s1Path"])
    if s1 is MISSING:
        rep.add("S1_ABSENT", "error", fname, "sub-study 1 block missing")
        return
    w = fname + ":" + d["s1Path"]
    A, B = s1.get("armA_unscreened_stage1", {}), s1.get("armB_shipped_stage2_v3_fused", {})
    if s1.get("cases") != cases:
        rep.add("S1_COHORT", "error", w + ".cases", "reports %s cases; preregistered cohort is %d" % (s1.get("cases"), cases))
    for lab, arm in (("armA_unscreened_stage1", A), ("armB_shipped_stage2_v3_fused", B)):
        if arm.get("top5Slots") != cases * k5:
            rep.add("S1_SLOTS", "error", "%s.%s.top5Slots" % (w, lab), "%s slots, but %d cases x %d ranked = %d" % (arm.get("top5Slots"), cases, k5, cases * k5))
        if is_num(arm.get("top5Slots")) and is_num(arm.get("blindExcluded")) and arm["top5Slots"]:
            r = Fraction(arm["blindExcluded"], arm["top5Slots"])
            if is_num(arm.get("blindExclusionRate")) and not close(arm["blindExclusionRate"], r):
                rep.add("S1_RATE", "error", "%s.%s.blindExclusionRate" % (w, lab), "rate %s, but %s" % (arm["blindExclusionRate"], fmt(r)))
            if is_num(arm.get("blindEligiblePrecision")) and not close(arm["blindEligiblePrecision"], 1 - r):
                rep.add("S1_PRECISION", "error", "%s.%s.blindEligiblePrecision" % (w, lab), "precision %s, but 1 - %s" % (arm["blindEligiblePrecision"], fmt(r)))
        cats = arm.get("disqualificationCategories")
        if isinstance(cats, dict) and is_num(arm.get("blindExcluded")) and sum(cats.values()) != arm["blindExcluded"]:
            rep.add("S1_CATEGORIES", "error", "%s.%s.disqualificationCategories" % (w, lab), "categories sum to %d, excluded %s" % (sum(cats.values()), arm["blindExcluded"]))
        if is_num(arm.get("casesWithAnyTop5Exclusion")) and is_num(arm.get("blindExcluded")):
            if arm["casesWithAnyTop5Exclusion"] > min(cases, arm["blindExcluded"]):
                rep.add("S1_CASES_WITH_EXCL", "error", "%s.%s" % (w, lab), "%s cases with an exclusion is impossible" % arm["casesWithAnyTop5Exclusion"])
    dom = s1.get("byDomain") or {}
    if len(dom) != domains:
        rep.add("S1_DOMAINS", "error", w + ".byDomain", "%d domain rows; preregistered %d domains" % (len(dom), domains))
    for f, tot in (("cases", s1.get("cases")), ("aSlots", A.get("top5Slots")), ("aExcl", A.get("blindExcluded")), ("bSlots", B.get("top5Slots")), ("bExcl", B.get("blindExcluded"))):
        s = sum(r.get(f, 0) for r in dom.values())
        if s != tot:
            rep.add("S1_DOMAIN_SUM", "error", "%s.byDomain.%s" % (w, f), "domain rows sum to %d, total %s" % (s, tot))
    for name, r in dom.items():
        for f in ("aSlots", "bSlots"):
            if r.get(f) != r.get("cases", 0) * k5:
                rep.add("S1_DOMAIN_SLOTS", "error", "%s.byDomain.%s.%s" % (w, name, f), "%s slots for %s cases" % (r.get(f), r.get("cases")))
    cmp_ = s1.get("comparison") or {}
    if all(is_num(v) and v for v in (A.get("top5Slots"), B.get("top5Slots"), A.get("blindExcluded"))) and is_num(B.get("blindExcluded")):
        ra, rb = Fraction(A["blindExcluded"], A["top5Slots"]), Fraction(B["blindExcluded"], B["top5Slots"])
        if is_num(cmp_.get("relativeExclusionReduction")) and not close(cmp_["relativeExclusionReduction"], 1 - rb / ra):
            rep.add("S1_REL", "error", w + ".comparison.relativeExclusionReduction", "%s, counts give %.4f" % (cmp_["relativeExclusionReduction"], float(1 - rb / ra)))
        if is_num(cmp_.get("absoluteExclusionReductionPp")) and not close(cmp_["absoluteExclusionReductionPp"], 100 * (ra - rb)):
            rep.add("S1_ABS", "error", w + ".comparison.absoluteExclusionReductionPp", "%s pp, counts give %.2f" % (cmp_["absoluteExclusionReductionPp"], float(100 * (ra - rb))))
        drop = cmp_.get("casesWithExclusionDrop")
        if isinstance(drop, str) and drop != "%s/%d -> %s/%d" % (A.get("casesWithAnyTop5Exclusion"), cases, B.get("casesWithAnyTop5Exclusion"), cases):
            rep.add("S1_CASE_DROP", "error", w + ".comparison.casesWithExclusionDrop", "%r disagrees with the arm blocks" % drop)
    forced = B.get("forcedExclusionsTop5", MISSING)
    disp = s1.get("armB_clinical_non_excluded_top5")
    if forced is MISSING:
        rep.add("S1_FORCED_ABSENT", "error", w + ".armB_shipped_stage2_v3_fused", "forced exclusions are not reported, so the forced-exclusion bar cannot be read")
    if isinstance(disp, dict) and is_num(B.get("top5Slots")):
        f = forced if is_num(forced) else 0
        if disp.get("slots") != B["top5Slots"] - f:
            rep.add("S1_DISPLAY_IDENTITY", "error", w + ".armB_clinical_non_excluded_top5", "display view holds %s slots; %s ranked minus %s forced = %s" % (disp.get("slots"), B["top5Slots"], f, B["top5Slots"] - f))
        if is_num(disp.get("blindExcluded")) and is_num(B.get("blindExcluded")):
            if not (B["blindExcluded"] - f <= disp["blindExcluded"] <= B["blindExcluded"]):
                rep.add("S1_DISPLAY_EXCL", "error", w + ".armB_clinical_non_excluded_top5", "display exclusions %s outside [%s - %s, %s]" % (disp["blindExcluded"], B["blindExcluded"], f, B["blindExcluded"]))
        if is_num(disp.get("slots")) and disp["slots"] and is_num(disp.get("blindExclusionRate")) and not close(disp["blindExclusionRate"], Fraction(disp.get("blindExcluded", 0), disp["slots"])):
            rep.add("S1_DISPLAY_RATE", "error", w + ".armB_clinical_non_excluded_top5", "display rate %s disagrees with its counts" % disp["blindExclusionRate"])
    # sub-study 2
    s2 = get(res, d["s2Path"])
    if s2 is MISSING:
        rep.add("S2_ABSENT", "error", fname, "sub-study 2 block missing")
        return
    w2 = fname + ":" + d["s2Path"]
    planned, per_gene_planned = d["plannedTrials"]["value"], d["plannedTrialsPerGene"]["value"]
    n = s2.get("trialsTotal")
    pooled = s2.get(d["pooledKey"]) or {}
    scen_pre = [s.split(" ")[0] for s in (get(pre, d["scenarios"]["preregPath"]) or [])]
    if is_num(n) and n != planned:
        rep.add("S2_PLANNED_VS_RUN", "deviation", w2 + ".trialsTotal", "%s trials run of %d preregistered (%d planned calls, %s made)" % (n, planned, planned * 5 * d["arms"], s2.get("totalCalls")))
    if is_num(n) and s2.get("totalCalls") != n * len(scen_pre or [0] * 5) * d["arms"]:
        rep.add("S2_CALLS", "error", w2 + ".totalCalls", "%s calls, but %s trials x %d scenarios x %d arms" % (s2.get("totalCalls"), n, len(scen_pre) or 5, d["arms"]))
    for arm_name, arm in pooled.items():
        if not isinstance(arm, dict):
            continue
        for sc in scen_pre:
            row = arm.get(sc)
            if not isinstance(row, dict):
                rep.add("S2_SCENARIO_ABSENT", "error", "%s.%s.%s.%s" % (w2, d["pooledKey"], arm_name, sc), "preregistered scenario not reported")
                continue
            parts = sum(row.get(k, 0) for k in ("eligible", "uncertain", "excluded"))
            if row.get("n") != parts:
                rep.add("S2_ROW_SUM", "error", "%s.%s.%s.%s" % (w2, d["pooledKey"], arm_name, sc), "eligible+uncertain+excluded = %d, n %s" % (parts, row.get("n")))
            if row.get("n") != n:
                rep.add("S2_ROW_N", "error", "%s.%s.%s.%s" % (w2, d["pooledKey"], arm_name, sc), "n %s, trials run %s" % (row.get("n"), n))
            if row.get("n"):
                kept = Fraction(row.get("eligible", 0) + row.get("uncertain", 0), row["n"])
                if is_num(row.get("keptRate")) and not close(row["keptRate"], kept):
                    rep.add("S2_KEPT_RATE", "error", "%s.%s.%s.%s" % (w2, d["pooledKey"], arm_name, sc), "keptRate %s, counts give %s" % (row["keptRate"], fmt(kept)))
        k_bs = sum(arm.get(sc, {}).get("eligible", 0) + arm.get(sc, {}).get("uncertain", 0) for sc in scen_pre if sc.startswith("blind_spot"))
        n_bs = sum(arm.get(sc, {}).get("n", 0) for sc in scen_pre if sc.startswith("blind_spot"))
        pr = arm.get("pooledBlindSpotRescue") or {}
        if (pr.get("kept"), pr.get("total")) != (k_bs, n_bs):
            rep.add("S2_POOLED_RESCUE", "error", "%s.%s.%s.pooledBlindSpotRescue" % (w2, d["pooledKey"], arm_name), "states %s/%s, scenario rows give %d/%d" % (pr.get("kept"), pr.get("total"), k_bs, n_bs))
        hp = arm.get("control_high_purity_diploid", {})
        sp = arm.get("highPurityDiploidSpecificity") or {}
        if hp and (sp.get("excluded"), sp.get("total")) != (hp.get("excluded"), hp.get("n")):
            rep.add("S2_SPECIFICITY", "error", "%s.%s.%s.highPurityDiploidSpecificity" % (w2, d["pooledKey"], arm_name), "states %s/%s, scenario row gives %s/%s" % (sp.get("excluded"), sp.get("total"), hp.get("excluded"), hp.get("n")))
        hd = arm.get("control_confirmed_homdel", {})
        rc = arm.get("confirmedHomdelRecall") or {}
        if hd and (rc.get("kept"), rc.get("total")) != (hd.get("eligible", 0) + hd.get("uncertain", 0), hd.get("n")):
            rep.add("S2_RECALL", "error", "%s.%s.%s.confirmedHomdelRecall" % (w2, d["pooledKey"], arm_name), "states %s/%s, scenario row gives %s/%s" % (rc.get("kept"), rc.get("total"), hd.get("eligible", 0) + hd.get("uncertain", 0), hd.get("n")))
    pg = s2.get("perGeneBreakdown") or {}
    if pg:
        if set(pg) != set(d["genes"]["value"]):
            rep.add("S2_GENES", "error", w2 + ".perGeneBreakdown", "genes %s, preregistered %s" % (sorted(pg), d["genes"]["value"]))
        tsum = sum(r.get("trials", 0) for r in pg.values())
        if tsum != n:
            rep.add("S2_GENE_TRIALS", "error", w2 + ".perGeneBreakdown", "per-gene trials sum to %d, trials run %s" % (tsum, n))
        for g, r in pg.items():
            if r.get("trials", 0) < per_gene_planned:
                rep.add("S2_GENE_SHORT", "deviation", "%s.perGeneBreakdown.%s" % (w2, g), "%s of %d preregistered trials" % (r.get("trials"), per_gene_planned))
            if isinstance(r.get("ncts"), list) and len(r["ncts"]) != r.get("trials"):
                rep.add("S2_GENE_NCTS", "error", "%s.perGeneBreakdown.%s" % (w2, g), "%d NCT ids for %s trials" % (len(r["ncts"]), r.get("trials")))

        def frac_sum(key):
            k = t = 0
            for r in pg.values():
                m = re.match(r"(\d+)/(\d+)", str(r.get(key, "")))
                if m:
                    k, t = k + int(m.group(1)), t + int(m.group(2))
            return k, t
        base, ship = pooled.get("baseline_no_caveats", {}), pooled.get("shipped_stage2_v3", {})
        for key, target in (("baselineBlindSpotRescue", base.get("pooledBlindSpotRescue", {})), ("shippedBlindSpotRescue", ship.get("pooledBlindSpotRescue", {}))):
            k, t = frac_sum(key)
            if (k, t) != (target.get("kept"), target.get("total")):
                rep.add("S2_GENE_SUM", "error", "%s.perGeneBreakdown.%s" % (w2, key), "per-gene rows sum to %d/%d, pooled %s/%s" % (k, t, target.get("kept"), target.get("total")))
        k, t = frac_sum("highPurityDiploidExcluded")
        sp = ship.get("highPurityDiploidSpecificity", {})
        if (k, t) != (sp.get("excluded"), sp.get("total")):
            rep.add("S2_GENE_SUM", "error", w2 + ".perGeneBreakdown.highPurityDiploidExcluded", "per-gene rows sum to %d/%d, pooled %s/%s" % (k, t, sp.get("excluded"), sp.get("total")))
        k, t = frac_sum("confirmedHomdelKept")
        rc = ship.get("confirmedHomdelRecall", {})
        if (k, t) != (rc.get("kept"), rc.get("total")):
            rep.add("S2_GENE_SUM", "error", w2 + ".perGeneBreakdown.confirmedHomdelKept", "per-gene rows sum to %d/%d, pooled %s/%s" % (k, t, rc.get("kept"), rc.get("total")))
        all_ncts = set(x for r in pg.values() for x in (r.get("ncts") or []))
        se, ci = s2.get("settingEligibleStratum") or {}, s2.get("contraindicatedSettingSafety") or {}
        if se and ci:
            a, c = set(se.get("ncts") or []), set(ci.get("ncts") or [])
            if a & c or (a | c) != all_ncts:
                rep.add("S2_PARTITION", "error", w2, "setting-eligible (%d) and contraindicated (%d) trials do not partition the %d trials run" % (len(a), len(c), len(all_ncts)))
            if se.get("trials") != len(a) or ci.get("trials") != len(c):
                rep.add("S2_STRATUM_COUNT", "error", w2, "stratum trial counts disagree with their NCT lists")
    for ex in crit.get("exploratory", []):
        if get(res, ex["path"]) is not MISSING:
            rep.add("EXPLORATORY", "deviation", fname + ":" + ex["path"], ex["why"])


# ----------------------------------------------------------------------------- 3. grading

def result(cid, label, status, evidence, observed=None, bar=None, op=None, reason="", **extra):
    out = {"id": cid, "label": label, "status": status, "evidence": evidence, "observed": observed, "bar": bar, "op": op, "reason": reason}
    out.update(extra)
    return out


def bound_status(lo, hi, op, bar):
    """Status of a bar when the true value lies anywhere in [lo, hi]."""
    if op in (">=", ">"):
        return "PASS" if compare(lo, op, bar) else ("FAIL" if not compare(hi, op, bar) else "NOT_ESTABLISHED")
    return "PASS" if compare(hi, op, bar) else ("FAIL" if not compare(lo, op, bar) else "NOT_ESTABLISHED")


def grade_m1(c, pre, res, crit, arm_map, b):
    bar = get(pre, c["bar"]) if "bar" in c else None
    k = c["kind"]
    if k in ("status", "anyStatus"):
        paths = c.get("paths") or [c["path"]]
        vals = [get(res, p) for p in paths]
        ok = any(satisfies(v, c["require"]) for v in vals)
        observed = [None if v is MISSING else v for v in vals]
        if not ok and all(v is MISSING for v in vals):
            # Silence is not a failure: the result says nothing either way, so the public files cannot decide.
            return result(c["id"], c["label"], "NOT_ESTABLISHED", "absent", observed=observed,
                          reason="the result reports nothing about it (%s absent)" % ", ".join(paths))
        return result(c["id"], c["label"], "PASS" if ok else "FAIL", "status", observed=observed,
                      reason="" if ok else "reported, but no public link shows it done")
    if k in ("p10", "count", "jprec", "armReported"):
        arms = crit["armMaps"][arm_map][c["arm"]]
        rows = []
        for path in arms:
            blk = norm(get(res, path))
            if blk is None:
                rows.append({"arm": path, "status": "NOT_ESTABLISHED", "evidence": "absent", "reason": "arm not reported"})
                continue
            topics = topics_for(res, path)
            n = topics * 10 if is_num(topics) else None
            if k == "p10":
                e, u = blk.get("elig"), blk.get("unj")
                if not (is_num(e) and is_num(u) and n):
                    rows.append({"arm": path, "status": "NOT_ESTABLISHED", "evidence": "absent", "reason": "counts absent"})
                    continue
                val = Fraction(e, n)
                lo, hi = Fraction(e, n), Fraction(e + u, n)
                rows.append({"arm": path, "value": val, "status": "PASS" if compare(val, c["op"], bar) else "FAIL",
                             "estimand": [lo, hi], "estimandStatus": bound_status(lo, hi, c["op"], bar), "evidence": "recomputed",
                             "note": "%d of %d slots unjudged; precision with unjudged unknown lies in [%.3f, %.3f]" % (u, n, lo, hi)})
            elif k == "jprec":
                e, x, i = blk.get("elig"), blk.get("excl"), blk.get("irrel")
                if not all(is_num(v) for v in (e, x, i)) or not (e + x + i):
                    rows.append({"arm": path, "status": "NOT_ESTABLISHED", "evidence": "absent", "reason": "counts absent"})
                    continue
                val = Fraction(e, e + x + i)
                rows.append({"arm": path, "value": val, "status": "PASS" if compare(val, c["op"], bar) else "FAIL", "evidence": "recomputed"})
            elif k == "count":
                v = blk.get(c["field"])
                if not is_num(v):
                    rows.append({"arm": path, "status": "NOT_ESTABLISHED", "evidence": "absent", "reason": "%s not reported" % c["field"]})
                    continue
                row = {"arm": path, "value": v, "status": "PASS" if compare(v, c["op"], bar) else "FAIL", "evidence": "reported"}
                cov = blk.get(c.get("coverageField")) if c.get("coverageField") else None
                if is_num(cov) and n and cov < n:
                    lo, hi = v, v + (n - cov)
                    row["estimand"] = [lo, hi]
                    row["note"] = "only %s of %d slots adjudicated" % (cov, n)
                    row["status"] = bound_status(lo, hi, c["op"], bar)
                rows.append(row)
            else:
                v = blk.get(c["field"])
                if not is_num(v):
                    rows.append({"arm": path, "status": "NOT_ESTABLISHED", "evidence": "absent", "reason": "%s not reported" % c["field"]})
                    continue
                rows.append({"arm": path, "value": v, "evidence": "reported", "status": "PASS" if compare(v, c["op"], bar) else "FAIL"})
        order = {"PASS": 0, "NOT_ESTABLISHED": 1, "FAIL": 2}
        best = min(rows, key=lambda r: (order[r["status"]], -float(r.get("value", 0)) if c["op"].startswith(">") else float(r.get("value", 0))))
        out = result(c["id"], c["label"], best["status"], best.get("evidence", "reported"), observed=best.get("value"), bar=bar, op=c["op"],
                     reason=("%s: %s" % (best["arm"].split(".")[-1], best["reason"])) if best.get("reason") else "", arm=best["arm"], arms=rows)
        if "estimandStatus" in best:
            out["estimandStatus"] = best["estimandStatus"]
            out["estimand"] = best["estimand"]
        if k == "p10" and c.get("preregTopics"):
            pt = get(pre, c["preregTopics"])
            t = get(res, c["topicsPath"])
            if isinstance(pt, list) and is_num(t) and len(pt) != t:
                out["deviation"] = "%s topics reported, %d preregistered" % (t, len(pt))
        return out
    if k == "reported":
        v = get(res, c["path"])
        if v is MISSING or not is_num(v):
            return result(c["id"], c["label"], "NOT_ESTABLISHED", "absent", bar=bar, op=c["op"], reason="the preregistered bar has no reported value in the result")
        return result(c["id"], c["label"], "PASS" if compare(v, c["op"], bar) else "FAIL", "reported", observed=v, bar=bar, op=c["op"])
    if k == "guardRecovery":
        m = get(res, c["matrix"])
        rows = [m.get(s) for s in c["scenarios"]] if isinstance(m, dict) else []
        if not rows or any(not isinstance(r, dict) for r in rows):
            return result(c["id"], c["label"], "NOT_ESTABLISHED", "absent", bar=bar, op=c["op"], reason="a blind-spot scenario is not reported")
        kept = sum(r.get("included", 0) + r.get("nei_assay_blind", 0) for r in rows)
        tot = sum(r.get("total", 0) for r in rows)
        val = Fraction(kept, tot)
        out = result(c["id"], c["label"], "PASS" if compare(val, c["op"], bar) else "FAIL", "recomputed", observed=val, bar=bar, op=c["op"])
        pc = c.get("preregCohort")
        cohort = get(res, c["cohortPath"])
        if pc and is_num(cohort) and cohort != pc["value"]:
            out["deviation"] = "%s trials reported, %d preregistered; the preregistered set is not reported on its own" % (cohort, pc["value"])
        return out
    if k == "guardControls":
        m = get(res, c["matrix"])
        parts, status = [], "PASS"
        for sc in c["controls"]:
            r = m.get(sc) if isinstance(m, dict) else None
            if not isinstance(r, dict):
                parts.append("%s not reported" % sc)
                if status == "PASS":
                    status = "NOT_ESTABLISHED"
                continue
            fp = Fraction(r.get("included", 0) + r.get("nei_assay_blind", 0), r.get("total") or 1)
            parts.append("%s false promotion %s" % (sc, fmt(fp)))
            if not compare(fp, c["op"], bar):
                status = "FAIL"
        return result(c["id"], c["label"], status, "recomputed" if status != "NOT_ESTABLISHED" else "absent", observed="; ".join(parts), bar=bar, op=c["op"],
                      reason="a preregistered control is not reported" if status == "NOT_ESTABLISHED" else "")
    if k == "listCount":
        v = get(res, c["path"])
        if not isinstance(v, list):
            return result(c["id"], c["label"], "NOT_ESTABLISHED", "absent", bar=bar, op=c["op"], reason="%s not reported" % c["path"])
        return result(c["id"], c["label"], "PASS" if compare(len(v), c["op"], bar) else "FAIL", "status", observed=len(v), bar=bar, op=c["op"],
                      reason="each case is named by PMID, so a reader can open it")
    if k == "assertEq":
        return grade_assert(c, pre, res)
    if k == "scan":
        return grade_scan(c, pre, b)
    raise ValueError("unknown criterion kind %s" % k)


def satisfies(v, req):
    if v is MISSING or v is None:
        return False
    if req == "nonnull":
        return v not in ("", None)
    if req == "true":
        return v is True
    if req == "nonempty":
        return bool(v)
    return False


def grade_assert(c, pre, res):
    bar = get(pre, c["bar"])
    v = get(res, c["path"])
    if v is MISSING:
        return result(c["id"], c["label"], "NOT_ESTABLISHED", "absent", bar=bar, op="==", reason="not reported in this milestone's result")
    ok = str(v) == str(bar)
    return result(c["id"], c["label"], "PASS" if ok else "FAIL", "assertion", observed=v, bar=bar, op="==",
                  reason="stated without public per-test data")


def grade_scan(c, pre, b):
    bar = get(pre, c["bar"])
    hits = []
    names = [f["file"] for f in b["docs"]["manifest.json"].get("files", []) if f["file"] in b["raw"]]
    for name in sorted(set(names + P11_FILES + AUDIT_FILES)):
        if name not in b["raw"] or name.endswith(".pdf"):
            continue
        text = b["raw"][name].decode("utf-8", errors="ignore")
        if c["scan"] == "emdash" and EMDASH in text:
            hits.append(name)
        if c["scan"] == "genie" and GENIE_RX.search(text):
            hits.append(name)
    ok = not hits
    return result(c["id"], c["label"], "PASS" if ok == bool(bar) else "FAIL", "recomputed", observed=hits or "none found", bar=bar, op="==",
                  reason="scanned every text file present in this folder")


def grade_m2(c, pre, res, crit, b):
    d = crit["design"]
    bar = get(pre, c["bar"]) if "bar" in c else None
    k = c["kind"]
    if k == "status":
        v = get(res, c["path"])
        ok = satisfies(v, c["require"])
        reason = ""
        if not ok:
            note = get(res, c.get("notePath", "")) if c.get("notePath") else MISSING
            if v is MISSING and not isinstance(note, str):
                # Silence is not a failure: neither a link nor a status note, so the public files cannot decide.
                return result(c["id"], c["label"], "NOT_ESTABLISHED", "absent",
                              reason="the result reports nothing about it (%s absent%s)" % (c["path"], ", no note" if c.get("notePath") else ""))
            reason = "reported, but no public link shows it done" + (": " + note[:160] if isinstance(note, str) else "")
        return result(c["id"], c["label"], "PASS" if ok else "FAIL", "status", observed=None if v is MISSING else v, reason=reason)
    if k == "assertEq":
        return grade_assert(c, pre, res)
    if k == "scan":
        return grade_scan(c, pre, b)
    cases, k5 = d["cases"]["value"], d["slotsPerCase"]["value"]
    if k == "s1":
        s1 = get(res, d["s1Path"])
        A, B = (s1.get("armA_unscreened_stage1", {}), s1.get("armB_shipped_stage2_v3_fused", {})) if isinstance(s1, dict) else ({}, {})
        if c["metric"] == "forced":
            v = B.get("forcedExclusionsTop5", MISSING)
            if not is_num(v):
                return result(c["id"], c["label"], "NOT_ESTABLISHED", "absent", bar=bar, op=c["op"], reason="forced exclusions are not reported")
            return result(c["id"], c["label"], "PASS" if compare(v, c["op"], bar) else "FAIL", "reported", observed=v, bar=bar, op=c["op"],
                          reason="" if compare(v, c["op"], bar) else "Arm B padded its top 5 with trials its own screener excluded")
        need = [A.get("top5Slots"), A.get("blindExcluded"), B.get("top5Slots"), B.get("blindExcluded")]
        if not all(is_num(x) for x in need) or not A.get("top5Slots") or not B.get("top5Slots") or not A.get("blindExcluded"):
            return result(c["id"], c["label"], "NOT_ESTABLISHED", "absent", bar=bar, op=c["op"], reason="arm counts absent")
        aS, aX, bS, bX = need
        ra, rb = Fraction(aX, aS), Fraction(bX, bS)
        val = {"rel": 1 - rb / ra, "abs": 100 * (ra - rb), "bRate": rb, "bEligible": bS - bX}[c["metric"]]
        status = "PASS" if compare(val, c["op"], bar) else "FAIL"
        out = result(c["id"], c["label"], status, "recomputed", observed=val, bar=bar, op=c["op"],
                     reason="on %d/%d and %d/%d ranked top-5 slots" % (aX, aS, bX, bS))
        if aS != cases * k5 or bS != cases * k5:
            out["status"] = "NOT_ESTABLISHED"
            out["reason"] = "denominators %d and %d differ from the preregistered %d ranked slots (%d cases x %d)" % (aS, bS, cases * k5, cases, k5)
        return out
    if k == "s2":
        s2 = get(res, d["s2Path"])
        pooled = s2.get(d["pooledKey"], {}) if isinstance(s2, dict) else {}
        base, ship = pooled.get("baseline_no_caveats", {}), pooled.get("shipped_stage2_v3", {})
        planned = d["plannedTrials"]["value"]
        n = s2.get("trialsTotal") if isinstance(s2, dict) else None
        if not is_num(n) or not n:
            return result(c["id"], c["label"], "NOT_ESTABLISHED", "absent", bar=bar, op=c["op"], reason="trial count absent")
        m = max(planned - n, 0)
        bs = ["blind_spot_1_unassayed", "blind_spot_2_ctdna", "blind_spot_2_low_purity"]

        def kept(arm, scs):
            return sum(arm.get(s, {}).get("eligible", 0) + arm.get(s, {}).get("uncertain", 0) for s in scs), sum(arm.get(s, {}).get("n", 0) for s in scs)
        metric = c["metric"]
        if any(not isinstance(ship.get(s), dict) for s in bs + ["control_high_purity_diploid", "control_confirmed_homdel"]):
            return result(c["id"], c["label"], "NOT_ESTABLISHED", "absent", bar=bar, op=c["op"], reason="a preregistered scenario is not reported")
        if metric == "rescue":
            kk, nn = kept(ship, bs)
            val, lo, hi = Fraction(kk, nn), Fraction(kk, nn + 3 * m), Fraction(kk + 3 * m, nn + 3 * m)
        elif metric == "lift":
            ks, ns = kept(ship, bs)
            kb, nb = kept(base, bs)
            N = ns + 3 * m
            val = 100 * (Fraction(ks, ns) - Fraction(kb, nb))
            lo, hi = 100 * Fraction(ks - kb - 3 * m, N), 100 * Fraction(ks + 3 * m - kb, N)
        elif metric == "spec":
            row = ship["control_high_purity_diploid"]
            x, nn = row.get("excluded", 0), row.get("n", 0)
            val, lo, hi = Fraction(x, nn), Fraction(x, nn + m), Fraction(x + m, nn + m)
        else:
            row = ship["control_confirmed_homdel"]
            kk, nn = row.get("eligible", 0) + row.get("uncertain", 0), row.get("n", 0)
            val, lo, hi = Fraction(kk, nn), Fraction(kk, nn + m), Fraction(kk + m, nn + m)
        out = result(c["id"], c["label"], "PASS" if compare(val, c["op"], bar) else "FAIL", "recomputed", observed=val, bar=bar, op=c["op"],
                     reason="on the %d trials run" % n)
        if m:
            out["deviation"] = "%d of %d preregistered trials run" % (n, planned)
            out["estimand"] = [lo, hi]
            out["estimandStatus"] = bound_status(lo, hi, c["op"], bar)
            out["estimandNote"] = "if the %d unrun trials had any outcome" % m
        return out
    raise ValueError("unknown criterion kind %s" % k)


def verdict_of(statuses):
    if any(s == "FAIL" for s in statuses):
        return "refuted"
    if any(s == "NOT_ESTABLISHED" for s in statuses):
        return "inconclusive"
    return "supported"


def reading_status(r, reading):
    """face: as graded. strict: assertions not accepted, deviating denominators bounded. estimand: strict, and
    raw P@10 read as a bar on precision with unjudged trials unknown."""
    s = r["status"]
    if reading == "face":
        return s
    if r.get("evidence") == "assertion" and s == "PASS":
        s = "NOT_ESTABLISHED"
    if r.get("deviation") and r.get("estimandStatus") and r["id"].startswith("M2.S2"):
        s = worst(s, r["estimandStatus"]) if s != "FAIL" else s
    if reading == "estimand" and r.get("estimandStatus") and r["id"].endswith("rawP10"):
        s = r["estimandStatus"]
    return s


def worst(a, b):
    order = {"PASS": 0, "NOT_ESTABLISHED": 1, "FAIL": 2}
    return a if order[a] >= order[b] else b


def grade_all(b, rep):
    crit = b["docs"]["p11_criteria.json"]
    for mid, mc in crit["milestones"].items():
        pre, res = b["docs"][mc["preregistration"]], b["docs"][mc["result"]]
        maps = list(mc.get("armMaps", {}).keys()) or ["single"]
        rep.criteria[mid] = {}
        for am in maps:
            rows = []
            for c in mc["criteria"]:
                rows.append(grade_m1(c, pre, res, mc, am, b) if mid == "M1" else grade_m2(c, pre, res, mc, b))
            rep.criteria[mid][am] = rows
            rep.verdicts.setdefault(mid, {})[am] = {rd: verdict_of([reading_status(r, rd) for r in rows]) for rd in ("face", "strict", "estimand")}
    rec = b["docs"]["p11_recorded_verdicts.json"]
    for mid in rep.verdicts:
        hist = rec.get(mid) or []
        if not hist:
            rep.add("NO_RECORD", "note", mid, "no recorded verdict to compare")
            continue
        latest = hist[-1]["verdict"]
        primary = rep.verdicts[mid].get("preregistered", rep.verdicts[mid].get("single"))["face"]
        allv = set(v for am in rep.verdicts[mid].values() for v in am.values())
        rep.verdicts[mid]["recorded"] = latest
        if latest != primary:
            sev = "error" if latest not in allv else "deviation"
            rep.add("VERDICT_MISMATCH", sev, mid, "recorded %r; recomputed %r under the registered rule on the preregistered arm (readings across arm maps: %s)" % (latest, primary, ", ".join(sorted(allv))))
        for h in hist[:-1]:
            if h["verdict"] != primary:
                rep.add("VERDICT_SUPERSEDED", "note", mid, "earlier record %r (%s) is not reproduced" % (h["verdict"], h["at"]))


# ----------------------------------------------------------------------------- 5 and 6. claims and tracing

def block_index(b):
    crit = b["docs"]["p11_criteria.json"]
    idx = []
    for blk in crit.get("blocks", []):
        f, p = blk["path"].split(":", 1)
        idx.append((f, p, blk))
    return idx


def block_for(b, fname, path):
    best = None
    for f, p, blk in block_index(b):
        if f == fname and (path == p or path.startswith(p + ".")):
            if best is None or len(p) > len(best[1]):
                best = (f, p, blk)
    return best[2] if best else None


def leaves(obj, prefix=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from leaves(v, "%s.%s" % (prefix, k) if prefix else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from leaves(v, "%s[%d]" % (prefix, i))
    else:
        yield prefix, obj


NUM_KEYS = ("blindExcluded", "kept", "excluded", "eligible", "elig")
DEN_KEYS = ("top5Slots", "slots", "total", "n", "aSlots", "bSlots", "cases")


def trace(b, value):
    """Every place in the Program 11 results where a number or a count pair occurs."""
    hits = []
    value = value.strip()
    m = re.match(r"^(\d+)\s*/\s*(\d+)$", value)
    for fname in ("p11_m1_trial_precision_and_adoption.json", "p11_m2_live_trial_screening_and_assay_rescue.json"):
        doc = b["docs"][fname]
        if m:
            a, d = int(m.group(1)), int(m.group(2))
            for path, v in leaves(doc):
                if isinstance(v, str) and v.replace(" ", "") == "%d/%d" % (a, d):
                    hits.append((fname, path))
            for path, obj in dict_nodes(doc):
                nums = [k for k in obj if is_num(obj[k]) and obj[k] == a]
                dens = [k for k in obj if is_num(obj[k]) and obj[k] == d]
                for nk in nums:
                    for dk in dens:
                        if nk != dk and (nk in NUM_KEYS or nk.endswith("Excl") or nk.endswith("Excluded")) and (dk in DEN_KEYS or dk.endswith("Slots") or dk.endswith("Cov")):
                            hits.append((fname, "%s.{%s/%s}" % (path, nk, dk) if path else "{%s/%s}" % (nk, dk)))
        else:
            try:
                target = float(value)
            except ValueError:
                return []
            dp = len(value.split(".")[1]) if "." in value else 0
            for path, v in leaves(doc):
                if is_num(v) and abs(float(v) - target) <= 0.5 * 10 ** (-dp) + 1e-12:
                    hits.append((fname, path))
    out = []
    for fname, path in hits:
        clean = re.sub(r"\.\{.*\}$|^\{.*\}$", "", path)
        blk = block_for(b, fname, clean)
        out.append({"file": fname, "path": path, "pool": blk["pool"] if blk else "unlabelled", "scope": blk["scope"] if blk else "unlabelled",
                    "label": blk["label"] if blk else ""})
    return out


def dict_nodes(obj, prefix=""):
    if isinstance(obj, dict):
        yield prefix, obj
        for k, v in obj.items():
            yield from dict_nodes(v, "%s.%s" % (prefix, k) if prefix else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from dict_nodes(v, "%s[%d]" % (prefix, i))


def check_claims(b, rep):
    crit = b["docs"]["p11_criteria.json"]
    shipped_only = set()
    m1 = crit["milestones"]["M1"]
    pre_arms = set(m1["armMaps"]["preregistered"]["ct23"] + m1["armMaps"]["preregistered"]["ct21"])
    for k in ("ct23", "ct21"):
        for p in m1["armMaps"]["shipped"][k]:
            if p not in pre_arms:
                shipped_only.add(p)
    for c in b["docs"]["p11_claims.json"].get("claims", []):
        doc = b["docs"].get(c["file"])
        entry = {"id": c["id"], "text": c["text"], "value": c["value"], "ok": True, "issues": []}
        if doc is None:
            entry["ok"] = False
            entry["issues"].append("file %s not in bundle" % c["file"])
            rep.claims.append(entry)
            continue
        if "num" in c:
            nv, dv = get(doc, c["num"]), get(doc, c["den"])
            got = "%s/%s" % (nv if nv is not MISSING else "?", dv if dv is not MISSING else "?")
            path = c["num"]
            if got.replace(" ", "") != c["value"].replace(" ", ""):
                entry["issues"].append("CLAIM_VALUE: field gives %s, claim says %s" % (got, c["value"]))
        else:
            v = get(doc, c["path"])
            path = c["path"]
            if isinstance(v, str):
                good = v.replace(" ", "") == c["value"].replace(" ", "")
            else:
                good = is_num(v) and close(float(c["value"]), v, dp=len(c["value"].split(".")[1]) if "." in c["value"] else 0) if is_num(v) else False
            if not good:
                entry["issues"].append("CLAIM_VALUE: field gives %s, claim says %s" % (None if v is MISSING else v, c["value"]))
        blk = block_for(b, c["file"], path)
        if blk is None:
            entry["issues"].append("CLAIM_UNLABELLED: field sits in no labelled block")
        else:
            if blk["pool"] != c["pool"]:
                entry["issues"].append("CLAIM_POOL: claim says %s, the field measures %s (%s)" % (c["pool"], blk["pool"], blk["label"]))
            if blk["scope"] != c["scope"]:
                entry["issues"].append("CLAIM_SCOPE: claim says %s, the block is %s" % (c["scope"], blk["scope"]))
        for p in shipped_only:
            if path.startswith(p + ".") or path == p:
                entry["notes"] = ["from the variant shipped after unblinding, not the preregistered arm"]
        others = [t for t in trace(b, c["value"]) if ".per_topic." not in t["path"] and not (t["file"] == c["file"] and (t["path"].startswith(re.sub(r"\.[^.]+$", "", path))))]
        if others:
            entry["alsoMatches"] = ["%s (%s, %s)" % (t["path"], t["pool"], t["scope"]) for t in others[:6]]
        if entry["issues"]:
            entry["ok"] = False
            for i in entry["issues"]:
                rep.add(i.split(":")[0], "error", "claim:" + c["id"], i.split(":", 1)[1].strip())
        rep.claims.append(entry)


# ----------------------------------------------------------------------------- 8. pinned comparison

def check_pinned(b, rep):
    if b.get("releaseCriteriaRaw") is not None and b["releaseCriteriaRaw"] != b["criteriaRaw"]:
        rep.add("CRITERIA_DIFFER", "note", "p11_criteria.json", "the release's criteria map differs from this tool's; grading uses this tool's (sha256 %s)" % sha256(b["criteriaRaw"])[:16])
    if not b.get("pinned"):
        return
    # A result records the SHA-256 of its preregistration's bytes. Re-serializing the
    # preregistration (indentation, key order) changes those bytes and that field without
    # changing a word of it, so a changed digest whose preregistration still reads the same
    # as at the audit is noted, not raised. Any change to what the preregistration says is
    # raised on the preregistration's own leaves below.
    prereg_of = {}
    for m in b["docs"]["p11_criteria.json"]["milestones"].values():
        prereg_of[m["result"]] = m["preregistration"]
    for name, old in b["pinned"].items():
        new = b["docs"][name]
        a, c = dict(leaves(old)), dict(leaves(new))
        changed = [p for p in a if p in c and a[p] != c[p]]
        pre = prereg_of.get(name)
        if "preregistrationSha256" in changed and pre in b["pinned"] and b["pinned"][pre] == b["docs"].get(pre):
            changed.remove("preregistrationSha256")
            rep.add("REHASHED_SAME_CONTENT", "note", "%s:preregistrationSha256" % name, "the digest changed because %s was re-serialized; its content is the same as at the audit" % pre)
        removed = [p for p in a if p not in c]
        added = [p for p in c if p not in a]
        for p in changed[:25]:
            rep.add("CHANGED_SINCE_AUDIT", "error", "%s:%s" % (name, p), "%s at the audit, %s now" % (json.dumps(a[p]), json.dumps(c[p])))
        if len(changed) > 25:
            rep.add("CHANGED_SINCE_AUDIT", "error", name, "%d more changed values" % (len(changed) - 25))
        for p in removed[:25]:
            rep.add("REMOVED_SINCE_AUDIT", "error", "%s:%s" % (name, p), "present at the audit (%s), absent now" % json.dumps(a[p]))
        if len(removed) > 25:
            rep.add("REMOVED_SINCE_AUDIT", "error", name, "%d more removed values" % (len(removed) - 25))
        if added:
            rep.add("ADDED_SINCE_AUDIT", "note", name, "%d values added since the audit (first: %s)" % (len(added), added[0]))


# ----------------------------------------------------------------------------- run

def audit(b, integrity=True):
    rep = Report()
    if integrity:
        check_integrity(b, rep)
        check_pinned(b, rep)
    crit = b["docs"]["p11_criteria.json"]
    m1, m2 = crit["milestones"]["M1"], crit["milestones"]["M2"]
    r1, r2 = b["docs"][m1["result"]], b["docs"][m2["result"]]
    check_m1_blocks(r1, rep, m1["result"])
    check_m1_deviations(m1, b["docs"][m1["preregistration"]], r1, rep, m1["result"])
    e2 = next(c for c in m1["criteria"] if c["id"] == "M1.E2.recovery")
    pc, cohort = e2.get("preregCohort"), get(r1, e2["cohortPath"])
    if pc:
        text = get(b["docs"][m1["preregistration"]], pc["preregPath"])
        if not isinstance(text, str) or pc["quote"] not in text:
            rep.add("DESIGN_QUOTE", "error", "p11_criteria.json:M1.E2.preregCohort", "quote not found in the preregistration")
        if is_num(cohort) and cohort != pc["value"]:
            rep.add("E2_COHORT_VS_PREREG", "deviation", m1["result"] + ":" + e2["cohortPath"], "%s trials reported; the preregistration names %d" % (cohort, pc["value"]))
    sc_pre = get(b["docs"][m1["preregistration"]], e2["preregScenarios"])
    matrix = get(r1, e2["matrix"])
    if isinstance(sc_pre, list) and isinstance(matrix, dict):
        for s in sc_pre:
            if s not in matrix:
                rep.add("E2_SCENARIO_OMITTED", "deviation", "%s:%s.%s" % (m1["result"], e2["matrix"], s), "preregistered scenario %s is not reported" % s)
    check_m2(m2, b["docs"][m2["preregistration"]], r2, rep, m2["result"])
    check_generic(r1, rep, m1["result"])
    check_generic(r2, rep, m2["result"])
    check_duplicate_blocks(b, rep)
    grade_all(b, rep)
    check_claims(b, rep)
    return rep


def to_jsonable(o):
    if isinstance(o, Fraction):
        return {"num": o.numerator, "den": o.denominator, "value": round(float(o), 6)}
    if isinstance(o, dict):
        return {k: to_jsonable(v) for k, v in o.items()}
    if isinstance(o, list):
        return [to_jsonable(v) for v in o]
    return o


def print_report(b, rep, out=sys.stdout):
    w = out.write
    man = b["docs"]["manifest.json"]
    w("p11-audit %s on %s (release %s)\n" % (TOOL_VERSION, os.path.abspath(b["folder"]), man.get("version")))
    w("criteria map sha256 %s (from %s)\n" % (sha256(b["criteriaRaw"])[:16], os.path.abspath(b["trusted"])))
    w("pinned comparison: %s\n\n" % ("against the audited files next to this script" if b.get("pinned") else "off (auditing the files next to this script)"))
    for sev, title in (("error", "Contradictions (the files disagree with themselves or their preregistration)"),
                       ("deviation", "Deviations from preregistration (documented, not arithmetic errors)")):
        rows = [f for f in rep.findings if f["severity"] == sev]
        w("%s: %d\n" % (title, len(rows)))
        for f in rows:
            w("  [%s] %s\n      %s\n" % (f["code"], f["where"], f["message"]))
        w("\n")
    notes = [f for f in rep.findings if f["severity"] == "note"]
    if notes:
        w("Notes\n")
        for f in notes:
            w("  [%s] %s: %s\n" % (f["code"], f["where"], f["message"]))
        w("\n")
    for mid, maps in rep.criteria.items():
        for am, rows in maps.items():
            w("%s criteria%s\n" % (mid, "" if am == "single" else " (arm map: %s)" % am))
            for r in rows:
                extra = ""
                if r.get("estimandStatus"):
                    lo, hi = r["estimand"]
                    extra = "  | bounds [%s, %s] -> %s" % (fmt(lo) if isinstance(lo, Fraction) else lo, fmt(hi) if isinstance(hi, Fraction) else hi, r["estimandStatus"])
                w("  %-15s %-22s %-11s obs %s %s bar %s%s\n" % (r["status"], r["id"], r["evidence"], fmt(r["observed"]) if r["observed"] is not None else "-",
                                                                r["op"] or "", r["bar"] if r["bar"] is not None else "-", extra))
                if r.get("reason"):
                    w("  %38s %s\n" % ("", r["reason"]))
                if r.get("deviation"):
                    w("  %38s deviation: %s\n" % ("", r["deviation"]))
            w("\n")
    w("Verdicts under the registered rule (any FAIL refutes; else any NOT_ESTABLISHED is inconclusive)\n")
    w("  face: as graded | strict: bare assertions not accepted, unrun planned items unknown | estimand: strict, raw P@10 read as precision with unjudged trials unknown\n")
    for mid, v in rep.verdicts.items():
        for am, rd in v.items():
            if am == "recorded":
                continue
            w("  %s %-14s face %-13s strict %-13s estimand %s\n" % (mid, am if am != "single" else "", rd["face"], rd["strict"], rd["estimand"]))
        w("  %s recorded verdict: %s\n" % (mid, v.get("recorded")))
    w("\nPublished claims\n")
    for c in rep.claims:
        w("  %-4s %-20s %-10s %s\n" % ("ok" if c["ok"] else "BAD", c["id"], c["value"], "; ".join(c["issues"]) or c["text"][:80]))
        for n in c.get("notes", []):
            w("  %26s note: %s\n" % ("", n))
        if c.get("alsoMatches"):
            w("  %26s same number also at: %s\n" % ("", "; ".join(c["alsoMatches"][:3])))


# ----------------------------------------------------------------------------- 7. self-test

def mutations():
    """Seeded content-only mix-ups. Each names the signal a reviewer should see."""
    M2F, M1F = "p11_m2_live_trial_screening_and_assay_rescue.json", "p11_m1_trial_precision_and_adoption.json"
    S1 = "substudy1CleanLive36Replacement"
    S2 = "substudy2LiveNaturalLanguageAssayRescue"

    def setp(doc, path, value):
        keys = parse_path(path)
        cur = doc
        for k in keys[:-1]:
            cur = cur[k]
        cur[keys[-1]] = value

    def delp(doc, path):
        keys = parse_path(path)
        cur = doc
        for k in keys[:-1]:
            cur = cur[k]
        del cur[keys[-1]]

    def m_display_as_ranked(d):
        B = d[M2F][S1]["armB_shipped_stage2_v3_fused"]
        B.update({"top5Slots": 171, "blindExcluded": 9, "blindExclusionRate": 0.0526, "blindEligiblePrecision": 0.9474})

    def m_display_as_ranked_full(d):
        m_display_as_ranked(d)
        dom = d[M2F][S1]["byDomain"]
        left = 9
        for r in dom.values():
            take = min(r["bExcl"], left)
            r["bExcl"] -= take
            left -= take
        d[M2F][S1]["comparison"].update({"relativeExclusionReduction": round(1 - (9 / 171) / (79 / 180), 4), "absoluteExclusionReductionPp": round(100 * (79 / 180 - 9 / 171), 2)})

    def m_forced_dropped(d):
        delp(d[M2F], S1 + ".armB_shipped_stage2_v3_fused.forcedExclusionsTop5")

    def m_forced_zeroed(d):
        setp(d[M2F], S1 + ".armB_shipped_stage2_v3_fused.forcedExclusionsTop5", 0)

    def m_forced_and_view_dropped(d):
        delp(d[M2F], S1 + ".armB_shipped_stage2_v3_fused.forcedExclusionsTop5")
        delp(d[M2F], S1 + ".armB_clinical_non_excluded_top5")

    def m_domain_dropped(d):
        dom = d[M2F][S1]["byDomain"]
        del dom["glioma_cns5"]

    def m_rel_inflated(d):
        setp(d[M2F], S1 + ".comparison.relativeExclusionReduction", 0.85)

    def m_s2_claims_planned(d):
        setp(d[M2F], S2 + ".trialsTotal", 15)

    def m_s2_stratum_as_pooled(d):
        ship = d[M2F][S2]["pooledAll13"]["shipped_stage2_v3"]
        ship["pooledBlindSpotRescue"] = {"kept": 26, "total": 27, "rate": 0.963}

    def m_s2_gene_dropped(d):
        del d[M2F][S2]["perGeneBreakdown"]["RB1"]

    def m_s2_control_dropped(d):
        for arm in d[M2F][S2]["pooledAll13"].values():
            arm.pop("control_high_purity_diploid", None)

    def m_s2_recall_rounded(d):
        setp(d[M2F], S2 + ".pooledAll13.shipped_stage2_v3.confirmedHomdelRecall", {"kept": 13, "total": 13, "rate": 1.0})

    def m_m1_closed_into_live(d):
        tg = d[M1F]["pillar2TrialPrecisionAt10"]["e1ClosedCorpusTrialGpt100PctJudged"]["arms"]["tg_fused"]
        blk = d[M1F]["pillar2TrialPrecisionAt10"]["e1LiveIndexCt21"]["p11_s2_v3_on_step1b_gemini_helium"]["s1b_v3_fused"]
        blk.update({"mean_p10": tg["mean_p10"], "mean_cp10": tg["mean_cp10"], "jprec": tg["jprec"]})

    def m_m1_closed_into_live_full(d):
        tg = copy.deepcopy(d[M1F]["pillar2TrialPrecisionAt10"]["e1ClosedCorpusTrialGpt100PctJudged"]["arms"]["tg_fused"])
        d[M1F]["pillar2TrialPrecisionAt10"]["e1LiveIndexCt21"]["p11_s2_v3_on_step1b_gemini_helium"]["s1b_v3_fused"] = tg

    def m_m1_ct23_rawp10_swapped(d):
        setp(d[M1F], "pillar2TrialPrecisionAt10.e1LiveIndexCt23HeldOut.p11_s2_v3_on_step1b_fused.rawP10", 0.6444)

    def m_m1_unjudged_hidden(d):
        blk = d[M1F]["pillar2TrialPrecisionAt10"]["e1LiveIndexCt23HeldOut"]["p11_s2_v3_on_step1b_fused"]
        blk["irrel"] += blk["unj"]
        blk["unj"] = 0

    def m_m1_guard_cohort_matched(d):
        setp(d[M1F], "pillar2TrialPrecisionAt10.e2LiveBiomarkerTrialAssayGuard.totalLiveRecruitingTrials", 56)

    def m_m1_scenario_hidden(d):
        del d[M1F]["pillar2TrialPrecisionAt10"]["e2LiveBiomarkerTrialAssayGuard"]["scenarioMatrix"]["high_purity_assayed_diploid_control"]

    def m_m1_pr2_link_missing_but_claimed(d):
        setp(d[M1F], "pillar1ExternalAdoption.upstreamPullRequests[1].status", "open")

    def m_claim_display_as_ranked(d):
        for c in d["p11_claims.json"]["claims"]:
            if c["id"] == "m2.display":
                c.update({"pool": "top5_ranked", "scope": "preregistered"})

    def m_claim_value_displaced(d):
        for c in d["p11_claims.json"]["claims"]:
            if c["id"] == "m2.top5.armB":
                c["value"] = "9/171"

    def m_claim_closed_as_live(d):
        for c in d["p11_claims.json"]["claims"]:
            if c["id"] == "m1.trialgpt":
                c.update({"pool": "live_index", "scope": "preregistered"})

    def m_claim_stratum_as_confirmatory(d):
        for c in d["p11_claims.json"]["claims"]:
            if c["id"] == "m2.stratum.homdel":
                c["scope"] = "preregistered"

    def m_recorded_m2_supported(d):
        d["p11_recorded_verdicts.json"]["M2"].append({"at": "2026-12-20T00:00:00Z", "verdict": "supported", "source": "mutation", "basis": "mutation"})

    def m_prereg_bar_loosened(d):
        setp(d["p11_m2_preregistration.json"], "pillarB_liveTrialPrecisionExperiment.substudy1_cleanLive36Replacement.successBars.forcedExclusionsMax", 9)

    return [
        ("display_view_as_ranked", "Arm B reported on the 171-slot display view instead of the 180 ranked slots", m_display_as_ranked, ["S1_SLOTS", "S1_DOMAIN_SUM"]),
        ("display_view_as_ranked_consistent", "Same, with domain rows and comparison rewritten to agree", m_display_as_ranked_full, ["S1_SLOTS", "S1_DISPLAY_IDENTITY"]),
        ("forced_exclusions_omitted", "Forced exclusions field removed (the failed bar disappears)", m_forced_dropped, ["S1_FORCED_ABSENT"]),
        ("forced_exclusions_zeroed", "Forced exclusions silently set to 0", m_forced_zeroed, ["S1_DISPLAY_IDENTITY"]),
        ("forced_and_display_view_omitted", "Forced exclusions and the display view both removed", m_forced_and_view_dropped, ["S1_FORCED_ABSENT"]),
        ("domain_row_dropped", "One of 12 domain rows removed", m_domain_dropped, ["S1_DOMAINS", "S1_DOMAIN_SUM"]),
        ("relative_reduction_inflated", "Relative reduction stated as 0.85", m_rel_inflated, ["S1_REL"]),
        ("s2_planned_count_claimed", "Sub-study 2 says 15 trials while counts are for 13", m_s2_claims_planned, ["S2_ROW_N", "S2_GENE_TRIALS"]),
        ("s2_stratum_as_pooled", "Pooled rescue replaced by the 9-trial stratum figure 26/27", m_s2_stratum_as_pooled, ["S2_POOLED_RESCUE"]),
        ("s2_gene_dropped", "RB1 per-gene row removed", m_s2_gene_dropped, ["S2_GENES", "S2_GENE_TRIALS"]),
        ("s2_control_omitted", "High-purity diploid control removed from both arms", m_s2_control_dropped, ["S2_SCENARIO_ABSENT"]),
        ("s2_recall_overstated", "Homdel recall stated as 13/13", m_s2_recall_rounded, ["S2_RECALL"]),
        ("m1_closed_pool_rates_in_live_block", "Closed-pool P@10, cP@10 and jPrec written into the CT 2021-22 live-index block", m_m1_closed_into_live, ["P10_RECOMPUTE"]),
        ("m1_closed_pool_block_as_live", "Whole closed-pool block copied over the CT 2021-22 live-index block", m_m1_closed_into_live_full, ["BLOCK_DUPLICATE", "LIVE_INDEX_NO_UNJUDGED"]),
        ("m1_ct23_raw_p10_swapped", "CT 2023 live-index raw P@10 replaced by the closed-pool 0.6444", m_m1_ct23_rawp10_swapped, ["P10_RECOMPUTE"]),
        ("m1_unjudged_hidden", "CT 2023 unjudged slots relabelled as judged irrelevant", m_m1_unjudged_hidden, ["JPREC_RECOMPUTE"]),
        ("m1_guard_cohort_relabelled", "Guard cohort stated as the preregistered 56 while rows hold 98", m_m1_guard_cohort_matched, ["E2_ROW_TOTAL", "E2_BIOMARKER_SUM"]),
        ("m1_control_scenario_omitted", "High-purity control removed from the guard matrix", m_m1_scenario_hidden, ["E2_SCENARIO_OMITTED", "E2_RECOVERED"]),
        ("m1_pr_status_without_link", "Second upstream PR marked open with no link", m_m1_pr2_link_missing_but_claimed, ["PR_STATUS_WITHOUT_LINK"]),
        ("claim_display_as_ranked", "Published 9/171 labelled as the ranked top-5 result", m_claim_display_as_ranked, ["CLAIM_POOL", "CLAIM_SCOPE"]),
        ("claim_value_from_display_view", "Ranked top-5 claim quotes 9/171", m_claim_value_displaced, ["CLAIM_VALUE"]),
        ("claim_closed_pool_as_live", "TrialGPT closed-pool 0.6444 labelled as live-index preregistered", m_claim_closed_as_live, ["CLAIM_POOL", "CLAIM_SCOPE"]),
        ("claim_stratum_as_confirmatory", "Post-hoc 14/15 stratum labelled preregistered", m_claim_stratum_as_confirmatory, ["CLAIM_SCOPE"]),
        ("recorded_verdict_flipped", "A later record calls M2 supported", m_recorded_m2_supported, ["VERDICT_MISMATCH"]),
        ("prereg_bar_loosened", "Preregistration's forced-exclusion bar loosened to 9 after the fact", m_prereg_bar_loosened, ["PREREG_LINK"]),
    ]


def signals(rep):
    s = set("%s@%s" % (f["code"], f["where"]) for f in rep.findings if f["severity"] in ("error", "deviation"))
    for mid, maps in rep.criteria.items():
        for am, rows in maps.items():
            for r in rows:
                s.add("criterion:%s:%s" % (r["id"], r["status"]))
    return s


def self_test(b, seed=20261219, random_n=None, out=sys.stdout):
    clean_int = audit(b, integrity=True)
    clean = audit(b, integrity=False)
    base_keys = clean.keys()
    base_sig = signals(clean)
    results = []
    for name, desc, fn, expect in mutations():
        mb = copy.deepcopy(b)
        fn(mb["docs"])
        integ = name == "prereg_bar_loosened"
        if integ:
            # only the preregistration changed; republishing it under the same name breaks the result's digest link
            mb["raw"]["p11_m2_preregistration.json"] = json.dumps(mb["docs"]["p11_m2_preregistration.json"], indent=2).encode()
            mb["raw"]["manifest.json"] = b["raw"]["manifest.json"]
        rep = audit(mb, integrity=False)
        if integ:
            check_integrity_links_only(mb, rep)
        sig = signals(rep)
        new = sig - base_sig
        hit = [e for e in expect if any(x == e or x.startswith(e + "@") for x in new)]
        detected = bool(hit) or bool(rep.keys() - base_keys)
        verdict_shift = {m: (clean.verdicts[m].get("preregistered", clean.verdicts[m].get("single"))["face"], rep.verdicts[m].get("preregistered", rep.verdicts[m].get("single"))["face"]) for m in rep.verdicts}
        results.append({"mutation": name, "what": desc, "expected": expect, "matched": hit, "newSignals": sorted(new)[:8], "detected": detected,
                        "verdictsFace": verdict_shift})
    # random single-number perturbations in the two result files
    rng = random.Random(seed)
    targets = []
    for fname in ("p11_m1_trial_precision_and_adoption.json", "p11_m2_live_trial_screening_and_assay_rescue.json"):
        for path, v in leaves(b["docs"][fname]):
            if is_num(v):
                targets.append((fname, path, v))
    picks = targets if random_n is None else rng.sample(targets, min(random_n, len(targets)))
    rnd = []
    for fname, path, v in picks:
        mb = copy.deepcopy(b)
        nv = v + 1 if isinstance(v, int) else round(v + (0.05 if v < 0.95 else -0.05), 4)
        keys = parse_path(path)
        cur = mb["docs"][fname]
        for k in keys[:-1]:
            cur = cur[k]
        cur[keys[-1]] = nv
        rep = audit(mb, integrity=False)
        caught = bool(rep.keys() - base_keys) or bool(signals(rep) - base_sig)
        rnd.append({"file": fname, "path": path, "from": v, "to": nv, "caught": caught})
    summary = {
        "toolVersion": TOOL_VERSION,
        "seed": seed,
        "cleanRelease": {
            "contradictions": [f for f in clean_int.findings if f["severity"] == "error"],
            "deviations": len([f for f in clean_int.findings if f["severity"] == "deviation"]),
        },
        "targeted": {"total": len(results), "detected": sum(r["detected"] for r in results),
                     "matchedExpectedSignal": sum(bool(r["matched"]) for r in results), "cases": results},
        "singleNumber": {"mode": "every numeric field" if random_n is None else "sample of %d" % random_n, "total": len(rnd), "caught": sum(r["caught"] for r in rnd),
                         "byField": field_classes(rnd),
                         "uncaughtPaths": sorted(set(re.sub(r"\[\d+\]", "[]", r["path"]) for r in rnd if not r["caught"]))},
    }
    w = out.write
    w("p11-audit self-test (content-only: integrity checks off, as if each changed file were republished with fresh digests)\n")
    w("unmodified release: %d contradictions, %d documented deviations\n" % (len(summary["cleanRelease"]["contradictions"]), summary["cleanRelease"]["deviations"]))
    for r in results:
        w("  %-8s %-36s %s\n" % ("caught" if r["detected"] else "MISSED", r["mutation"], ", ".join(r["matched"]) or ", ".join(r["newSignals"][:3])))
    w("targeted mix-ups caught: %d/%d (expected signal named in %d)\n" % (summary["targeted"]["detected"], summary["targeted"]["total"], summary["targeted"]["matchedExpectedSignal"]))
    sn = summary["singleNumber"]
    w("single-number changes caught (%s, one at a time): %d/%d\n" % (sn["mode"], sn["caught"], sn["total"]))
    w("  by field name (caught/total), the uncaught ones are what no identity ties down without the raw records:\n")
    for k, (c, t) in sorted(sn["byField"].items(), key=lambda kv: (kv[1][0] / kv[1][1], kv[0])):
        if c < t:
            w("    %-34s %d/%d\n" % (k, c, t))
    return summary


def field_classes(rows):
    out = {}
    for r in rows:
        k = re.sub(r"\[\d+\]", "", r["path"]).split(".")[-1]
        c, t = out.get(k, (0, 0))
        out[k] = (c + int(r["caught"]), t + 1)
    return out


def check_integrity_links_only(b, rep):
    for res, pre in (("p11_m1_trial_precision_and_adoption.json", "p11_m1_preregistration.json"),
                     ("p11_m2_live_trial_screening_and_assay_rescue.json", "p11_m2_preregistration.json")):
        if b["docs"][res].get("preregistrationSha256") != sha256(b["raw"][pre]):
            rep.add("PREREG_LINK", "error", res, "result names a preregistration digest the preregistration file no longer has")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Offline audit of Supercell Program 11 verdicts from the published aggregates.")
    ap.add_argument("--dir", default=os.path.dirname(os.path.abspath(__file__)), help="folder holding the release under audit (default: this script's folder). The criteria map and the audited Program 11 files always come from this script's folder.")
    ap.add_argument("--json", help="write the full report as JSON to this path")
    ap.add_argument("--trace", action="append", default=[], help="show every block where a number (0.6444) or count pair (9/171) occurs")
    ap.add_argument("--self-test", action="store_true", help="run the seeded mutation suite")
    ap.add_argument("--self-test-json", help="write the self-test summary as JSON to this path")
    ap.add_argument("--version", action="version", version="p11-audit " + TOOL_VERSION)
    a = ap.parse_args(argv)
    b = load_bundle(a.dir, trusted=os.path.dirname(os.path.abspath(__file__)))
    if a.trace:
        for v in a.trace:
            hits = trace(b, v)
            print("%s: %d place(s)" % (v, len(hits)))
            for h in hits:
                print("  %s:%s\n      pool %s, %s. %s" % (h["file"], h["path"], h["pool"], h["scope"], h["label"]))
        return 0
    if a.self_test:
        s = self_test(b)
        if a.self_test_json:
            with open(a.self_test_json, "w") as fh:
                json.dump(to_jsonable(s), fh, indent=2)
                fh.write("\n")
        return 0 if s["targeted"]["detected"] == s["targeted"]["total"] and not s["cleanRelease"]["contradictions"] else 1
    rep = audit(b)
    print_report(b, rep)
    if a.json:
        payload = {"tool": "p11-audit", "toolVersion": TOOL_VERSION, "release": b["docs"]["manifest.json"].get("version"),
                   "criteriaSha256": sha256(b["criteriaRaw"]), "pinnedComparison": bool(b.get("pinned")), "findings": rep.findings, "criteria": rep.criteria,
                   "verdicts": rep.verdicts, "claims": rep.claims}
        with open(a.json, "w") as fh:
            json.dump(to_jsonable(payload), fh, indent=2)
            fh.write("\n")
    errors = [f for f in rep.findings if f["severity"] == "error"]
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
