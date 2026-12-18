"""
Reproducible Evaluation Suite for Arteri-2 RiC-CM-Inspired Contextual Discovery Engine.

Implements:
1. Grid Search & Hyperparameter Sensitivity on Validation Set (Q_val = 20, 5/domain).
2. Hold-out Test Set Evaluation (Q_test = 80, 20/domain) with identical candidate pool (N=999, seed excluded):
   - Baseline 1: Chronological Sorting (ORDER BY tanggal DESC, id ASC)
   - Baseline 2: Lexical BM25 (k1=1.5, b=0.75, Indonesian stopwords, indexed fields documented)
   - Proposed A: CAS Default (Arteri-2 RicContextualDiscoveryService.php: 0.35/0.45/0.20, tau=365)
   - Proposed B: CAS Validation-Tuned (optimal weights & tau selected strictly on Q_val)
3. Component Ablation Study (Agent-only, Activity-only, Temporal-only, pairwise, Full CAS).
4. Domain-disaggregated breakdown + Cross-unit vs Single-unit breakdown.
5. Metadata Degradation Stress Tests (10%, 20%, 30% missing kode / tanggal / unit_pengolah).
6. Full Statistical Analysis: Mean, SD, Median, IQR, 95% Paired Bootstrap CI (B=10,000),
   Paired t-test, Wilcoxon signed-rank test, Cohen's dz, Rank-biserial r.
7. Strict Arithmetic Audit Assertions verifying exact rational multiples for P@5 and P@10.
"""

import csv
import datetime
import json
import math
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy import stats

DATA_DIR = Path(__file__).parent / "data"
RESULTS_DIR = Path(__file__).parent / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

ID_STOPWORDS = {
    "dan", "di", "ke", "dari", "yang", "untuk", "pada", "dengan", "atas", "dalam",
    "oleh", "tentang", "tahun", "nomor", "no", "surat", "dokumen", "berkas",
    "pelaksanaan", "kegiatan", "hasil", "daerah", "pemerintah", "unit", "kerja",
    "ini", "itu", "atau", "sebagai", "terhadap", "serta", "antara",
}


