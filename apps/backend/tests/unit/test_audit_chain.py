import dataclasses
import hashlib
import itertools

import pytest

from verity.shared.kernel.audit import (
    GENESIS_HASH,
    AuditEntry,
    AuditValidationError,
    Checkpoint,
    build_entry,
    verify_chain,
)


def _chain(length: int) -> list[AuditEntry]:
    entries: list[AuditEntry] = []
    for index in range(length):
        entries.append(build_entry(
            entries[-1] if entries else None,
            actor=f"user-{index}", action="KEY_REVOKED", target=f"key-{index}",
            context="trust", occurred_at=f"2026-11-28T12:00:0{index}.000000Z",
        ))
    return entries


def test_entry_hashes_are_pinned() -> None:
    # Hashes calculados com a serialização provisória anterior; a troca para trust-core
    # (JCS completo) não pode alterá-los. Inclui não ASCII, aspas e barra invertida.
    first = build_entry(None, actor="admin-1", action="CHANNEL_REVOKED", target="ch-1",
                        context="trust", occurred_at="2026-11-28T12:00:00.000000Z")
    second = build_entry(first, actor="operação-ç", action="KEY_REVOKED",
                         target='chave "x" \\ é', context="trust",
                         occurred_at="2026-11-28T12:00:01.000000Z")
    assert first.entry_hash == "f2c882c03cd44271d8ee1dfe0cc5fcea33c20337b9f5965a28c3960b15046ab5"
    assert second.entry_hash == "abb8350b52db26081f50e25633b45a51d85320666910d750a75499c9f8cf8151"


def test_entry_hash_is_sha256_of_prefix_and_jcs_body() -> None:
    entry = _chain(1)[0]
    body = ('{"action":"KEY_REVOKED","actor":"user-0","context":"trust",'
            '"occurred_at":"2026-11-28T12:00:00.000000Z","prev_hash":"' + GENESIS_HASH + '",'
            '"sequence":1,"target":"key-0"}')
    expected = hashlib.sha256(b"VERITY-AUDIT-v1\n" + body.encode()).hexdigest()
    assert entry.entry_hash == expected


def test_valid_chain_starts_at_genesis_and_links_hashes() -> None:
    entries = _chain(4)
    assert entries[0].sequence == 1
    assert entries[0].prev_hash == GENESIS_HASH
    assert all(b.prev_hash == a.entry_hash for a, b in itertools.pairwise(entries))
    assert verify_chain(entries, [Checkpoint(4, entries[3].entry_hash)]).valid


def test_altered_field_is_detected_at_its_sequence() -> None:
    entries = _chain(4)
    entries[1] = dataclasses.replace(entries[1], actor="attacker")
    result = verify_chain(entries)
    assert (result.valid, result.first_divergent_sequence, result.reason) == (
        False, 2, "ENTRY_HASH_MISMATCH",
    )


def test_recomputed_entry_breaks_next_link() -> None:
    entries = _chain(3)
    forged = build_entry(
        entries[0], actor="attacker", action="KEY_REVOKED", target="key-1",
        context="trust", occurred_at=entries[1].occurred_at,
    )
    entries[1] = forged
    result = verify_chain(entries)
    assert (result.first_divergent_sequence, result.reason) == (3, "PREV_HASH_MISMATCH")


def test_removed_middle_entry_is_a_sequence_gap() -> None:
    entries = _chain(4)
    del entries[1]
    result = verify_chain(entries)
    assert (result.first_divergent_sequence, result.reason) == (2, "SEQUENCE_GAP")


def test_truncation_up_to_last_checkpoint_is_detected() -> None:
    entries = _chain(5)
    checkpoints = [Checkpoint(3, entries[2].entry_hash)]
    result = verify_chain(entries[:2], checkpoints)
    assert (result.first_divergent_sequence, result.reason) == (3, "TRUNCATED_BEFORE_CHECKPOINT")


def test_truncation_after_last_checkpoint_is_a_documented_limit() -> None:
    # ADR-0012: registros após o último checkpoint podem sumir sem detecção.
    entries = _chain(5)
    assert verify_chain(entries[:3], [Checkpoint(3, entries[2].entry_hash)]).valid


def test_rewritten_chain_does_not_match_checkpoint() -> None:
    original = _chain(3)
    rewritten = [original[0]]
    rewritten.append(build_entry(
        rewritten[0], actor="attacker", action="KEY_REVOKED", target="key-1",
        context="trust", occurred_at=original[1].occurred_at,
    ))
    result = verify_chain(rewritten, [Checkpoint(2, original[1].entry_hash)])
    assert (result.first_divergent_sequence, result.reason) == (2, "CHECKPOINT_MISMATCH")


@pytest.mark.parametrize("value", ["", "line\nbreak", "tab\tchar", "x" * 257])
def test_rejects_empty_oversized_or_control_characters(value: str) -> None:
    with pytest.raises(AuditValidationError):
        build_entry(None, actor=value, action="A", target="T", context="C",
                    occurred_at="2026-11-28T12:00:00.000000Z")
