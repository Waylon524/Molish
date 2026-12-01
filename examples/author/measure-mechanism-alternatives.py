"""Compare the analysis reports to independently written ordinary Molish queries."""

from itertools import combinations, product
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "engine"))
from author import AuthorModel
from molish import check_queries


def check_with_queries(source, queries, **options):
    model = AuthorModel()
    model.read(source, "trial.mol")
    package, engine = model.package()
    if queries:
        model.read("".join(line + "\n" for line in queries), "additional-queries.mol")
        extended, engine = model.package()
        assert package == extended, "adding queries changed the model"
    return check_queries(model, package, engine, **options)


def imprinting():
    source = (HERE / "igf2-h19-imprinting.mol").read_text()
    guard = "when in_cis(p, c) & igf2(p)"
    assert source.count(guard) == 1
    pairs = list(product(("H19_M", "H19_P"), ("Igf2_M", "Igf2_P")))
    queries = [f"query pair_{h}_{i} = is(Output, {h}, initiated) & is(Output, {i}, initiated)"
               for h, i in pairs]
    print("Igf2/H19: H19 (maternal, paternal) x Igf2 (maternal, paternal), row-major")
    for label, variant, expected in [
        ("cis", guard, ["NO", "YES", "NO", "NO"]),
        ("trans", "when not in_cis(p, c) & igf2(p)", ["YES", "NO", "NO", "NO"]),
        ("unrestricted", "when igf2(p)", ["YES", "YES", "NO", "NO"]),
    ]:
        report = check_with_queries(source.replace(guard, variant), queries, binding_targets=["both_genes"],
                                    reachable_bindings=[["both_genes"]])
        rows = [report["queries"][f"pair_{h}_{i}"] for h, i in pairs]
        observed = [row["verdict"] for row in rows]
        assert observed == expected
        endpoint = report["queries"]["both_genes"]["bindingsAtEnd"]
        assert endpoint["complete"] and len(endpoint["matches"]) == 1
        coverage, = report["reachableBindings"]
        assert coverage["complete"] and coverage["totalBindings"] == 16
        found = {(row["binding"]["h"], row["binding"]["i"]): row["cases"][0]["verdict"]
                 for row in coverage["rows"]}
        assert [found[pair] for pair in pairs] == observed
        assert all(value == "NO" for pair, value in found.items() if pair not in pairs)
        results = sum(len(bytes.fromhex(row["resultCbor"])) for row in rows)
        print(f"  {label}: {observed}, first endpoint {endpoint['matches']}, "
              f"{results} B for 4 hand-selected pairs, {coverage['resultBytes']} B for all 16")


def blocking_sets(filename, target, candidates, expected):
    source = (HERE / filename).read_text()
    queries = []
    targets = {frozenset(): target}
    for size in range(1, len(candidates) + 1):
        for subset in combinations(candidates, size):
            name = "disable_" + "_".join(subset)
            targets[frozenset(subset)] = name
            queries.append(f"query {name} = {target} without {', '.join(subset)}")
    report = check_with_queries(source, queries, minimal_blocks=[[target, *candidates]])
    rows = {subset: report["queries"][name] for subset, name in targets.items()}
    assert rows[frozenset()]["verdict"] == "YES"
    assert all(row["verdict"] in ("YES", "NO") for row in rows.values())
    minimal = [s for s, row in rows.items() if row["verdict"] == "NO"
               and all(rows[s - {rule}]["verdict"] == "YES" for rule in s)]
    assert set(minimal) == expected
    analysis, = report["minimalBlocks"]
    assert analysis["complete"]
    assert {frozenset(entry["rules"]) for entry in analysis["sets"]} == expected
    results = sum(len(bytes.fromhex(row["resultCbor"])) for row in rows.values())
    verified_bytes = sum(len(bytes.fromhex(row["resultCbor"])) for row in analysis["evaluations"])
    print(f"{filename}: {len(rows)} subsets checked manually, {results} B results; "
          f"{len(analysis['evaluations'])} solver calls for minimal blocks, {verified_bytes} B results")
    for s in minimal:
        print("  minimal: " + ", ".join(sorted(s)))
        for rule in sorted(s):
            events = rows[s - {rule}]["events"]
            print(f"    restore {rule}: " + " -> ".join(e["rule"] for e in events))


def member_counts():
    source = (HERE / "meiotic-crossover.mol").read_text()
    report = check_with_queries(source, [])
    rows = report["invariants"]
    for name in ("no_three_B", "no_three_b", "balanced"):
        assert rows[name]["status"] == "PASS"
        show_cost(name, rows[name]["violation"])
    write = " & set(Distal, p, B)"
    assert source.count(write) == 1
    failure = check_with_queries(source.replace(write, ""), [])["invariants"]["balanced"]
    assert failure["status"] == "FAIL"
    step, = failure["violation"]["events"]
    assert step["rule"] == "crossover"
    print("  omitted reciprocal write:", step["rule"], step["binding"])

    source = (HERE / "nucleosome-assembly.mol").read_text()
    queries = check_with_queries(source, [])["queries"]
    for original, counted, expected in [("nucleosome", "full_templates", "YES"),
                                        ("split_only", "full_after_split", "NO")]:
        assert queries[original]["verdict"] == queries[counted]["verdict"] == expected
        show_cost(original, queries[original])
        show_cost(counted, queries[counted])


def show_cost(name, result):
    q = len(bytes.fromhex(result["queryCbor"]))
    r = len(bytes.fromhex(result["resultCbor"]))
    print(f"  {name}: {q} B query, {r} B result, {result['stats']['checks']} checks")


if __name__ == "__main__":
    imprinting()
    blocking_sets("adenylate-buffering.mol", "restored", ("ck", "ak"), {frozenset(("ck", "ak"))})
    blocking_sets("channel-gating.mol", "transported", ("open_by_signal", "open_by_voltage", "transit"),
                  {frozenset(("open_by_signal", "open_by_voltage")), frozenset(("transit",))})
    member_counts()
