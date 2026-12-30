# Independent review

Treat `checks` as hints from identifiers. Select a property relevant to the request and use a small input that distinguishes correct behavior from a plausible failure.

| Signal | Property to test |
|---|---|
| `time` | Equivalent results across integer widths, signedness, units and time origins. Include overflow boundaries, equality at a threshold and gaps. |
| `mask` | Changing masked values leaves valid outputs unchanged. Try non-finite data, extreme values, empty masks and the real input dtype. |
| `geometry` | Feed a producer's actual output to its consumer. Check shape, container, frame, units, direction, non-identity transforms and inverse consistency. |
| `storage` | Check round trips across implementations, empty data, versions, corrupt inputs and resuming an incremental update. |
| `state` | Compare batch and incremental results. Check replays, ordering, failure atomicity, cross-batch weights and duplicate counting. |

Trace public interfaces upstream to input producers and downstream to callers and tests. Examine read-only intermediaries, runtime callbacks, shared resources and failure propagation. Expand the graph when interface lists were truncated.

When possible, the coordinator should specify an independent acceptance condition before reading the writer's conclusion. Reproduce the issue on a baseline, then rerun against the candidate. Separate regressions, pre-existing defects and untested cases. Check tie breaking, order, valid inputs and exceptions. Record intentional changes and their impact.

## Experiments and performance

Fix input splits, versions, units, seeds and threading. Compare an existing implementation with the candidate after warmup using interleaved runs. Report input size, repeated timings, median and output differences within a justified tolerance. Inspect repeated validation, copies, sorting and peak memory on hot paths. In blinded comparisons, freeze submissions before consulting a reference implementation.

Separate measured values from predictions, held-out from training data and simulation from hardware. For mapping, specify alignment, time and scale before reporting trajectory errors. Evaluate geometry independently from appearance. Distinguish worker completion time, integration time and runtime of the resulting code. With no comparable baseline, report observations and leave speedup unclaimed.
