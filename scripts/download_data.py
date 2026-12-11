"""Step 1: download the Olist dataset from Kaggle and unzip the 9 CSVs into data/raw/.

    python scripts/download_data.py          # skips files that are already there
    python scripts/download_data.py --force  # downloads again

The dataset is public, so no Kaggle account or API key is needed for this link.
If the download is blocked on your network, download the zip by hand from
https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce and unzip it into data/raw/.
"""
import argparse
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline import config  # noqa: E402


def download(force: bool = False) -> None:
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    missing = [name for name in config.RAW_FILES if not (config.RAW_DIR / name).exists()]
    if not missing and not force:
        print(f"All {len(config.RAW_FILES)} raw files already in {config.RAW_DIR} - skipping download.")
        return

    print(f"Downloading dataset from Kaggle (~43 MB): {config.DATASET_URL}")
    request = urllib.request.Request(config.DATASET_URL, headers={"User-Agent": "olist-analytics-pipeline"})
    with urllib.request.urlopen(request, timeout=300) as response:
        payload = response.read()

    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        for member in archive.infolist():
            name = Path(member.filename).name
            # Only extract the expected CSV files, never paths outside data/raw/.
            if name not in config.RAW_FILES or member.filename != name:
                continue
            (config.RAW_DIR / name).write_bytes(archive.read(member))
            print(f"  extracted {name} ({member.file_size / 1e6:.1f} MB)")

    still_missing = [name for name in config.RAW_FILES if not (config.RAW_DIR / name).exists()]
    if still_missing:
        raise SystemExit(f"Download finished but these files are missing: {still_missing}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="download even if the files exist")
    download(force=parser.parse_args().force)
