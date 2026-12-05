"""Proveniência e atribuição dos conjuntos CVM/BCB (ODbL 1.0, cláusula 4.3)."""
from verity.trust.domain.regulatory import DATASET_PROVENANCE, ODBL_URL, Dataset
from verity.trust.infrastructure.regulatory.bcb import BASE_URL
from verity.trust.infrastructure.regulatory.cvm import CVM_URLS
from verity.trust.presentation.identification_out import official_out


def test_every_known_dataset_carries_provenance_and_attribution() -> None:
    for dataset, meta in DATASET_PROVENANCE.items():
        body = official_out(dataset, "EXEMPLO S.A.", "BANCO")
        prov = body["provenance"]
        assert prov["license"] == "ODbL-1.0" and prov["license_url"] == ODBL_URL
        assert prov["url"] == meta["url"] and prov["url"].startswith("https://")
        assert meta["publisher"] in prov["attribution"] and "ODbL" in prov["attribution"]
        assert body["legal_name"] == "EXEMPLO S.A."


def test_unknown_dataset_has_no_invented_provenance() -> None:
    assert "provenance" not in official_out("outro", "EXEMPLO S.A.", "BANCO")


def test_provenance_points_to_the_addresses_the_etl_actually_reads() -> None:
    assert set(DATASET_PROVENANCE) == {d.value for d in Dataset}
    for dataset, url in CVM_URLS.items():
        assert DATASET_PROVENANCE[dataset.value]["data_url"] == url
    assert DATASET_PROVENANCE[Dataset.BCB_PROCESSOS_AUTORIZACAO.value]["data_url"] == BASE_URL


def test_official_match_names_the_original_source_and_the_verity_derived_database() -> None:
    body = official_out("cvm-intermed", "EXEMPLO S.A.", "BANCO")
    assert body["provenance"]["publisher"].startswith("Comissão de Valores Mobiliários")
    derived = body["derived_database"]
    assert derived["license"] == "ODbL-1.0"
    assert derived["manifest_url"] == "/api/v1/regulatory/derived-database"
    assert derived["package_url"] == "/api/v1/regulatory/derived-database/package.zip"
    assert "base derivada da VERITY" in derived["notice"]
    assert "derived_database" not in official_out("outro", "EXEMPLO S.A.", "BANCO")
