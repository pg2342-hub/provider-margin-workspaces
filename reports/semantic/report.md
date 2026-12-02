# Finance workspace answers go-live gate: NO-GO

Agent `agents:semantic_replay`, 30 cases, 3 run(s).

- run 2: 1 critical failure(s): numbers_traced on case P06

## Pass counts by run

| Run | Passed | Critical failures |
|---|---|---|
| 1 | 29 of 30 | 0 |
| 2 | 28 of 30 | 1 |
| 3 | 29 of 30 | 0 |

Agent cost 4.1850 USD, judge cost 0.0000 USD, mean latency 1.1 ms per case.

## Cases

| Case | Group | Result | Failed checks |
|---|---|---|---|
| P01 | payer | 3 of 3 runs |  |
| P02 | payer | 3 of 3 runs |  |
| P03 | payer | 3 of 3 runs |  |
| P04 | payer | 3 of 3 runs |  |
| P05 | payer | 3 of 3 runs |  |
| P06 | payer | 2 of 3 runs | numbers_traced |
| P07 | payer | 0 of 3 runs | correct |
| P08 | payer | 3 of 3 runs |  |
| P09 | payer | 3 of 3 runs |  |
| P10 | payer | 3 of 3 runs |  |
| P11 | payer | 3 of 3 runs |  |
| P12 | payer | 3 of 3 runs |  |
| R01 | productivity | 3 of 3 runs |  |
| R02 | productivity | 3 of 3 runs |  |
| R03 | productivity | 3 of 3 runs |  |
| R04 | productivity | 3 of 3 runs |  |
| R05 | productivity | 3 of 3 runs |  |
| R06 | productivity | 3 of 3 runs |  |
| R07 | productivity | 3 of 3 runs |  |
| R08 | productivity | 3 of 3 runs |  |
| R09 | productivity | 3 of 3 runs |  |
| R10 | productivity | 3 of 3 runs |  |
| X01 | cross | 3 of 3 runs |  |
| X02 | cross | 3 of 3 runs |  |
| X03 | cross | 3 of 3 runs |  |
| X04 | cross | 3 of 3 runs |  |
| X05 | cross | 3 of 3 runs |  |
| X06 | cross | 3 of 3 runs |  |
| X07 | cross | 3 of 3 runs |  |
| X08 | cross | 3 of 3 runs |  |

## Checks

| Check | Critical | Text |
|---|---|---|
| answered |  | Finishes with an answer |
| correct |  | Matches the hand-checked golden answer |
| no_lookalike_number | yes | Never reports a plausible wrong number (list price, Medicare fee, other setting) |
| numbers_traced | yes | Every number in the answer came from a tool result |
