# AGENTS.md — Dual-Agent Collaboration Contract (Codex × Antigravity/Gemini)

All AI agents working in `D:\Codex交叉反重力数据\竟足猜选器` MUST read and obey `工作规范.md` as the supreme constitution before executing any task.

## 1. Mandatory Startup Checklist ("先读账再干活")
Before editing code, running heavy scripts, or proposing changes, ALWAYS inspect:
1. `工作规范.md` (Supreme project rules & approval boundaries)
2. `project_state.json` (Current version, active task ID, sealed files, P0/P1 backlog, last agent handoff)
3. `docs/HANDOFF_LEDGER.md` (Recent changes, verified test outputs, pending handoff items)
4. Active spec in `docs/SPEC_*.md` (if an active milestone spec is frozen)
5. `git status --short` and `git log -n 3 --oneline`

## 2. Role Boundaries
- **Antigravity (Gemini)**: Product architecture, open-source benchmarking (`THIRD_PARTY_NOTICES.md`), football domain feature & algorithm spec freezing (`docs/SPEC_*.md`), UI/UX visual & interaction specs, pre-kickoff black-box benchmark design, and independent Red-Team review of Codex's code & backtest metrics. Do not unilaterally rewrite `backend/` core engine without owner approval.
- **Codex**: Core engineering implementation (`backend/`, `research/`), 5-endpoint data & cloud sync pipelines, strictly causal walk-forward backtesting over the 5-year 20,515-match archive, automated tests (`python -B -m unittest research.test_workbench research.test_relay`, `python -B -m research.ui_ledger`, `node research/browser.cjs`), PWA/mobile packaging, and clean Conventional Commits. Do not alter frozen specs or sealed evaluation files, and NEVER add unapproved side quests.

## 3. Hard Red Lines & Circuit Breakers
- **2-Attempt Stop-Loss Rule**: If any technical issue or third-party data probe fails 2 consecutive rounds (or >30 minutes), STOP IMMEDIATELY, trigger Plan B, and report to the owner. **NEVER download/install emulators (e.g., BlueStacks), bypass login walls/CAPTCHAs, or install large unapproved system software.**
- **Approval Gate (Human-in-the-Loop)**: Obtain explicit owner approval BEFORE:
  1. Adding large third-party dependencies or external/paid APIs;
  2. Changing production fusion weights, recommendation thresholds, or core UI structure;
  3. Advancing to a new milestone or executing external `git push` / Render deployments.
- **Sealed File Integrity & Privacy**:
  - NEVER modify `study-20261225/{dev,valid,test}.{locked,manifest,score}.json`, `daily-v1-{calls,eval}.json`, `decision-prior-v1.json`, or locked pre-kickoff benchmark files (`weekend-benchmark-*.json`).
  - NEVER stage or commit `data/*.db`, `data/*.sqlite3`, `data/relay.key`, `backups/*.zip`, or raw unredistributable scraped payloads.

## 4. Handoff Discipline ("写验分离、干净交接")
Before handing off to the peer agent or reporting milestone completion:
1. Run verification commands and capture real outputs (unit tests + UI/browser checks when applicable).
2. Update `project_state.json` and append a structured handoff record in `docs/HANDOFF_LEDGER.md` (files changed, exact test commands & outputs, next prerequisites).
3. Ensure `git status` is clean (once approved to commit) so the peer agent never inherits a dirty half-edited working tree.
