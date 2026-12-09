"""DotCLI CI24 v2 producer. Devtool independently verifies its evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "config/delivery-ci24.json"
ROSTER = ROOT / "config/ci24-pytest-roster.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    # Match the reviewed v2 receiver canonical encoding exactly.
    return (
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
        + "\n"
    ).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def case_id(nodeid):
    path, sep, rest = nodeid.partition("::")
    require(
        sep and path.startswith("tests/") and path.endswith(".py"),
        "unexpected pytest node ID",
    )
    # Pytest's JUnit address keeps parametrization (including :: in a parameter)
    # on the final name, and dot-joins file/class components.
    base, bracket, params = rest.partition("[")
    names = base.split("::")
    return (
        path,
        ".".join([path[:-3].replace("/", "."), *names[:-1]])
        + "::"
        + names[-1]
        + bracket
        + params,
    )


def collect():
    import pytest

    class Collector:
        def __init__(self):
            self.items = []

        def pytest_collection_finish(self, session):
            self.items = [item.nodeid for item in session.items]

    collector = Collector()
    result = pytest.main(
        ["--collect-only", "-q", str(ROOT / "tests")], plugins=[collector]
    )
    require(result == 0, "pytest collection failed")
    roster, nodes = {}, {}
    for node in collector.items:
        path, case = case_id(node)
        require(case not in nodes, "duplicate pytest identity")
        nodes[case] = node
        roster.setdefault(path, []).append(case)
    roster = {path: sorted(cases) for path, cases in sorted(roster.items())}
    files = {str(p.relative_to(ROOT)) for p in (ROOT / "tests").rglob("test_*.py")}
    require(
        set(roster) == files and len(nodes) >= 24, "incomplete source test inventory"
    )
    return roster, nodes


def partition(roster):
    groups = [{} for _ in range(24)]
    for i, (case, path) in enumerate(
        sorted((case, path) for path, cases in roster.items() for case in cases)
    ):
        groups[i % 24].setdefault(path, []).append(case)
    require(all(groups), "empty CI24 shard")
    return groups


def identity(policy):
    event = os.environ["GITHUB_EVENT_NAME"]
    route = policy["routes"].get(event)
    require(route is not None, "unreviewed CI24 event")
    payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    repo = os.environ["GITHUB_REPOSITORY"].casefold()
    require(
        repo == policy["repository"].casefold()
        and payload["repository"]["id"] == policy["repository_id"],
        "repository identity mismatch",
    )
    if event == "pull_request":
        pr = payload["pull_request"]
        require(
            pr["head"]["repo"]["id"] == policy["repository_id"],
            "foreign PR head is not admitted",
        )
        commit, branch, number = pr["head"]["sha"], pr["head"]["ref"], pr["number"]
    else:
        commit, branch, number = (
            os.environ["GITHUB_SHA"],
            os.environ["GITHUB_REF_NAME"],
            None,
        )
    require(
        git("rev-parse", "HEAD") == commit
        and not git("status", "--porcelain", "--untracked-files=all"),
        "CI24 checkout differs from exact clean head",
    )
    workflow_path = ".github/workflows/" + route["workflow"]
    # The authenticated native receiver rechecks workflow ID and path against GitHub.
    require(
        os.environ["GITHUB_WORKFLOW_REF"]
        .casefold()
        .startswith((policy["repository"] + "/" + workflow_path + "@").casefold()),
        "workflow path mismatch",
    )
    return {
        "repository": repo,
        "repository_id": policy["repository_id"],
        "commit": commit,
        "tree": git("rev-parse", "HEAD^{tree}"),
        "workflow_id": route["workflow_id"],
        "workflow_path": workflow_path,
        "event": event,
        "branch": branch,
        "pr_number": number,
        "run_id": int(os.environ["GITHUB_RUN_ID"]),
        "run_attempt": int(os.environ["GITHUB_RUN_ATTEMPT"]),
        "policy_sha256": digest(POLICY.read_bytes()),
    }


def read_cases(raw, expected):
    require(
        b"<!DOCTYPE" not in raw.upper() and b"<!ENTITY" not in raw.upper(), "unsafe XML"
    )
    root = ET.fromstring(raw)
    suites = (
        [root]
        if root.tag == "testsuite"
        else list(root) if root.tag == "testsuites" else []
    )
    require(suites and all(s.tag == "testsuite" for s in suites), "invalid JUnit root")
    cases = {}
    for suite in suites:
        items = suite.findall("testcase")
        require(
            suite.get("tests") == str(len(items))
            and all(suite.get(k) == "0" for k in ("errors", "failures", "skipped")),
            "nonpassing or incomplete JUnit suite",
        )
        for case in items:
            require(
                not any(x.tag in ("failure", "error", "skipped") for x in case.iter()),
                "nonpassing test",
            )
            key = case.get("classname", "") + "::" + case.get("name", "")
            require(key not in cases, "duplicate JUnit case")
            cases[key] = case
    require(set(cases) == set(expected), "JUnit inventory differs")
    return cases


def write_shard(output, identity_value, number, group, nodes):
    expected = sorted(case for cases in group.values() for case in cases)
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="dotcli-ci24-") as temp:
        xml = Path(temp) / "pytest.xml"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-o",
                "junit_family=xunit2",
                "--junitxml",
                str(xml),
                *[nodes[c] for c in expected],
            ],
            cwd=ROOT,
            check=True,
        )
        cases = read_cases(xml.read_bytes(), expected)
    members = {}
    for i, unit in enumerate(sorted(group), 1):
        # Split actual successful testcase elements by committed source unit.
        suite = ET.Element(
            "testsuite",
            {
                "tests": str(len(group[unit])),
                "errors": "0",
                "failures": "0",
                "skipped": "0",
            },
        )
        for case in group[unit]:
            suite.append(cases[case])
        raw = ET.tostring(suite, encoding="utf-8", xml_declaration=True)
        name = f"unit-{i}.xml"
        (output / name).write_bytes(raw)
        members[name] = digest(raw)
    receipt = {
        "schema": 2,
        "identity": identity_value,
        "label": f"shard-{number}",
        "status": "PASS",
        "units": sorted(group),
        "tests": len(expected),
        "members": members,
    }
    (output / "receipt.json").write_bytes(canonical(receipt))


def artifact_name(identity_value, label):
    return f"ci24-v2-{identity_value['run_id']}-{identity_value['run_attempt']}-{label}"


def aggregate(input_dir, output, identity_value, roster):
    groups = partition(roster)
    expected_names = {artifact_name(identity_value, f"shard-{i}") for i in range(1, 25)}
    require(
        {p.name for p in input_dir.iterdir()} == expected_names,
        "missing or extra shard evidence",
    )
    receipts, total = {}, 0
    for number, group in enumerate(groups, 1):
        name = artifact_name(identity_value, f"shard-{number}")
        folder = input_dir / name
        raw = (folder / "receipt.json").read_bytes()
        members = {}
        for i, unit in enumerate(sorted(group), 1):
            member = f"unit-{i}.xml"
            data = (folder / member).read_bytes()
            read_cases(data, group[unit])
            members[member] = digest(data)
        require(
            {p.name for p in folder.iterdir()} == {"receipt.json", *members},
            "unexpected shard members",
        )
        count = sum(map(len, group.values()))
        require(
            json.loads(raw)
            == {
                "schema": 2,
                "identity": identity_value,
                "label": f"shard-{number}",
                "status": "PASS",
                "units": sorted(group),
                "tests": count,
                "members": members,
            },
            "shard receipt mismatch",
        )
        receipts[name] = digest(raw)
        total += count
    output.mkdir(parents=True, exist_ok=False)
    summary = {
        "schema": 2,
        "identity": identity_value,
        "status": "PASS",
        "shards": 24,
        "tests": total,
        "supplemental_tests": 0,
        "inventory_sha256": digest(canonical(roster)),
        "receipt_sha256": receipts,
        "device_qualified": False,
        "release_qualified": False,
    }
    (output / "summary.json").write_bytes(canonical(summary))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    capture = sub.add_parser("collect")
    capture.add_argument("--output", type=Path, required=True)
    shard = sub.add_parser("shard")
    shard.add_argument("--number", type=int, choices=range(1, 25), required=True)
    shard.add_argument("--output", type=Path, required=True)
    summary = sub.add_parser("aggregate")
    summary.add_argument("--input", type=Path, required=True)
    summary.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "collect":
        roster, _ = collect()
        args.output.write_bytes(canonical(roster))
        return
    policy = json.loads(POLICY.read_bytes())
    ident = identity(policy)
    roster = json.loads(ROSTER.read_bytes())
    if args.action == "shard":
        actual, nodes = collect()
        require(
            actual == roster,
            "actual collected pytest inventory differs from committed roster",
        )
        write_shard(
            args.output, ident, args.number, partition(roster)[args.number - 1], nodes
        )
    else:
        aggregate(args.input, args.output, ident, roster)


if __name__ == "__main__":
    main()
