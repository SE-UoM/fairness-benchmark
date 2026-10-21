# fairness-benchmark

## Setup

```bash
pip install -r requirements.txt
```

## Running Scripts

```bash
python scripts/data_acquisition/01_fetch_datasets.py
# etc ...
```

## Structure

- `scripts/data_acquisition/` - numbered data acquisition scripts (01_, 02_, etc.)
- `scripts/data_analysis/` - assess DOIs with the FAIR tools and save the results (see its README)
- `data/` - CSV outputs (intermediate and final)
- `logs/` - execution logs
