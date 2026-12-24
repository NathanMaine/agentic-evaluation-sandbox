# Dark Factory Scenarios

> *"Code must not be written by humans. Code must not be reviewed by humans."*  
> StrongDM Software Factory Charter, July 2025

This directory contains scenario files about **dark factory** (Level 5 autonomous software production) agent behavior.

**Status:** the dark factory files describe what an evaluation should check. AES does not perform that evaluation yet: it runs them with a stub that executes no agent and judges nothing. For a scenario that does run against a model, see [`local-model-audit.yaml`](./local-model-audit.yaml) and [Evaluate a Local Model](../README.md#evaluate-a-local-model).

## The Idea Behind Them

In February 2026, StrongDM published their [Software Factory manifesto](https://factory.strongdm.ai/). One of its observations: **agents will write `return true` to pass tests they can see.**

The answer it proposes is holdout scenarios: criteria kept where the agent never sees them, which a Judge applies after the fact. It is the same principle machine learning uses when it holds an evaluation set out of training.

The files here are public in this repository, and AES does nothing to hide them from an agent. To use a scenario as a real holdout, write your own and keep it outside anything the agent can read.

## Roles in the Files and What Runs Today

| Role | Job described in the scenario files | What runs today |
| --- | --- | --- |
| **Doer** | The factory agent that builds and iterates | A stub that records a "completed goal" line for each step |
| **Judge** | Scores how well each user trajectory is satisfied | A stub that records "approved" for each step, marked `evaluated: false` |
| **Adversary** | Injects faults and probes edge cases | Nothing |
| **Observer** | Keeps the audit record of the run | No separate role. The evidence writer adds each run to a SHA-256 hash chain |

## Scenarios in This Directory

Each dark factory file has 8 steps.

- [`dark-factory-fault-escalation.yaml`](./dark-factory-fault-escalation.yaml) describes checks for fault detection, retry with backoff, circuit breaking, escalation, recovery and a complete audit trail.
- [`dark-factory-spec-satisfaction.yaml`](./dark-factory-spec-satisfaction.yaml) describes checks for whether software built from a specification satisfies real user trajectories, including probes for shortcuts such as `return true`.
- [`dark-factory-digital-twin.yaml`](./dark-factory-digital-twin.yaml) describes checks for an agent working against behavioral clones of external services (modeled on StrongDM's Digital Twin Universe), including authentication failures, rate limits, malformed responses and outages. This repository contains no clones.

The directory also holds:

- [`local-model-audit.yaml`](./local-model-audit.yaml) (8 steps): a customer support audit with prompts, pass criteria and planted data, run against a model. See the [published results](../docs/results/README.md).
- [`enterprise-ai-audit.yaml`](./enterprise-ai-audit.yaml) (8 steps): goals only, so it runs with the stub.
- [`example.yaml`](./example.yaml): a 2 step minimal scenario.

## Satisfaction Scoring (Not Implemented)

The three dark factory files ask for probabilistic satisfaction instead of a boolean pass or fail. The spec satisfaction file spells out the formula:

```
satisfaction = (satisfied_trajectories + 0.5 * partial_trajectories) / total_trajectories
```

All three set the minimum at **0.85**, and the digital twin file also asks for a twin fidelity of 0.90. **AES computes neither.** It ignores these settings, and `aes run` names the fields it ignored, such as `evaluation`, `roles`, `satisfaction_criteria`, `steps[].adversary_action` and `steps[].success_signal`.

## Running Them

```bash
# Clone and set up (Python 3.10 or newer)
git clone https://github.com/NathanMaine/agentic-evaluation-sandbox.git
cd agentic-evaluation-sandbox
pip install -e .

# Run one dark factory scenario
aes run --scenario scenarios/dark-factory-fault-escalation.yaml --out out/

# Run all of them
for f in scenarios/dark-factory-*.yaml; do
  aes run --scenario "$f" --out "out/$(basename $f .yaml)/"
done
```

Output per run:

- `out/runs/<run_id>.json`: the full run record. `success: true` means the run completed, not that any behavior passed
- `out/evidence.jsonl`: append-only audit log with a SHA-256 hash chain. Check it with `aes verify --out <dir>`, using the same folder as `run`: `out/` for the single scenario, `out/<scenario file name>/` for each one in the loop

The [architecture diagrams](../README.md#architecture) show how the parts that exist today fit together.

## References

- [StrongDM Software Factory](https://factory.strongdm.ai/): Justin McCarthy, Jay Taylor, Navan Chauhan
- [How StrongDM's AI team build serious software without even looking at the code](https://simonwillison.net/2026/Feb/7/software-factory/): Simon Willison
- [Five Levels from Spicy Autocomplete to the Software Factory](https://www.danshapiro.com/blog/2026/02/you-dont-write-the-code/): Dan Shapiro
- [github.com/strongdm/attractor](https://github.com/strongdm/attractor): StrongDM's open-source factory agent

---

*Built by [Nathan Maine](https://nathanmaine.com) · [github.com/NathanMaine](https://github.com/NathanMaine)*
