PYTHON ?= python3

.PHONY: build serve test live-install reproduce report browser-test preview

build:
	$(PYTHON) scripts/frontend.py

report:
	$(PYTHON) scripts/report.py

preview: build
	$(PYTHON) scripts/preview.py

serve:
	$(PYTHON) scripts/serve.py --open

live-install:
	cd live && npm ci --ignore-scripts --cache ../.build/npm-cache --no-fund --no-audit

test: build
	$(PYTHON) -m unittest discover -s tests -v
	node --test tests/*.test.mjs

browser-test: build live-install report
	node tests/browser.mjs

reproduce:
	$(PYTHON) scripts/experiment.py
	$(PYTHON) scripts/policy.py
	$(PYTHON) scripts/lead.py
	$(PYTHON) scripts/lead.py --pogo
	cmp benchmarks/paired-results.csv .build/experiments/paired-results.csv
	cmp benchmarks/experiment.json .build/experiments/experiment.json
	cmp benchmarks/selected-plan.json .build/experiments/selected-plan.json
	cmp benchmarks/policy-tree.json .build/policy/policy-tree.json
	cmp benchmarks/policy-results.json .build/policy/policy-results.json
	cmp benchmarks/policy-test.csv .build/policy/policy-test.csv
	cmp benchmarks/lead.json .build/lead/lead.json
	cmp benchmarks/pogo.json .build/lead/pogo.json
