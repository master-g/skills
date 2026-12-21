# skills

Personal agent skills maintained by [master-g](https://github.com/master-g).

The repository follows the Agent Skills directory convention. Each skill lives under `skills/<name>/` and contains a `SKILL.md` entry point.

## Install

List the available skills:

```sh
npx skills add master-g/skills --list
```

Install one skill globally:

```sh
npx skills add master-g/skills --skill <name> -g
```

Install all active skills globally only if you need them; prefer selecting individual skills:

```sh
npx skills add master-g/skills --skill '*' -g
```

## Included skills

- `ad-astra`: pair-coach a from-scratch reimplementation (BPE, 6502, backtests…) from primary sources and an oracle, then settle it into Obsidian or shelf.
- `ask-me`: pull the decisions an agent left pending in the conversation and ask them one by one through the interactive question tool, then resume the task.
- `autopilot`: keep pushing toward a stated goal until its acceptance checks pass or the user needs to take over.
- `better-writing`: draft, revise, or check an argument-driven nonfiction essay in three passes (thesis, structure, sentences), drawing on Harvard's essay guides, Orwell, and Paul Graham, with a separate sentence checklist for Chinese.
- `bootstrap-agents`: bootstrap and maintain cross-agent project instructions (`AGENTS.md`, `CLAUDE.md` pointer, `GEMINI.md` convergence) and `PROJECT_MEMORY.md` for Claude Code, Codex, and Antigravity.
- `bootstrap-claude`: **DEPRECATED** — superseded by `bootstrap-agents` (which covers Claude Code, Codex, and Antigravity). Kept as `skills/deprecated/bootstrap-claude/ARCHIVE.md` for reference, without a discoverable SKILL.md entry. `make deprecate` removed the installed copy.
- `codebase-to-book`: turn a codebase into a bilingual technical book.
- `delusional-prompting`: rewrite a task as an order-of-magnitude goal with a hard invariant and an empirical proof bar, after @poteto's "your prompts should feel a little delusional"; hands the prompt back for confirmation before running it.
- `disco-elysium-narrative`: write multi-voice Disco Elysium-style narratives.
- `dispatch`: outsource bounded implementation tasks to heterogeneous workers (headless `codex`/`pi`/`omp` with GPT routed to headless `codex` by default and OMP GPT gated on explicit opt-in, visible Herdr panes, or host-native subagents) with deterministic SHA-256 boundary/acceptance gates and default `git worktree` pool isolation.
- `guide-me`: assess where the work stands from session history and progress records, then plan next steps from first principles.
- `farm`: **DEPRECATED** — superseded by `dispatch` (which merges model discovery, adds deterministic SHA-256 boundary/acceptance gates, and defaults `k≥2` pools to `git worktree` isolation). Kept as `skills/deprecated/farm/ARCHIVE.md` for reference, without a discoverable SKILL.md entry. `make deprecate` removed the installed copy.
- `setup-farm`: **DEPRECATED** — merged into `dispatch` (`scripts/discover.py`, refreshed on demand). Kept as `skills/deprecated/setup-farm/ARCHIVE.md` for reference, without a discoverable SKILL.md entry. `make deprecate` removed the installed copy.
- `herdr-app`: find, read, and drive other terminals and agents in the Herdr desktop app, whose terminals run in herdr-core rather than the `herdr` server.
- `holy-shoot`: **DEPRECATED** — retired because the result was not good enough; no successor. Kept as `skills/deprecated/holy-shoot/ARCHIVE.md` for reference, without a discoverable SKILL.md entry. Previously installed copies are not removed automatically.
- `makemake`: consolidate project commands into a documented Makefile.
- `mdxcn-term`: draw mdxcn-style framed ASCII figures in the terminal, aligned for CJK labels (derived from MIT-licensed [mdxcn](https://github.com/keshav-exe/mdxcn)).
- `office-hours`: **DEPRECATED** — retired because it was almost never invoked; no successor. Kept as `skills/deprecated/office-hours/ARCHIVE.md` for reference, without a discoverable SKILL.md entry. `make deprecate` removed the installed copy.
- `reflect`: review the past week — in a code repo, cluster recurring patches, trace architectural root causes and propose structural fixes as large before/after SVG diagrams; elsewhere, mine the user's own decisions across agent sessions into high-precision rules so they stop being asked; the user picks which to adopt.
- `send-to-obsidian`: capture and summarize material into an Obsidian inbox.
- `sharpen`: **DEPRECATED** — superseded by `pstack:sharpen` from the pstack plugin. Kept as `skills/deprecated/sharpen/ARCHIVE.md` for reference, without a discoverable SKILL.md entry. `make deprecate` removed the installed copy.
- `show-me-html`: create offline-readable HTML explanations using an owned editorial visual system.
- `storage-price-is-too-damn-high`: survey user-level macOS disk usage and draft a risk-tiered cleanup plan for caches, build artifacts, and large files, using `mole` previews when installed.
- `storm`: research and write citation-grounded articles using the STORM method.
- `tufte-reader`: translate or organize papers and technical docs, or write an original primer from sources, as a Tufte-style single-file Chinese reading edition with sidenotes, MathML formulas, and a light/dark toggle.

## License

Original repository content is available under the MIT License. Bundled third-party assets retain the licenses and notices stored beside those assets.
