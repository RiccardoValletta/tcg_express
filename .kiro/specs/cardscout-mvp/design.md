# Design: CardScout MVP
Authoritative design docs: `docs/decisions.md` (ADRs), `docs/contracts.md` (API + types), `README.md` (diagram).
Requirement → code map: R1 `api/routes.py:search_cards` · R2/R4/R5 `services/credits.py`, `agent/runner.py` · R3 `agent/policy.py`, `agent/runner.py` · R6/R7 `api/routes.py:process_creem_event`, `integrations/creem.py` · R8 `agent/tools.py`, `integrations/keenable.py` · R9/R10 `optimizer/basket.py` · R11 `api/routes.py:_owned_job` · R12 `integrations/llm.py`, `agent/policy.py`.
Tests: `backend/tests/` (one or more tests per requirement).
