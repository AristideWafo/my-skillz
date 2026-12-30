# my-skillz

Portable skills, specialized development agents, and deterministic hooks for Claude and Codex.

Each skill uses a shared portable core:

```text
skills/skill-name/
├── SKILL.md              # Claude and Codex instructions
├── references/           # Loaded only when the task needs them
└── agents/openai.yaml    # Optional Codex UI metadata; ignored by Claude
```

## Layout

```text
.claude-plugin/    Claude Code plugin and marketplace manifests
skills/            Agent Skills, shared by Claude and Codex
agents/            Agent definitions (source)
codex/agents/      Generated Codex agents
hooks/             Hook scripts and the plugin hooks.json
tools/             Standalone tools, one folder each
docs/video/        Illustrated guide to the two video skills
scripts/, tests/   Validation, generation, installation
```

## Tools

| Tool | What it does | Claude Code | Gemini CLI | Codex |
|---|---|---|---|---|
| [agent-notify](tools/agent-notify/README.md) | macOS notification when the agent waits or finishes; Allow/Deny popup | yes | notifications only | not tested |
| [claude-usage-monitor](tools/claude-usage-monitor/README.md) | Subscription quota and pace in the status line | yes | no | not tested |

## Skills

| Skill | Use for | Route elsewhere when |
|---|---|---|
| `frontend-application-builder` | Browser-facing features, accessibility, responsive UI, frontend tests | The primary work is backend behavior or system architecture |
| `backend-service-builder` | APIs, services, jobs, authorization, persistence, migrations | The primary work is frontend presentation or architecture exploration |
| `ansible-project-builder` | Ansible playbooks, roles, inventories, variables, tests | The task is wider delivery-system design |
| `cicd-pipeline-builder` | CI/CD workflows, releases, promotion, deployment strategy | The change is inside a Docker image or Ansible artifact |
| `docker-builder` | Dockerfiles, images, build contexts, Compose | The task is the wider delivery pipeline |
| `grafana-dashboard-builder` | Grafana dashboards, panels, variables, queries | The task is cross-system observability or incident diagnosis |
| `sre-observability-expert` | Incidents, reliability, performance, SLI/SLO, observability design | A concrete artifact has a specialized skill |
| `video-montage` | Vlogs, talking-head videos, TikToks and Shorts: plan, cut, caption, mix, export | The request is a stylised transition or visual effect |
| `video-effects` | Over 100 transitions, animated titles, screen demos, layouts, looks, sound design, study of a reference | The work is story, cutting, captions or export |
| `doc-coauthoring` | Technical documents, RFCs, proposals, decision records | The request is a trivial one-paragraph edit |

The two video skills need [FFmpeg](https://ffmpeg.org). Start with the illustrated [video guide](docs/video/README.md).

## Agents

Five equivalent agents are provided in Claude and Codex formats, installed through the plugin or user-level links:

| Agent | Responsibility | Default boundary |
|---|---|---|
| `frontend-implementer` | Implement bounded browser-facing work | Frontend files and contracts |
| `backend-implementer` | Implement bounded server-side work | Backend files, data, and APIs |
| `platform-release-engineer` | Delivery, containers, infrastructure, deployment, observability | Route through the relevant DevOps skill |
| `software-reviewer` | Independent correctness, security, and test review | Read-only |
| `solution-architect` | Cross-boundary contracts and architecture decisions | Read-only |

`agents/*.md` is the single source, in Claude format. `codex/agents/*.toml` is generated from it with `python3 scripts/build_agents.py`; never edit the TOML files. Agent descriptions are intentionally narrow so small tasks stay with the primary agent and parallel agents do not edit overlapping files.

## Hooks

Claude and Codex both run the same dependency-free Python handlers:

- `SessionStart`: injects a small stack, branch, and routing snapshot without reading secrets;
- `PreToolUse`: blocks a narrow set of catastrophic local deletion, Git, Docker, formatting, and raw-device commands;
- `PostToolUse`: reports syntax errors after direct edits to JSON, TOML, Python, or Markdown.

The platform adapters are `hooks/hooks.json` (Claude plugin) and `.codex/hooks.json` (Codex, this repository only). Hooks do not auto-deploy, auto-approve, or replace normal sandbox and permission controls. Both platforms require project trust before local hooks run.

## Design conventions

- Inspect the project before introducing a new convention.
- Preserve coherent project architecture unless a concrete defect justifies migration.
- Keep discovery descriptions short and discriminating.
- Put decision logic and safety boundaries in `SKILL.md`; put conditional detail in `references/`.
- Use absolute language only for genuine security, data-integrity, authorization, or workflow invariants.
- Verify version-sensitive guidance from primary documentation when making a material change.
- Define completion through checks proportional to the task and report anything not verified.
- Keep product-specific metadata outside the portable `SKILL.md` body.

## Validation

Run the dependency-free repository validator:

```bash
python3 scripts/validate_skills.py
python3 -m unittest tests/test_hooks.py tests/test_scripts.py tests/test_video.py
```

It checks folder/frontmatter compatibility, required files, reference links, unfinished placeholders, fence balance, portable entrypoints, and unsafe mutable action examples.

Skill regression cases are in [tests/behavioral-scenarios.md](tests/behavioral-scenarios.md), and delegation cases are in [tests/agent-scenarios.md](tests/agent-scenarios.md). They evaluate behavior and boundaries, not wording snapshots.

## Installing or using

Use one of these two methods for Claude Code, not both, or every skill and agent appears twice.

**Claude Code plugin** (skills, agents, and hooks):

```bash
claude plugin marketplace add AristideWafo/my-skillz
claude plugin install my-skillz@my-skillz
```

Claude Code ignores `permissionMode` in plugin agents, so the read-only agents are then limited only by their tool list, which still includes `Bash`.

**Local links** (Claude Code and Codex, edits apply from this checkout, no global hooks):

```bash
python3 scripts/install.py         # dry run
python3 scripts/install.py --yes
```

It links each skill into `~/.claude/skills` and `~/.agents/skills`, and the agent folders into `~/.claude/agents` and `~/.codex/agents`. It never replaces an existing file, directory or symlink; remove a stale link by hand first.

`agents/openai.yaml` inside a skill improves Codex presentation but is not required by the portable workflow.

## Maintenance

When changing a skill:

1. reproduce the decision failure or add a realistic scenario;
2. make the narrowest instruction or reference change that fixes it;
3. run `python3 scripts/validate_skills.py`;
4. review cross-skill routing and version-sensitive claims;
5. avoid adding generic explanations the agent already knows.

The latest repository-wide audit is documented in [docs/quality-audit-2026-08-31.md](docs/quality-audit-2026-08-31.md).

## Versions

Releases follow [SemVer](https://semver.org) and are published as `vX.Y.Z` tags on the [releases page](https://github.com/AristideWafo/my-skillz/releases). To update an installed plugin:

```bash
claude plugin marketplace update my-skillz
claude plugin update my-skillz@my-skillz
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT. See [LICENSE](LICENSE).
