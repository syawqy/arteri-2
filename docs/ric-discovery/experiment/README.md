# Supplementary Materials & Reproducibility Package — Manuscript #27

**Title:** Finding Related Records in Arteri-2 Across Single-Unit and Cross-Unit Dossiers  
**Author:** Syauqi Fuadi  
**Operational Artifact:** Arteri-2 (`https://github.com/syawqy/arteri-2/`, baseline commit `60b8b6c` with refactored `app/Services/RicContextualDiscoveryService.php` verified by PHPUnit 3/3 tests, 18 assertions).

---

## 1. Repository Contents

- `generate_dataset.py` — Deterministic generator (`SEED = 42`) producing the 1,000-record synthetic municipal collection (`data/corpus_records.csv`, `data/dossiers_metadata.csv`, `data/queries_split.csv`, `data/qrels.csv`).
- `run_experiment.py` — Validation grid search (1,155 configurations on `Q_val = 20`), hold-out test evaluation (`Q_test = 80`), seven-configuration ablation, paired bootstrap 95% CIs (10,000 resamples), paired $t$-tests, Wilcoxon signed-rank tests, and per-query outputs (`results/per_query_test_results.csv`, `results/experiment_full_results.json`).
- `run_r2_verifications.py` — Pairwise date-gap analysis, 10-permutation random tie-breaking check, operational pre-filter recall on `Q_test = 80`, cross-unit partner-record anatomy, 20-run multi-seed metadata stress test, and `Q002` Python reference output (`results/r2_verification_results.json`).
- `verify_php_python_parity.php` — Executes `App\Services\RicContextualDiscoveryService::computeAffinity()` directly in PHP 8.4 against `data/corpus_records.csv` for query `Q002` and verifies exact Top-5 ID and 4-decimal score parity with Python (`results/php_python_parity.json`).
- `benchmark_sql_scale.php` — 100,000-row SQLite 3.46.0 / PHP 8.4.9 execution-plan (`EXPLAIN QUERY PLAN`) and latency benchmark (`results/sql_scale_benchmark_100k.json`).
- `validate_rico_jsonld.py` — Vocabulary audit of JSON-LD predicates against official ICA RiC-O v1.0 (`results/rico_jsonld_audit.json`).

---

## 2. Exact Reproduction Commands

```bash
# 1. Generate deterministic synthetic corpus (1,000 records; 100 dossiers)
python generate_dataset.py

# 2. Run validation grid search, hold-out evaluation, ablation, and statistics
python run_experiment.py

# 3. Run date-gap, tie-breaking, pre-filter recall, cross-unit, and 20-run stress tests
python run_r2_verifications.py

# 4. Verify 100% Python vs. PHP parity on query Q002
php verify_php_python_parity.php

# 5. Run 100,000-row SQL execution plan and latency benchmark
php benchmark_sql_scale.php

# 6. Run RiC-O v1.0 JSON-LD vocabulary audit
python validate_rico_jsonld.py
```

---

## 3. Detailed Mathematical Definitions of CAS Sub-Affinities

For a seed record $R_{\text{seed}}$ and candidate record $R_{\text{cand}}$, the Contextual Affinity Score (CAS) is:

$$\text{CAS}(R_{\text{seed}}, R_{\text{cand}}) = w_{\text{agent}} \cdot \text{Aff}_{\text{agent}} + w_{\text{act}} \cdot \text{Aff}_{\text{act}} + w_{\text{temp}} \cdot \text{Aff}_{\text{temp}}$$

subject to $w_{\text{agent}} + w_{\text{act}} + w_{\text{temp}} = 1.0$ and $w_i \ge 0$:

1. **Agency Co-Provenance Affinity ($\text{Aff}_{\text{agent}}$):**
   $$\text{Aff}_{\text{agent}} = 0.60 \cdot \mathbb{I}(\text{pencipta}_{\text{seed}} = \text{pencipta}_{\text{cand}}) + 0.40 \cdot \mathbb{I}(\text{unit}_{\text{seed}} = \text{unit}_{\text{cand}})$$
   Empty strings are never matched (`!empty(...)` guard, returning `0.0`).

2. **Functional Activity Classification Affinity ($\text{Aff}_{\text{act}}$):**
   - `1.0` if `kode_seed == kode_cand` (exact sub-code match)
   - `0.5` if `prefix(kode_seed) == prefix(kode_cand)` (same functional series before the first `.`)
   - `0.0` otherwise (or if either `kode` is empty)

