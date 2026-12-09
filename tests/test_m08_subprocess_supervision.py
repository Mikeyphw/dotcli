"""Real child processes and recovery-aware subprocess supervision."""

from __future__ import annotations

import subprocess
import sys
import time

import pytest

from dotcli.cancellation import (
    CancellationToken,
    cancellation_scope,
    checkpoint,
    run_cancellable,
)
from dotcli.execution_coordinator import (
    coordinated_execution,
    execution_status,
    reconcile_execution,
)
from dotcli.subprocess_supervision import SupervisionError, SupervisionTimeout
from dotcli.web.operations_stream import OperationStreamManager
from tests.test_m06_cancellation_correctness import wait_for
from tests.test_ov09_web_backend_operation_model import _success_state


def python(code, *args):
    # These synthetic children use only the standard library. Avoid loading
    # ambient site packages and cold-cache instrumentation before the actual
    # pipe/signal exercise; production DotCLI children remain unchanged.
    return [sys.executable, "-I", "-B", "-S", "-c", code, *map(str, args)]


def test_binary_duplex_capture_preserves_exact_bytes():
    # More than a pipe buffer in both directions. The child writes before
    # consuming input; sequential write/read implementations deadlock here.
    payload = b"\x00\xff" * 100_000
    result = run_cancellable(
        python(
            "import sys; sys.stderr.buffer.write(b'e'*200000); sys.stderr.flush(); sys.stdout.buffer.write(sys.stdin.buffer.read())"
        ),
        mutating=False,
        capture_output=True,
        input=payload,
        timeout=5,
        check=True,
    )
    assert result.stdout == payload and result.stderr == b"e" * 200_000


def test_text_encoding_and_universal_newlines():
    result = run_cancellable(
        python(
            "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()+b'\\r\\nx\\r')"
        ),
        mutating=False,
        input="é",
        encoding="utf-8",
        capture_output=True,
        timeout=3,
    )
    assert result.stdout == "é\nx\n" and result.stderr == ""


def test_exit_code_contract_and_redirected_file(tmp_path):
    target = tmp_path / "stdout"
    with target.open("wb") as out:
        result = run_cancellable(
            python("import sys; print('ok'); sys.exit(7)"),
            stdout=out,
            stderr=subprocess.PIPE,
            check=False,
            timeout=3,
        )
    assert (
        result.returncode == 7
        and result.stdout is None
        and target.read_bytes() == b"ok\n"
    )
    with pytest.raises(subprocess.CalledProcessError) as failure:
        run_cancellable(
            python("import sys; print('bad'); sys.exit(4)"),
            capture_output=True,
            check=True,
        )
    assert failure.value.returncode == 4 and failure.value.stdout == b"bad\n"


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_capture_limit_refuses_instead_of_truncating(stream):
    with pytest.raises(SupervisionError, match=stream + " exceeded") as failure:
        run_cancellable(
            python(
                f"import sys,time; sys.{stream}.buffer.write(b'x'*100000); sys.{stream}.flush(); time.sleep(30)"
            ),
            mutating=False,
            capture_output=True,
            capture_limit=4096,
            timeout=3,
        )
    assert not failure.value.recovery_required


def test_default_deadline_applies_without_operation_token(monkeypatch):
    monkeypatch.setattr("dotcli.subprocess_supervision.DEFAULT_TIMEOUT", 1.0)
    start = time.monotonic()
    with pytest.raises(SupervisionTimeout) as failure:
        run_cancellable(
            python("import sys,time; print('started',flush=True); time.sleep(30)"),
            capture_output=True,
            mutating=False,
        )
    assert failure.value.output == b"started\n"
    assert not failure.value.recovery_required
    assert time.monotonic() - start < 5


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan")])
def test_invalid_deadline_refuses_before_spawn(tmp_path, timeout):
    target = tmp_path / "spawned"
    with pytest.raises(ValueError, match="finite and positive"):
        run_cancellable(
            python(
                "from pathlib import Path; import sys; Path(sys.argv[1]).touch()",
                target,
            ),
            timeout=timeout,
        )
    assert not target.exists()


def test_explicit_interactive_can_exceed_default_deadline(monkeypatch):
    monkeypatch.setattr("dotcli.subprocess_supervision.DEFAULT_TIMEOUT", 0.01)
    result = run_cancellable(
        python("import time; time.sleep(.15); print('ok')"),
        interactive=True,
        mutating=False,
        capture_output=True,
        text=True,
    )
    assert result.stdout == "ok\n"


def test_leader_exit_cannot_release_live_same_group_descendant(tmp_path):
    marker = tmp_path / "descendant"
    code = 'import sys,time,signal; from pathlib import Path; signal.signal(signal.SIGTERM,signal.SIG_IGN); p=Path(sys.argv[1]); exec(\'while True:\\n with p.open("a") as f: f.write("x")\\n time.sleep(.01)\')'
    leader = "import sys,subprocess,time; from pathlib import Path; subprocess.Popen([sys.executable,'-I','-B','-S','-c',sys.argv[2],sys.argv[1]],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); p=Path(sys.argv[1]); deadline=time.monotonic()+3; exec('while not p.exists() and time.monotonic()<deadline: time.sleep(.01)')"
    with pytest.raises(SupervisionError, match="active descendant") as failure:
        run_cancellable(python(leader, marker, code), timeout=5, capture_output=True)
    assert failure.value.recovery_required and marker.exists()
    size = marker.stat().st_size
    time.sleep(0.1)
    assert marker.stat().st_size == size


