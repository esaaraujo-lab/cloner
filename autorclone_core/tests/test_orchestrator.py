import builtins
import os
from pathlib import Path

import pytest

# Import the orchestrator function
from autorclone_core.orchestrator import orchestrate

# Helper to create a temporary config file
def write_temp_config(tmp_path, extra=None):
    config = {
        "source_remote": "src",
        "dest_remote": "dst",
        "service_accounts_dir": str(tmp_path / "service_accounts"),
        "log_dir": str(tmp_path / "logs"),
    }
    if extra:
        config.update(extra)
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(__import__('json').dumps(config), encoding='utf-8')
    return cfg_path

# Helper to create a minimal manifest with one pending SA
def write_temp_manifest(tmp_path, email="test@example.com"):
    manifest_dir = tmp_path / "service_accounts"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / "manifest.json"
    manifest_data = [{
        "index": 1,
        "project_id": "proj",
        "name": "test-sa",
        "email": email,
        "key_file": str(manifest_dir / "key.json"),
        "status": "pending",
    }]
    # create an empty key file (rclone will never be invoked because we stub it)
    (manifest_dir / "key.json").write_text("{}", encoding='utf-8')
    manifest_path.write_text(__import__('json').dumps(manifest_data), encoding='utf-8')
    return manifest_path

def test_orchestrator_runs_one_cycle(monkeypatch, tmp_path):
    # Write temporary config and manifest files
    cfg_path = write_temp_config(tmp_path)
    write_temp_manifest(tmp_path)
    # Stub out the copy runner so no external commands are executed
    called = {}
    def fake_run_copy_cycle(cfg, manifest):
        # Record that the function was called and that there is a pending account
        pending = manifest.pending()
        called['pending'] = pending
        # Simulate successful processing by updating status manually
        for acc in pending:
            manifest.update_status(acc['email'], 'success')
    monkeypatch.setattr('autorclone_core.copy_runner.run_copy_cycle', fake_run_copy_cycle)

    # Run orchestrator in once mode (should exit after one iteration)
    orchestrate(config_path=cfg_path, once=True, interval_seconds=1)

    # Verify that the fake runner saw the pending account and that status was updated
    assert 'pending' in called
    assert len(called['pending']) == 1
    assert called['pending'][0]['email'] == 'test@example.com'
    # Verify manifest file now shows success status
    from autorclone_core.manifest import Manifest
    manifest = Manifest()
    entry = manifest.get_by_email('test@example.com')
    assert entry is not None
    assert entry['status'] == 'success'
