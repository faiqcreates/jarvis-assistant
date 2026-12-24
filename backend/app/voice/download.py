"""Download the speech model: `.venv\\Scripts\\python -m app.voice.download`.

This is the only place that fetches a model. JARVIS itself never downloads one.
"""

import os
import sys

from app.config import Settings
from app.voice.models import FILES, MODELS, is_downloaded, model_dir


def main() -> int:
    settings = Settings()
    name = settings.stt_model
    folder = model_dir(settings.jarvis_data_dir, name)
    if is_downloaded(folder):
        print(f"{name} is already in {folder}")
        return 0

    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"  # read when huggingface_hub is imported
    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        print('Run: .venv\\Scripts\\python -m pip install -e ".[voice]"', file=sys.stderr)
        return 1

    repo, revision, size = MODELS[name]
    print(f"Downloading {name} ({size} MB) to {folder}")
    try:
        # token=False: never send a Hugging Face login that happens to be on this computer.
        snapshot_download(
            repo, revision=revision, local_dir=folder, allow_patterns=list(FILES), token=False
        )
    except Exception as err:  # network, disk or Hugging Face errors: all end the same way
        print(f"Download failed ({type(err).__name__}). Run it again to resume.", file=sys.stderr)
        return 1
    if not is_downloaded(folder):
        print("Download is incomplete. Run it again to resume.", file=sys.stderr)
        return 1
    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
