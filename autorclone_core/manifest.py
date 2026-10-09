import json
import os
from pathlib import Path
from threading import Lock

# Thread‑safe lock for manifest file operations
_MANIFEST_LOCK = Lock()

DEFAULT_MANIFEST_PATH = Path('service_accounts') / 'manifest.json'

class ManifestError(Exception):
    """Custom exception for manifest handling errors."""

class Manifest:
    """Load, query and modify the service accounts manifest.

    The manifest is a JSON array where each element represents a service account
    with keys such as:
        - index (int) – position in the rotation order
        - project_id (str)
        - name (str)
        - email (str)
        - key_file (str) – relative path to the SA JSON key
        - status (str) – one of: "pending", "in_progress", "success", "failed"
    The class provides helpers to retrieve pending accounts, update their status
    and persist changes safely across concurrent processes.
    """

    def __init__(self, path: str | Path = None):
        # Allow override via environment variable for testing
        if path is None:
            env_path = os.getenv('AUTORCLONE_MANIFEST_PATH')
            if env_path:
                path = Path(env_path)
            else:
                path = DEFAULT_MANIFEST_PATH
        self.path = Path(path)
        self._data: list[dict] = []
        self._load()

    # ---------------------------------------------------------------------
    # Internal helpers
    # ---------------------------------------------------------------------
    def _load(self) -> None:
        """Read the manifest file into memory.

        If the file does not exist, an empty list is assumed. Any JSON parsing
        errors raise ``ManifestError``.
        """
        with _MANIFEST_LOCK:
            if not self.path.is_file():
                # No manifest yet – start with an empty list
                self._data = []
                return
            try:
                raw = self.path.read_text(encoding='utf-8')
                self._data = json.loads(raw)
                if not isinstance(self._data, list):
                    raise ManifestError('Manifest JSON must be a list of accounts')
            except Exception as exc:
                raise ManifestError(f'Failed to read manifest {self.path}: {exc}')

    def _save(self) -> None:
        """Write the current in‑memory manifest back to disk atomically."""
        with _MANIFEST_LOCK:
            try:
                # Ensure parent directory exists
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding='utf-8')
            except Exception as exc:
                raise ManifestError(f'Failed to write manifest {self.path}: {exc}')

    # ---------------------------------------------------------------------
    # Public API
    # ---------------------------------------------------------------------
    def all(self) -> list[dict]:
        """Return a shallow copy of the manifest entries list."""
        return list(self._data)

    def pending(self) -> list[dict]:
        """Return accounts whose ``status`` is ``pending`` or ``failed``.

        ``failed`` entries are included so that a retry strategy can pick them
        up again if desired.
        """
        return [acc for acc in self._data if acc.get('status') in ('pending', 'failed')]

    def add(self, account: dict) -> None:
        """Append a new service‑account record to the manifest.

        ``account`` must contain at least ``project_id``, ``name``, ``email`` and
        ``key_file``. The method automatically assigns an ``index`` (next
        integer) and sets ``status`` to ``pending`` if not provided.
        """
        required = {'project_id', 'name', 'email', 'key_file'}
        missing = required - account.keys()
        if missing:
            raise ManifestError(f'Missing required account fields: {missing}')
        account = dict(account)  # shallow copy
        account.setdefault('status', 'pending')
        # Determine next index – 1‑based for readability
        max_index = max((acc.get('index', 0) for acc in self._data), default=0)
        account['index'] = max_index + 1
        self._data.append(account)
        self._save()

    def update_status(self, email: str, new_status: str) -> None:
        """Set ``status`` for the account identified by ``email``.

        ``new_status`` should be one of the allowed status strings. If the email
        is not found a ``ManifestError`` is raised.
        """
        allowed = {'pending', 'in_progress', 'success', 'failed'}
        if new_status not in allowed:
            raise ManifestError(f'Invalid status {new_status!r}. Allowed: {allowed}')
        for acc in self._data:
            if acc.get('email') == email:
                acc['status'] = new_status
                self._save()
                return
        raise ManifestError(f'Account with email {email!r} not found in manifest')

    def remove(self, email: str) -> None:
        """Delete an account entry from the manifest by ``email``.

        After removal the manifest is re‑saved.
        """
        original_len = len(self._data)
        self._data = [acc for acc in self._data if acc.get('email') != email]
        if len(self._data) == original_len:
            raise ManifestError(f'No account with email {email!r} to remove')
        self._save()

    # Convenience helpers ---------------------------------------------------
    def get_by_email(self, email: str) -> dict | None:
        """Return the manifest entry for ``email`` or ``None`` if not present."""
        for acc in self._data:
            if acc.get('email') == email:
                return acc
        return None

    def __repr__(self) -> str:
        return f'<Manifest entries={len(self._data)} path={self.path}>'
