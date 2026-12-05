"""Proveniência e atribuição dos conjuntos CVM/BCB (ODbL 1.0, cláusula 4.3)."""
from verity.trust.presentation.identification_out import (
    DATASET_PROVENANCE,
    ODBL_URL,
    official_out,
)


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
