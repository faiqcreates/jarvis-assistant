"""Speech models JARVIS may use, pinned to exact Hugging Face revisions."""

from pathlib import Path

# name: (repository, revision, download size in MB)
MODELS = {
    "small.en": (
        "Systran/faster-whisper-small.en",
        "d1d751a5f8271d482d14ca55d9e2deeebbae577f",
        486,
    ),
    "base.en": (
        "Systran/faster-whisper-base.en",
        "3d3d5dee26484f91867d81cb899cfcf72b96be6c",
        148,
    ),
}
FILES = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")


def model_dir(data_dir: Path, name: str) -> Path:
    return data_dir / "models" / name


def is_downloaded(folder: Path) -> bool:
    return all((folder / f).is_file() for f in FILES)
