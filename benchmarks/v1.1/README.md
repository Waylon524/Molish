# Molish v1.1 benchmark data

The two reachability rounds contain 78 distinct queries across 30 finite models. Each starts from one explicit initial state, with limits of 1,024 states, 100,000 checks and 65,536 bytes per case. A correct decision contributes one point. An `UNKNOWN` contributes zero. The score measures answers under this budget.

## Reproduce the Molish results

From the repository root, run the following with Python 3.9 or newer.

```sh
python3 benchmarks/v1.1/check.py
# To exercise an extracted release:
python3 benchmarks/v1.1/check.py --exact --cli /path/to/molish-1.1.0/bin/molish
```

The checker recompiles the original models and queries, checks answers and witness lengths against reference distances, and invokes the offline verifier on every certificate. Use `--exact` with the historical release to compare the model, query and certificate digests and certificate sizes as well. The ledger includes both Molish releases and uses JSON null where there was no BioNetGen comparison. [Query ledger](reachability.json) · [All Molish inputs](models/)

The 46 shared binding questions comprise 16 about competing for two ligands and 30 about compatible receptor–ligand pairs. BioNetGen 2.9.3 generated a named reaction network for each BNGL input. The first comparison traversed the network's state graph. The second recovered the allowed pairs from the forward and reverse reactions, then computed the maximum number of simultaneously occupied ligands. For each of the four smallest selective-binding networks, full enumeration provided a second check on the matching calculation. Results record input and network hashes. The remaining 32 questions measure processing of individual molecules. [BNGL inputs](bngl/) · [Shared-ligand networks and verdicts](bionetgen-shared.json) · [Selective-binding networks and bounds](bionetgen-selective.json)

In the 32-receptor example, L1 and L2 can bind any receptor. L3 and L4 can bind only R1. Every allowed pair therefore uses R1, L1 or L2, so three pairs is an upper bound. The release produces a 104-byte certificate for this bound. Adding the single pair R2–L4 makes the four-pair goal reachable in four steps. [Original model](models/bottleneck-32.mol) · [Additional pair](models/bridge-32.mol)

## One-second binding

The single-pair model starts with one free molecule of each type and permits one irreversible binding. With constant effective rate k, the probability by one second is 1 − exp(−k). The native BioNetGen stochastic simulator ran 2,048 independent trajectories per rate. The recorded endpoints give 1,318 hits for k = 1/s and 1,758 for k = 2/s. The intervals reported on the project homepage are 95% Wilson intervals. [BNGL model at 1/s](binding.bngl) · [Simulation settings, endpoint samples and intervals](bionetgen-rates.json)

To compute the first-hit probability from Molish, use the PRISM 4.11 adapter with one of the model/configuration pairs below. Each enabled binding has its own constant rate in seconds⁻¹. For the single-pair case at 2/s, change `rates.attach.value` to 2. For the competition model, select `A_wins` or `B_wins` as the query with both rates present. Four probabilities were checked against analytic values, with a maximum absolute error below 8.1 × 10⁻¹¹. Both missing-rate controls were rejected before invoking PRISM. [Single-pair model](binding.mol) · [Rate configuration](binding.json) · [Competition model](race.mol) · [Competition rates](race.json) · [Numerical results and controls](prism-rates.json)

```sh
python3 adapters/prism/molish_prism.py benchmarks/v1.1/binding.mol benchmarks/v1.1/binding.json --prism /path/to/prism/bin/prism
```
