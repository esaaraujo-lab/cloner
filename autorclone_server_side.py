# autorclone_server_side.py
"""Server‑side copy script for autorclone.

For each service‑account JSON listed in `manifest.json`:
  1. Add the SA email to the configured Google Group (if the group exists).
  2. Write a temporary `rclone.conf` using that SA for both source and destination.
  3. Run `rclone copy` with `--drive-server-side-across-configs` and the transfer limit defined in `config.json`.
  4. Log output to a timestamped file in the `logs/` directory.
  5. Delete the temporary config and the SA key file.
"""

import sys
import subprocess
import json
import time
from pathlib import Path
from datetime import datetime

# Ensure stdout/stderr handle UTF‑8 correctly (Windows PowerShell)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

# Load configuration – reuse utilities from autorclone.py if available
try:
    from autorclone import Config, load_json, save_json, ensure_dir
except ImportError:
    # Minimal fallback implementations
    def ensure_dir(p: Path):
        p.mkdir(parents=True, exist_ok=True)

    def load_json(p: Path, default=None):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return default if default is not None else {}

    def save_json(p: Path, data):
        p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    class Config:
        def __init__(self, path: str):
            self.path = Path(path)
            self.data = load_json(self.path, default={})
            if not self.data:
                raise RuntimeError(f"config file not found or empty: {self.path}")

        def get(self, key, default=None):
            return self.data.get(key, default)

# Paths and configuration values
BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"
config = Config(str(CONFIG_PATH))

GCLOUD_ACCOUNT = config.get("admin_account", "admin@araujo.eu.org")
SERVICE_ACCOUNTS_DIR = Path(config.get("service_accounts_dir", "service_accounts"))
MANIFEST_PATH = SERVICE_ACCOUNTS_DIR / "manifest.json"
LOG_DIR = Path(config.get("log_dir", "logs"))
ensure_dir(LOG_DIR)

# Remote identifiers (folder IDs) – keep the same IDs used by autorclone
SOURCE_REMOTE = config.get("source_remote")  # e.g. "gdrive:{folderId}"
DEST_REMOTE = config.get("dest_remote")

def parse_remote(remote_str: str):
    """Extract remote name and folder ID from a string like 'gdrive:{abcd}'."""
    if not remote_str:
        return None, None
    parts = remote_str.split(":", 1)
    name = parts[0]
    folder_id = None
    if len(parts) > 1:
        folder_id = parts[1].strip("{}")
    return name, folder_id

source_name, source_folder_id = parse_remote(SOURCE_REMOTE)
dest_name, dest_folder_id = parse_remote(DEST_REMOTE)

if not source_folder_id or not dest_folder_id:
    raise RuntimeError("source_remote or dest_remote missing folder IDs in config.json")

# Transfer limit – use value from config (e.g., "20G")
MAX_TRANSFER = config.get("max_transfer_per_sa", "20G")

while True:
    manifest = load_json(MANIFEST_PATH, default=[])
    if not manifest:
        print("[DONE] No more service‑account entries to process.")
        break

    for account in manifest:
        email = account.get("email")
        key_file = Path(account.get("key_file"))
        if not key_file.is_file():
            print(f"[WARN] Key file missing for {email}, skipping.")
            continue

        # 1. Add to Google Group (if configured and the group exists)
        group_email = config.get("google_group_email")
        if group_email:
            cmd_group = (
                f"gcloud --account={GCLOUD_ACCOUNT} identity groups memberships add "
                f"--group-email={group_email} --member-email={email}"
            )
            subprocess.run(cmd_group, shell=True, check=False)

        # 2. Write temporary rclone config for this SA
        safe_email = email.replace('@', '_').replace('.', '_')
        temp_conf_path = BASE_DIR / f"rclone_temp_{safe_email}.conf"
        conf_content = (
            "[origin]\n"
            "type = drive\n"
            f"service_account_file = {key_file}\n"
            "scope = drive\n\n"
            "[dest]\n"
            "type = drive\n"
            f"service_account_file = {key_file}\n"
            "scope = drive\n"
        )
        temp_conf_path.write_text(conf_content, encoding="utf-8")

        # 3. Build and run rclone copy command
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_path = LOG_DIR / f"server_side_{timestamp}.log"
        src = f"origin:{source_folder_id}"
        dst = f"dest:{dest_folder_id}"
        cmd = (
            f"rclone copy {src} {dst} "
            f"--config {str(temp_conf_path)} "
            "--drive-server-side-across-configs "
            f"--max-transfer {MAX_TRANSFER} "
            f"--log-file {str(log_path)} "
            "--log-level INFO"
        )
        print(f"[RUN] {email} – executing server‑side copy (limit {MAX_TRANSFER})")
        result = subprocess.run(cmd, shell=True, text=True, capture_output=True)
        if result.returncode != 0:
            print(f"[ERROR] Copy failed for {email}: {result.stderr.strip()}")
        else:
            print(f"[OK] Copy completed for {email}, log saved to {log_path}")

        # 4. Cleanup temporary config and key file
        try:
            temp_conf_path.unlink()
        except Exception as e:
            print(f"[WARN] Could not delete temp config {temp_conf_path}: {e}")
        try:
            key_file.unlink()
        except Exception as e:
            print(f"[WARN] Could not delete key file {key_file}: {e}")

        # Small pause to avoid hitting API limits
        time.sleep(2)

    # After processing the current manifest, remove it so the loop exits
    try:
        MANIFEST_PATH.unlink()
    except Exception:
        pass

print("[DONE] All service‑account copies processed.")
