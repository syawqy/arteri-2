"""
Audit & Validation Script for Arteri-2 JSON-LD Output against Official ICA RiC-O v1.0 Vocabulary.

Checks every class and property emitted by RicContextualDiscoveryService::generateJsonLdGraph()
against official ICA RiC-O v1.0 (https://www.ica.org/standards/RiC/ontology#) terms,
flags non-standard terms, and outputs a compliant revised JSON-LD separating:
- `rico:` (official ICA RiC-O v1.0 classes & properties)
- `arteri:` (local Arteri-2 namespace for computed heuristic links & CAS scores)
"""

import json
from pathlib import Path

RESULTS_DIR = Path(__file__).parent / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# Verified official ICA RiC-O v1.0 classes and properties (https://www.ica.org/standards/RiC/ontology)
OFFICIAL_RICO_CLASSES = {
    "Record", "RecordResource", "RecordSet", "RecordPart",
    "Agent", "CorporateBody", "Person", "Family",
    "Activity", "Place", "Date", "SingleDate", "DateRange",
    "Identifier", "Title", "Instantiation",
}

OFFICIAL_RICO_PROPERTIES = {
    "title",
    "hasOrHadIdentifier",
    "identifier",
    "hasCreationDate",
    "expressedDate",
    "normalizedDateValue",
    "hasCreator",
    "isOrWasAffectedBy",
    "isAssociatedWithActivity",
    "hasOrHadManager",
    "hasOrHadLocation",
    "isOrWasHeldBy",
    "isOrWasIncludedIn",
    "isDirectlyIncludedIn",
    "isOrWasRelatedTo",
    "resultsOrResultedFrom",
    "hasProvenance",
}

# Exact terms currently emitted by RicContextualDiscoveryService.php (commit 60b8b6c)
CURRENT_CODE_TERMS = {
    "classes": ["Record", "CorporateBody", "Activity", "Place"],
    "properties": [
        "hasRecordIdentifier",      # Non-standard (RiC-O v1.0 uses hasOrHadIdentifier / identifier)
        "title",                    # Official
        "expressedDate",            # Official (datatype property on Date, or via hasCreationDate -> Date)
        "hasCreator",               # Official
        "hasManagingAgent",         # Non-standard (RiC-O v1.0 uses hasOrHadManager)
        "hasActivity",              # Non-standard (RiC-O v1.0 uses resultsOrResultedFrom / isAssociatedWithActivity)
        "hasLocation",              # Non-standard (RiC-O v1.0 uses hasOrHadLocation)
        "isContextuallyRelatedTo",  # Non-standard (heuristic inferred link -> arteri: namespace)
        "contextualAffinityScore",  # Non-standard (heuristic CAS score -> arteri: namespace)
    ],
}

# Exact terms in the submitted paper Listing 1
SUBMITTED_PAPER_LISTING1_TERMS = {
    "classes": ["Record", "CorporateBody", "Activity"],
    "properties": [
        "hasIdentifier",            # Non-standard in RiC-O v1.0 (official: hasOrHadIdentifier / identifier)
        "title",                    # Official
        "hasCreator",               # Official
        "isAssociatedWith",         # Non-standard (too generic; official: resultsOrResultedFrom or isOrWasRelatedTo)
        "isContextuallyRelatedTo",  # Non-standard -> move to arteri:
        "hasAffinityScore",         # Non-standard -> move to arteri:
    ],
}


def audit_terms(term_set):
    report = {"classes": {}, "properties": {}}
    for c in term_set["classes"]:
        report["classes"][f"rico:{c}"] = "VALID_RICO_V1" if c in OFFICIAL_RICO_CLASSES else "NON_STANDARD"
    for p in term_set["properties"]:
        report["properties"][f"rico:{p}"] = "VALID_RICO_V1" if p in OFFICIAL_RICO_PROPERTIES else "NON_STANDARD_REQUIRES_FIX"
    return report


COMPLIANT_JSONLD_EXAMPLE = {
    "@context": {
        "rico": "https://www.ica.org/standards/RiC/ontology#",
        "arteri": "https://arteri.local/ns/discovery#",
        "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
        "xsd": "http://www.w3.org/2001/XMLSchema#",
    },
    "@id": "https://arteri.local/api/v1/arsip/1042",
    "@type": "rico:Record",
    "rico:identifier": "TI.02.02/2025/0088",
    "rico:title": "Surat Perjanjian Kontrak Pelaksanaan Pengadaan Server Basis Data SPBE",
    "rico:hasCreationDate": {
        "@type": "rico:SingleDate",
        "rico:normalizedDateValue": {
            "@value": "2025-02-20",
            "@type": "xsd:date",
        },
    },
    "rico:hasCreator": {
        "@id": "https://arteri.local/agent/pencipta/dinas-komunikasi-dan-informatika",
        "@type": "rico:CorporateBody",
        "rdfs:label": "Dinas Komunikasi dan Informatika",
    },
    "rico:hasOrHadManager": {
        "@id": "https://arteri.local/agent/pengolah/bidang-infrastruktur-ti",
        "@type": "rico:CorporateBody",
        "rdfs:label": "Bidang Infrastruktur TI",
    },
    "rico:resultsOrResultedFrom": {
        "@id": "https://arteri.local/activity/kode/TI.02.02",
        "@type": "rico:Activity",
        "rico:identifier": "TI.02.02",
        "rdfs:label": "Pengadaan dan Lelang Infrastruktur TI",
    },
    "rico:hasOrHadLocation": {
        "@type": "rico:Place",
        "rdfs:label": "Depo Arsip Kominfo Rak A1",
    },
    "arteri:hasInferredContextualRelation": [
        {
            "@type": "arteri:InferredContextualLink",
            "arteri:targetRecord": {
                "@id": "https://arteri.local/api/v1/arsip/1044",
                "@type": "rico:Record",
                "rico:title": "Berita Acara Serah Terima Hasil Pekerjaan (BAST) Server Basis Data SPBE",
            },
            "arteri:contextualAffinityScore": {
                "@value": 0.942,
                "@type": "xsd:decimal",
            },
            "arteri:agentAffinity": 1.0,
            "arteri:activityAffinity": 0.5,
            "arteri:temporalAffinity": 0.884,
            "arteri:linkProvenance": "heuristic-cas-v1",
        }
    ],
}


def main():
    audit = {
        "current_php_code_audit": audit_terms(CURRENT_CODE_TERMS),
        "submitted_paper_listing1_audit": audit_terms(SUBMITTED_PAPER_LISTING1_TERMS),
        "revised_compliant_jsonld": COMPLIANT_JSONLD_EXAMPLE,
    }
    with open(RESULTS_DIR / "rico_jsonld_audit.json", "w", encoding="utf-8") as f:
        json.dump(audit, f, indent=2)
    print(json.dumps(audit["current_php_code_audit"], indent=2))
    print("\nSaved compliant JSON-LD and audit report to results/rico_jsonld_audit.json")


if __name__ == "__main__":
    main()
