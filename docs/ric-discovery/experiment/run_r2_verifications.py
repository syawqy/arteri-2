"""
Round 2 Verification Experiments addressing Reviewer B Comments #4, #6, #9, and #12:
1. Date-gap distribution: intra-dossier vs. inter-dossier (same unit & classification prefix).
2. Random tie-breaking sensitivity vs. id ASC across all methods and ablations (10 random perms).
3. Operational candidate pre-filter evaluation on the 1,000-record corpus (Q_test = 80):
   candidate recall and post-ranking P@5, P@10, Recall@10, MRR, nDCG@10 vs. full 999-candidate ranking.
4. Cross-unit failure anatomy: partner-record recovery rate in top-10 + concrete failure example.
5. Multi-run metadata degradation stress test (20 independent random seeds -> mean ± SD and min–max).
6. Concrete query output for Python-vs-PHP parity verification.
"""

import csv
import datetime
import json
import math
import random
from collections import defaultdict
from pathlib import Path

import numpy as np

from run_experiment import (
    BM25Index,
    compute_cas_components,
    eval_ranking,
    load_data,
    rank_cas,
    rank_chronological,
    summarize_metrics,
)

RESULTS_DIR = Path(__file__).parent / "results"
WA, WACT, WT, TAU = 0.25, 0.05, 0.70, 365.0


def date_gap_analysis(records):
    intra_gaps = []
    inter_same_unit_prefix = []

    dos_groups = defaultdict(list)
    for r in records.values():
        if r["dossier_id"] != "BACKGROUND":
            dos_groups[r["dossier_id"]].append(r)

    # Intra-dossier pairwise gaps
    for did, items in dos_groups.items():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                intra_gaps.append(abs((items[i]["date_obj"] - items[j]["date_obj"]).days))

    # Inter-dossier pairs sharing same pencipta, unit_pengolah, and classification prefix
    dos_records = [r for r in records.values() if r["dossier_id"] != "BACKGROUND"]
    by_key = defaultdict(list)
    for r in dos_records:
        pref = r["kode"].split(".")[0]
        by_key[(r["pencipta"], r["unit_pengolah"], pref)].append(r)

    for key, items in by_key.items():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                if items[i]["dossier_id"] != items[j]["dossier_id"]:
                    inter_same_unit_prefix.append(abs((items[i]["date_obj"] - items[j]["date_obj"]).days))

    def dist_stats(arr):
        a = np.array(arr, dtype=float)
        return {
            "n_pairs": int(len(a)),
            "min": float(np.min(a)),
            "p25": float(np.percentile(a, 25)),
            "median": float(np.median(a)),
            "mean": float(np.mean(a)),
            "p75": float(np.percentile(a, 75)),
            "max": float(np.max(a)),
            "pct_within_30d": float(np.mean(a <= 30) * 100),
            "pct_within_90d": float(np.mean(a <= 90) * 100),
            "pct_within_180d": float(np.mean(a <= 180) * 100),
            "pct_within_365d": float(np.mean(a <= 365) * 100),
        }

    return {
        "intra_dossier": dist_stats(intra_gaps),
        "inter_dossier_same_unit_prefix": dist_stats(inter_same_unit_prefix),
    }