3. **Temporal Proximity Decay ($\text{Aff}_{\text{temp}}$):**
   $$\text{Aff}_{\text{temp}} = \exp\!\left(-\frac{|\Delta t|}{\tau}\right)$$
   where $|\Delta t|$ is the absolute difference in calendar days between creation dates and $\tau$ is the decay time constant in days (equivalent half-life $t_{1/2} = \tau \ln 2$). If either date is missing, $\text{Aff}_{\text{temp}}$ defaults to `0.5` ($\approx 253$ days at $\tau = 365$).

---

## 4. Validation Grid Search Sensitivity (`Q_val = 20`, 1,155 Configurations)

| Decay Constant $\tau$ (Days) | Equiv. $t_{1/2}$ (Days) | Best $(w_{\text{agent}}, w_{\text{act}}, w_{\text{temp}})$ | Val P@5 | Val Recall@10 | Val MRR | Val nDCG@10 |
|---:|---:|---|---:|---:|---:|---:|
| 30 | 20.8 | `(0.65, 0.00, 0.35)` | 0.6500 | 0.8398 | 0.7917 | 0.7656 |
| 60 | 41.6 | `(0.60, 0.05, 0.35)` | 0.6100 | 0.8398 | 0.8417 | 0.7697 |
| 90 | 62.4 | `(0.50, 0.05, 0.45)` | 0.6000 | 0.8398 | 0.8667 | 0.7732 |
| 180 | 124.8 | `(0.35, 0.05, 0.60)` | 0.6000 | 0.8510 | 0.8583 | 0.7743 |
| **365 (Selected)** | **253.0** | **`(0.25, 0.05, 0.70)`** | **0.5800** | **0.8493** | **0.8833** | **0.7760** |

---

## 5. Competency Query Verification (CQ1–CQ3) & Full Audited JSON-LD Output

| Competency Query | Sample Input | Expected Output | Actual JSON-LD Output (Arteri-2) | Interpretation Boundary |
|---|---|---|---|---|
| **CQ1:** Provenance & activity lookup | Seed `id=13` (`TI.02.02/2024/0013`) | Creating agency, managing unit, classification label | `rico:hasCreator` (`Dinas Kominfo`), `rico:hasOrHadManager` (`Bidang Aplikasi Informatika`), `rico:resultsOrResultedFrom` (`TI.02.02`) | Returns recurring activity type (classification code), not a unique transaction ID; reflects last stored custodial state only. |
| **CQ2:** Ranked dossier candidates | Seed `id=13`, limit `K=5`, calibrated weights | Top-5 candidates with scores, source URI, weight profile | 5 `arteri:InferredContextualLink` nodes (`id=958, 14, 886, 10, 15`) with `CAS` `0.9700`–`0.9180` | Includes high-scoring false positives (`id=958`, `BG-0278`); requires archivist verification. |
| **CQ3:** Separate documented vs. heuristic links | Consumer parsing `@graph[0]` | Programmatic inclusion/exclusion of suggestions | Filtering `https://www.ica.org/standards/RiC/ontology#` yields documented DB fields only; `arteri:hasInferredContextualRelation` isolates CAS suggestions | Guarantees syntactic isolation of source entries vs. computed links, not source data accuracy. |

