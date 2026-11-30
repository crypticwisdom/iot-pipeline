# IoT Telemetry Pipeline - Makefile
# Usage:
#   make setup    → create venv and install dependencies
#   make run      → run the full pipeline
#   make test     → run all tests

.PHONY: setup run test clean

# Detect OS for venv activation command
ifeq ($(OS),Windows_NT)
    VENV_ACTIVATE = venv\Scripts\activate
    PYTHON = venv\Scripts\python
    PIP = venv\Scripts\pip
else
    VENV_ACTIVATE = venv/bin/activate
    PYTHON = venv/bin/python
    PIP = venv/bin/pip
endif

setup:
	python -m venv venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
	@echo ""
	@echo ""
	@echo "Setup complete."
	@echo "Manually activate your venv with:"
ifeq ($(OS),Windows_NT)
	@echo "venv\Scripts\activate"
else
	@echo "source venv/bin/activate"
endif

run:
	$(PYTHON) -m pipeline run --data-dir ./pipeline/data --out-dir ./out

test:
	$(PYTHON) -m pytest tests/ -v

clean:
	rm -rf out/
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true