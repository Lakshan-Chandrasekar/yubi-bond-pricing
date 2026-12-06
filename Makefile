IMAGE := yubi-bond-pricing:1.0.0

.PHONY: run build test local bench

## One command: build the container and run tests + sample pricing + benchmark
run: build
	docker run --rm $(IMAGE)

build:
	docker build -t $(IMAGE) .

## Same pipeline without Docker (needs Python 3.11+ and `pip install -r requirements.txt`)
local:
	sh scripts/run_all.sh

test:
	PYTHONPATH=src python -m pytest

bench:
	PYTHONPATH=src python benchmarks/bench.py --n 50000
