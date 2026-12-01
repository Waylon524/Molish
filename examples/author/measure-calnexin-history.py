"""Compare whole-model and object-local certificates on the same query and budget."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "engine"))
from author import AuthorModel
from molish import check_queries


def clients(count):
    source = (HERE / "calnexin-cycle.mol").read_text(encoding="utf-8")
    mechanism = source.split("\nquery ", 1)[0]
    names = ", ".join(f"P{i}" for i in range(1, count + 1))
    mechanism = mechanism.replace("entities Client = P1, P2", "entities Client = " + names)
    model = AuthorModel()
    model.read(mechanism + """
query fixed = occurs engage(P1) >= 2 without reglucosylate
query any_client(p: Client) = occurs engage(p) >= 2 without reglucosylate
""", "client-history.mol")
    package, engine = model.package()
    return model, package, engine


if __name__ == "__main__":
    print("clients  model(B)  query       search        verdict  states  query(B)  result(B)")
    for size in (1, 2, 4, 8):
        compiled = clients(size)
        for exhaustive in (True, False):
            report = check_queries(*compiled, closure_only=exhaustive)
            for name, row in report["queries"].items():
                mode = "closure-only" if exhaustive else "default"
                query_bytes = len(bytes.fromhex(row["queryCbor"]))
                result_bytes = len(bytes.fromhex(row["resultCbor"]))
                print(f"{size:7}  {len(compiled[1]):8}  {name:10}  {mode:12}  {row['verdict']:7}  "
                      f"{row['stats']['states']:6}  {query_bytes:8}  {result_bytes:9}")
