"""Paths, CSV columns and CSV helpers shared by every script."""
import csv
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
CONFIG_DIR = SKILL_DIR / "knowledge" / "config"
TRACKED_SKUS = CONFIG_DIR / "tracked_skus.csv"
KVI_LIST = CONFIG_DIR / "kvi_list.md"
RUNS_DIR = SKILL_DIR.parents[2] / "projects" / "check-price-index" / "runs"

DEFAULT_CDP = "http://localhost:9222"          # Chrome started with --remote-debugging-port=9222

# Where each file lives inside a run folder. What the user opens sits at the top; each step's working files
# sit in their own folder.
RUN_LAYOUT = {
    "report.md": "", "comparison.csv": "", "extracted_prices.csv": "",
    "raw_tiles.json": "1_search", "capture_status.json": "1_search", "chips.json": "1_search", "chips_new.json": "1_search",
    "collect_status.json": "1_collect",
    "candidates.md": "2_select", "selections.csv": "2_select",
    "qa_report.json": "2_qa",
    "confirm.md": "3_confirm", "proposed_pins.csv": "3_confirm", "read_problems.json": "3_confirm",
    "page_reads.json": "3_confirm",
    "run_log.json": "logs", "extractor_log.md": "logs",
}


def run_file(run_dir, name):
    """Path of a run file in its step folder. A run made before the folders existed keeps its files flat at the
    top; if the file is there and not in its folder, that path is returned instead. Folders are created when a
    file is written (save, write_csv), so a run only gets the folders of the steps it ran."""
    run_dir = Path(run_dir)
    path = run_dir / RUN_LAYOUT.get(name, "") / name
    flat = run_dir / name
    return flat if not path.exists() and flat.exists() else path


def save(path, text, encoding="utf-8"):
    """Write a text file, creating its folder first."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding=encoding)


# One row per product in <run>/extracted_prices.csv. Meaning of each column: knowledge/rules/extraction_schema.md
EXTRACT_COLUMNS = [
    "run_date", "company", "keyword", "rank", "sponsored", "sku_name", "variant", "subvariant", "chip_label",
    "pack_size_raw", "pack_size_value", "pack_size_unit", "price_list", "price_final",
    "promo_flag", "promo_type", "gate_condition", "gate_min_spend", "gated_price",
    "in_stock", "popularity_signal", "capture_ref", "selected", "selection_reason",
    "confidence", "notes", "source"]

# One row per pinned product in knowledge/config/tracked_skus.csv
TRACKED_COLUMNS = ["company", "keyword", "role", "sku_name", "pack_size_value", "pack_size_unit",
                   "product_url", "pinned_on", "chip_label"]


def read_csv(path):
    """All rows of a CSV as dicts; [] if the file does not exist."""
    if not Path(path).exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path, columns, rows, crlf=False):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore",
                                lineterminator="\r\n" if crlf else "\n")
        writer.writeheader()
        writer.writerows(rows)


def blank_row(company, keyword, source, run_date):
    """An extracted_prices.csv row with every column empty except the identifying ones."""
    row = dict.fromkeys(EXTRACT_COLUMNS, "")
    row.update(run_date=run_date, company=company, keyword=keyword, sponsored="N", source=source)
    return row
