# Dark Factory Scenarios — Setup & Demo

These scenarios run with the stub. To evaluate a real local model, see [Evaluate a Local Model](README.md#evaluate-a-local-model) and the [published results](docs/results/README.md).

## Setup

```bash
git clone https://github.com/NathanMaine/agentic-evaluation-sandbox.git
cd agentic-evaluation-sandbox
pip install -e .
```

## Run a single scenario

```bash
aes run --scenario scenarios/dark-factory-fault-escalation.yaml --out out/dark-factory-test/

# Expected output:
# Run saved to out/dark-factory-test/runs/<run_id>.json
# Evidence appended to out/dark-factory-test/evidence.jsonl
# aes: warning: stub run, no agent was evaluated; ... Ignored scenario fields: ...
```

## Run the full demo

Run all three dark factory scenarios in sequence:

```bash
#!/bin/bash
echo "=== DARK FACTORY SCENARIO SUITE ==="
echo ""

for scenario in \
  "scenarios/dark-factory-fault-escalation.yaml" \
  "scenarios/dark-factory-spec-satisfaction.yaml" \
  "scenarios/dark-factory-digital-twin.yaml"
do
  name=$(grep "^title:" "$scenario" | sed 's/title: "//' | sed 's/"//')
  echo "Running: $name"
  echo "---"
  aes run --scenario "$scenario" --out "out/demo/$(basename $scenario .yaml)/"
  echo ""
done

echo "=== EVIDENCE AUDIT TRAIL ==="
cat out/demo/*/evidence.jsonl | python3 -m json.tool --json-lines | head -60
```

## What to show in the demo

1. **The scenario YAML**: what an evaluation should check. These files are public in this repository, so they are not a real holdout set. Keep your own outside anything the agent can read.

2. **The run output**: step-by-step Doer and Judge entries from the stub runner, marked `evaluated: false`. No satisfaction score is computed.

3. **The evidence JSONL**: append-only audit trail. Every run logged in a SHA-256 hash chain; `aes verify --out <dir>` detects later edits (unkeyed, see README).

4. **The architecture diagrams** in README.md: what runs today, from scenario file to verified evidence.
