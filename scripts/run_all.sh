#!/bin/sh
# End-to-end run: invariant/parity test suite -> price the sample book -> benchmark.
# Any failure stops the run with a non-zero exit code.
set -eu
cd "$(dirname "$0")/.."
export PYTHONPATH="${PYTHONPATH:-src}"

echo "== 1/3 test suite (unit, edge cases, property-based invariants, QuantLib parity) =="
python -m pytest -p no:cacheprovider

echo
echo "== 2/3 pricing sample book: ${INPUT:-data/sample_bonds.csv} =="
python -m bondpricer.cli --input "${INPUT:-data/sample_bonds.csv}" --output "${OUTPUT:-output/priced_bonds.csv}"

echo
echo "== 3/3 benchmark (${BENCH_N:-20000} random out-of-sample bonds) =="
python benchmarks/bench.py --n "${BENCH_N:-20000}"
