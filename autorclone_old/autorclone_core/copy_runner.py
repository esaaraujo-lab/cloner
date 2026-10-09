import logging
from pathlib import Path
from typing import List

from .config import Config
from .manifest import Manifest
from .rclone_builder import build_rclone_command, run_rclone_copy, classify_rclone_result

logger = logging.getLogger('autorclone.copy_runner')

def run_copy_cycle(config: Config, manifest: Manifest) -> None:
    """Execute a copy cycle for all pending service accounts.

    For each pending account the function builds an rclone command, runs it, classifies
    the result and updates the manifest status accordingly.
    """
    pending_accounts = manifest.pending()
    if not pending_accounts:
        logger.info('No pending service accounts to process.')
        return

    for account in pending_accounts:
        email = account.get('email')
        key_path = Path(account.get('key_file'))
        logger.info(f'Starting copy for service account {email}')

        # Build the rclone command using the temporary config file
        cmd = build_rclone_command(config, key_path)
        log_file = Path(config.get('log_dir', 'logs')) / f'copy_{email.replace("@", "_")}.log'
        log_file.parent.mkdir(parents=True, exist_ok=True)

        result = run_rclone_copy(cmd, log_file)
        status = classify_rclone_result(result)
        logger.info(f'Copy result for {email}: {status}')

        # Update manifest status based on classification
        if status == 'success':
            manifest.update_status(email, 'success')
        else:
            # For simplicity, treat any non‑success as a failure that should be retried later
            manifest.update_status(email, 'failed')

        # Optionally, remove the key file after a successful run (policy can be added later)
        if status == 'success' and key_path.is_file():
            try:
                key_path.unlink()
                logger.debug(f'Removed key file {key_path}')
            except OSError as exc:
                logger.warning(f'Could not delete key file {key_path}: {exc}')

    logger.info('Copy cycle completed.')