```json
{
  "@context": {
    "rico": "https://www.ica.org/standards/RiC/ontology#",
    "arteri": "https://arteri.local/ns/discovery#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "xsd": "http://www.w3.org/2001/XMLSchema#"
  },
  "@graph": [
    {
      "@id": "https://arteri.local/api/v1/arsip/13",
      "@type": "rico:Record",
      "rico:identifier": "TI.02.02/2024/0013",
      "rico:title": "Surat Perjanjian Kontrak Pelaksanaan Pengadaan Jaringan Fiber Optik Kecamatan",
      "rico:hasCreationDate": {
        "@type": "rico:SingleDate",
        "rico:normalizedDateValue": { "@value": "2024-07-01", "@type": "xsd:date" }
      },
      "rico:hasCreator": {
        "@id": "https://arteri.local/agent/pencipta/Dinas%20Komunikasi%20dan%20Informatika",
        "@type": "rico:CorporateBody",
        "rdfs:label": "Dinas Komunikasi dan Informatika"
      },
      "rico:hasOrHadManager": {
        "@id": "https://arteri.local/agent/pengolah/Bidang%20Aplikasi%20Informatika",
        "@type": "rico:CorporateBody",
        "rdfs:label": "Bidang Aplikasi Informatika"
      },
      "rico:resultsOrResultedFrom": {
        "@id": "https://arteri.local/activity/kode/TI.02.02",
        "@type": "rico:Activity",
        "rico:identifier": "TI.02.02",
        "rdfs:label": "Pengadaan dan Lelang Infrastruktur TI"
      },
      "rico:hasOrHadLocation": {
        "@type": "rico:Place",
        "rdfs:label": "Depo Arsip Kominfo Rak A1"
      },
      "arteri:hasInferredContextualRelation": [
        {
          "@type": "arteri:InferredContextualLink",
          "arteri:sourceRecord": "https://arteri.local/api/v1/arsip/13",
          "arteri:targetRecord": {
            "@id": "https://arteri.local/api/v1/arsip/14",
            "@type": "rico:Record",
            "rico:identifier": "TI.02.03/2024/0014"
          },
          "arteri:contextualAffinityScore": { "@value": 0.9505, "@type": "xsd:decimal" },
          "arteri:weightProfile": "cas-v1(agent=0.25,act=0.05,temp=0.70,tau=365)",
          "arteri:linkProvenance": "heuristic-cas-v1"
        }
      ]
    }
  ]
}
```

---

## 6. Operational SQL Pre-Filter Benchmark (`N = 100,000` Rows) & Labeled Corpus Recall (`Q_test = 80`)

Hardware: AMD Ryzen 7 PRO 5850U, 32 GB RAM (30.8 GB usable), Windows 10, PHP 8.4.9, SQLite 3.46.0 (44.69 MB WAL database, `ANALYZE` executed; 100 timed queries after 5 warmups). Composite B-tree indexes: `idx_pencipta_tgl(pencipta, tanggal)`, `idx_unit_tgl(unit_pengolah, tanggal)`, `idx_kode_tgl(kode, tanggal)`.

| Execution / Pre-Filter Mode | 100k `EXPLAIN` & Latency: Median / p95 / p99 (ms) | 100k Mean Cands | 1k Mean Cands | 1k Candidate Recall (Mean / Min) | 1k Post-Rank P@5 / Rec@10 / nDCG@10 |
|---|---|---:|---:|---:|---|
| Full Ranking (No Pre-Filter) | Unbounded full scan | 99,999.0 | 999.0 | `1.0000 / 1.0000` | `0.5250 / 0.7142 / 0.6566` |
| Mode 1: `OR` predicate (prefix, unbounded) | `SCAN a` · 133.32 / 161.03 / 173.09 | 4,999.0 | 224.3 | `1.0000 / 1.0000` | `0.5250 / 0.7206 / 0.6601` |
| Mode 2: Composite `UNION` (exact `kode`) + ±365d | 3× `SEARCH idx_*` · 49.38 / 59.31 / 63.79 | 1,545.6 | 107.8 | `0.8345 / 0.1667` | `0.5250 / 0.7055 / 0.6520` |
| Mode 2b: Composite `UNION` (`kode` prefix) + ±365d | 3× `SEARCH idx_*` + `UNION` | — | 126.9 | `1.0000 / 1.0000` | `0.5250 / 0.7206 / 0.6601` |

---

## 7. Python vs. PHP Parity Verification (`Q002`, Seed `id = 13`)

Executing `php verify_php_python_parity.php` against `results/r2_verification_results.json` confirms `exact_top5_id_and_score_parity: true`:

| Rank | Record ID | Record Number | Dossier ID | Relevant? | Python CAS | PHP CAS |
|---:|---:|---|---|---:|---:|---:|
| 1 | 958 | `TI.02.02/2024/BG-0278` | `BACKGROUND` | No | 0.9700 | 0.9700 |
| 2 | 14 | `TI.02.03/2024/0014` | `DOS-TI02-02` | Yes | 0.9505 | 0.9505 |
| 3 | 886 | `TI.02.02/2024/BG-0206` | `BACKGROUND` | No | 0.9343 | 0.9343 |
| 4 | 10 | `TI.02.01/2024/0010` | `DOS-TI02-02` | Yes | 0.9233 | 0.9233 |
| 5 | 15 | `TI.02.03/2024/0015` | `DOS-TI02-02` | Yes | 0.9180 | 0.9180 |
