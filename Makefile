CONFIG ?= configs/demo.yaml
.PHONY: setup demo test lint dashboard clean
setup:      ; uv sync
demo:       ; uv run portpulse run all --config $(CONFIG)
test:       ; uv run pytest
lint:       ; uv run ruff check .
dashboard:  ; uv run streamlit run app/Home.py
clean:      ; rm -rf data/interim data/processed data/synthetic/*.csv data/synthetic/*.parquet data/synthetic/ground_truth
