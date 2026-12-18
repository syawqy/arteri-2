<?php

declare(strict_types=1);

/**
 * Real 100,000-Record SQL & PHP Latency Benchmark for Arteri-2 RicContextualDiscoveryService.
 *
 * Mirrors exact schema and B-tree indexes from:
 * - app/Database/Migrations/2026-05-01-000000_CreateArteriTables.php
 * - app/Database/Migrations/2026-05-15-000002_AddAdditionalIndexes.php
 * - app/Services/RicContextualDiscoveryService.php
 *
 * Benchmarks BOTH:
 * 1. Current Arteri-2 OR-predicate query + PHP computeAffinity/usort (exact code in RicContextualDiscoveryService.php)
 * 2. Optimized UNION-indexed candidate pre-filter + 365-day temporal window + PHP scoring
 */

require_once 'D:/codes/php/arteri-migrasi/ci4/app/Services/RicContextualDiscoveryService.php';

use App\Services\RicContextualDiscoveryService;

$resultsDir = __DIR__ . '/results';
if (!is_dir($resultsDir)) {
    mkdir($resultsDir, 0777, true);
}

$dbPath = $resultsDir . '/bench_100k.sqlite';
if (file_exists($dbPath)) {
    unlink($dbPath);
}

$pdo = new PDO('sqlite:' . $dbPath);
$pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
$pdo->exec('PRAGMA journal_mode = WAL;');
$pdo->exec('PRAGMA synchronous = NORMAL;');

