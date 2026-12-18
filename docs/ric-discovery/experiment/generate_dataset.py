"""
Deterministic Synthetic Municipal Archival Corpus Generator for Arteri-2 RiC-CM Discovery Benchmark.

Generates:
- 100 multi-stage administrative dossiers across 4 domains (25 dossiers/domain):
    - Domain A (TI.02): IT Infrastructure Procurement (180 records, avg 7.2)
    - Domain B (KP.01): Civil Servant Recruitment & Onboarding (165 records, avg 6.6)
    - Domain C (PW.03): Inspectorate Internal Governance Audit (175 records, avg 7.0)
    - Domain D (KU.01): Strategic Municipal Budget Planning (160 records, avg 6.4)
  Subtotal dossier records = 680.
- 320 routine background / distractor records (including same-agency and same-classification-prefix
  records across overlapping dates) so that classification code alone cannot trivially leak dossier identity.
  Total repository size = 1,000 records.
- Stratified split by domain:
    - Validation set (for CAS weight & decay grid search): 20 dossiers (5 per domain)
    - Hold-out Test set (for final evaluation & ablation): 80 dossiers (20 per domain)
- Includes realistic cross-unit transactions (approx. 40% of dossiers have 1-2 records from
  partner agencies/units) and realistic Indonesian administrative terminology variations.
"""

import csv
import datetime
import json
import random
from pathlib import Path

SEED = 42
OUT_DIR = Path(__file__).parent / "data"


