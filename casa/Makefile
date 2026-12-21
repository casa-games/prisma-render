# Run from the repository root with make -f casa/Makefile.
.PHONY: setup check
setup:
	uv venv --allow-existing --python 3.13 build/venv
	uv pip install --python build/venv/bin/python -r casa/requirements.txt

check:
	build/venv/bin/python -m unittest discover -v -s casa/tests -p 'test_*.py'

# Pin the reviewed development revision for repeatable offline checks.
BASE ?= 7aebc6d6d8d11c133088ebce7f980e9aba03f587
.PHONY: audit
audit:
	python3 casa/audit.py --base "$(BASE)"
