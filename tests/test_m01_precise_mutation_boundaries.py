"""M01 behavioral controls: no unrelated tree snapshots or recursive rollback."""

from pathlib import Path

import pytest

from dotcli import builder
from dotcli.asset_transactions import FilesystemTransaction
from dotcli.config_io import atomic_write_text
from dotcli.services import dotclirc, host_lifecycle, hosts, symlinks
from dotcli.services.symlinks import SymlinkSpec, apply_symlink_plan
from tests.test_ov05_06_dry_run_host_transaction import _add_plan


def test_refuse_directory_parent_and_root_before_any_mutation(tmp_path):
    directory = tmp_path / "parent"
    directory.mkdir()
    leaf = directory / "keep"
    leaf.write_text("keep")
    with (
        pytest.raises(ValueError, match="Unsupported filesystem object"),
        FilesystemTransaction([directory]),
    ):
        pytest.fail("unbounded directory transaction entered")
    for root in (Path("/"), Path.home(), Path.home().parent):
        with (
            pytest.raises(ValueError, match="unbounded"),
            FilesystemTransaction([root], move_only=[root]),
        ):
            pytest.fail("protected root transaction entered")
    assert leaf.read_text() == "keep"


def test_refuse_overlapping_directory_replacement_and_child_write(tmp_path):
    root = tmp_path / "dir"
    root.mkdir()
    with (
        pytest.raises(ValueError, match="Overlapping"),
        FilesystemTransaction([root, root / "leaf"], move_only=[root]),
    ):
        pytest.fail("ambiguous transaction entered")


def test_new_parent_kept_when_unrelated_file_appears(tmp_path):
    root = tmp_path / "new" / "nested"
    owned = root / "owned"
    extra = root / "unrelated"
    with pytest.raises(RuntimeError, match="fail"), FilesystemTransaction([owned]):
        root.mkdir(parents=True)
        owned.write_text("candidate")
        extra.write_text("unrelated")
        raise RuntimeError("fail")
    assert not owned.exists()
    assert extra.read_text() == "unrelated"