def test_supervisor_stops_group_when_leader_exits_with_inherited_pipe(tmp_path):
    marker = tmp_path / "descendant"
    code = 'import sys,time,signal; from pathlib import Path; signal.signal(signal.SIGTERM,signal.SIG_IGN); p=Path(sys.argv[1]); exec(\'while True:\\n with p.open("a") as f: f.write("x")\\n time.sleep(.01)\')'
    leader = "import sys,subprocess,time; from pathlib import Path; subprocess.Popen([sys.executable,'-I','-B','-S','-c',sys.argv[2],sys.argv[1]]); p=Path(sys.argv[1]); deadline=time.monotonic()+3; exec('while not p.exists() and time.monotonic()<deadline: time.sleep(.01)')"
    with pytest.raises(SupervisionError, match="active descendant"):
        run_cancellable(python(leader, marker, code), timeout=4, capture_output=True)
    size = marker.stat().st_size
    time.sleep(0.1)
    assert marker.stat().st_size == size


def test_abnormal_signal_exit_requires_reconciliation():
    with pytest.raises(SupervisionError, match="terminated by signal") as failure:
        run_cancellable(
            python("import os,signal; os.kill(os.getpid(),signal.SIGKILL)"), check=False
        )
    assert failure.value.recovery_required


def test_caught_mutating_timeout_blocks_next_command_and_keeps_lease(tmp_path):
    target = tmp_path / "must-not-run"
    with (
        cancellation_scope(CancellationToken()),
        pytest.raises(SupervisionTimeout),
        coordinated_execution("cli", "git pull"),
    ):
        try:
            run_cancellable(python("import time; time.sleep(20)"), timeout=0.15)
        except subprocess.TimeoutExpired:
            pass
        with pytest.raises(SupervisionTimeout):
            checkpoint()
        with pytest.raises(SupervisionTimeout):
            run_cancellable(
                python(
                    "import sys; from pathlib import Path; Path(sys.argv[1]).touch()",
                    target,
                )
            )
    assert not target.exists()
    state = execution_status()
    assert state["status"] == "recovery-required"
    assert reconcile_execution(state["operation"]["id"])["status"] == "reconciled"


def test_readonly_timeout_does_not_poison_operation_token():
    with cancellation_scope(CancellationToken()):
        with pytest.raises(subprocess.TimeoutExpired):
            run_cancellable(
                python("import time; time.sleep(10)"), mutating=False, timeout=0.1
            )
        checkpoint()
        assert (
            run_cancellable(
                python("print('ok')"), capture_output=True, mutating=False
            ).stdout
            == b"ok\n"
        )


def test_web_caught_timeout_cannot_publish_success(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH",
        tmp_path / "history.json",
    )
    manager = OperationStreamManager()

    def runner(emit):
        try:
            run_cancellable(python("import time; time.sleep(10)"), timeout=0.1)
        except subprocess.TimeoutExpired:
            return _success_state()
        pytest.fail("expected deadline")

    job = manager.start_job(
        action="rsync-exec",
        scope="alpha",
        dry_run=False,
        selected_hosts=["alpha"],
        runner=runner,
    )
    wait_for(lambda: not job.terminal_pending)
    assert job.status == "recovery-required"
    assert execution_status()["status"] == "recovery-required"
    manager.acknowledge_recovery(job.job_id)
    assert execution_status()["status"] == "idle"


def test_group_options_refused_before_spawn():
    with pytest.raises(ValueError, match="ownership options"):
        run_cancellable(python("raise SystemExit(0)"), start_new_session=True)


def test_lost_group_leader_binding_never_signals_numeric_group(monkeypatch):
    from dotcli import subprocess_supervision as supervisor

    signals = []

    def lost(*args):
        raise ChildProcessError("simulated external reaper")

    monkeypatch.setattr(supervisor, "_exited", lost)
    monkeypatch.setattr(supervisor.os, "killpg", lambda *args: signals.append(args))
    with pytest.raises(SupervisionError, match="ownership was lost") as failure:
        run_cancellable(python("pass"), capture_output=True, timeout=3)
    assert failure.value.recovery_required and not signals


def test_direct_coordinator_retains_caught_timeout_without_prior_token():
    with (
        pytest.raises(SupervisionTimeout),
        coordinated_execution("web", "symlinks-apply"),
    ):
        try:
            run_cancellable(python("import time; time.sleep(10)"), timeout=0.15)
        except subprocess.TimeoutExpired:
            pass
    status = execution_status()
    assert status["status"] == "recovery-required"
    reconcile_execution(status["operation"]["id"])


def test_invalid_text_encoding_refuses_before_spawn(tmp_path):
    target = tmp_path / "spawned"
    with pytest.raises(LookupError):
        run_cancellable(
            python(
                "import sys; from pathlib import Path; Path(sys.argv[1]).touch()",
                target,
            ),
            encoding="dotcli-nonexistent-encoding",
            capture_output=True,
        )
    assert not target.exists()


def test_readonly_and_batch_transport_group_even_from_terminal_token():
    from dotcli.rsync import _run_transport_command

    code = "import os; print(os.getpgrp()==os.getpid())"
    with cancellation_scope(CancellationToken(interactive=True)):
        result = run_cancellable(
            python(code), mutating=False, capture_output=True, text=True
        )
        assert result.stdout == "True\n"
        transport = _run_transport_command(python(code), host="alpha", timeout=3)
        assert transport.ok and transport.stdout == "True\n"
        terminal = run_cancellable(
            python(code), mutating=True, capture_output=True, text=True
        )
        assert terminal.stdout == "False\n"
