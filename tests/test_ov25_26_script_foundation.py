from dotcli.script_results import ScriptResult
from dotcli.script_runtime import ScriptRequest

def test_result_contract():
    assert ScriptResult.success(changed=True).exit_code == 0
    assert ScriptResult.failure('x').exit_code == 1

def test_dry_run_request_preserves_argv():
    r=ScriptRequest.parse(['echo','hello world'], dry_run=True)
    assert r.argv == ('echo','hello world')
    assert r.shell_preview() == "echo 'hello world'"
