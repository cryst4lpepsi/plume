# Plume: one command per stage. Everything runs from the repo root.
PY := PYTHONPATH=ml .venv/bin/python

RUN ?= 2
.PHONY: setup data tensors train eval eval3 export report check bundle bundle3 test web build

setup:            ## Python venv + web dependencies
	python3 -m venv .venv
	.venv/bin/pip install -q --upgrade pip
	.venv/bin/pip install -q torch --index-url https://download.pytorch.org/whl/cpu
	.venv/bin/pip install -q -r ml/requirements.txt pytest
	cd web && npm install

data:             ## download + clean observations, pick stations, extract ERA5 and CAMS (about 1 h, 60 GB transferred)
	$(PY) -m plume_data.fetch_geo
	$(PY) -m plume_data.discover
	$(PY) -m plume_data.meta
	$(PY) -m plume_data.coverage_list
	$(PY) -m plume_data.probe_extra
	$(PY) -m plume_data.shortlist
	$(PY) -m plume_data.download 0 1
	$(PY) -m plume_data.eea
	$(PY) -m plume_data.prepare
	$(PY) -m plume_data.om_fetch cams_europe
	$(PY) -m plume_data.om_fetch cams_global
	$(PY) -m plume_data.om_fetch copernicus_era5
	$(PY) -m plume_data.firms
	$(MAKE) tensors

tensors:          ## model-ready arrays and graphs
	$(PY) -m plume.data

train:            ## baselines, tuning runs, then every graph-model run (resumable; several hours on 4 cores). RUN=3: the third run
	$(PY) -m plume.queue --run $(RUN)

eval:             ## re-score every model from saved predictions, rewrite results/*.json, re-export and verify
	$(PY) -m plume.evaluate
	$(PY) -m plume.export
	$(PY) -m plume.check_export
	$(PY) ml/tools/report_tables.py

eval3:            ## the third run: results/run3.json, and its model exported to the app (results/main.json untouched)
	$(PY) -m plume.evaluate --run 3
	$(PY) -m plume.export --tag r3_sh_s0
	$(PY) -m plume.check_export

export:           ## frontend binaries
	$(PY) -m plume.export_geo
	$(PY) -m plume.export

report:           ## refresh the result tables in README.md and REPORT.md
	$(PY) ml/tools/report_tables.py

check:            ## reload the shipped binaries and reproduce results/replay_check.json
	$(PY) -m plume.check_export

bundle:           ## weights + replay-window inputs per region, for one-station forecasts (data/bundle/)
	$(PY) -m plume.bundle

bundle3:          ## bundles of the third run's model
	$(PY) -m plume.bundle --tag r3_sh_s0

test:             ## unit tests (cleaning, selection, graph, metrics)
	$(PY) -m pytest ml/tests -q

web:              ## dev server
	cd web && npm run dev

build:            ## static site in web/dist
	cd web && npm run build