def tie_breaking_sensitivity(records, test_queries, qrels):
    """Compare id ASC tie-breaking vs. 10 fixed random permutations independent of dossier_id."""
    all_ids = sorted(records.keys())
    configs = {
        "cas_tuned": (WA, WACT, WT, TAU),
        "ablation_agent_only": (1.0, 0.0, 0.0, TAU),
        "ablation_activity_only": (0.0, 1.0, 0.0, TAU),
        "ablation_temporal_only": (0.0, 0.0, 1.0, TAU),
        "ablation_agent_activity": (WA / (WA + WACT), WACT / (WA + WACT), 0.0, TAU),
        "ablation_agent_temporal": (WA / (WA + WT), 0.0, WT / (WA + WT), TAU),
        "ablation_activity_temporal": (0.0, WACT / (WACT + WT), WT / (WACT + WT), TAU),
    }

    out = {}
    for name, (wa, wact, wt, tau) in configs.items():
        # id ASC baseline
        id_res = []
        for q in test_queries:
            sid = q["seed_record_id"]
            cands = [rid for rid in all_ids if rid != sid]
            ranked = rank_cas(sid, cands, records, wa, wact, wt, tau)
            id_res.append(eval_ranking(ranked, qrels[q["query_id"]]))

        # 10 random tie-break orders
        rand_runs = {m: [] for m in ["P@5", "Recall@10", "MRR", "nDCG@10"]}
        for rseed in range(200, 210):
            rng = random.Random(rseed)
            perm = {rid: rng.random() for rid in all_ids}
            run_metrics = []
            for q in test_queries:
                sid = q["seed_record_id"]
                seed = records[sid]
                cands = [rid for rid in all_ids if rid != sid]
                scored = []
                for cid in cands:
                    a, act, t = compute_cas_components(seed, records[cid], tau=tau)
                    cas = round(wa * a + wact * act + wt * t, 6)
                    scored.append((cid, cas, perm[cid]))
                scored.sort(key=lambda x: (-x[1], x[2]))
                ranked = [x[0] for x in scored]
                run_metrics.append(eval_ranking(ranked, qrels[q["query_id"]]))
            for m in rand_runs:
                rand_runs[m].append(float(np.mean([x[m] for x in run_metrics])))

        out[name] = {
            "id_asc": {m: round(float(np.mean([x[m] for x in id_res])), 4) for m in ["P@5", "Recall@10", "MRR", "nDCG@10"]},
            "random_tie_mean": {m: round(float(np.mean(rand_runs[m])), 4) for m in rand_runs},
            "random_tie_sd": {m: round(float(np.std(rand_runs[m], ddof=1)), 4) for m in rand_runs},
        }
    return out


def operational_prefilter_eval(records, test_queries, qrels):
    """Evaluate actual operational SQL candidate pre-filters on the 1,000-record corpus (Q_test=80)."""
    all_ids = sorted(records.keys())

    def eval_filter(label, pred_fn):
        cand_counts = []
        cand_recalls = []
        post_metrics = []
        for q in test_queries:
            sid = q["seed_record_id"]
            seed = records[sid]
            rel_set = qrels[q["query_id"]]
            filtered = [rid for rid in all_ids if rid != sid and pred_fn(seed, records[rid])]
            cand_counts.append(len(filtered))
            survived = sum(1 for r in filtered if r in rel_set)
            cand_recalls.append(survived / len(rel_set))
            ranked = rank_cas(sid, filtered, records, WA, WACT, WT, TAU)
            post_metrics.append(eval_ranking(ranked, rel_set))

        sm = summarize_metrics(post_metrics)
        return {
            "label": label,
            "mean_candidates": round(float(np.mean(cand_counts)), 1),
            "candidate_recall_mean": round(float(np.mean(cand_recalls)), 4),
            "candidate_recall_min": round(float(np.min(cand_recalls)), 4),
            "P@5": round(sm["P@5"]["mean"], 4),
            "P@10": round(sm["P@10"]["mean"], 4),
            "Recall@10": round(sm["Recall@10"]["mean"], 4),
            "MRR": round(sm["MRR"]["mean"], 4),
            "nDCG@10": round(sm["nDCG@10"]["mean"], 4),
        }

    def pref(k):
        return k.split(".")[0]

    return {
        "full_999": eval_filter("Full ranking (no pre-filter, N=999)", lambda s, c: True),
        "mode1_or_unbounded": eval_filter(
            "Mode 1: OR predicate (pencipta OR unit OR kode prefix, no date window)",
            lambda s, c: (c["pencipta"] == s["pencipta"])
            or (c["unit_pengolah"] == s["unit_pengolah"])
            or (pref(c["kode"]) == pref(s["kode"])),
        ),
        "mode2_union_exact_365d": eval_filter(
            "Mode 2: Composite UNION (pencipta OR unit OR exact kode) + +/-365d window",
            lambda s, c: (abs((c["date_obj"] - s["date_obj"]).days) <= 365)
            and (
                (c["pencipta"] == s["pencipta"])
                or (c["unit_pengolah"] == s["unit_pengolah"])
                or (c["kode"] == s["kode"])
            ),
        ),
        "mode2b_union_prefix_365d": eval_filter(
            "Mode 2b: Composite UNION (pencipta OR unit OR kode prefix) + +/-365d window",
            lambda s, c: (abs((c["date_obj"] - s["date_obj"]).days) <= 365)
            and (
                (c["pencipta"] == s["pencipta"])
                or (c["unit_pengolah"] == s["unit_pengolah"])
                or (pref(c["kode"]) == pref(s["kode"]))
            ),
        ),
    }