DOMAINS = {
    "TI.02": {
        "name": "IT Infrastructure Procurement",
        "total_records": 180,  # 25 dossiers -> avg 7.2
        "size_pool": [7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 8, 8, 8, 8, 8, 8, 8, 6, 6, 6, 6, 9, 7],
        "primary_creators": ["Dinas Komunikasi dan Informatika"],
        "units": [
            "Bidang Infrastruktur TI",
            "Bidang Aplikasi Informatika",
            "Bidang Keamanan Informasi",
        ],
        "partner_creators": [
            ("Bagian Pengadaan Barang dan Jasa", "Subbagian Layanan Pengadaan"),
            ("Badan Pengelolaan Keuangan Daerah", "Bidang Perbendaharaan"),
        ],
        "subcodes": ["TI.02.01", "TI.02.02", "TI.02.03"],
        "projects": [
            "Server Basis Data SPBE", "Jaringan Fiber Optik Kecamatan", "Firewall Pusat Data Daerah",
            "Sistem Backup Cloud Pemerintahan", "Switch Core Jaringan Intranet", "Storage SAN Arsip Digital",
            "Perangkat Video Conference Pimpinan", "Lisensi Keamanan Siber Endpoint", "UPS Ruang Server Utama",
            "Akses Poin Wi-Fi Layanan Publik", "Gateway Integrasi Satu Data", "Rack Server dan Pendingin Presisi",
            "Sistem Monitoring Trafik Jaringan", "Perangkat Otentikasi Tanda Tangan Elektronik", "Kabel Struktur Gedung Balai Kota",
            "Server Virtualisasi Layanan Kependudukan", "Router Redundansi Data Center", "Perangkat Firewall Aplikasi Web",
            "Infrastruktur Disaster Recovery Center", "Terminal Kios Pelayanan Mandiri", "Sistem Manajemen Identitas Pegawai",
            "Perangkat Enkripsi Komunikasi Daerah", "Server Portal Layanan Perizinan", "Jaringan Nirkabel Puskesmas Terpadu",
            "Upgrade Kapasitas Bandwidth Backbone",
        ],
        "stages": [
            ("TI.02.01", "Nota Dinas Usulan Kebutuhan Anggaran {proj}", False),
            ("TI.02.01", "Kerangka Acuan Kerja (KAK) Pekerjaan {proj}", False),
            ("TI.02.01", "Dokumen Harga Perkiraan Sendiri (HPS) dan Survei Pasar {proj}", False),
            ("TI.02.02", "Surat Keputusan Penetapan Pokja Pemilihan Tender {proj}", True),
            ("TI.02.02", "Berita Acara Evaluasi Penawaran dan Klarifikasi Teknis {proj}", True),
            ("TI.02.02", "Surat Perjanjian Kontrak Pelaksanaan Pengadaan {proj}", False),
            ("TI.02.03", "Laporan Uji Fungsi dan Pengujian Keamanan {proj}", False),
            ("TI.02.03", "Berita Acara Serah Terima Hasil Pekerjaan (BAST) {proj}", False),
            ("TI.02.03", "Surat Perintah Pencairan Dana (SP2D) Pembayaran {proj}", True),
        ],
        "locations": ["Depo Arsip Kominfo Rak A1", "Depo Arsip Kominfo Rak A2", "Ruang Arsip Aktif TI Boks 04"],
    },
    "KP.01": {
        "name": "Civil Servant Recruitment",
        "total_records": 165,  # 25 dossiers -> avg 6.6
        "size_pool": [6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 8, 8, 8, 5, 6],
        "primary_creators": ["Badan Kepegawaian dan Pengembangan SDM"],
        "units": [
            "Bidang Pengadaan dan Mutasi",
            "Bidang Pengembangan Kompetensi",
            "Bidang Pembinaan Pegawai",
        ],
        "partner_creators": [
            ("Sekretariat Daerah", "Bagian Organisasi dan Tata Laksana"),
            ("Dinas Kesehatan", "Subbagian Kepegawaian"),
        ],
        "subcodes": ["KP.01.01", "KP.01.02", "KP.01.03"],
        "projects": [
            "Formasi Tenaga Teknis Informatika", "Formasi Tenaga Kesehatan Puskesmas", "Formasi Guru Sekolah Dasar",
            "Formasi Arsiparis Ahli Pertama", "Formasi Auditor Inspektorat", "Formasi Analis Kebijakan Publik",
            "Formasi Pranata Komputer Terampil", "Formasi Perencana Pembangunan", "Formasi Pengelola Pengadaan",
            "Formasi Penyuluh Pertanian Lapangan", "Formasi Pengawas Bangunan Gedung", "Formasi Analis Keuangan Daerah",
            "Formasi Pustakawan Ahli Pertama", "Formasi Apoteker Rumah Sakit Daerah", "Formasi Dokter Umum Layanan Primer",
            "Formasi Bidan Terampil Wilayah Timur", "Formasi Guru Matematika SMP", "Formasi Penata Kelola Pemerintahan",
            "Formasi Analis Hukum Peraturan", "Formasi Mediator Hubungan Industrial", "Formasi Pengendali Dampak Lingkungan",
            "Formasi Statistisi Data Sektoral", "Formasi Pranata Humas Daerah", "Formasi Pengelola Layanan Operasional",
            "Formasi PPPK Tenaga Administrasi",
        ],
        "stages": [
            ("KP.01.01", "Usulan Kebutuhan dan Pemetaan Jabatan {proj}", True),
            ("KP.01.01", "Surat Keputusan Panitia Seleksi Daerah {proj}", False),
            ("KP.01.01", "Pengumuman Resmi Pembukaan Pendaftaran {proj}", False),
            ("KP.01.02", "Berita Acara Verifikasi Berkas Administrasi Pelamar {proj}", False),
            ("KP.01.02", "Rekapitulasi Nilai Seleksi Kompetensi Dasar dan Bidang {proj}", False),
            ("KP.01.03", "Penetapan Kelulusan Akhir dan Masa Sanggah {proj}", False),
            ("KP.01.03", "Surat Keputusan Pengangkatan dan Usulan NIP {proj}", False),
            ("KP.01.03", "Berita Acara Pengambilan Sumpah Jabatan dan Orientasi {proj}", True),
        ],
        "locations": ["Depo Arsip BKPSDM Rak B1", "Depo Arsip BKPSDM Rak B3", "Ruang Arsip Kepegawaian Boks 12"],
    },
    "PW.03": {
        "name": "Inspectorate Internal Audit",
        "total_records": 175,  # 25 dossiers -> avg 7.0
        "size_pool": [7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 8, 8, 8, 8, 8, 6, 6, 6, 6, 6],
        "primary_creators": ["Inspektorat Daerah"],
        "units": [
            "Inspektorat Pembantu Wilayah I",
            "Inspektorat Pembantu Wilayah II",
            "Inspektorat Pembantu Wilayah III",
        ],
        "partner_creators": [
            ("Dinas Pendidikan", "Sekretariat Dinas"),
            ("Dinas Pekerjaan Umum", "Subbagian Keuangan"),
            ("Dinas Kesehatan", "Sekretariat Dinas"),
        ],
        "subcodes": ["PW.03.01", "PW.03.02", "PW.03.03"],
        "projects": [
            "Audit Kinerja Belanja Modal Infrastruktur", "Audit Kepatuhan Dana BOS Sekolah", "Audit Pengelolaan Aset Tetap Daerah",
            "Audit Pengadaan Alat Kesehatan RSUD", "Audit Realisasi Bantuan Sosial Triwulan", "Audit Tata Kelola Retribusi Pasar",
            "Audit Operasional Layanan Perizinan", "Audit Kinerja Program Penanganan Stunting", "Audit Belanja Hibah Lembaga Masyarakat",
            "Audit Pengelolaan Persediaan Obat", "Audit Sistem Pengendalian Intern SPBE", "Audit Pelaksanaan Dana Desa Kecamatan Utara",
            "Audit Kepatuhan Perjalanan Dinas", "Audit Pengelolaan Kendaraan Operasional", "Audit Pendapatan Pajak Daerah",
            "Audit Proyek Rehabilitasi Jalan Kota", "Audit Kinerja Dinas Perhubungan", "Audit Pengadaan Sarana Pendidikan",
            "Audit Pengelolaan Sampah dan Kebersihan", "Audit Kepatuhan Pengelolaan Kas Bendahara", "Audit Kinerja Layanan Kependudukan",
            "Audit Proyek Drainase Kawasan Timur", "Audit Pemeliharaan Gedung Perkantoran", "Audit Tata Kelola Kearsipan Perangkat Daerah",
            "Audit Kepatuhan Pengadaan Jasa Konsultansi",
        ],
        "stages": [
            ("PW.03.01", "Surat Tugas Pelaksanaan Pemeriksaan Reguler {proj}", False),
            ("PW.03.01", "Notula Rapat Pembukaan (Entry Meeting) {proj}", False),
            ("PW.03.02", "Kertas Kerja Pemeriksaan Bukti Transaksi {proj}", False),
            ("PW.03.02", "Daftar Temuan Sementara dan Permintaan Klarifikasi {proj}", False),
            ("PW.03.02", "Surat Tanggapan Resmi Auditi atas Temuan {proj}", True),
            ("PW.03.03", "Berita Acara Pembahasan Akhir (Exit Meeting) {proj}", False),
            ("PW.03.03", "Laporan Hasil Pemeriksaan (LHP) Final {proj}", False),
            ("PW.03.03", "Bukti Tindak Lanjut Rekomendasi Perbaikan {proj}", True),
        ],
        "locations": ["Depo Arsip Inspektorat Rak C1", "Depo Arsip Inspektorat Rak C2", "Lemari Arsip Pengawasan Boks 08"],
    },
    "KU.01": {
        "name": "Strategic Budget Planning",
        "total_records": 160,  # 25 dossiers -> avg 6.4
        "size_pool": [6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 8, 5, 5],
        "primary_creators": ["Badan Perencanaan Pembangunan Daerah"],
        "units": [
            "Bidang Perencanaan Makro",
            "Bidang Anggaran Belanja",
            "Bidang Pengendalian Fiskal",
        ],
        "partner_creators": [
            ("Badan Pengelolaan Keuangan Daerah", "Bidang Penyusunan Anggaran"),
            ("Sekretariat DPRD", "Bagian Persidangan dan Anggaran"),
        ],
        "subcodes": ["KU.01.01", "KU.01.02", "KU.01.03"],
        "projects": [
            "Prioritas Infrastruktur Transportasi Kota", "Program Transformasi Digital Daerah", "Pengembangan Layanan Kesehatan Dasar",
            "Revitalisasi Fasilitas Pendidikan Menengah", "Ketahanan Pangan dan Pertanian Perkotaan", "Pengendalian Banjir dan Tata Air",
            "Pemberdayaan UMKM dan Ekonomi Kreatif", "Modernisasi Layanan Kearsipan dan Perpustakaan", "Penataan Ruang Terbuka Hijau",
            "Peningkatan Keselamatan Jalan Daerah", "Program Penanggulangan Kemiskinan Ekstrem", "Pengelolaan Persampahan Berkelanjutan",
            "Penguatan Kapasitas Aparatur Daerah", "Pengembangan Pariwisata Berbasis Budaya", "Infrastruktur Air Minum Layak",
            "Digitalisasi Sistem Pajak dan Retribusi", "Rehabilitasi Pasar Rakyat Terpadu", "Program Kesiapsiagaan Bencana Daerah",
            "Pengembangan Kawasan Industri Kecil", "Peningkatan Mutu Layanan RSUD", "Penataan Kawasan Permukiman Kumuh",
            "Integrasi Data Geospasial Daerah", "Program Perlindungan Sosial Terpadu", "Optimalisasi Aset Produktif Daerah",
            "Efisiensi Energi Penerangan Jalan Umum",
        ],
        "stages": [
            ("KU.01.01", "Surat Edaran Pagu Indikatif dan Arah Kebijakan {proj}", False),
            ("KU.01.01", "Matriks Usulan Rencana Kerja dan Anggaran (RKA) {proj}", False),
            ("KU.01.02", "Risalah Musyawarah Perencanaan Pembangunan {proj}", False),
            ("KU.01.02", "Notula Rapat Pembahasan Tim Anggaran Pemerintah Daerah {proj}", True),
            ("KU.01.02", "Transkrip Rapat Kerja Badan Anggaran Legislatif {proj}", True),
            ("KU.01.03", "Keputusan Harmonisasi dan Sinkronisasi Plafon {proj}", False),
            ("KU.01.03", "Dokumen Pelaksanaan Anggaran (DPA) Definitif {proj}", False),
            ("KU.01.03", "Laporan Evaluasi Perubahan Alokasi Fiskal {proj}", True),
        ],
        "locations": ["Depo Arsip Bappeda Rak D1", "Depo Arsip Bappeda Rak D2", "Ruang Arsip Anggaran Boks 03"],
    },
}