def load_data():
    records = {}
    with open(DATA_DIR / "corpus_records.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            row["id"] = int(row["id"])
            row["is_cross_unit_record"] = int(row["is_cross_unit_record"])
            row["date_obj"] = datetime.date.fromisoformat(row["tanggal"])
            records[row["id"]] = row

    queries = []
    with open(DATA_DIR / "queries_split.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            row["seed_record_id"] = int(row["seed_record_id"])
            row["relevant_count"] = int(row["relevant_count"])
            row["is_cross_unit_dossier"] = int(row["is_cross_unit_dossier"])
            queries.append(row)

    qrels = defaultdict(set)
    with open(DATA_DIR / "qrels.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if int(row["relevance"]) > 0:
                qrels[row["query_id"]].add(int(row["record_id"]))

    return records, queries, qrels


def tokenize_id(text: str):
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [t for t in tokens if len(t) > 1 and t not in ID_STOPWORDS]


class BM25Index:
    """Standard Okapi BM25 over (uraian, noarsip, pencipta, unit_pengolah, kode)."""

    def __init__(self, records_dict, k1=1.5, b=0.75):
        self.k1 = k1
        self.b = b
        self.doc_tokens = {}
        self.doc_tf = {}
        self.doc_len = {}
        self.df = Counter()

        for rid, rec in records_dict.items():
            full_text = f"{rec['uraian']} {rec['noarsip']} {rec['pencipta']} {rec['unit_pengolah']} {rec['kode']}"
            toks = tokenize_id(full_text)
            self.doc_tokens[rid] = toks
            tf = Counter(toks)
            self.doc_tf[rid] = tf
            self.doc_len[rid] = len(toks)
            for term in tf:
                self.df[term] += 1

        self.N = len(records_dict)
        self.avgdl = sum(self.doc_len.values()) / max(1, self.N)

    def score_all(self, seed_id, candidate_ids):
        q_tokens = self.doc_tokens[seed_id]
        scores = []
        for cid in candidate_ids:
            s = 0.0
            tf_c = self.doc_tf[cid]
            dl = self.doc_len[cid]
            denom_norm = self.k1 * (1.0 - self.b + self.b * (dl / self.avgdl))
            for term in q_tokens:
                tf = tf_c.get(term, 0)
                if tf == 0:
                    continue
                df = self.df[term]
                idf = math.log((self.N - df + 0.5) / (df + 0.5) + 1.0)
                s += idf * (tf * (self.k1 + 1.0)) / (tf + denom_norm)
            scores.append((cid, s))
        # Deterministic tie-break by id ASC
        scores.sort(key=lambda x: (-x[1], x[0]))
        return [cid for cid, _ in scores]


def compute_cas_components(seed, cand, tau=365.0):
    """Exact parity with Arteri-2 RicContextualDiscoveryService::computeAffinity."""
    # 1. Agent Affinity
    agent = 0.0
    if seed["pencipta"] and cand["pencipta"] and seed["pencipta"] == cand["pencipta"]:
        agent += 0.6
    if seed["unit_pengolah"] and cand["unit_pengolah"] and seed["unit_pengolah"] == cand["unit_pengolah"]:
        agent += 0.4

    # 2. Activity / Classification Affinity
    act = 0.0
    sk = seed["kode"] or ""
    ck = cand["kode"] or ""
    if sk and ck:
        if sk == ck:
            act = 1.0
        elif sk.split(".")[0] == ck.split(".")[0]:
            act = 0.5

    # 3. Temporal Affinity: exp(-|dt| / tau) as implemented in RicContextualDiscoveryService.php
    if seed["date_obj"] is not None and cand["date_obj"] is not None:
        diff_days = abs((seed["date_obj"] - cand["date_obj"]).days)
        temp = math.exp(-diff_days / tau)
    else:
        temp = 0.5

    return agent, act, temp


def rank_cas(seed_id, candidate_ids, records, w_agent, w_act, w_temp, tau):
    seed = records[seed_id]
    scored = []
    for cid in candidate_ids:
        a, act, t = compute_cas_components(seed, records[cid], tau=tau)
        cas = round(w_agent * a + w_act * act + w_temp * t, 6)
        scored.append((cid, cas))
    scored.sort(key=lambda x: (-x[1], x[0]))
    return [cid for cid, _ in scored]


def rank_chronological(seed_id, candidate_ids, records):
    scored = [(cid, records[cid]["tanggal"]) for cid in candidate_ids]
    scored.sort(key=lambda x: (x[1], -x[0]), reverse=True)
    return [cid for cid, _ in scored]


def eval_ranking(ranked_ids, rel_set):
    top5 = ranked_ids[:5]
    top10 = ranked_ids[:10]
    rel5 = sum(1 for r in top5 if r in rel_set)
    rel10 = sum(1 for r in top10 if r in rel_set)
    p5 = rel5 / 5.0
    p10 = rel10 / 10.0
    recall10 = rel10 / len(rel_set) if rel_set else 0.0

    rr = 0.0
    for idx, rid in enumerate(ranked_ids, start=1):
        if rid in rel_set:
            rr = 1.0 / idx
            break

    # nDCG@10 (binary relevance)
    dcg = sum((1.0 / math.log2(idx + 1)) for idx, rid in enumerate(top10, start=1) if rid in rel_set)
    ideal_k = min(10, len(rel_set))
    idcg = sum((1.0 / math.log2(idx + 1)) for idx in range(1, ideal_k + 1))
    ndcg10 = dcg / idcg if idcg > 0 else 0.0

    return {
        "P@5": p5,
        "P@10": p10,
        "Recall@10": recall10,
        "MRR": rr,
        "nDCG@10": ndcg10,
        "rel_in_5": rel5,
        "rel_in_10": rel10,
    }


def arithmetic_audit(per_query_metrics, label):
    q = len(per_query_metrics)
    p5_mean = np.mean([m["P@5"] for m in per_query_metrics])
    p10_mean = np.mean([m["P@10"] for m in per_query_metrics])
    # Exact multiple check: mean(P@5) * Q * 5 must be integer
    exact_hits5 = p5_mean * q * 5
    exact_hits10 = p10_mean * q * 10
    assert abs(exact_hits5 - round(exact_hits5)) < 1e-9, f"Arithmetic fail P@5 in {label}: {exact_hits5}"
    assert abs(exact_hits10 - round(exact_hits10)) < 1e-9, f"Arithmetic fail P@10 in {label}: {exact_hits10}"
    return {
        "Q": q,
        "hits_at_5": int(round(exact_hits5)),
        "hits_at_10": int(round(exact_hits10)),
        "p5_unit_step": 1.0 / (q * 5),
        "p10_unit_step": 1.0 / (q * 10),
    }


def summarize_metrics(per_query_list):
    out = {}
    for k in ["P@5", "P@10", "Recall@10", "MRR", "nDCG@10"]:
        vals = np.array([m[k] for m in per_query_list], dtype=float)
        q25, q75 = np.percentile(vals, [25, 75])
        out[k] = {
            "mean": float(np.mean(vals)),
            "sd": float(np.std(vals, ddof=1)),
            "median": float(np.median(vals)),
            "iqr": float(q75 - q25),
        }
    return out


def paired_statistics(vals_a, vals_b, n_boot=10000, seed=42):
    """Compare method A vs baseline B (delta = A - B)."""
    a = np.array(vals_a, dtype=float)
    b = np.array(vals_b, dtype=float)
    diff = a - b
    n = len(diff)
    mean_diff = float(np.mean(diff))
    sd_diff = float(np.std(diff, ddof=1))

    # Paired bootstrap 95% CI
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    boot_means = diff[idx].mean(axis=1)
    ci_low, ci_high = np.percentile(boot_means, [2.5, 97.5])

    # Paired t-test
    if sd_diff == 0.0:
        t_stat, t_p = 0.0, 1.0
        cohens_dz = 0.0
    else:
        t_res = stats.ttest_rel(a, b)
        t_stat, t_p = float(t_res.statistic), float(t_res.pvalue)
        cohens_dz = mean_diff / sd_diff

    # Wilcoxon signed-rank test + rank-biserial correlation
    nz = diff[diff != 0]
    if len(nz) == 0:
        w_stat, w_p, r_rb = 0.0, 1.0, 0.0
    else:
        w_res = stats.wilcoxon(a, b, zero_method="wilcox", alternative="two-sided")
        w_stat, w_p = float(w_res.statistic), float(w_res.pvalue)
        # Rank-biserial correlation r = 1 - 2W / (n_nz * (n_nz + 1) / 2) signed by direction
        total_rank_sum = len(nz) * (len(nz) + 1) / 2.0
        ranks = stats.rankdata(np.abs(nz))
        w_pos = float(np.sum(ranks[nz > 0]))
        w_neg = float(np.sum(ranks[nz < 0]))
        r_rb = (w_pos - w_neg) / total_rank_sum

    return {
        "delta_mean": mean_diff,
        "ci95_low": float(ci_low),
        "ci95_high": float(ci_high),
        "t_stat": t_stat,
        "df": n - 1,
        "t_pvalue": t_p,
        "wilcoxon_W": w_stat,
        "wilcoxon_pvalue": w_p,
        "cohens_dz": float(cohens_dz),
        "rank_biserial_r": float(r_rb),
    }


def grid_search_validation(records, val_queries, qrels):
    """Grid search over simplex (step 0.05) and tau in {30, 60, 90, 180, 365} on Validation Set ONLY."""
    all_ids = sorted(records.keys())
    taus = [30.0, 60.0, 90.0, 180.0, 365.0]
    steps = [round(i * 0.05, 2) for i in range(21)]

    # Precompute components per tau for fast exact grid search
    best_cfg = None
    best_score = -1.0
    tau_summary = {}

    for tau in taus:
        precomp = {}
        for q in val_queries:
            sid = q["seed_record_id"]
            cands = [rid for rid in all_ids if rid != sid]
            seed_rec = records[sid]
            precomp[q["query_id"]] = (
                cands,
                [compute_cas_components(seed_rec, records[cid], tau=tau) for cid in cands],
                qrels[q["query_id"]],
            )

        best_for_tau = None
        for wa in steps:
            for wact in steps:
                wt = round(1.0 - wa - wact, 2)
                if wt < -1e-9 or wt > 1.0 + 1e-9:
                    continue
                wt = max(0.0, wt)
                if abs(wa + wact + wt - 1.0) > 1e-6:
                    continue

                p5s, rec10s, mrrs, ndcg10s = [], [], [], []
                for q in val_queries:
                    cands, comps, rel_set = precomp[q["query_id"]]
                    scored = [
                        (cands[i], round(wa * comps[i][0] + wact * comps[i][1] + wt * comps[i][2], 6))
                        for i in range(len(cands))
                    ]
                    scored.sort(key=lambda x: (-x[1], x[0]))
                    ranked = [cid for cid, _ in scored]
                    m = eval_ranking(ranked, rel_set)
                    p5s.append(m["P@5"])
                    rec10s.append(m["Recall@10"])
                    mrrs.append(m["MRR"])
                    ndcg10s.append(m["nDCG@10"])

                mean_ndcg = float(np.mean(ndcg10s))
                mean_p5 = float(np.mean(p5s))
                mean_rec = float(np.mean(rec10s))
                mean_mrr = float(np.mean(mrrs))
                # Objective: nDCG@10 (captures both top-rank precision and full dossier recall)
                obj = mean_ndcg + 1e-4 * mean_p5 + 1e-5 * mean_rec

                cfg = {
                    "w_agent": wa,
                    "w_act": wact,
                    "w_temp": wt,
                    "tau_days": tau,
                    "equiv_half_life_days": round(tau * math.log(2), 1),
                    "val_P@5": mean_p5,
                    "val_Recall@10": mean_rec,
                    "val_MRR": mean_mrr,
                    "val_nDCG@10": mean_ndcg,
                }
                if best_for_tau is None or obj > best_for_tau["_obj"]:
                    best_for_tau = {**cfg, "_obj": obj}
                if obj > best_score:
                    best_score = obj
                    best_cfg = cfg

        best_for_tau.pop("_obj", None)
        tau_summary[str(int(tau))] = best_for_tau

    return best_cfg, tau_summary


def run_stress_test(records, test_queries, qrels, w_agent, w_act, w_temp, tau):
    """Evaluate degradation when 10%, 20%, 30% of records lose kode, tanggal, or unit_pengolah."""
    all_ids = sorted(records.keys())
    stress_results = {}

    for field in ["kode", "tanggal", "unit_pengolah"]:
        stress_results[field] = {}
        for rate in [0.10, 0.20, 0.30]:
            rng = random.Random(1000 + int(rate * 100))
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

            metrics_list = []
            for q in test_queries:
                sid = q["seed_record_id"]
                cands = [rid for rid in all_ids if rid != sid]
                ranked = rank_cas(sid, cands, corrupted, w_agent, w_act, w_temp, tau)
                metrics_list.append(eval_ranking(ranked, qrels[q["query_id"]]))
            stress_results[field][f"{int(rate*100)}%"] = {
                k: v["mean"] for k, v in summarize_metrics(metrics_list).items()
            }

    return stress_results


def main():
    records, queries, qrels = load_data()
    val_queries = [q for q in queries if q["split"] == "val"]
    test_queries = [q for q in queries if q["split"] == "test"]
    all_ids = sorted(records.keys())

    print(f"Loaded {len(records)} records | {len(val_queries)} val queries | {len(test_queries)} test queries")

    # 1. Validation Grid Search
    print("Running Validation Grid Search (231 weight combos x 5 tau values = 1,155 configs)...")
    best_cfg, tau_sensitivity = grid_search_validation(records, val_queries, qrels)
    print("Best Validation Config:", json.dumps(best_cfg, indent=2))

    # 2. Build BM25 Index
    bm25 = BM25Index(records, k1=1.5, b=0.75)

    # 3. Evaluate all methods on Hold-Out Test Set (Q_test = 80)
    wa_t, wact_t, wt_t, tau_t = (
        best_cfg["w_agent"],
        best_cfg["w_act"],
        best_cfg["w_temp"],
        best_cfg["tau_days"],
    )

    methods = {
        "chronological": lambda sid, cands: rank_chronological(sid, cands, records),
        "bm25": lambda sid, cands: bm25.score_all(sid, cands),
        "cas_default": lambda sid, cands: rank_cas(sid, cands, records, 0.35, 0.45, 0.20, 365.0),
        "cas_tuned": lambda sid, cands: rank_cas(sid, cands, records, wa_t, wact_t, wt_t, tau_t),
        # Ablations (using tuned tau)
        "ablation_agent_only": lambda sid, cands: rank_cas(sid, cands, records, 1.0, 0.0, 0.0, tau_t),
        "ablation_activity_only": lambda sid, cands: rank_cas(sid, cands, records, 0.0, 1.0, 0.0, tau_t),
        "ablation_temporal_only": lambda sid, cands: rank_cas(sid, cands, records, 0.0, 0.0, 1.0, tau_t),
        "ablation_agent_activity": lambda sid, cands: rank_cas(
            sid, cands, records, wa_t / (wa_t + wact_t), wact_t / (wa_t + wact_t), 0.0, tau_t
        ),
        "ablation_agent_temporal": lambda sid, cands: rank_cas(
            sid, cands, records, wa_t / (wa_t + wt_t), 0.0, wt_t / (wa_t + wt_t), tau_t
        ),
        "ablation_activity_temporal": lambda sid, cands: rank_cas(
            sid, cands, records, 0.0, wact_t / (wact_t + wt_t), wt_t / (wact_t + wt_t), tau_t
        ),
    }

    per_query_all = {m: [] for m in methods}
    per_query_rows = []

    for q in test_queries:
        qid = q["query_id"]
        sid = q["seed_record_id"]
        rel_set = qrels[qid]
        cands = [rid for rid in all_ids if rid != sid]
        assert len(cands) == len(records) - 1 and sid not in cands

        row = {
            "query_id": qid,
            "dossier_id": q["dossier_id"],
            "domain": q["domain"],
            "seed_record_id": sid,
            "relevant_count": len(rel_set),
            "is_cross_unit": q["is_cross_unit_dossier"],
        }

        for mname, fn in methods.items():
            ranked = fn(sid, cands)
            res = eval_ranking(ranked, rel_set)
            per_query_all[mname].append({**res, "domain": q["domain"], "is_cross_unit": q["is_cross_unit_dossier"]})
            if mname in ("chronological", "bm25", "cas_default", "cas_tuned"):
                for k in ["P@5", "P@10", "Recall@10", "MRR", "nDCG@10"]:
                    row[f"{mname}_{k}"] = round(res[k], 6)

        per_query_rows.append(row)

    # Save per-query CSV
    with open(RESULTS_DIR / "per_query_test_results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(per_query_rows[0].keys()))
        writer.writeheader()
        writer.writerows(per_query_rows)

    # Summarize & Audit Arithmetic
    summaries = {}
    audits = {}
    for mname, mlist in per_query_all.items():
        summaries[mname] = summarize_metrics(mlist)
        audits[mname] = arithmetic_audit(mlist, mname)

    # Domain breakdown for cas_tuned, cas_default, bm25, chronological
    domain_breakdown = {}
    for dom in ["TI.02", "KP.01", "PW.03", "KU.01"]:
        domain_breakdown[dom] = {}
        for mname in ["chronological", "bm25", "cas_default", "cas_tuned"]:
            sub = [x for x in per_query_all[mname] if x["domain"] == dom]
            domain_breakdown[dom][mname] = {
                "summary": summarize_metrics(sub),
                "audit": arithmetic_audit(sub, f"{mname}_{dom}"),
            }

    # Single-unit vs Cross-unit breakdown
    cross_unit_breakdown = {}
    for flag, label in [(0, "single_unit"), (1, "cross_unit")]:
        cross_unit_breakdown[label] = {}
        for mname in ["chronological", "bm25", "cas_default", "cas_tuned"]:
            sub = [x for x in per_query_all[mname] if x["is_cross_unit"] == flag]
            cross_unit_breakdown[label][mname] = {
                "N": len(sub),
                "summary": summarize_metrics(sub),
            }

    # Paired Statistical Tests (cas_tuned vs chronological, cas_tuned vs bm25, cas_default vs bm25)
    stat_tests = {}
    comparisons = [
        ("cas_tuned_vs_chronological", "cas_tuned", "chronological"),
        ("cas_tuned_vs_bm25", "cas_tuned", "bm25"),
        ("cas_tuned_vs_cas_default", "cas_tuned", "cas_default"),
        ("cas_default_vs_chronological", "cas_default", "chronological"),
        ("cas_default_vs_bm25", "cas_default", "bm25"),
    ]
    for label, ma, mb in comparisons:
        stat_tests[label] = {}
        for metric in ["P@5", "P@10", "Recall@10", "MRR", "nDCG@10"]:
            va = [x[metric] for x in per_query_all[ma]]
            vb = [x[metric] for x in per_query_all[mb]]
            stat_tests[label][metric] = paired_statistics(va, vb)

    # Stress Tests on Hold-Out Test Set
    print("Running metadata degradation stress tests...")
    stress_tests = run_stress_test(records, test_queries, qrels, wa_t, wact_t, wt_t, tau_t)

    full_report = {
        "split_info": {
            "total_records": len(records),
            "val_queries": len(val_queries),
            "test_queries": len(test_queries),
            "avg_relevant_excl_seed_test": float(np.mean([q["relevant_count"] for q in test_queries])),
            "theoretical_max_P10_test": float(np.mean([q["relevant_count"] for q in test_queries]) / 10.0),
        },
        "validation_grid_search": {
            "best_config": best_cfg,
            "tau_sensitivity": tau_sensitivity,
        },
        "holdout_test_summary": summaries,
        "arithmetic_audit": audits,
        "domain_breakdown": domain_breakdown,
        "cross_unit_breakdown": cross_unit_breakdown,
        "paired_statistics": stat_tests,
        "stress_tests_cas_tuned": stress_tests,
    }

    with open(RESULTS_DIR / "experiment_full_results.json", "w", encoding="utf-8") as f:
        json.dump(full_report, f, indent=2)

    # Print concise readable summary table
    print("\n=== HOLD-OUT TEST SET RESULTS (Q = 80, N_cand = 999) ===")
    print(f"{'Method':<28} | {'P@5':>7} | {'P@10':>7} | {'Rec@10':>7} | {'MRR':>7} | {'nDCG@10':>7}")
    print("-" * 78)
    for mname in methods:
        s = summaries[mname]
        print(
            f"{mname:<28} | {s['P@5']['mean']:>7.4f} | {s['P@10']['mean']:>7.4f} | "
            f"{s['Recall@10']['mean']:>7.4f} | {s['MRR']['mean']:>7.4f} | {s['nDCG@10']['mean']:>7.4f}"
        )

    print("\n=== PAIRED STATS: cas_tuned vs bm25 ===")
    for metric, st in stat_tests["cas_tuned_vs_bm25"].items():
        print(
            f"{metric:<10}: delta={st['delta_mean']:+.4f} "
            f"95%CI=[{st['ci95_low']:+.4f}, {st['ci95_high']:+.4f}] "
            f"t={st['t_stat']:.2f} (p={st['t_pvalue']:.2e}) "
            f"W={st['wilcoxon_W']:.1f} (p={st['wilcoxon_pvalue']:.2e}) "
            f"dz={st['cohens_dz']:.2f} r={st['rank_biserial_r']:.2f}"
        )

    print("\n=== CROSS-UNIT vs SINGLE-UNIT (cas_tuned vs bm25) ===")
    for grp in ["single_unit", "cross_unit"]:
        ct = cross_unit_breakdown[grp]["cas_tuned"]
        bm = cross_unit_breakdown[grp]["bm25"]
        print(
            f"{grp:<12} (N={ct['N']}): "
            f"CAS_tuned P@5={ct['summary']['P@5']['mean']:.4f}, Rec@10={ct['summary']['Recall@10']['mean']:.4f}, MRR={ct['summary']['MRR']['mean']:.4f} | "
            f"BM25 P@5={bm['summary']['P@5']['mean']:.4f}, Rec@10={bm['summary']['Recall@10']['mean']:.4f}, MRR={bm['summary']['MRR']['mean']:.4f}"
        )

    print("\n=== STRESS TEST (cas_tuned P@5 / Recall@10) ===")
    for field, rates in stress_tests.items():
        line = f"{field:<15}: " + " | ".join(
            f"{r}: P@5={v['P@5']:.4f}, Rec@10={v['Recall@10']:.4f}" for r, v in rates.items()
        )
        print(line)

    print(f"\nAll results saved to {RESULTS_DIR}")


if __name__ == "__main__":
    main()