def cross_unit_anatomy(records, test_queries, qrels):
    all_ids = sorted(records.keys())
    cross_qs = [q for q in test_queries if q["is_cross_unit_dossier"] == 1]

    total_partner_rel = 0
    partner_in_top10 = 0
    total_same_agency_rel = 0
    same_agency_in_top10 = 0
    failure_examples = []

    for q in cross_qs:
        sid = q["seed_record_id"]
        seed = records[sid]
        rel_set = qrels[q["query_id"]]
        cands = [rid for rid in all_ids if rid != sid]
        ranked = rank_cas(sid, cands, records, WA, WACT, WT, TAU)
        rank_pos = {rid: idx + 1 for idx, rid in enumerate(ranked)}
        top10 = set(ranked[:10])

        for rid in sorted(rel_set):
            rec = records[rid]
            is_diff_agent = (rec["pencipta"] != seed["pencipta"]) and (rec["unit_pengolah"] != seed["unit_pengolah"])
            if is_diff_agent:
                total_partner_rel += 1
                if rid in top10:
                    partner_in_top10 += 1
                else:
                    a, act, t = compute_cas_components(seed, rec, tau=TAU)
                    cas = round(WA * a + WACT * act + WT * t, 4)
                    failure_examples.append({
                        "query_id": q["query_id"],
                        "dossier_id": q["dossier_id"],
                        "domain": q["domain"],
                        "seed": {
                            "id": sid, "noarsip": seed["noarsip"], "uraian": seed["uraian"],
                            "pencipta": seed["pencipta"], "unit": seed["unit_pengolah"],
                            "kode": seed["kode"], "tanggal": seed["tanggal"],
                        },
                        "missed_partner": {
                            "id": rid, "noarsip": rec["noarsip"], "uraian": rec["uraian"],
                            "pencipta": rec["pencipta"], "unit": rec["unit_pengolah"],
                            "kode": rec["kode"], "tanggal": rec["tanggal"],
                            "rank": rank_pos[rid],
                            "cas": cas, "aff_agent": a, "aff_act": act, "aff_temp": round(t, 4),
                            "diff_days": abs((seed["date_obj"] - rec["date_obj"]).days),
                        },
                    })
            else:
                total_same_agency_rel += 1
                if rid in top10:
                    same_agency_in_top10 += 1

    # Pick a clean IT Procurement (TI.02) failure example if available
    ti_ex = [e for e in failure_examples if e["domain"] == "TI.02"]
    chosen_example = ti_ex[0] if ti_ex else (failure_examples[0] if failure_examples else None)

    return {
        "n_cross_unit_test_dossiers": len(cross_qs),
        "partner_records_total": total_partner_rel,
        "partner_records_in_top10": partner_in_top10,
        "partner_recall_at_10": round(partner_in_top10 / max(1, total_partner_rel), 4),
        "same_agency_records_total": total_same_agency_rel,
        "same_agency_records_in_top10": same_agency_in_top10,
        "same_agency_recall_at_10": round(same_agency_in_top10 / max(1, total_same_agency_rel), 4),
        "concrete_failure_example": chosen_example,
    }


