# Contributing

Issues and pull requests are welcome.

## Workflow

1. Fork, then branch from `prod`: `feat/…`, `fix/…`, `docs/…`, `chore/…`.
2. Keep one topic per pull request. Open an issue first for a new skill, agent or tool.
3. Use [Conventional Commits](https://www.conventionalcommits.org): `type(scope): description`.
4. Run the checks below, then open the pull request against `prod`. CI must be green.

## Where things go

| You are adding | Location | Also required |
|---|---|---|
| A skill | `skills/<name>/SKILL.md` | `agents/openai.yaml` in the skill, a `## <name>` section in `tests/behavioral-scenarios.md` |
| An agent | `agents/<name>.md` | `python3 scripts/build_agents.py`, `REQUIRED_AGENTS` (and `READ_ONLY_AGENTS` if it uses `permissionMode: plan`) in `scripts/validate_skills.py`, a section in `tests/agent-scenarios.md` |
| A tool | `tools/<name>/` | its own `README.md` and `tests/`, a test step in `.github/workflows/validate-skills.yml`, a row in the root README |

Never edit `codex/agents/*.toml` by hand; they are generated.

## Checks

```bash
python3 scripts/validate_skills.py
python3 -m unittest tests/test_hooks.py tests/test_scripts.py tests/test_video.py
python3 -m unittest discover -s tools/agent-notify/tests
(cd tools/claude-usage-monitor && python3 -m unittest discover -s tests)
```

No third-party Python packages: everything runs on the standard library.

## Releasing (maintainers)

1. In a pull request, set the same new `version` in `.claude-plugin/plugin.json` and `tools/agent-notify/.claude-plugin/plugin.json`. Installed plugins only pick up changes when `version` changes.
2. After the merge: `git switch prod && git pull && git tag vX.Y.Z && git push origin vX.Y.Z`.
3. The `Release` workflow re-runs the checks, verifies that the tag matches both manifests and publishes the GitHub release.

Major: a skill, agent or tool is removed or renamed. Minor: something is added. Patch: fixes and wording.
