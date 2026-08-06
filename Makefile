.PHONY: install lint typecheck test app smoke-test run-standard run-falsification evaluate clean

PYTHON ?= python3
VENV := .venv
VENV_BIN := $(VENV)/bin

# Use Python 3.11 or 3.12. browsergym-core==0.14.3 pins playwright==1.44,
# which pulls in greenlet==3.0.3 -- a version with no prebuilt wheel for
# Python 3.13 at time of writing, which forces a from-source build that
# fails against recent clang. See README "Known limitations".
install:
	$(PYTHON) -m venv $(VENV)
	$(VENV_BIN)/pip install --upgrade pip
	$(VENV_BIN)/pip install -e ".[dev,llm]"
	$(VENV_BIN)/python -m playwright install chromium

lint:
	$(VENV_BIN)/ruff check falsifygui tests scripts

typecheck:
	$(VENV_BIN)/mypy falsifygui

test:
	$(VENV_BIN)/pytest -q

app:
	$(VENV_BIN)/python -m falsifygui.cli app

smoke-test:
	$(VENV_BIN)/python -m falsifygui.cli smoke-test

run-standard:
	$(VENV_BIN)/python -m falsifygui.cli run --config configs/experiment_standard.yaml

run-falsification:
	$(VENV_BIN)/python -m falsifygui.cli run --config configs/experiment_falsification.yaml

evaluate:
	$(VENV_BIN)/python -m falsifygui.cli evaluate --input outputs/form_rules_standard

clean:
	rm -rf outputs/*/ .pytest_cache .ruff_cache
