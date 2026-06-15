import pytest

from dotcli.errors import ValidationError
from dotcli.services.diagnostics import load_warning_policy, warning_level_for


def test_warning_policy_uses_default_overrides_when_file_is_missing(tmp_path):
    policy_path = tmp_path / "warnings.yaml"

    policy = load_warning_policy(policy_path)

    assert warning_level_for("binary", "completion_metadata_missing_file", policy) == "info"
    assert warning_level_for("binary", "missing_binary_file", policy) == "warning"
    assert warning_level_for("completion", "missing_completion_file", policy) == "info"


def test_warning_policy_rejects_invalid_levels(tmp_path):
    policy_path = tmp_path / "warnings.yaml"
    policy_path.write_text(
        "warnings:\n  binary:\n    missing_binary_file: loud\n",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        load_warning_policy(policy_path)