BACKGROUND_AGENCIES = [
    ("Dinas Komunikasi dan Informatika", "Bidang Infrastruktur TI", "TI.02.01"),
    ("Dinas Komunikasi dan Informatika", "Bidang Aplikasi Informatika", "TI.02.02"),
    ("Badan Kepegawaian dan Pengembangan SDM", "Bidang Pengadaan dan Mutasi", "KP.01.01"),
    ("Badan Kepegawaian dan Pengembangan SDM", "Bidang Pembinaan Pegawai", "KP.01.02"),
    ("Inspektorat Daerah", "Inspektorat Pembantu Wilayah I", "PW.03.01"),
    ("Inspektorat Daerah", "Inspektorat Pembantu Wilayah II", "PW.03.02"),
    ("Badan Perencanaan Pembangunan Daerah", "Bidang Perencanaan Makro", "KU.01.01"),
    ("Badan Perencanaan Pembangunan Daerah", "Bidang Anggaran Belanja", "KU.01.02"),
    ("Biro Hukum", "Bagian Dokumentasi Hukum", "HK.01.01"),
    ("Bagian Umum", "Subbagian Rumah Tangga", "UM.01.02"),
    ("Dinas Sosial", "Bidang Rehabilitasi Sosial", "SS.01.01"),
    ("Dinas Perhubungan", "Bidang Lalu Lintas", "PH.02.01"),
]

