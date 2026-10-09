import json
import subprocess
import shlex
from pathlib import Path
from typing import List, Optional

# NOTE: This implementation uses the `gcloud` command line to interact with the
# Google Drive API via the `gcloud alpha` commands where available. For a more
# robust solution a proper Google API client library (google‑api‑python‑client)
# should be used. The functions below provide a minimal usable interface for the
# current project requirements.

def _run_cmd(command: str, cwd: Optional[Path] = None) -> subprocess.CompletedProcess:
    """Execute a shell command safely.

    ``command`` is split with ``shlex.split``. ``cwd`` may be provided. The
    function returns the CompletedProcess object; callers are responsible for
    checking ``returncode`` and handling errors.
    """
    args = shlex.split(command)
    result = subprocess.run(args, cwd=str(cwd) if cwd else None,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True)
    return result


def share_folder_with_account(folder_id: str, member_email: str, role: str = "writer") -> None:
    """Share a Drive folder with a given member (service account or group).

    This function uses the `gcloud` "drive" commands which are part of the alpha
    components. If the command is unavailable the function raises RuntimeError.
    ``role`` can be one of the Drive permission roles such as ``writer`` or
    ``reader``.
    """
    cmd = (
        f"gcloud alpha resource-manager folders add-iam-policy-binding {shlex.quote(folder_id)} "
        f"--member=serviceAccount:{shlex.quote(member_email)} --role=roles/{shlex.quote(role)}"
    )
    result = _run_cmd(cmd)
    if result.returncode != 0:
        raise RuntimeError(
            f"Failed to share folder {folder_id} with {member_email}: {result.stderr.strip()}"
        )


def batch_share_folder(folder_id: str, member_emails: List[str], role: str = "writer") -> dict:
    """Share a folder with multiple members.

    Returns a dictionary mapping each email to ``True`` on success or the error
    message on failure. The operation proceeds even if some members fail.
    """
    results = {}
    for email in member_emails:
        try:
            share_folder_with_account(folder_id, email, role)
            results[email] = True
        except Exception as exc:
            results[email] = str(exc)
    return results

# Exported symbols for convenience
__all__ = ["share_folder_with_account", "batch_share_folder"]
