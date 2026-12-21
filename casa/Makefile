# Run from the repository root with make -f casa/Makefile.
.PHONY: setup check
setup:
	uv venv --allow-existing --python 3.13 build/venv
	uv pip install --python build/venv/bin/python -r casa/requirements.txt

check:
	build/venv/bin/python -m unittest discover -v -s casa/tests -p 'test_*.py'
