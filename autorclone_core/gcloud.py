import subprocess
import json
from pathlib import Path
from typing import List, Optional

class GCloudError(Exception):
    """Raised for any gcloud command failures."""

def _run_gcloud(args: List[str], capture_output: bool = True) -> subprocess.CompletedProcess:
    """Run a gcloud command with given arguments.

    Args:
        args: List of arguments to pass after the initial 'gcloud'.
        capture_output: Whether to capture stdout/stderr. Defaults to True.
    Returns:
        CompletedProcess instance.
    Raises:
        GCloudError if the command exits with non‑zero status.
    """
    cmd = ["gcloud"] + args
    try:
        result = subprocess.run(
            cmd,
            check=True,
            capture_output=capture_output,
            text=True,
        )
        return result
    except subprocess.CalledProcessError as exc:
        raise GCloudError(f"gcloud command failed: {' '.join(cmd)}\nExit code: {exc.returncode}\nStdout: {exc.stdout}\nStderr: {exc.stderr}")

def get_current_project() -> str:
    """Return the currently configured GCP project ID.

    Raises:
        GCloudError if the project cannot be determined.
    """
    result = _run_gcloud(["config", "get-value", "project"])
    return result.stdout.strip()

def set_project(project_id: str) -> None:
    """Set the active GCP project.

    Args:
        project_id: The project identifier.
    """
    _run_gcloud(["config", "set", "project", project_id])

def enable_apis(project_id: str, apis: List[str]) -> None:
    """Enable a list of APIs for the given project.

    Args:
        project_id: GCP project ID.
        apis: List of API service names, e.g. ['cloudresourcemanager.googleapis.com', 'iam.googleapis.com'].
    """
    for api in apis:
        _run_gcloud(["services", "enable", api, "--project", project_id])

def create_service_account(project_id: str, name: str, display_name: Optional[str] = None) -> dict:
    """Create a new service account in the specified project.

    Returns a dict with the service account email and unique ID.
    """
    display = display_name or name
    result = _run_gcloud([
        "iam", "service-accounts", "create", name,
        f"--display-name={display}",
        f"--project={project_id}",
        "--format=json"
    ])
    return json.loads(result.stdout)

def add_iam_policy_binding(project_id: str, member: str, role: str) -> None:
    """Add an IAM policy binding to the project.

    Args:
        project_id: GCP project ID.
        member: Member identifier, e.g., 'serviceAccount:my-sa@my-project.iam.gserviceaccount.com'.
        role: IAM role, e.g., 'roles/owner' or 'roles/iam.serviceAccountUser'.
    """
    _run_gcloud([
        "projects", "add-iam-policy-binding", project_id,
        f"--member={member}",
        f"--role={role}",
        "--quiet"
    ])

def generate_key(service_account_email: str, output_path: Path) -> Path:
    """Generate a JSON key for the given service account.

    The key file will be written to ``output_path``.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _run_gcloud([
        "iam", "service-accounts", "keys", "create", str(output_path),
        f"--iam-account={service_account_email}"
    ])
    return output_path

def list_service_accounts(project_id: str) -> List[dict]:
    """List all service accounts in the project.

    Returns a list of dicts parsed from the JSON output.
    """
    result = _run_gcloud([
        "iam", "service-accounts", "list",
        f"--project={project_id}",
        "--format=json"
    ])
    return json.loads(result.stdout)
def get_access_token(scopes: List[str] | None = None) -> str:
    """Retrieve an OAuth access token using gcloud.

    ``scopes`` is accepted for API compatibility but not used because ``gcloud``
    prints a token with the default cloud-platform scope. If specific scopes are
    required they can be requested via separate gcloud commands or using the
    Application Default Credentials flow.
    """
    # ``gcloud auth print-access-token`` returns a token with sufficient scopes for
    # Drive operations. The command exits with status 0 on success.
    result = _run_gcloud(["auth", "print-access-token"])
    return result.stdout.strip()

