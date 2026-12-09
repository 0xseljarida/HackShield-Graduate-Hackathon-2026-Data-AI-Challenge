## Decision branch plan

0. understand the Porject needs. **done**
1. Load CLM-SYN-001.json and read two values: the €1,850 estimate and €300 deductible. **done**
2. Check the collision coverage and policy dates. Return covered, €1,550, and citations for C-01 and C-05. Write one test for that result. **done**
3. Add 002: a missing estimate goes to human review. **done**
4. Add 003: conflicting dates and amounts go to fraud review. **done**
5. Add 004: a mechanical failure is not covered. Cite C-02. **done**
6. Run all four tests and verify that every citation resolves to evidence. Check that the decision still works with only the EvidenceStore and no raw claim files. **done**

## Run the decision tests

From the hackathon repository root, using your Python environment:

```bash
python3 -m pip install -r requirements-decision.txt
PYTHONPATH=src python3 -m unittest discover -s tests/decision -v
```

The handoff check reads the four files under `results/evidence/` when present. The decision-only checkout uses the smaller test fixtures. To run against the original handoffs from the evidence branch without merging it:

```bash
evidence_dir=$(mktemp -d)
for case in 001 002 003 004; do
  git show "origin/BRANCH_EL_JARIDA_ALIOUALI-evidence:results/evidence/CLM-SYN-$case.json" \
    > "$evidence_dir/CLM-SYN-$case.json"
done
VERICLAIM_EVIDENCE_DIR="$evidence_dir" PYTHONPATH=src \
  python3 -m unittest discover -s tests/decision -p test_handoff.py -v
```
