# autorclone_server_side.py
"""Server‑side copy script for autorclone.

For each service‑account JSON already created (manifest.json):
  1. Add the SA email to the configured Google Group (if the group exists).
  2. Write a temporary rclone.conf using that SA for both source and destination.
  3. Run `rclone copy` with `--drive-server-side-across-configs` and `--max-transfer 20G`.
  4. Log output to logs/sa_<email>.log.
  5. Delete the temporary config and the SA key file.

The script runs without `--dry-run`; it performs real copies.
"""

import sys
import subprocess
import json
import time
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8')

# Load configuration (reuse same Config class from autorclone.py if available)
try:
    from autorclone import Config, load_json, save_json, ensure_dir
except ImportError:
    # Minimal fallback if imported module not available
    def ensure_dir(p):
        Path(p).mkdir(parents=True, exist_ok=True)
    def load_json(p, default=None):
        try:
            return json.loads(Path(p).read_text(encoding="utf-8"))
        except Exception:
            return default if default is not None else {}
    def save_json(p, data):
        Path(p).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    class Config:
        def __init__(self, path):
            self.path = Path(path)
            self.data = load_json(self.path, default={})
            if not self.data:
                raise RuntimeError(f"config file not found or empty: {self.path}")
        def get(self, key, default=None):
            return self.data.get(key, default)

# Paths
BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"
config = Config(str(CONFIG_PATH))

GCLOUD_ACCOUNT = "araujoelron@gmail.com"  # same as in autorclone.py
SERVICE_ACCOUNTS_DIR = Path(config.get("service_accounts_dir", "service_accounts"))
MANIFEST_PATH = SERVICE_ACCOUNTS_DIR / "manifest.json"
LOG_DIR = Path(config.get("log_dir", "logs"))
ensure_dir(LOG_DIR)

# Remote identifiers (folder IDs) – keep the same IDs used by autorclone
SOURCE_REMOTE = config.get("source_remote")  # e.g. "gdrive:{folderId}"
DEST_REMOTE = config.get("dest_remote")

def parse_remote(remote_str):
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

