"""Garantias do workflow de ingestão regulatória (sem executá-lo)."""

import re

from tests.support import BACKEND_DIR

WORKFLOW = (BACKEND_DIR.parents[1] / ".github" / "workflows" / "regulatory-etl.yml").read_text(
    "utf-8"
)


def _non_comment_lines() -> list[str]:
    return [line for line in WORKFLOW.splitlines() if not line.lstrip().startswith("#")]


def test_runs_daily_at_0200_utc_which_is_2300_in_sao_paulo_and_can_be_dispatched() -> None:
    assert 'cron: "0 2 * * *"' in WORKFLOW
    assert "workflow_dispatch:" in WORKFLOW
    assert WORKFLOW.count("cron:") == 1


def test_manual_runs_default_to_dry_run_and_the_mode_is_a_closed_choice() -> None:
    block = WORKFLOW.split("mode:", 1)[1].split("dataset:", 1)[0]
    assert "type: choice" in block and "options: [dry-run, publish]" in block
    assert "default: dry-run" in block


def test_minimal_permissions_and_no_write_scope() -> None:
    assert re.search(r"^permissions:\n  contents: read$", WORKFLOW, re.MULTILINE)
    assert not re.search(r":\s*write\b", "\n".join(_non_comment_lines()))
    assert "persist-credentials: false" in WORKFLOW


def test_concurrency_never_cancels_a_running_ingestion() -> None:
    assert re.search(
        r"^concurrency:\n  group: regulatory-etl\n  cancel-in-progress: false$",
        WORKFLOW,
        re.MULTILINE,
    )


def test_job_and_step_have_timeouts_and_retries_are_bounded() -> None:
    assert "timeout-minutes: 30" in WORKFLOW and "timeout-minutes: 25" in WORKFLOW
    assert "for attempt in 1 2; do" in WORKFLOW


def test_the_database_secret_is_only_referenced_once_and_never_written_in_the_file() -> None:
    assert WORKFLOW.count("secrets.DATABASE_URL") == 1
    assert "${{ secrets.DATABASE_URL }}" in WORKFLOW
    assert not re.search(r"postgres(ql)?(\+\w+)?://[^\s$]+", "\n".join(_non_comment_lines()))
    assert "::add-mask::" in WORKFLOW


def test_inputs_never_reach_the_shell_through_expression_interpolation() -> None:
    for line in _non_comment_lines():
        if "${{" in line and ("inputs." in line or "github.event" in line):
            assert line.strip().startswith("INPUT_"), line  # só como variável de ambiente


def test_steps_pin_the_uv_installer_and_run_the_documented_commands() -> None:
    assert "astral-sh/setup-uv@1db35dd8eee11c5894872e0b383ae6c406cf738d" in WORKFLOW
    assert "verity.trust.infrastructure.regulatory.cli" in WORKFLOW
    assert "--check-freshness" in WORKFLOW
    assert "alembic upgrade head" in WORKFLOW  # só no SQLite temporário do modo dry-run
    # nunca roda migrações no banco do segredo: o ramo `else` não chama alembic
    publish_branch = WORKFLOW.split("else", 1)[1].split("fi", 1)[0]
    assert "alembic" not in publish_branch
