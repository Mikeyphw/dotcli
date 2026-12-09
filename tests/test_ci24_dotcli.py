"""CI24 producer controls. Real hosted qualification remains independent."""

from __future__ import annotations

import json
from xml.etree import ElementTree as ET

import pytest

from scripts import ci24_dotcli as ci


def test_case_address_preserves_param_and_class():
    assert ci.case_id("tests/test_example.py::Suite::test_case[a::b]") == (
        "tests/test_example.py",
        "tests.test_example.Suite::test_case[a::b]",
    )
    assert ci.case_id("tests/test_example.py::test_case") == (
        "tests/test_example.py",
        "tests.test_example::test_case",
    )


def test_partition_is_disjoint_complete_and_deterministic():
    roster = {
        "tests/test_a.py": [f"tests.test_a::test_{i:02}" for i in range(49)],
        "tests/test_b.py": ["tests.test_b::test_case"],
    }
    groups = ci.partition(roster)
    assert len(groups) == 24 and all(groups)
    observed = [case for group in groups for cases in group.values() for case in cases]
    assert len(observed) == len(set(observed)) == 50
    assert set(observed) == {case for cases in roster.values() for case in cases}
    assert groups == ci.partition(dict(reversed(list(roster.items()))))


def test_canonical_encoding_matches_protocol():
    assert ci.canonical({"b": "é", "a": 1}) == b'{"a":1,"b":"\\u00e9"}\n'


@pytest.mark.parametrize(
    "kind", ["skipped", "failure", "error", "duplicate", "missing", "unexpected"]
)
def test_junit_rejects_invalid_roster_and_nonpassing_cases(kind):
    attrs = {"tests": "1", "errors": "0", "failures": "0", "skipped": "0"}
    suite = ET.Element("testsuite", attrs)
    case = ET.SubElement(
        suite, "testcase", {"classname": "tests.test_a", "name": "test_a"}
    )
    if kind in ("skipped", "failure", "error"):
        ET.SubElement(case, kind)
    elif kind == "duplicate":
        suite.append(case)
        suite.set("tests", "2")
    elif kind == "missing":
        suite.remove(case)
        suite.set("tests", "0")
    else:
        case.set("name", "test_extra")
    with pytest.raises(ValueError):
        ci.read_cases(ET.tostring(suite), ["tests.test_a::test_a"])


def test_aggregate_checks_exact_identity_and_all_shards(tmp_path):
    # Synthetic input is a verifier control, not a hosted qualification receipt.
    roster = {"tests/test_a.py": [f"tests.test_a::test_{i:02}" for i in range(24)]}
    identity = {"run_id": 123, "run_attempt": 2, "commit": "fixture-only"}
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    for i, group in enumerate(ci.partition(roster), 1):
        folder = incoming / ci.artifact_name(identity, f"shard-{i}")
        folder.mkdir()
        suite = ET.Element(
            "testsuite", {"tests": "1", "errors": "0", "failures": "0", "skipped": "0"}
        )
        ET.SubElement(
            suite,
            "testcase",
            dict(
                zip(
                    ("classname", "name"),
                    next(iter(group.values()))[0].split("::"),
                    strict=True,
                )
            ),
        )
        xml = ET.tostring(suite)
        (folder / "unit-1.xml").write_bytes(xml)
        (folder / "receipt.json").write_bytes(
            ci.canonical(
                {
                    "schema": 2,
                    "identity": identity,
                    "label": f"shard-{i}",
                    "status": "PASS",
                    "units": sorted(group),
                    "tests": 1,
                    "members": {"unit-1.xml": ci.digest(xml)},
                }
            )
        )
    output = tmp_path / "summary"
    ci.aggregate(incoming, output, identity, roster)
    summary = json.loads((output / "summary.json").read_bytes())
    assert summary["tests"] == 24 and summary["shards"] == 24
    assert len(summary["receipt_sha256"]) == 24
    assert not summary["device_qualified"] and not summary["release_qualified"]
    first = incoming / ci.artifact_name(identity, "shard-1") / "receipt.json"
    record = json.loads(first.read_bytes())
    record["identity"]["run_attempt"] = 1
    first.write_bytes(ci.canonical(record))
    with pytest.raises(ValueError, match="shard receipt mismatch"):
        ci.aggregate(incoming, tmp_path / "bad", identity, roster)
    first.unlink()
    with pytest.raises(FileNotFoundError):
        ci.aggregate(incoming, tmp_path / "missing", identity, roster)


def test_unregistered_dispatch_is_refused(monkeypatch):
    policy = json.loads(ci.POLICY.read_bytes())
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    with pytest.raises(ValueError, match="unreviewed CI24 event"):
        ci.identity(policy)