def multi_run_stress_test(records, test_queries, qrels, n_runs=20):
    """20 independent random draws per missingness rate (seed metadata also subject to corruption)."""
    all_ids = sorted(records.keys())
    out = {}
    for field in ["kode", "unit_pengolah", "tanggal"]:
        out[field] = {}
        for rate in [0.10, 0.20, 0.30]:
            p5_runs, rec10_runs = [], []
            for run_idx in range(n_runs):
                rng = random.Random(5000 + int(rate * 1000) + run_idx)
                corrupted = {}
                for rid, rec in records.items():
                    c = dict(rec)
                    if rng.random() < rate:
                        if field == "tanggal":
                            c["tanggal"] = ""
                            c["date_obj"] = None
                        else:
                            c[field] = ""
                    corrupted[rid] = c
                ms = []
                for q in test_queries:
                    sid = q["seed_record_id"]
                    cands = [rid for rid in all_ids if rid != sid]
                    ranked = rank_cas(sid, cands, corrupted, WA, WACT, WT, TAU)
                    ms.append(eval_ranking(ranked, qrels[q["query_id"]]))
                p5_runs.append(float(np.mean([m["P@5"] for m in ms])))
                rec10_runs.append(float(np.mean([m["Recall@10"] for m in ms])))
            out[field][f"{int(rate*100)}%"] = {
                "n_runs": n_runs,
                "P@5_mean": round(float(np.mean(p5_runs)), 4),
                "P@5_sd": round(float(np.std(p5_runs, ddof=1)), 4),
                "P@5_min": round(float(np.min(p5_runs)), 4),
                "P@5_max": round(float(np.max(p5_runs)), 4),
                "Recall@10_mean": round(float(np.mean(rec10_runs)), 4),
                "Recall@10_sd": round(float(np.std(rec10_runs, ddof=1)), 4),
                "Recall@10_min": round(float(np.min(rec10_runs)), 4),
                "Recall@10_max": round(float(np.max(rec10_runs)), 4),
            }
    return out


def parity_example_query(records, test_queries, qrels):
    """Export top-5 Python scores for the first TI.02 hold-out query for PHP parity check."""
    q = next(x for x in test_queries if x["domain"] == "TI.02")
    sid = q["seed_record_id"]
    seed = records[sid]
    all_ids = sorted(records.keys())
    cands = [rid for rid in all_ids if rid != sid]
    scored = []
    for cid in cands:
        a, act, t = compute_cas_components(seed, records[cid], tau=TAU)
        cas = round(WA * a + WACT * act + WT * t, 4)  # 4-decimal parity with PHP round($totalCas, 4)
        scored.append((cid, cas, round(a, 4), round(act, 4), round(t, 4)))
    scored.sort(key=lambda x: (-x[1], x[0]))
    top5 = []
    for rank, (cid, cas, a, act, t) in enumerate(scored[:5], start=1):
        rec = records[cid]
        top5.append({
            "rank": rank,
            "id": cid,
            "noarsip": rec["noarsip"],
            "dossier_id": rec["dossier_id"],
            "is_relevant": int(cid in qrels[q["query_id"]]),
            "cas_score": cas,
            "agent_affinity": a,
            "activity_affinity": act,
            "temporal_affinity": t,
        })
    return {
        "query_id": q["query_id"],
        "dossier_id": q["dossier_id"],
        "seed_id": sid,
        "seed_noarsip": seed["noarsip"],
        "seed_uraian": seed["uraian"],
        "python_top5": top5,
    }


def main():
    records, queries, qrels = load_data()
    test_queries = [q for q in queries if q["split"] == "test"]

    res = {
        "date_gap_analysis": date_gap_analysis(records),
        "tie_breaking_sensitivity": tie_breaking_sensitivity(records, test_queries, qrels),
        "operational_prefilter_eval": operational_prefilter_eval(records, test_queries, qrels),
        "cross_unit_anatomy": cross_unit_anatomy(records, test_queries, qrels),
        "multi_run_stress_test_20runs": multi_run_stress_test(records, test_queries, qrels, n_runs=20),
        "parity_example_query": parity_example_query(records, test_queries, qrels),
    }
    out_path = RESULTS_DIR / "r2_verification_results.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