def test_explicit_directory_move_never_reads_descendants(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    target = tmp_path / "target"
    target.mkdir()
    nested = target / "nested"
    nested.mkdir()
    leaf = nested / "large-file"
    leaf.write_text("existing directory contents")
    original = (target.stat().st_ino, leaf.stat().st_ino)
    read = Path.read_bytes

    def reject_reads(path):
        if path == leaf or target in path.parents:
            pytest.fail("directory descendant must not be snapshotted")
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", reject_reads)
    spec = SymlinkSpec("host", "common", "source", source, target, "dir", False, False)
    monkeypatch.setattr(
        symlinks, "dump_json", lambda *a: (_ for _ in ()).throw(OSError("late failure"))
    )
    result = apply_symlink_plan(
        {"host": [spec]}, tracking_base=tmp_path / "tracking", force=True
    )
    assert not result["ok"]
    assert "late failure" in result["errors"][0]["error"]
    assert not target.is_symlink()
    assert (target.stat().st_ino, leaf.stat().st_ino) == original
    assert leaf.read_text() == "existing directory contents"
    assert not list(tmp_path.glob("target.backup-*"))


def test_directory_rollback_preserves_backup_when_replacement_contains_unrelated_data(
    tmp_path,
):
    target = tmp_path / "target"
    target.mkdir()
    (target / "original").write_text("original")
    backup = tmp_path / "backup"
    with (
        pytest.raises(OSError, match="rollback incomplete"),
        FilesystemTransaction([target], move_only=[target]) as transaction,
    ):
        transaction.move_aside(target, backup)
        target.mkdir()
        (target / "unrelated").write_text("keep")
        raise RuntimeError("fail")
    assert (backup / "original").read_text() == "original"
    assert (target / "unrelated").read_text() == "keep"


def test_nested_commit_propagates_exact_leaves_and_backup_moves(tmp_path):
    target = tmp_path / "file"
    target.write_text("original")
    inode = target.stat().st_ino
    backup = tmp_path / "backup"
    side = tmp_path / "side"
    with (
        pytest.raises(RuntimeError, match="outer failure"),
        FilesystemTransaction([], collect_nested=True),
    ):
        with FilesystemTransaction([], collect_nested=True) as middle:
            with FilesystemTransaction([target]) as inner:
                inner.move_aside(target, backup)
                atomic_write_text(target, "candidate")
                side.write_text("unrelated")
                inner.commit()
            middle.commit()
        raise RuntimeError("outer failure")
    assert target.read_text() == "original"
    assert target.stat().st_ino == inode
    assert not backup.exists()
    assert side.read_text() == "unrelated"


def test_fragment_failure_preserves_sibling_update(tmp_path, monkeypatch):
    config_path = tmp_path / "dotclirc.yaml"
    initial = {"common": {}, "hosts": {"alpha": {"files": {}}, "beta": {"files": {}}}}
    dotclirc.save_dotclirc(initial, config_path)
    alpha = dotclirc.dotclirc_host_file("alpha", config_path)
    beta = dotclirc.dotclirc_host_file("beta", config_path)
    original = alpha.read_bytes()
    real = dotclirc.dump_yaml

    def fail(path, data):
        real(path, data)
        beta.write_text("files: {}\n# independent edit\n")
        raise OSError("write failed")

    monkeypatch.setattr(dotclirc, "dump_yaml", fail)
    with pytest.raises(OSError, match="write failed"):
        dotclirc.save_dotclirc_fragment(initial, "host", "alpha", config_path)
    assert alpha.read_bytes() == original
    assert beta.read_text().endswith("# independent edit\n")


def test_full_fragment_write_does_not_delete_new_unplanned_fragment(
    tmp_path, monkeypatch
):
    config_path = tmp_path / "dotclirc.yaml"
    dotclirc.save_dotclirc({"common": {}, "hosts": {"old": {"files": {}}}}, config_path)
    created = dotclirc.dotclirc_host_file("new", config_path)
    stale = dotclirc.dotclirc_host_file("old", config_path)
    real = dotclirc.dump_yaml

    def concurrent_write(path, data):
        real(path, data)
        created.write_text("files: {}\n# independent\n")

    monkeypatch.setattr(dotclirc, "dump_yaml", concurrent_write)
    dotclirc.save_dotclirc({"common": {}, "hosts": {}}, config_path)
    assert not stale.exists()
    assert created.read_text().endswith("# independent\n")


def test_failed_host_add_preserves_new_siblings_and_existing_fragment(
    tmp_path, monkeypatch
):
    dotfiles, manifest, config, plan = _add_plan(tmp_path)
    prior = manifest.read_bytes()
    host = dotfiles / "newhost"
    sibling = host / "private-note"
    existing_fragment = dotclirc.dotclirc_host_file("existing", config)
    original = hosts.atomic_write_text

    def fail(path, content):
        original(path, content)
        sibling.write_text("keep")
        existing_fragment.write_text("files: {}\n# independent\n")
        raise OSError("scaffold failure")

    monkeypatch.setattr(hosts, "atomic_write_text", fail)
    with pytest.raises(OSError, match="scaffold failure"):
        host_lifecycle.apply_host_add(plan)
    assert manifest.read_bytes() == prior
    assert not dotclirc.dotclirc_host_file("newhost", config).exists()
    assert existing_fragment.read_text().endswith("# independent\n")
    assert sibling.read_text() == "keep"
    assert sorted(host.iterdir()) == [sibling]


def test_scaffold_refuses_symlinked_parent_before_writes(tmp_path):
    destination = tmp_path / "outside"
    destination.mkdir()
    host = tmp_path / "alpha"
    host.mkdir()
    (host / "home_sourcing").symlink_to(destination, target_is_directory=True)
    with pytest.raises(Exception, match="Invalid scaffold parent"):
        hosts.plan_host_scaffold("alpha", dotfiles_dir=tmp_path)
    assert not list(destination.iterdir())
    assert not (host / "bin").exists()


def test_generated_cleanup_only_removes_identified_leaves(tmp_path):
    root = tmp_path / "generated"
    remote = root / "hosts" / "remote"
    remote.mkdir(parents=True)
    marked = "# Generated by dotcli. Do not edit.\n"
    (root / "current.zsh").write_text(marked)
    (remote / "ctx-user.zsh").write_text(marked)
    user = root / "user.zsh"
    user.write_text("# personal\n")
    note = remote / "note.txt"
    note.write_text(marked)
    (root / "link.zsh").symlink_to(user)
    external = tmp_path / "external"
    external.mkdir()
    (external / "ctx-user.zsh").write_text(marked)
    (root / "hosts" / "alias").symlink_to(external, target_is_directory=True)
    builder._clear_generated_shell(root)
    assert not (root / "current.zsh").exists()
    assert not (remote / "ctx-user.zsh").exists()
    assert user.read_text() == "# personal\n"
    assert note.read_text() == marked
    assert (root / "link.zsh").is_symlink()
    assert (external / "ctx-user.zsh").read_text() == marked
