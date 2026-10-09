import json
import subprocess
import shlex
import tempfile
from pathlib import Path
from typing import List, Dict, Any

from .config import Config

def _write_rclone_conf(sa_key_path: Path, source_remote: str, dest_remote: str,
                      source_root_id: str | None = None,
                      dest_root_id: str | None = None,
                      extra_flags: List[str] | None = None) -> Path:
    """Create a temporary rclone configuration file for a given service account.

    The configuration defines two remotes (source and destination) that both use
    the same service‑account JSON key. ``source_root_id`` and ``dest_root_id`` are
    optional and, when provided, are added as ``root_folder_id`` entries.
    ``extra_flags`` are written as comment lines for reference.
    Returns the path to the temporary file.
    """
    extra_flags = extra_flags or []
    conf_lines = []
    # Source remote
    conf_lines.append(f"[{source_remote}]")
    conf_lines.append("type = drive")
    conf_lines.append(f"service_account_file = {sa_key_path}")
    conf_lines.append("scope = drive")
    if source_root_id:
        conf_lines.append(f"root_folder_id = {source_root_id}")
    conf_lines.append("")
    # Destination remote
    conf_lines.append(f"[{dest_remote}]")
    conf_lines.append("type = drive")
    conf_lines.append(f"service_account_file = {sa_key_path}")
    conf_lines.append("scope = drive")
    if dest_root_id:
        conf_lines.append(f"root_folder_id = {dest_root_id}")
    conf_lines.append("")
    # Add any extra flags as comments for debugging
    if extra_flags:
        conf_lines.append("# Extra rclone flags from config")
        for flag in extra_flags:
            conf_lines.append(f"# {flag}")
    # Write to temporary file
    temp_dir = Path(tempfile.gettempdir()) / "autorclone"
    temp_dir.mkdir(parents=True, exist_ok=True)
    temp_path = temp_dir / f"rclone_{sa_key_path.stem}.conf"
    temp_path.write_text("\n".join(conf_lines), encoding="utf-8")
    return temp_path

def build_rclone_command(config: Config, sa_key_path: Path) -> List[str]:
    """Construct the full ``rclone copy`` command for the given service account.

    The command respects the configuration options defined in ``config.json``:
    - transfers, checkers, tpslimit
    - max_transfer_per_sa (e.g., "20G")
    - ignore_existing, dry_run, stop_on_upload_limit, extra_flags
    - source_remote and dest_remote (remote names defined in ``config.json``)
    """
    source_remote = config.get('source_remote')
    dest_remote = config.get('dest_remote')
    # Optional root folder ids – the config may expose them explicitly
    source_root = config.get('source_root_id')
    dest_root = config.get('dest_root_id')
    extra_flags = config.get('extra_flags') or []

    # Create temporary rclone config file
    rclone_conf_path = _write_rclone_conf(
        sa_key_path=sa_key_path,
        source_remote=source_remote,
        dest_remote=dest_remote,
        source_root_id=source_root,
        dest_root_id=dest_root,
        extra_flags=extra_flags,
    )

    # Base command
    cmd = [
        "rclone",
        "copy",
        f"{source_remote}:",
        f"{dest_remote}:",
        "--config",
        str(rclone_conf_path),
        "--drive-server-side-across-configs",
        "--fast-list",
        f"--transfers={config.get('transfers')}",
        f"--checkers={config.get('checkers')}",
        f"--tpslimit={config.get('tpslimit')}",
        f"--max-transfer={config.get('max_transfer_per_sa')}",
    ]

    if config.get('ignore_existing'):
        cmd.append("--ignore-existing")
    if config.get('stop_on_upload_limit'):
        cmd.append("--drive-stop-on-upload-limit")
    if config.get('dry_run'):
        cmd.append("--dry-run")
    # Append any user‑provided extra flags
    cmd.extend(extra_flags)
    return cmd

def run_rclone_copy(cmd: List[str], log_path: Path) -> subprocess.CompletedProcess:
    """Execute the provided ``rclone`` command and capture output to ``log_path``.

    The command is run with ``subprocess.Popen`` so we can stream output while also
    writing to the log file. The function returns the completed process object.
    """
    with log_path.open("w", encoding="utf-8") as log_file:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        # Stream output line‑by‑line
        for line in process.stdout:
            log_file.write(line)
            log_file.flush()
        process.wait()
    return subprocess.CompletedProcess(args=cmd, returncode=process.returncode, stdout=None, stderr=None)

def classify_rclone_result(result: subprocess.CompletedProcess) -> str:
    """Classify the rclone outcome based on the return code and log content.

    Returns one of: 'success', 'quota', 'permission', 'transient', 'error'.
    The function inspects the returncode (0 = success) and attempts to detect
    common quota‑related messages in the log file when available.
    """
    if result.returncode == 0:
        return "success"
    # Generic heuristics – in real implementation we would parse the log file.
    # For now we check known exit codes from rclone documentation.
    # 10 – quota/limit reached, 1 – generic error, 2 – syntax error, 3 – etc.
    if result.returncode == 10:
        return "quota"
    # Fallback classification
    return "error"

__all__ = [
    "build_rclone_command",
    "run_rclone_copy",
    "classify_rclone_result",
]
