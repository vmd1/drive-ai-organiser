.PHONY: help install run run-interactive run-discovery run-full clean test lint

help:
	@echo "Drive AI Organizer - Commands"
	@echo "=============================="
	@echo "make install          - Install dependencies"
	@echo "make run              - Run interactive mode"
	@echo "make run-discovery    - Run discovery only"
	@echo "make run-full         - Run full pipeline"
	@echo "make test             - Run tests"
	@echo "make lint             - Run linting"
	@echo "make clean            - Clean up files"
	@echo "make format           - Format code with black"

install:
	pip install -r requirements.txt

run:
	python -m src.main

run-interactive:
	python -m src.main --mode interactive

run-discovery:
	python -m src.main --mode discovery

run-full:
	python -m src.main --mode full --dry-run

test:
	python -m pytest tests.py -v

lint:
	python -m pylint src/ --disable=C0111,W0212

format:
	python -m black src/ --line-length=100

clean:
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
	rm -rf .pytest_cache/
	rm -rf build/ dist/ *.egg-info/

setup:
	python setup.py
