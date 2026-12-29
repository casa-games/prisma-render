# Run from the repository root with make -f casa/Makefile.
.PHONY: setup check check-metal
setup:
	uv venv --clear --python 3.15.3 build/venv
	uv pip sync --python build/venv/bin/python casa/requirements.txt

check:
	build/venv/bin/python -m unittest discover -v -s casa/tests -p 'test_*.py'

# The portable suite can skip Metal. Explicit native verification must run it.
check-metal:
	@test -n "$$DAWN_ENGINE" && test -f "$$DAWN_ENGINE/Package.swift" || { echo "Set DAWN_ENGINE to a local DawnEngine package" >&2; exit 1; }
	build/venv/bin/python -m unittest -v casa.tests.test_apple

# Pin the reviewed development revision for repeatable offline checks.
BASE ?= 364cf25e349f0ce5886e7b2b65adbe1838d40636
.PHONY: audit
audit:
	python3 casa/audit.py --base "$(BASE)"
