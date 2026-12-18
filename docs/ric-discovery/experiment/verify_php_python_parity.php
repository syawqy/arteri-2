<?php

declare(strict_types=1);

/**
 * Python-vs-PHP Parity Verification Script (Reviewer B Comment #12).
 *
 * Loads the exact synthetic corpus (data/corpus_records.csv), executes
 * App\Services\RicContextualDiscoveryService::computeAffinity() on the
 * designated TI.02 hold-out test query, and compares Top-5 candidate IDs
 * and scores against Python's r2_verification_results.json.
 */

require_once 'D:/codes/php/arteri-migrasi/ci4/app/Services/RicContextualDiscoveryService.php';

use App\Services\RicContextualDiscoveryService;

$dataDir = __DIR__ . '/data';
$resultsDir = __DIR__ . '/results';

$records = [];
if (($h = fopen($dataDir . '/corpus_records.csv', 'r')) !== false) {
    $hdr = fgetcsv($h);
    while (($row = fgetcsv($h)) !== false) {
        $rec = array_combine($hdr, $row);
        $rec['id'] = (int)$rec['id'];
        $records[$rec['id']] = $rec;
    }
    fclose($h);
}

$pyData = json_decode(file_get_contents($resultsDir . '/r2_verification_results.json'), true);
$parity = $pyData['parity_example_query'];
$seedId = (int)$parity['seed_id'];
$seed = $records[$seedId];

$service = new RicContextualDiscoveryService(null, null, 0.25, 0.05, 0.70, 365.0);

$scored = [];
foreach ($records as $cid => $cand) {
    if ($cid === $seedId) {
        continue;
    }
    $sc = $service->computeAffinity($seed, $cand);
    $scored[] = [
        'id' => $cid,
        'noarsip' => $cand['noarsip'],
        'dossier_id' => $cand['dossier_id'],
        'cas_score' => $sc['cas_score'],
        'agent_affinity' => $sc['agent_affinity'],
        'activity_affinity' => $sc['activity_affinity'],
        'temporal_affinity' => $sc['temporal_affinity'],
    ];
}

usort($scored, static function (array $a, array $b): int {
    $cmp = $b['cas_score'] <=> $a['cas_score'];
    return $cmp !== 0 ? $cmp : ($a['id'] <=> $b['id']);
});

$phpTop5 = array_slice($scored, 0, 5);
$pyTop5 = $parity['python_top5'];

$exactMatch = true;
for ($i = 0; $i < 5; $i++) {
    if (
        $phpTop5[$i]['id'] !== $pyTop5[$i]['id']
        || abs($phpTop5[$i]['cas_score'] - $pyTop5[$i]['cas_score']) > 1e-4
    ) {
        $exactMatch = false;
    }
}

$report = [
    'query_id' => $parity['query_id'],
    'seed_id' => $seedId,
    'seed_noarsip' => $seed['noarsip'],
    'exact_top5_id_and_score_parity' => $exactMatch,
    'php_top5' => $phpTop5,
    'python_top5' => $pyTop5,
];

file_put_contents($resultsDir . '/php_python_parity.json', json_encode($report, JSON_PRETTY_PRINT));
echo json_encode($report, JSON_PRETTY_PRINT) . "\n";
