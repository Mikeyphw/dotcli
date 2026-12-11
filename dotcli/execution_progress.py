"""Private, interface-independent progress for coordinated operations.

Only operation kinds, stage sizes and bounded counters are persisted. Host
names, command arguments, outputs and credentials never enter this contract.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable

from .cancellation import checkpoint

# Local actions that can contain multiple separately committed work units.
LOCAL_ACTIONS = frozenset(
    {
        "generate",
        "reconcile",
        "apply",
        "host-add",
        "host-remove",
        "host-edit",
        "tool-add",
        "tool-edit",
        "tool-remove",
        "config-split-dotclirc",
        "prune",
        "bin-checklist",
        "completion-checklist",
        "tool-checklist",
        "alias-checklist",
        "env-checklist",
        "function-checklist",
        "tool-enable",
        "tool-disable",
        "tool-toggle",
        "tool-install",
        "tool-uninstall",
        "tool-update",
        "tool-sync-init",
        "zsh-render",
        "env-secrets-migrate",
        "env-secrets-rotate",
        "env-secrets-contain",
    }
)

# Explicit families, not a permissive fallback for arbitrary command names.
LOCAL_ACTIONS |= frozenset(
    f"{family}-{action}"
    for family, actions in {
        "bin": "add import edit remove move rename enable disable toggle backup restore",
        "completion": "add edit remove move rename enable disable toggle generate",
        "alias": "add edit remove move rename enable disable toggle",
        "env": "add edit remove move rename enable disable toggle",
        "function": "add edit remove move rename enable disable toggle",
        "zsh-sources": "order phase move normalize",
        "zsh-mode": "set",
        "zsh-hook": "install remove",
        "zsh-completion": "install",
        "zsh-plugins": "add remove move order lucid lazy phase enable disable toggle checklist",
        "zsh-groups": "add remove rename order enable disable toggle checklist",
    }.items()
    for action in actions.split()
)

ACTIONS = LOCAL_ACTIONS | frozenset(
    {
        "git-push",
        "git-pull",
        "git-resolve",
        "git-continue",
        "rsync-sync",
        "rsync-exec",
        "symlinks-apply",
    }
)
COUNTERS = ("started", "succeeded", "failed", "interrupted")
MAX_UNITS = 100_000
MAX_EVENTS = 12

_sink: ContextVar[Callable | None] = ContextVar("dotcli_progress_sink", default=None)


def cli_contract_action(args) -> str | None:
    command = getattr(args, "command", None)
    action = f"{command}-{getattr(args, f'{command}_command', None)}"
    if command in {"generate", "apply", "prune", "reconcile"}:
        action = command
    elif action == "env-secrets":
        action += f"-{getattr(args, 'secret_storage_command', None)}"
    elif command == "zsh":
        nested_prefix = action.replace("-", "_")
        nested = getattr(args, f"{nested_prefix}_command", None)
        if nested:
            action += f"-{nested}"
        elif action == "zsh-mode":
            action += "-set"
    if action == "symlinks-create":
        return "symlinks-apply"
    return action if action in ACTIONS else None


def initial_contract(action: str) -> dict:
    if action not in ACTIONS:
        raise ValueError("Unsupported execution contract action.")
    return {"action": action, "stages": [], "events": [], "sequence": 0}


def valid_contract(value: object) -> bool:
    if not isinstance(value, dict) or set(value) != {
        "action",
        "stages",
        "events",
        "sequence",
    }:
        return False
    if value["action"] not in ACTIONS:
        return False
    stages, events, sequence = value["stages"], value["events"], value["sequence"]
    if (
        not isinstance(stages, list)
        or len(stages) > 2
        or not isinstance(events, list)
        or len(events) > MAX_EVENTS
    ):
        return False
    if type(sequence) is not int or not 0 <= sequence <= 4 * MAX_UNITS + 1:
        return False
    kinds = []
    for stage in stages:
        if (
            not isinstance(stage, dict)
            or set(stage) != {"kind", "planned", *COUNTERS}
            or stage["kind"] not in {"local", "remote"}
        ):
            return False
        if any(
            type(stage[key]) is not int or not 0 <= stage[key] <= MAX_UNITS
            for key in ("planned", *COUNTERS)
        ):
            return False
        if (
            not 0 < stage["planned"]
            or stage["started"] > stage["planned"]
            or sum(stage[k] for k in COUNTERS[1:]) > stage["started"]
        ):
            return False
        kinds.append(stage["kind"])
    if len(kinds) != len(set(kinds)):
        return False
    if value["action"].startswith("rsync-") and kinds not in ([], ["remote"]):
        return False
    if value["action"] in LOCAL_ACTIONS | {
        "git-resolve",
        "git-continue",
        "symlinks-apply",
    } and kinds not in (
        [],
        ["local"],
    ):
        return False
    if value["action"] == "git-push" and kinds not in (
        [],
        ["local"],
        ["local", "remote"],
    ):
        return False
    if value["action"] == "git-pull" and kinds not in (
        [],
        ["local"],
        ["remote", "local"],
    ):
        return False
    if value["action"] not in LOCAL_ACTIONS | {"symlinks-apply"} and any(
        s["kind"] == "local" and s["planned"] != 1 for s in stages
    ):
        return False
    if sequence != (1 if stages else 0) + sum(
        sum(s[k] for k in COUNTERS) for s in stages
    ):
        return False
    if len(events) != min(sequence, MAX_EVENTS):
        return False
    for index, event in enumerate(events, sequence - len(events) + 1):
        if (
            not isinstance(event, dict)
            or set(event) != {"sequence", "type", "stage"}
            or type(event["sequence"]) is not int
            or event["sequence"] != index
        ):
            return False
        if event["type"] == "planned":
            if index != 1 or event["stage"] is not None:
                return False
        elif event["type"] not in COUNTERS or event["stage"] not in kinds:
            return False
    return True


def transition(contract: dict, event: str, payload) -> None:
    if event == "planned":
        if contract["stages"] or not payload:
            raise ValueError("Execution plan has already been declared or is empty.")
        contract["stages"] = [
            dict(kind=kind, planned=count, **dict.fromkeys(COUNTERS, 0))
            for kind, count in payload
            if count
        ]
        stage_kind = None
    else:
        stage_kind = payload
        stages = contract["stages"]
        stage = next((s for s in stages if s["kind"] == stage_kind), None)
        if stage is None or event not in COUNTERS:
            raise ValueError("Execution progress is outside the declared plan.")
        completed = sum(stage[k] for k in COUNTERS[1:])
        if event == "started":
            if (
                stage["started"] != completed
                or stage["started"] >= stage["planned"]
                or any(
                    s["started"] != s["planned"]
                    or sum(s[k] for k in COUNTERS[1:]) != s["planned"]
                    for s in stages[: stages.index(stage)]
                )
            ):
                raise ValueError("Execution progress is out of sequence.")
        elif stage["started"] != completed + 1:
            raise ValueError("No active unit can be completed.")
        stage[event] += 1
    contract["sequence"] += 1
    contract["events"].append(
        {"sequence": contract["sequence"], "type": event, "stage": stage_kind}
    )
    del contract["events"][:-MAX_EVENTS]
    if not valid_contract(contract):
        raise ValueError("Invalid execution progress transition.")


@contextmanager
def progress_scope(sink: Callable | None):
    marker = _sink.set(sink)
    try:
        yield
    finally:
        _sink.reset(marker)


def declare_plan(*stages: tuple[str, int]) -> None:
    sink = _sink.get()
    if sink is not None:
        sink("planned", stages)


def execute_unit(kind: str, call: Callable, *, succeeded: Callable = bool):
    """Report actual work boundaries, not guessed success or remote effects."""
    sink = _sink.get()
    if sink is None:
        return call()
    checkpoint()
    sink("started", kind)
    try:
        # A composite unit owns its nested operations; do not append another
        # plan to the parent receipt or report a nested transaction twice.
        with progress_scope(None):
            result = call()
        outcome = "succeeded" if succeeded(result) else "failed"
    except BaseException:
        # A raised call may have partially mutated; never infer completion.
        sink("interrupted", kind)
        raise
    sink(outcome, kind)
    return result


def local_unit(call: Callable, *args, **kwargs):
    """One local work boundary; normal return is completion, including None.

    Used only for functions whose failure contract is an exception. An atomic
    transaction is a single unit, not separate speculative pre-commit effects.
    """
    return execute_unit(
        "local", lambda: call(*args, **kwargs), succeeded=lambda _: True
    )


def local_operation(call: Callable, *args, **kwargs):
    declare_plan(("local", 1))
    return local_unit(call, *args, **kwargs)
