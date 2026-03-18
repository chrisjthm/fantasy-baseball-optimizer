PYTHONPATH=src

.PHONY: test run run-phase2 ui desktop desktop-build

test:
	PYTHONPATH=$(PYTHONPATH) pytest -q

run:
	PYTHONPATH=$(PYTHONPATH) python3 -m fantasy_optimizer.cli \
		--hitters hitter_projections_thebatx.tsv \
		--roster yahoo_position_eligibility.tsv \
		--lineup config/current_lineup.yaml \
		--weights config/objective.yaml \
		--current-team current_team.tsv

run-phase2:
	PYTHONPATH=$(PYTHONPATH) python3 -m fantasy_optimizer.cli \
		--hitters hitter_projections_thebatx.tsv \
		--roster yahoo_position_eligibility.tsv \
		--lineup config/current_lineup.yaml \
		--weights config/objective_need_based.yaml \
		--candidates config/candidates.yaml \
		--current-team current_team.tsv \
		--auto-best-lineup \
		--top-n 10 \
		--two-player-limit 30

ui:
	PYTHONPATH=$(PYTHONPATH) streamlit run app.py

desktop:
	PYTHONPATH=$(PYTHONPATH) python3 desktop_app.py

desktop-build:
	zsh scripts/build_macos_app.sh
