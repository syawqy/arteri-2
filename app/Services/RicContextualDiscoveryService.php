<?php

declare(strict_types=1);

namespace App\Services;

use App\Models\ArsipModel;
use CodeIgniter\Database\BaseConnection;
use Config\Database;

/**
 * Contextual discovery service inspired by ICA Records in Contexts (RiC-CM v1.0 / RiC-O v1.0).
 *
 * Maps selected operational columns in Arteri-2 (data_arsip, master_kode) to RiC-O v1.0
 * classes/properties and strictly separates documented metadata relations (`rico:`) from
 * heuristic similarity links inferred via the Contextual Affinity Score (`arteri:`).
 */
class RicContextualDiscoveryService
{
    protected ?BaseConnection $db = null;
    protected ?ArsipModel $arsipModel = null;

    // Validation-calibrated default weights for Contextual Affinity Score (CAS)
    protected float $weightAgent = 0.25;
    protected float $weightActivity = 0.05;
    protected float $weightTemporal = 0.70;
    protected float $temporalDecayDays = 365.0; // Exponential decay time constant tau (days; t_1/2 ~= 253 days)

    public function __construct(
        ?BaseConnection $db = null,
        ?ArsipModel $arsipModel = null,
        float $weightAgent = 0.25,
        float $weightActivity = 0.05,
        float $weightTemporal = 0.70,
        float $temporalDecayDays = 365.0
    ) {
        $this->db = $db;
        $this->arsipModel = $arsipModel;
        $this->weightAgent = $weightAgent;
        $this->weightActivity = $weightActivity;
        $this->weightTemporal = $weightTemporal;
        $this->temporalDecayDays = $temporalDecayDays;
    }

    protected function getDb(): BaseConnection
    {
        if ($this->db === null) {
            $this->db = Database::connect();
        }
        return $this->db;
    }

    protected function getArsipModel(): ArsipModel
    {
        if ($this->arsipModel === null) {
            $this->arsipModel = new ArsipModel();
        }
        return $this->arsipModel;
    }

    /**
     * Compute deterministic Contextual Affinity Score (CAS) between seed and candidate records.
     */
    public function computeAffinity(array $seed, array $candidate): array
    {
        $seedDate = !empty($seed['tanggal']) ? strtotime((string)$seed['tanggal']) : 0;
        $candDate = !empty($candidate['tanggal']) ? strtotime((string)$candidate['tanggal']) : 0;
        $diffDays = ($seedDate > 0 && $candDate > 0) ? abs($seedDate - $candDate) / (60 * 60 * 24) : 0;

        // 1. Agent Affinity (Creating Body & Operational Unit)
        $agentScore = 0.0;
        if (!empty($seed['pencipta']) && !empty($candidate['pencipta']) && $candidate['pencipta'] === $seed['pencipta']) {
            $agentScore += 0.6;
        }
        if (!empty($seed['unit_pengolah']) && !empty($candidate['unit_pengolah']) && $candidate['unit_pengolah'] === $seed['unit_pengolah']) {
            $agentScore += 0.4;
        }

        // 2. Activity / Functional Classification Affinity
        $activityScore = 0.0;
        $seedKode = (string)($seed['kode'] ?? '');
        $candKode = (string)($candidate['kode'] ?? '');

        if ($seedKode !== '' && $candKode !== '') {
            if ($seedKode === $candKode) {
                $activityScore = 1.0;
            } else {
                $seedPrefix = explode('.', $seedKode)[0];
                $candPrefix = explode('.', $candKode)[0];
                if ($seedPrefix !== '' && $seedPrefix === $candPrefix) {
                    $activityScore = 0.5;
                }
            }
        }

        // 3. Temporal Proximity Decay: exp(-|dt| / tau)
        $temporalScore = ($seedDate > 0 && $candDate > 0)
            ? exp(-1.0 * ($diffDays / $this->temporalDecayDays))
            : 0.5;

        // Weighted Contextual Affinity Score (CAS)
        $totalCas = ($this->weightAgent * $agentScore)
            + ($this->weightActivity * $activityScore)
            + ($this->weightTemporal * $temporalScore);

        return [
            'cas_score' => round($totalCas, 4),
            'agent_affinity' => round($agentScore, 4),
            'activity_affinity' => round($activityScore, 4),
            'temporal_affinity' => round($temporalScore, 4),
        ];
    }

