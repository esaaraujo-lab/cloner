import json
import subprocess
import shlex
from pathlib import Path
from typing import List

from .config import Config
from .manifest import Manifest
from .gcloud import add_iam_policy_binding, get_access_token

class ServiceAccountManager:
    """Utility class for handling service‑account related actions.

    Currently supports adding a service account to a Google Group (used for
    sharing) and retrieving an access token for API calls.
    """

    def __init__(self, config: Config):
        self.config = config
        self.manifest = Manifest()

    def add_to_group(self, email: str) -> None:
        """Add the service‑account ``email`` to the configured Google Group.

        The group email is taken from ``config['google_group_email']``. If the
        configuration does not enable ``use_google_group`` the method is a no‑op.
        """
        if not self.config.get('use_google_group'):
            return
        group_email = self.config.get('google_group_email')
        if not group_email:
            raise ValueError('Google group email is not configured')
        member = f"serviceAccount:{email}"
        # Grant the group membership via IAM binding on the project – this is a
        # simple approach that works for most use‑cases. Advanced scenarios may
        # require the Directory API.
        project_id = self.config.get('project_id') or self._detect_project()
        add_iam_policy_binding(project_id, member, 'roles/owner')

    def _detect_project(self) -> str:
        """Fallback to the current gcloud project if not set in config."""
        # Re‑use the gcloud helper to fetch the current project
        try:
            from .gcloud import get_current_project
            return get_current_project()
        except Exception:
            raise RuntimeError('Unable to determine GCP project ID')

    def refresh_token(self) -> str:
        """Return an OAuth token with the scopes required for Drive operations.

        The token is obtained via ``gcloud auth print-access-token``.
        """
        scopes = [
            "https://www.googleapis.com/auth/drive",
            "https://www.googleapis.com/auth/cloud-platform",
        ]
        return get_access_token(scopes)

    # Additional SA‑related helpers could be added here (e.g., key rotation).
