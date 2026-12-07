.PHONY: install dev test lint format serve doctor benchmark build clean

install:
	python -m pip install -e ".[mlx,macos]"

dev:
	uv venv --python 3.12
	uv pip install -e ".[dev,macos]"

test:
	pytest -q

lint:
	ruff check .
	ruff format --check .

format:
	ruff format .
	ruff check --fix .

serve:
	pageglyph serve

doctor:
	pageglyph doctor

benchmark:
	python scripts/benchmark.py

build:
	python -m build

clean:
	rm -rf dist build .pytest_cache .ruff_cache .mypy_cache htmlcov .coverage