# Helper to check if a Google Group exists
def group_exists(group_email: str) -> bool:
    cmd = f"gcloud --account={GCLOUD_ACCOUNT} identity groups describe {group_email}"
    result = subprocess.run(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return result.returncode == 0

while True:
    # Load manifest of existing service accounts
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

        # 1. Add to Google Group (if configured and group exists)
        group_email = config.get("google_group_email")
        if group_email and group_exists(group_email):
            cmd_group = (
                f"gcloud --account={GCLOUD_ACCOUNT} identity groups memberships add "
                f"--group-email={group_email} --member-email={email}"
            )
            subprocess.run(cmd_group, shell=True, check=False)
        else:
            if group_email:
                print(f"[INFO] Google Group {group_email} not found – skipping group add for {email}.")

        # 2. Write temporary rclone config for this SA
        safe_email = email.replace('@', '_').replace('.', '_')
        temp_conf_path = BASE_DIR / f"rclone_temp_{safe_email}.conf"
        conf_content = (
            f"[origin]\n"
            f"type = drive\n"
            f"service_account_file = {key_file}\n"
            f"scope = drive\n\n"
            f"[dest]\n"
            f"type = drive\n"
            f"service_account_file = {key_file}\n"
            f"scope = drive\n"
        )
        temp_conf_path.write_text(conf_content, encoding="utf-8")

        # 3. Build and run rclone copy command
        log_path = LOG_DIR / f"sa_{safe_email}.log"
        src = f"origin:{source_folder_id}:"
        dst = f"dest:{dest_folder_id}:"
        cmd = (
            f"rclone copy {src} {dst} "
            f"--config {str(temp_conf_path)} "
            f"--drive-server-side-across-configs "
            f"--max-transfer 20G "
            f"--log-file {str(log_path)} "
            f"--log-level INFO"
        )
        print(f"[RUN] {email} - executing server-side copy (~20 GB limit)")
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

    # After processing all entries, delete the manifest to avoid re‑processing
    try:
        MANIFEST_PATH.unlink()
    except Exception:
        pass
    # Loop will exit because manifest is now empty

print("[DONE] All service‑account copies processed.")
"""Server‑side copy script for autorclone.

For each service‑account JSON already created (manifest.json):
  1. Add the SA email to the configured Google Group.
  2. Write a temporary rclone.conf using that SA for *both* source and destination.
  3. Run `rclone copy` with `--drive-server-side-across-configs` and `--max-transfer 20G`.
  4. Log output to logs/sa_<email>.log.
  5. Delete the temporary config and the SA key file.

This script runs without `--dry-run`; it performs real copies.
"""

import subprocess
import json
import time
from pathlib import Path

# Load configuration (reuse same Config class from autorclone.py if available)
try:
    from autorclone import Config, load_json, save_json, ensure_dir
except ImportError:
    # Minimal fallback if imported module not available
    def ensure_dir(p):
        Path(p).mkdir(parents=True, exist_ok=True)
    def load_json(p, default=None):
        try:
            return json.loads(Path(p).read_text(encoding="utf-8"))
        except Exception:
            return default if default is not None else {}
    def save_json(p, data):
        Path(p).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    class Config:
        def __init__(self, path):
            self.path = Path(path)
            self.data = load_json(self.path, default={})
            if not self.data:
                raise RuntimeError(f"config file not found or empty: {self.path}")
        def get(self, key, default=None):
            return self.data.get(key, default)

# Paths
BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"
config = Config(str(CONFIG_PATH))

GCLOUD_ACCOUNT = "araujoelron@gmail.com"  # same as in autorclone.py
SERVICE_ACCOUNTS_DIR = Path(config.get("service_accounts_dir", "service_accounts"))
MANIFEST_PATH = SERVICE_ACCOUNTS_DIR / "manifest.json"
LOG_DIR = Path(config.get("log_dir", "logs"))
ensure_dir(LOG_DIR)

# Remote identifiers (folder IDs) – keep the same IDs used by autorclone
SOURCE_REMOTE = config.get("source_remote")  # e.g. "gdrive:{folderId}"
DEST_REMOTE = config.get("dest_remote")

def parse_remote(remote_str):
    """Extract remote name and folder ID from a string like 'gdrive:{abcd}'."""
    if not remote_str:
        return None, None
    parts = remote_str.split(":", 1)
    name = parts[0]
    folder_id = None
    if len(parts) > 1:
        # Remove surrounding braces if present
        folder_id = parts[1].strip("{}")
    return name, folder_id

source_name, source_folder_id = parse_remote(SOURCE_REMOTE)
dest_name, dest_folder_id = parse_remote(DEST_REMOTE)

if not source_folder_id or not dest_folder_id:
    raise RuntimeError("source_remote or dest_remote missing folder IDs in config.json")

# Load manifest of existing service accounts
manifest = load_json(MANIFEST_PATH, default=[])

for account in manifest:
    email = account.get("email")
    key_file = Path(account.get("key_file"))
    if not key_file.is_file():
        print(f"[WARN] Key file missing for {email}, skipping.")
        continue

    # 1. Add to Google Group (if configured)
    group_email = config.get("google_group_email")
    if group_email:
        cmd_group = (
            f"gcloud --account={GCLOUD_ACCOUNT} identity groups memberships add "
            f"--group-email={group_email} --member-email={email}"
        )
        subprocess.run(cmd_group, shell=True, check=False)

    # 2. Write temporary rclone config for this SA
    temp_conf_path = BASE_DIR / f"rclone_temp_{email.replace('@', '_').replace('.', '_')}.conf"
    conf_content = (
        f"[origin]\n"
        f"type = drive\n"
        f"service_account_file = {key_file}\n"
        f"scope = drive\n\n"
        f"[dest]\n"
        f"type = drive\n"
        f"service_account_file = {key_file}\n"
        f"scope = drive\n"
    )
    temp_conf_path.write_text(conf_content, encoding="utf-8")

    # 3. Build and run rclone copy command
    log_path = LOG_DIR / f"sa_{email.replace('@', '_').replace('.', '_')}.log"
    src = f"origin:{source_folder_id}:"
    dst = f"dest:{dest_folder_id}:"
    cmd = (
        f"rclone copy {src} {dst} "
        f"--config {str(temp_conf_path)} "
        f"--drive-server-side-across-configs "
        f"--max-transfer 20G "
        f"--log-file {str(log_path)} "
        f"--log-level INFO"
    )
    print(f"[RUN] {email} – executing server‑side copy (≈20 GB limit)")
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

print("[DONE] All service‑account copies processed.")
