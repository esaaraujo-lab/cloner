# add_sas_to_group.py
import json
import subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

BASE_DIR = Path(__file__).parent
MANIFEST_PATH = BASE_DIR / "service_accounts" / "manifest.json"
CONFIG_PATH = BASE_DIR / "config.json"

def run_cmd(cmd):
    result = subprocess.run(cmd, shell=True, text=True, capture_output=True)
    return result

def add_sa_to_group(email, group_email):
    print(f"[GROUP] Adding {email} to {group_email}...")
    cmd = (
        f"gcloud --account=admin@araujo.eu.org identity groups memberships add "
        f"--group-email={group_email} --member-email={email}"
    )
    res = run_cmd(cmd)
    if res.returncode == 0:
        print(f"[SUCCESS] {email} added successfully.")
    elif "already exists" in (res.stderr or "").lower() or "already exists" in (res.stdout or "").lower():
        print(f"[ALREADY] {email} is already in the group.")
    else:
        print(f"[FAILED] {email}: {res.stderr.strip() or res.stdout.strip()}")

def main():
    if not CONFIG_PATH.exists():
        print("[ERROR] config.json not found.")
        return
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    group_email = config.get("google_group_email")
    if not group_email:
        print("[ERROR] google_group_email not configured in config.json.")
        return

    if not MANIFEST_PATH.exists():
        print("[ERROR] manifest.json not found.")
        return
    sas = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    print(f"[START] Loaded {len(sas)} service accounts from manifest.")
    print(f"[START] Adding them to Google Group: {group_email} using admin@araujo.eu.org...")

    # Run additions in parallel to maximize speed
    with ThreadPoolExecutor(max_workers=20) as executor:
        for sa in sas:
            email = sa.get("email")
            if email:
                executor.submit(add_sa_to_group, email, group_email)

    print("[FINISHED] Done adding all service accounts to the Google Group.")

if __name__ == "__main__":
    main()