    /**
     * Retrieve top-K contextually related candidate records for a given seed record ID.
     * Supports optional temporal pre-filter window (+/- $windowDays) for index-assisted pruning.
     */
    public function findRelatedRecords(int $seedArsipId, int $limit = 10, ?int $windowDays = 365): array
    {
        $seed = $this->getArsipModel()->find($seedArsipId);
        if (!$seed) {
            return [
                'seed' => [],
                'related' => [],
                'stats' => ['error' => 'Seed record not found'],
            ];
        }

        $kodePrefix = explode('.', (string)$seed['kode'])[0] ?? (string)$seed['kode'];

        $builder = $this->getDb()->table('data_arsip a')
            ->select('a.*, k.nama as nama_kode, k.retensi as retensi_jra')
            ->join('master_kode k', 'k.kode = a.kode', 'left')
            ->where('a.id !=', $seedArsipId)
            ->where('a.deleted_at', null);

        if ($windowDays !== null && !empty($seed['tanggal'])) {
            $seedTs = strtotime((string)$seed['tanggal']);
            if ($seedTs !== false) {
                $minDate = date('Y-m-d', $seedTs - ($windowDays * 86400));
                $maxDate = date('Y-m-d', $seedTs + ($windowDays * 86400));
                $builder->where('a.tanggal >=', $minDate)
                    ->where('a.tanggal <=', $maxDate);
            }
        }

        $builder->groupStart()
            ->where('a.pencipta', $seed['pencipta'])
            ->orWhere('a.unit_pengolah', $seed['unit_pengolah'])
            ->orLike('a.kode', $kodePrefix, 'after')
            ->groupEnd();

        $candidates = $builder->get()->getResultArray();
        $scoredRecords = [];

        foreach ($candidates as $candidate) {
            $scores = $this->computeAffinity($seed, $candidate);
            $candidate = array_merge($candidate, $scores);
            $scoredRecords[] = $candidate;
        }

        usort($scoredRecords, static function (array $a, array $b): int {
            $cmp = $b['cas_score'] <=> $a['cas_score'];
            return $cmp !== 0 ? $cmp : ((int)($a['id'] ?? 0) <=> (int)($b['id'] ?? 0));
        });

        $topRelated = array_slice($scoredRecords, 0, $limit);

        return [
            'seed' => $seed,
            'related' => $topRelated,
            'stats' => [
                'total_candidates_evaluated' => count($candidates),
                'top_returned' => count($topRelated),
                'window_days' => $windowDays,
                'weights' => [
                    'agent' => $this->weightAgent,
                    'activity' => $this->weightActivity,
                    'temporal' => $this->weightTemporal,
                    'tau_days' => $this->temporalDecayDays,
                ],
            ],
        ];
    }

    /**
     * Build JSON-LD graph conforming to ICA RiC-O v1.0 (`rico:`) for documented metadata
     * and local `arteri:` namespace for heuristic CAS-inferred contextual relations.
     */
    public function generateJsonLdGraph(array $arsip, array $relatedRecords = [], string $baseUrl = 'http://localhost:8082'): array
    {
        $id = $arsip['id'] ?? 0;
        $baseUrl = rtrim($baseUrl, '/');

        $mainNode = [
            '@id' => "{$baseUrl}/api/v1/arsip/{$id}",
            '@type' => 'rico:Record',
            'rico:identifier' => $arsip['noarsip'] ?? '',
            'rico:title' => $arsip['uraian'] ?? '',
            'rico:hasCreationDate' => [
                '@type' => 'rico:SingleDate',
                'rico:normalizedDateValue' => [
                    '@value' => $arsip['tanggal'] ?? '',
                    '@type' => 'xsd:date',
                ],
            ],
            'rico:hasCreator' => [
                '@id' => "{$baseUrl}/agent/pencipta/" . rawurlencode((string)($arsip['pencipta'] ?? '')),
                '@type' => 'rico:CorporateBody',
                'rdfs:label' => $arsip['pencipta'] ?? '',
            ],
            'rico:hasOrHadManager' => [
                '@id' => "{$baseUrl}/agent/pengolah/" . rawurlencode((string)($arsip['unit_pengolah'] ?? '')),
                '@type' => 'rico:CorporateBody',
                'rdfs:label' => $arsip['unit_pengolah'] ?? '',
            ],
            'rico:resultsOrResultedFrom' => [
                '@id' => "{$baseUrl}/activity/kode/" . rawurlencode((string)($arsip['kode'] ?? '')),
                '@type' => 'rico:Activity',
                'rico:identifier' => $arsip['kode'] ?? '',
                'rdfs:label' => $arsip['nama_kode'] ?? ($arsip['kode'] ?? ''),
            ],
            'rico:hasOrHadLocation' => [
                '@type' => 'rico:Place',
                'rdfs:label' => $arsip['lokasi'] ?? '',
            ],
        ];

        if (!empty($relatedRecords)) {
            $inferredLinks = [];
            foreach ($relatedRecords as $rel) {
                $relId = $rel['id'] ?? 0;
                $inferredLinks[] = [
                    '@type' => 'arteri:InferredContextualLink',
                    'arteri:targetRecord' => [
                        '@id' => "{$baseUrl}/api/v1/arsip/{$relId}",
                        '@type' => 'rico:Record',
                        'rico:identifier' => $rel['noarsip'] ?? '',
                        'rico:title' => $rel['uraian'] ?? '',
                    ],
                    'arteri:contextualAffinityScore' => [
                        '@value' => $rel['cas_score'] ?? 0.0,
                        '@type' => 'xsd:decimal',
                    ],
                    'arteri:linkProvenance' => 'heuristic-cas-v1',
                ];
            }
            $mainNode['arteri:hasInferredContextualRelation'] = $inferredLinks;
        }

        return [
            '@context' => [
                'rico' => 'https://www.ica.org/standards/RiC/ontology#',
                'arteri' => "{$baseUrl}/ns/discovery#",
                'rdfs' => 'http://www.w3.org/2000/01/rdf-schema#',
                'xsd' => 'http://www.w3.org/2001/XMLSchema#',
            ],
            '@graph' => [$mainNode],
        ];
    }
}