BACKGROUND_TEMPLATES = [
    "Nota Dinas Koordinasi Rutin Operasional Bulan {m} Tahun {y}",
    "Surat Tugas Perjalanan Dinas Dalam Daerah Kegiatan {topic} Nomor {n}",
    "Daftar Hadir Rapat Evaluasi Mingguan Unit Kerja Periode {m}/{y}",
    "Laporan Pemeliharaan Berkala Sarana Administrasi Perkantoran {y}",
    "Surat Edaran Penyampaian Jadwal Pelaporan Kinerja Triwulan {q} Tahun {y}",
    "Memo Internal Permintaan Data Pendukung Layanan Publik {topic}",
    "Berita Acara Rekonsiliasi Inventaris Barang Milik Daerah Semester {s} {y}",
    "Surat Undangan Bimbingan Teknis Tata Naskah Dinas Elektronik {y}",
]

BACKGROUND_TOPICS = [
    "Server dan Jaringan", "Kepegawaian dan Mutasi", "Pengawasan Internal",
    "Anggaran dan Fiskal", "Tata Persuratan", "Layanan Informasi",
]


def main():
    rng = random.Random(SEED)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Verify exact record counts per domain
    for dom_code, cfg in DOMAINS.items():
        assert len(cfg["size_pool"]) == 25, f"{dom_code} size_pool != 25"
        assert sum(cfg["size_pool"]) == cfg["total_records"], f"{dom_code} sum mismatch"

    records = []
    dossiers = []
    qrels = []
    queries = []

    rec_id = 1
    dossier_idx = 1

    # Date span: 2023-01-15 to 2026-06-01 (~3.4 years) -> multiple overlapping dossiers per unit/code!
    base_date = datetime.date(2023, 1, 15)

    for dom_code, cfg in DOMAINS.items():
        sizes = list(cfg["size_pool"])
        rng.shuffle(sizes)

        # Stratified split: 5 validation dossiers, 20 hold-out test dossiers per domain
        split_labels = ["val"] * 5 + ["test"] * 20
        rng.shuffle(split_labels)

        for i in range(25):
            dos_id = f"DOS-{dom_code.replace('.', '')}-{i+1:02d}"
            dos_size = sizes[i]
            split = split_labels[i]
            proj = cfg["projects"][i]
            primary_creator = cfg["primary_creators"][0]
            primary_unit = cfg["units"][i % len(cfg["units"])]
            is_cross_unit = (i % 5 in (1, 3))  # 40% of dossiers involve cross-unit records (10 per domain)
            partner_creator, partner_unit = cfg["partner_creators"][i % len(cfg["partner_creators"])]

            # Start date distributed across 2023-01 to 2026-03 (intentional temporal overlap between dossiers)
            start_offset = rng.randint(0, 1120)
            start_date = base_date + datetime.timedelta(days=start_offset)

            # Pick ordered subset of stages of length dos_size
            all_stages = cfg["stages"]
            if dos_size <= len(all_stages):
                chosen_indices = sorted(rng.sample(range(len(all_stages)), dos_size))
                chosen_stages = [all_stages[idx] for idx in chosen_indices]
            else:
                chosen_stages = list(all_stages)

            dos_record_ids = []
            cur_date = start_date
            for step_idx, (subcode, template, can_be_partner) in enumerate(chosen_stages):
                if step_idx > 0:
                    cur_date = cur_date + datetime.timedelta(days=rng.randint(3, 18))

                # Cross-unit variation on designated partner steps
                if is_cross_unit and can_be_partner:
                    creator = partner_creator
                    unit = partner_unit
                else:
                    creator = primary_creator
                    unit = primary_unit

                # Subtle realistic variation: 20% of records in a dossier omit project keyword or use shortened phrasing
                uraian = template.format(proj=proj)
                if rng.random() < 0.25:
                    # Drop the explicit project suffix to simulate real administrative vocabulary gap
                    uraian = template.replace(" {proj}", "").format(proj="") + f" Tahun {cur_date.year}"

                noarsip = f"{subcode}/{cur_date.year}/{rec_id:04d}"
                lokasi = cfg["locations"][step_idx % len(cfg["locations"])]

                records.append({
                    "id": rec_id,
                    "noarsip": noarsip,
                    "pencipta": creator,
                    "unit_pengolah": unit,
                    "tanggal": cur_date.isoformat(),
                    "uraian": uraian,
                    "kode": subcode,
                    "lokasi": lokasi,
                    "domain": dom_code,
                    "dossier_id": dos_id,
                    "is_cross_unit_record": int(creator != primary_creator),
                })
                dos_record_ids.append(rec_id)
                rec_id += 1

            # Choose seed record (middle procedural step so both antecedents & successors exist)
            seed_pos = dos_size // 2
            seed_id = dos_record_ids[seed_pos]

            dossiers.append({
                "dossier_id": dos_id,
                "domain": dom_code,
                "domain_name": cfg["name"],
                "split": split,
                "size": dos_size,
                "relevant_count_excl_seed": dos_size - 1,
                "is_cross_unit_dossier": int(is_cross_unit),
                "primary_creator": primary_creator,
                "primary_unit": primary_unit,
                "start_date": start_date.isoformat(),
                "end_date": cur_date.isoformat(),
                "seed_record_id": seed_id,
            })

            queries.append({
                "query_id": f"Q{dossier_idx:03d}",
                "dossier_id": dos_id,
                "domain": dom_code,
                "split": split,
                "seed_record_id": seed_id,
                "relevant_count": dos_size - 1,
                "is_cross_unit_dossier": int(is_cross_unit),
            })

            for rid in dos_record_ids:
                if rid != seed_id:
                    qrels.append({
                        "query_id": f"Q{dossier_idx:03d}",
                        "dossier_id": dos_id,
                        "record_id": rid,
                        "relevance": 1,
                    })

            dossier_idx += 1

    # Add 320 routine background / distractor records (half from the same 4 domains/agencies!)
    for b in range(320):
        creator, unit, kode = BACKGROUND_AGENCIES[b % len(BACKGROUND_AGENCIES)]
        b_date = base_date + datetime.timedelta(days=rng.randint(0, 1200))
        tpl = BACKGROUND_TEMPLATES[b % len(BACKGROUND_TEMPLATES)]
        topic = BACKGROUND_TOPICS[b % len(BACKGROUND_TOPICS)]
        uraian = tpl.format(
            m=b_date.month,
            y=b_date.year,
            q=((b_date.month - 1) // 3) + 1,
            s=1 if b_date.month <= 6 else 2,
            n=f"{b+1:03d}",
            topic=topic,
        )
        records.append({
            "id": rec_id,
            "noarsip": f"{kode}/{b_date.year}/BG-{b+1:04d}",
            "pencipta": creator,
            "unit_pengolah": unit,
            "tanggal": b_date.isoformat(),
            "uraian": uraian,
            "kode": kode,
            "lokasi": f"Ruang Arsip Umum Rak {(b % 5) + 1}",
            "domain": "BACKGROUND",
            "dossier_id": "BACKGROUND",
            "is_cross_unit_record": 0,
        })
        rec_id += 1

    # Write CSV files
    def write_csv(filename, rows):
        with open(OUT_DIR / filename, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    write_csv("corpus_records.csv", records)
    write_csv("dossiers_metadata.csv", dossiers)
    write_csv("queries_split.csv", queries)
    write_csv("qrels.csv", qrels)

    summary = {
        "seed": SEED,
        "total_records": len(records),
        "dossier_records": sum(1 for r in records if r["dossier_id"] != "BACKGROUND"),
        "background_records": sum(1 for r in records if r["dossier_id"] == "BACKGROUND"),
        "total_dossiers": len(dossiers),
        "val_queries": sum(1 for q in queries if q["split"] == "val"),
        "test_queries": sum(1 for q in queries if q["split"] == "test"),
        "cross_unit_dossiers": sum(d["is_cross_unit_dossier"] for d in dossiers),
        "domains": {
            dom: {
                "dossiers": sum(1 for d in dossiers if d["domain"] == dom),
                "records": sum(d["size"] for d in dossiers if d["domain"] == dom),
                "val_queries": sum(1 for q in queries if q["domain"] == dom and q["split"] == "val"),
                "test_queries": sum(1 for q in queries if q["domain"] == dom and q["split"] == "test"),
            }
            for dom in DOMAINS
        },
    }
    with open(OUT_DIR / "dataset_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