// 1. Create exact schema from CreateArteriTables.php + AddSoftDeletes.php + AddAdditionalIndexes.php
$pdo->exec("
CREATE TABLE master_kode (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kode VARCHAR(10) NOT NULL UNIQUE,
    nama VARCHAR(255) NOT NULL,
    retensi INTEGER NOT NULL
);
CREATE INDEX idx_mk_nama ON master_kode(nama);

CREATE TABLE data_arsip (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    noarsip VARCHAR(100) NOT NULL,
    pencipta VARCHAR(255) NOT NULL,
    unit_pengolah VARCHAR(255) NOT NULL,
    tanggal DATE NOT NULL,
    uraian TEXT NOT NULL,
    ket VARCHAR(100) NOT NULL,
    kode VARCHAR(10) NOT NULL,
    jumlah INTEGER NOT NULL,
    nobox VARCHAR(10) NOT NULL,
    lokasi VARCHAR(255) NOT NULL,
    media VARCHAR(255) NOT NULL,
    file TEXT NULL,
    tgl_input DATETIME NULL,
    tgl_update DATETIME NULL,
    username VARCHAR(255) NOT NULL,
    deleted_at DATETIME NULL
);
CREATE INDEX idx_noarsip ON data_arsip(noarsip);
CREATE INDEX idx_pencipta ON data_arsip(pencipta);
CREATE INDEX idx_unit_pengolah ON data_arsip(unit_pengolah);
CREATE INDEX idx_kode ON data_arsip(kode);
CREATE INDEX idx_lokasi ON data_arsip(lokasi);
CREATE INDEX idx_media ON data_arsip(media);
CREATE INDEX idx_username ON data_arsip(username);
CREATE INDEX idx_tanggal ON data_arsip(tanggal);
CREATE INDEX idx_ket ON data_arsip(ket);
");

// 2. Populate 120 master_kode and 100,000 data_arsip rows
$prefixes = [
    'TI', 'KP', 'PW', 'KU', 'HK', 'UM', 'SS', 'PH', 'PR', 'PP',
    'KS', 'LT', 'OT', 'RT', 'PK', 'DL', 'PL', 'KM', 'DG', 'LH',
];
$kodes = [];
$stmtMk = $pdo->prepare('INSERT INTO master_kode (kode, nama, retensi) VALUES (?, ?, ?)');
$pdo->beginTransaction();
foreach ($prefixes as $p) {
    for ($sub = 1; $sub <= 6; $sub++) {
        $k = sprintf('%s.%02d.01', $p, $sub);
        $kodes[] = $k;
        $stmtMk->execute([$k, "Klasifikasi Urusan {$k}", 5]);
    }
}
$pdo->commit();

$agencies = [];
for ($a = 1; $a <= 20; $a++) {
    $agencies[] = "Perangkat Daerah {$a}";
}
$units = [];
for ($u = 1; $u <= 60; $u++) {
    $units[] = "Bidang Operasional {$u}";
}

mt_srand(42);
$baseTs = strtotime('2020-01-01');
$spanDays = 2190; // 6 years

$tInsertStart = microtime(true);
$pdo->beginTransaction();
$stmtIns = $pdo->prepare("
    INSERT INTO data_arsip (noarsip, pencipta, unit_pengolah, tanggal, uraian, ket, kode, jumlah, nobox, lokasi, media, username, deleted_at)
    VALUES (?, ?, ?, ?, ?, 'Asli', ?, 1, 'B01', 'Depo A', 'Digital', 'admin', NULL)
");
$N = 100000;
for ($i = 1; $i <= $N; $i++) {
    $agIdx = ($i - 1) % 20;
    $unIdx = ($agIdx * 3) + (($i >> 2) % 3);
    $kdIdx = ($agIdx * 6) + (($i >> 3) % 6);
    $dt = date('Y-m-d', $baseTs + (mt_rand(0, $spanDays) * 86400));
    $stmtIns->execute([
        sprintf('%s/%s/%06d', $kodes[$kdIdx], substr($dt, 0, 4), $i),
        $agencies[$agIdx],
        $units[$unIdx],
        $dt,
        "Dokumen Administrasi Transaksi Pemerintahan Nomor {$i}",
        $kodes[$kdIdx],
    ]);
}
$pdo->commit();
$insertSec = microtime(true) - $tInsertStart;

// Run ANALYZE so SQLite query planner has exact table statistics
$pdo->exec('ANALYZE;');

$ricService = new RicContextualDiscoveryService();

// Select 100 deterministic seed IDs across the 100k table
$seedIds = [];
for ($q = 0; $q < 100; $q++) {
    $seedIds[] = 500 + ($q * 990);
}

function statsSummary(array $vals): array {
    sort($vals);
    $n = count($vals);
    $mean = array_sum($vals) / $n;
    $pct = function (float $p) use ($vals, $n): float {
        $idx = ($p / 100.0) * ($n - 1);
        $lo = (int)floor($idx);
        $hi = (int)ceil($idx);
        return $vals[$lo] + ($vals[$hi] - $vals[$lo]) * ($idx - $lo);
    };
    return [
        'min' => round($vals[0], 3),
        'median' => round($pct(50), 3),
        'mean' => round($mean, 3),
        'p95' => round($pct(95), 3),
        'p99' => round($pct(99), 3),
        'max' => round($vals[$n - 1], 3),
    ];
}

// --- EXPLAIN QUERY PLAN for Mode 1 (Current OR-predicate in RicContextualDiscoveryService.php) ---
$sampleSeed = $pdo->query("SELECT * FROM data_arsip WHERE id = 500")->fetch(PDO::FETCH_ASSOC);
$samplePrefix = explode('.', $sampleSeed['kode'])[0];

$sqlMode1 = "
    SELECT a.*, k.nama AS nama_kode, k.retensi AS retensi_jra
    FROM data_arsip a
    LEFT JOIN master_kode k ON k.kode = a.kode
    WHERE a.id != :seed_id
      AND a.deleted_at IS NULL
      AND (a.pencipta = :pencipta OR a.unit_pengolah = :unit OR a.kode LIKE :kode_prefix)
";
$stmtEx1 = $pdo->prepare("EXPLAIN QUERY PLAN " . $sqlMode1);
$stmtEx1->execute([
    ':seed_id' => $sampleSeed['id'],
    ':pencipta' => $sampleSeed['pencipta'],
    ':unit' => $sampleSeed['unit_pengolah'],
    ':kode_prefix' => $samplePrefix . '%',
]);
$explainMode1 = $stmtEx1->fetchAll(PDO::FETCH_ASSOC);

// --- Mode 2: Composite-indexed / Temporal-windowed UNION pre-filter (+/- 365 days) ---
$pdo->exec("CREATE INDEX idx_pencipta_tgl ON data_arsip(pencipta, tanggal);");
$pdo->exec("CREATE INDEX idx_unit_tgl ON data_arsip(unit_pengolah, tanggal);");
$pdo->exec("CREATE INDEX idx_kode_tgl ON data_arsip(kode, tanggal);");
$pdo->exec("ANALYZE;");

$sqlMode2 = "
    WITH cand_ids AS (
        SELECT id FROM data_arsip WHERE pencipta = :pencipta AND tanggal BETWEEN :d_min AND :d_max AND deleted_at IS NULL
        UNION
        SELECT id FROM data_arsip WHERE unit_pengolah = :unit AND tanggal BETWEEN :d_min AND :d_max AND deleted_at IS NULL
        UNION
        SELECT id FROM data_arsip WHERE kode = :kode AND tanggal BETWEEN :d_min AND :d_max AND deleted_at IS NULL
    )
    SELECT a.*, k.nama AS nama_kode, k.retensi AS retensi_jra
    FROM cand_ids c
    JOIN data_arsip a ON a.id = c.id
    LEFT JOIN master_kode k ON k.kode = a.kode
    WHERE a.id != :seed_id
";
$dMin = date('Y-m-d', strtotime($sampleSeed['tanggal'] . ' -365 days'));
$dMax = date('Y-m-d', strtotime($sampleSeed['tanggal'] . ' +365 days'));
$stmtEx2 = $pdo->prepare("EXPLAIN QUERY PLAN " . $sqlMode2);
$stmtEx2->execute([
    ':seed_id' => $sampleSeed['id'],
    ':pencipta' => $sampleSeed['pencipta'],
    ':unit' => $sampleSeed['unit_pengolah'],
    ':kode' => $sampleSeed['kode'],
    ':d_min' => $dMin,
    ':d_max' => $dMax,
]);
$explainMode2 = $stmtEx2->fetchAll(PDO::FETCH_ASSOC);

// Benchmark runner
$stmtSeed = $pdo->prepare("SELECT * FROM data_arsip WHERE id = ?");
$stmt1 = $pdo->prepare($sqlMode1);
$stmt2 = $pdo->prepare($sqlMode2);

$mode1SqlMs = []; $mode1PhpMs = []; $mode1TotMs = []; $mode1Cands = [];
$mode2SqlMs = []; $mode2PhpMs = []; $mode2TotMs = []; $mode2Cands = [];

// Warmup 5 queries
for ($w = 0; $w < 5; $w++) {
    $stmtSeed->execute([$seedIds[$w]]);
    $s = $stmtSeed->fetch(PDO::FETCH_ASSOC);
    $stmt1->execute([':seed_id' => $s['id'], ':pencipta' => $s['pencipta'], ':unit' => $s['unit_pengolah'], ':kode_prefix' => explode('.', $s['kode'])[0] . '%']);
    $stmt1->fetchAll(PDO::FETCH_ASSOC);
}

foreach ($seedIds as $sid) {
    $stmtSeed->execute([$sid]);
    $seed = $stmtSeed->fetch(PDO::FETCH_ASSOC);
    $pref = explode('.', $seed['kode'])[0];

    // Mode 1: Exact RicContextualDiscoveryService.php logic
    $t0 = hrtime(true);
    $stmt1->execute([
        ':seed_id' => $seed['id'],
        ':pencipta' => $seed['pencipta'],
        ':unit' => $seed['unit_pengolah'],
        ':kode_prefix' => $pref . '%',
    ]);
    $cands1 = $stmt1->fetchAll(PDO::FETCH_ASSOC);
    $t1 = hrtime(true);

    $scored1 = [];
    foreach ($cands1 as $c) {
        $sc = $ricService->computeAffinity($seed, $c);
        $c['cas_score'] = $sc['cas_score'];
        $scored1[] = $c;
    }
    usort($scored1, fn($a, $b) => $b['cas_score'] <=> $a['cas_score']);
    $top1 = array_slice($scored1, 0, 10);
    $t2 = hrtime(true);

    $mode1SqlMs[] = ($t1 - $t0) / 1e6;
    $mode1PhpMs[] = ($t2 - $t1) / 1e6;
    $mode1TotMs[] = ($t2 - $t0) / 1e6;
    $mode1Cands[] = count($cands1);

    // Mode 2: Composite-indexed UNION + +/-365d temporal window
    $dMin = date('Y-m-d', strtotime($seed['tanggal'] . ' -365 days'));
    $dMax = date('Y-m-d', strtotime($seed['tanggal'] . ' +365 days'));
    $t3 = hrtime(true);
    $stmt2->execute([
        ':seed_id' => $seed['id'],
        ':pencipta' => $seed['pencipta'],
        ':unit' => $seed['unit_pengolah'],
        ':kode' => $seed['kode'],
        ':d_min' => $dMin,
        ':d_max' => $dMax,
    ]);
    $cands2 = $stmt2->fetchAll(PDO::FETCH_ASSOC);
    $t4 = hrtime(true);

    $scored2 = [];
    foreach ($cands2 as $c) {
        $sc = $ricService->computeAffinity($seed, $c);
        $c['cas_score'] = $sc['cas_score'];
        $scored2[] = $c;
    }
    usort($scored2, fn($a, $b) => $b['cas_score'] <=> $a['cas_score']);
    $top2 = array_slice($scored2, 0, 10);
    $t5 = hrtime(true);

    $mode2SqlMs[] = ($t4 - $t3) / 1e6;
    $mode2PhpMs[] = ($t5 - $t4) / 1e6;
    $mode2TotMs[] = ($t5 - $t3) / 1e6;
    $mode2Cands[] = count($cands2);
}

$dbSizeMb = round(filesize($dbPath) / (1024 * 1024), 2);
$sqliteVer = $pdo->query('SELECT sqlite_version()')->fetchColumn();

$report = [
    'environment' => [
        'php_version' => PHP_VERSION,
        'sqlite_version' => $sqliteVer,
        'os' => PHP_OS_FAMILY . ' ' . php_uname('r'),
        'total_rows' => $N,
        'db_file_size_mb' => $dbSizeMb,
        'insert_time_sec' => round($insertSec, 2),
        'timed_queries' => count($seedIds),
        'arteri2_commit' => trim((string)shell_exec('git -C "D:/codes/php/arteri-migrasi/ci4" rev-parse --short HEAD')),
    ],
    'mode1_current_or_predicate' => [
        'description' => 'Exact RicContextualDiscoveryService::findRelatedRecords OR-predicate + PHP computeAffinity + usort',
        'candidates_per_query' => statsSummary($mode1Cands),
        'sql_fetch_ms' => statsSummary($mode1SqlMs),
        'php_score_sort_ms' => statsSummary($mode1PhpMs),
        'total_end_to_end_ms' => statsSummary($mode1TotMs),
        'explain_query_plan' => $explainMode1,
    ],
    'mode2_composite_union_windowed' => [
        'description' => 'Composite B-tree indexed UNION pre-filter (+/- 365 days window) + PHP computeAffinity + usort',
        'candidates_per_query' => statsSummary($mode2Cands),
        'sql_fetch_ms' => statsSummary($mode2SqlMs),
        'php_score_sort_ms' => statsSummary($mode2PhpMs),
        'total_end_to_end_ms' => statsSummary($mode2TotMs),
        'explain_query_plan' => $explainMode2,
    ],
];

file_put_contents($resultsDir . '/sql_scale_benchmark_100k.json', json_encode($report, JSON_PRETTY_PRINT));
echo json_encode($report, JSON_PRETTY_PRINT) . "\n";

// Clean up large temp sqlite file to save disk space
$pdo = null;
@unlink($dbPath);
@unlink($dbPath . '-wal');
@unlink($dbPath . '-shm');
