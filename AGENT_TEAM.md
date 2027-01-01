# Agent Team - Project Doc

Status: **V01, PLAN. Waiting for approval. No agents built yet.**

## Goal
- Team of agents, each with one job
- Big work split into parts, run by subagents
- Panel review only when asked
- Panel scores each category, notes fixes, work improves, panel scores again

## Team (proposed)
| Agent | Job | Can edit files |
|---|---|---|
| planner | Split big work into small parts | No |
| researcher | Find and verify facts | No |
| designer | Layout, colour, type, design spec | Yes |
| builder | Write code. Many can run together | Yes |
| writer | Page text, emails, client docs | Yes |
| tester | Run it, find what breaks | No |

Main Claude session = lead. It hands out parts and joins results.

## Panel (proposed)
| Judge | Scores | Weight |
|---|---|---|
| design-judge | Look, hierarchy, originality | 25% |
| ux-judge | Ease of use, mobile, accessibility | 20% |
| code-judge | Correctness, speed, clean code | 20% |
| content-judge | Facts, clarity, tone | 20% |
| goal-judge | Does it meet the brief? | 15% |

- Judges cannot edit files, and do not see each other's scores
- Score 1 to 10 per category, with proof for each point
- Each note: problem, where, fix, priority (P1 / P2 / P3)
- Pass = weighted average 8+, no category below 7, no open P1
- Category does not apply: mark N/A, reweight the rest

## Commands (proposed)
| Command | Does |
|---|---|
| `/team <task>` | Plan, ask approval, split, build, test |
| `/panel <work>` | Review and score. Changes nothing |
| `/improve` | Fix panel notes, P1 first. Then offer re-score |

## Files (proposed)
- `.claude/agents/` : 6 workers + 5 judges
- `.claude/skills/` : team, panel, improve
- `reviews/<project>_V01.md`, `_V02.md` : scores and change log per round

## Open decisions
- Where it lives: this repo, or a private repo
- Work type: websites first, or general

## Change log
| Version | Change |
|---|---|
| V01 | First plan |
