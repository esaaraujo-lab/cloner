# run_cycle.py - Orchestrates share_folders and autorclone_server_side execution in a loop

"""
Automated cycle runner for the Autorclone project.

Steps per cycle:
1. Ensure all service accounts from the manifest have edit access to the source and destination
   folders by invoking `share_folders.py`.
2. Perform the server‑side copy using all available service accounts via
   `autorclone_server_side.py`.
3. If the copy completed without fatal errors, check the manifest for remaining
   accounts.  The `autorclone_server_side.py` script spawns a background thread that
   generates additional service accounts up to the configured `max_accounts`
   (default 500).  The cycle repeats until the manifest becomes empty (all work
   finished) or a non‑recoverable error occurs.

All stdout/stderr from the subprocesses are streamed to a central log file
`run_cycle.log` located in the `logs` directory.  The script exits with status 0
when the entire workflow finishes successfully.
"""

import subprocess
import json
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8')

PROJECT_ROOT = Path(__file__).parent
CONFIG_PATH = PROJECT_ROOT / "config.json"
MANIFEST_PATH = PROJECT_ROOT / "service_accounts" / "manifest.json"
LOG_FILE = PROJECT_ROOT / "logs" / "run_cycle.log"

def log(message: str) -> None:
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    LOG_FILE.parent.mkdir(exist_ok=True, parents=True)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {message}\n")
    print(message)

def run_subprocess(command: list[str]) -> int:
    """Run a command, streaming output to the central log.

    Returns the subprocess exit code.
    """
    log(f"Running: {' '.join(command)}")
    proc = subprocess.Popen(
        command,
        cwd=PROJECT_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    for line in proc.stdout:
        log(line.rstrip())
    proc.wait()
    return proc.returncode

def manifest_is_empty() -> bool:
    if not MANIFEST_PATH.exists():
        return True
    try:
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        return len(data) == 0
    except Exception as exc:
        log(f"[ERROR] Could not read manifest: {exc}")
        return True

def main() -> None:
    log("=== Autorclone automated cycle start ===")
    cycle = 0
    while True:
        cycle += 1
        log(f"--- Cycle {cycle} ---")
        # Step 1: share folders
        rc = run_subprocess([sys.executable, "share_folders.py"])
        if rc != 0:
            log(f"[FATAL] share_folders.py exited with code {rc}. Stopping cycle.")
            sys.exit(rc)

        # Step 2: server‑side copy
        rc = run_subprocess([sys.executable, "autorclone_server_side.py"])
        if rc != 0:
            log(f"[FATAL] autorclone_server_side.py exited with code {rc}. Stopping cycle.")
            sys.exit(rc)

        # Step 3: check if there is more work to do
        if manifest_is_empty():
            log("Manifest is empty – all work completed. Exiting loop.")
            break
        else:
            log("Manifest still contains accounts – starting next cycle.")
        # Small pause to avoid hammering the API in case of rapid loops
        time.sleep(5)

    log("=== Autorclone automated cycle finished successfully ===")

if __name__ == "__main__":
    main()
