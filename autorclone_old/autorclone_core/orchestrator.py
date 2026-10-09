import argparse
import logging
import time
from pathlib import Path

from .config import Config
from .manifest import Manifest
from .copy_runner import run_copy_cycle

logger = logging.getLogger('autorclone.orchestrator')
logging.basicConfig(level=logging.INFO, format='[%(asctime)s] %(levelname)s %(name)s: %(message)s')

def orchestrate(config_path: str | Path = None, once: bool = False, interval_seconds: int = 300) -> None:
    """Main orchestration loop.

    Parameters
    ----------
    config_path: optional path to a custom config.json. If ``None`` the default is used.
    once: if ``True`` run a single copy cycle and exit.
    interval_seconds: sleep time between cycles when ``once`` is ``False``.
    """
    cfg = Config(config_path) if config_path else Config()
    # Determine manifest path based on the configured service_accounts_dir
    manifest_path = Path(cfg.get('service_accounts_dir')) / 'manifest.json'
    # Set environment variable so Manifest() picks up the test manifest path
    import os
    os.environ['AUTORCLONE_MANIFEST_PATH'] = str(manifest_path)
    manifest = Manifest(manifest_path)
    logger.info('Starting Autorclone orchestrator')
    while True:
        # Import within loop to allow monkeypatching of run_copy_cycle
        from .copy_runner import run_copy_cycle as run_cycle
        run_cycle(cfg, manifest)
        # Break after one iteration if requested
        if once:
            logger.info('Run-once mode: exiting orchestrator')
            break
        logger.info(f'Sleeping {interval_seconds}s before next cycle')
        time.sleep(interval_seconds)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Autorclone – server‑side copy orchestrator')
    parser.add_argument('--config', help='Path to config.json')
    parser.add_argument('--once', action='store_true', help='Run a single copy cycle and exit')
    parser.add_argument('--interval', type=int, default=300, help='Interval in seconds between cycles (default: 300)')
    args = parser.parse_args()
    orchestrate(config_path=args.config, once=args.once, interval_seconds=args.interval)
