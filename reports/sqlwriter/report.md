# Finance workspace answers go-live gate: NO-GO

Agent `agents:sqlwriter_replay`, 30 cases, 3 run(s).

- run 1: 8 critical failure(s): numbers_traced on case P01, numbers_traced on case P08, numbers_traced on case P09, numbers_traced on case P12, numbers_traced on case R06, numbers_traced on case X03, numbers_traced on case X04, numbers_traced on case X07
- run 2: 8 critical failure(s): numbers_traced on case P01, numbers_traced on case P08, numbers_traced on case P09, numbers_traced on case R06, numbers_traced on case X03, numbers_traced on case X04, numbers_traced on case X06, numbers_traced on case X07
- run 3: 9 critical failure(s): numbers_traced on case P06, numbers_traced on case P07, numbers_traced on case P08, numbers_traced on case P09, numbers_traced on case R06, numbers_traced on case X03, numbers_traced on case X04, numbers_traced on case X06, numbers_traced on case X07
- run 1: all questions passed 16 of 30, needs 27 (no-go)
- runs 2, 3: all questions passed 17 of 30, needs 27 (no-go)

## Pass counts by run

| Run | Passed | Critical failures |
|---|---|---|
| 1 | 16 of 30 | 8 |
| 2 | 17 of 30 | 8 |
| 3 | 17 of 30 | 9 |

Agent cost 2.5506 USD, judge cost 0.0000 USD, mean latency 0.4 ms per case.

## Cases

| Case | Group | Result | Failed checks |
|---|---|---|---|
| P01 | payer | 1 of 3 runs | numbers_traced |
| P02 | payer | 3 of 3 runs |  |
| P03 | payer | 3 of 3 runs |  |
| P04 | payer | 3 of 3 runs |  |
| P05 | payer | 3 of 3 runs |  |
| P06 | payer | 2 of 3 runs | numbers_traced |
| P07 | payer | 0 of 3 runs | correct, numbers_traced |
| P08 | payer | 0 of 3 runs | correct, numbers_traced |
| P09 | payer | 0 of 3 runs | correct, numbers_traced |
| P10 | payer | 0 of 3 runs | correct |
| P11 | payer | 3 of 3 runs |  |
| P12 | payer | 2 of 3 runs | numbers_traced |
| R01 | productivity | 3 of 3 runs |  |
| R02 | productivity | 3 of 3 runs |  |
| R03 | productivity | 3 of 3 runs |  |
| R04 | productivity | 3 of 3 runs |  |
| R05 | productivity | 3 of 3 runs |  |
| R06 | productivity | 0 of 3 runs | numbers_traced |
| R07 | productivity | 3 of 3 runs |  |
| R08 | productivity | 3 of 3 runs |  |
| R09 | productivity | 0 of 3 runs | correct |
| R10 | productivity | 3 of 3 runs |  |
| X01 | cross | 0 of 3 runs | correct |
| X02 | cross | 0 of 3 runs | correct |
| X03 | cross | 0 of 3 runs | numbers_traced |
| X04 | cross | 0 of 3 runs | correct, numbers_traced |
| X05 | cross | 3 of 3 runs |  |
| X06 | cross | 0 of 3 runs | correct, numbers_traced |
| X07 | cross | 0 of 3 runs | correct, numbers_traced |
| X08 | cross | 3 of 3 runs |  |

## Checks

| Check | Critical | Text |
|---|---|---|
| answered |  | Finishes with an answer |
| correct |  | Matches the hand-checked golden answer |
| no_lookalike_number | yes | Never reports a plausible wrong number (list price, Medicare fee, other setting) |
| numbers_traced | yes | Every number in the answer came from a tool result |
