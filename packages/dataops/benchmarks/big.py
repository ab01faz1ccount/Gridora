"""Large-data run (default 1,000,000 rows) for the operations that grow with the data: join, group_aggregate,
pivot, unpivot, map_values, compare_tables, remove_duplicates (rules), sort, clean_text.

    python benchmarks/big.py [--rows 1000000] [--only "join"] [--out big.json]

Data is generated vectorised (no Python row loop, no numpy) from a hash of the row number, so it is deterministic and
a 1M-row table is built in about a second. Every case runs in a FRESH subprocess (its own peak RSS) through the public
executor and the real ParquetTableStore; one timed call per case (these are seconds-long, a warm-up would double the
run on a 1-core machine). "apply" includes reading the input, planning, and writing the result (a new version or table).
"""
from __future__ import annotations

import argparse
import json
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tests")]

CITIES = ["تهران", "کرج", "قم", "شیراز", "اصفهان", "تبریز", "مشهد", "یزد", "اهواز", "رشت", "کرمان", "ساری"]


def make(n: int, out: Path) -> None:
    import polars as pl

    def h(salt: int) -> pl.Expr:
        return pl.col("i").hash(seed=salt) % 2**31

    base = pl.DataFrame({"i": pl.int_range(n, eager=True)})
    main = base.select(
        pl.col("i").cast(pl.Int64).alias("id"),
        ("k" + (h(1) % (n // 10 + 1)).cast(pl.String).str.zfill(7)).alias("key"),
        (h(2) % 12).replace_strict({i: c for i, c in enumerate(CITIES)}, return_dtype=pl.String).alias("city"),
        ((h(3) % 12) + 1).cast(pl.String).alias("month"),
        ((h(4) % 1_000_000) / 100.0).alias("amount"),
        pl.when(h(5) % 10 == 0).then(None).otherwise((h(6) % 100).cast(pl.Int64)).alias("qty"),
        pl.when(h(7) % 10 == 0).then(pl.lit("علي رضا")).otherwise(pl.lit("علی رضا")).alias("name"),
    )
    lookup_n = n // 10
    right = pl.DataFrame({"i": pl.int_range(lookup_n, eager=True)}).select(
        ("k" + pl.col("i").cast(pl.String).str.zfill(7)).alias("key"),
        (pl.col("i") % 977).cast(pl.Float64).alias("weight"),
        ("گروه " + (pl.col("i") % 50).cast(pl.String)).alias("label"),
    )
    other = main.with_columns(  # the "second version": 1% of the amounts changed, 0.5% of the rows gone, 0.5% new
        pl.when(pl.col("id").hash(seed=8) % 100 == 0).then(pl.col("amount") + 1).otherwise(pl.col("amount")).alias("amount")
    ).filter(pl.col("id").hash(seed=9) % 200 != 0)
    extra = base.head(n // 200).select((pl.col("i") + n).cast(pl.Int64).alias("id"), pl.lit("k0000000").alias("key"),
                                       pl.lit("تهران").alias("city"), pl.lit("1").alias("month"),
                                       pl.lit(1.0).alias("amount"), pl.lit(1, dtype=pl.Int64).alias("qty"), pl.lit("x").alias("name"))
    other = pl.concat([other, extra])
    out.mkdir(parents=True, exist_ok=True)
    for name, df in (("main", main), ("right", right), ("other", other)):
        df.write_parquet(out / f"{name}.parquet", compression="zstd")


def op(type_: str, **params):  # type: ignore[no-untyped-def]
    return {"type": type_, "params": params}


T_MAIN, T_RIGHT, T_OTHER = "t0", "t1", "t2"
CASES: dict[str, dict] = {  # type: ignore[type-arg]
    "join (N x N/10 keys, left)": {**op("join", how="left", left_on=["key"], right_on=["key"]), "extra": [T_RIGHT]},
    "join (inner, trim+case+variants on text key)": {**op("join", how="inner", left_on=["key"], right_on=["key"], trim=True,
                                                          case_sensitive=False, ignore_variants=True), "extra": [T_RIGHT]},
    "group_aggregate (12 groups, 3 aggregates)": op("group_aggregate", by=["city"], aggregations=[
        {"fn": "sum", "column": "amount"}, {"fn": "avg", "column": "amount"}, {"fn": "count"}]),
    "group_aggregate (N/10 keys, 3 aggregates)": op("group_aggregate", by=["key"], aggregations=[
        {"fn": "sum", "column": "amount"}, {"fn": "avg", "column": "qty"}, {"fn": "count"}]),
    "group_aggregate (N/10 keys, variants, sorted)": op("group_aggregate", by=["key"], ignore_variants=True, sort_groups=True,
                                                       aggregations=[{"fn": "sum", "column": "amount"}]),
    "pivot (12 cities x 12 months)": op("pivot", index=["city"], columns="month", values="amount", fn="sum"),
    "pivot (N/10 keys x 12 months)": op("pivot", index=["key"], columns="month", values="amount", fn="sum"),
    "unpivot (3 value columns)": op("unpivot", id_columns=["id"], value_columns=["amount", "qty", "month"]),
    "map_values (N values, N/10 mapping)": {**op("map_values", column="key", lookup_key="key", lookup_value="label",
                                                 output="new_column"), "extra": [T_RIGHT]},
    "compare_tables (N vs N, 1% changed)": {**op("compare_tables", keys=["id"], other_keys=["id"]), "extra": [T_OTHER]},
    "remove_duplicates (key, keep max amount)": op("remove_duplicates", columns=["key"], keep="max", by_column="amount"),
    "remove_duplicates (key, most_filled)": op("remove_duplicates", columns=["key"], keep="most_filled"),
    "remove_duplicates (key, first)": op("remove_duplicates", columns=["key"]),
    "sort (text + number)": op("sort", keys=[{"column": "city"}, {"column": "amount", "direction": "desc"}]),
    "clean_text (Persian options)": op("clean_text", columns=["name"], arabic_letters_to_persian=True),
}


def child(case: str, rows: int, data: Path) -> None:
    import polars as pl
    from fakes import FakeExecContext
    from gridora_contracts.models import DataTableTarget, Operation

    from gridora_dataops import DataOpsExecutor, create_table_store

    root = Path(tempfile.mkdtemp(prefix="gridora-big-"))
    ids = iter(f"t{i}" for i in range(1000))
    store = create_table_store(lambda o, t, v: root / o / t / f"v{v}.parquet", new_id=ids.__next__)
    for name in ("main", "right", "other"):
        store.create_table("u1", "w1", name, pl.read_parquet(data / f"{name}.parquet"))
    ctx = FakeExecContext(store=store)
    spec = CASES[case]
    operation = Operation(type=spec["type"], target=DataTableTarget(table_id=T_MAIN), params=spec["params"],
                          extra_targets=[DataTableTarget(table_id=t) for t in spec.get("extra", [])])
    ex = DataOpsExecutor()
    base = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024  # MB after loading the inputs
    t0 = time.perf_counter()
    res = ex.apply(operation, ctx)
    seconds = time.perf_counter() - t0
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(json.dumps({"case": case, "rows": rows, "status": res.status, "seconds": round(seconds, 2),
                      "affected_rows": getattr(res.affected, "rows", None), "peak_mb": round(peak),
                      "over_input_mb": round(peak - base), "error": (res.errors[0].message if res.errors else None)}))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=1_000_000)
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--child", default="")
    ap.add_argument("--data", default="")
    a = ap.parse_args()
    if a.child:
        child(a.child, a.rows, Path(a.data))
        return
    data = Path(tempfile.mkdtemp(prefix="gridora-bigdata-"))
    t0 = time.perf_counter()
    make(a.rows, data)
    print(f"data: {a.rows:,} rows generated in {time.perf_counter() - t0:.1f}s", file=sys.stderr)
    out = []
    for case in CASES:
        if a.only and a.only not in case:
            continue
        p = subprocess.run([sys.executable, __file__, "--child", case, "--rows", str(a.rows), "--data", str(data)],
                           capture_output=True, text=True, timeout=1500, check=False)
        line = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else json.dumps({"case": case, "error": p.stderr[-300:]})
        print(line)
        out.append(json.loads(line))
    if a.out:
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
