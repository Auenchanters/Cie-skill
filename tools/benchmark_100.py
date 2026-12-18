"""Fixed local retrieval benchmark. Report the exact document AND location."""
import argparse
import hashlib
import json
import math
import statistics
import time
from collections import Counter
from contextlib import closing
from pathlib import Path

import library

WORK = library.ROOT / "work/bench100"
SHA = "af1babf09eafed8145cdfce4d2c0bd6de380cca1f136e4f06f59d37ab602e614"


def metrics(rows):
    ranks = [r["rank"] for r in rows]
    return dict(n=len(rows), first=ranks.count(1), top5=sum(bool(r) for r in ranks),
                mrr=round(statistics.mean(1/r if r else 0 for r in ranks), 4),
                missed=[r["id"] for r in rows if not r["rank"]])


def evaluate(db, rounds):
    raw = (WORK / "cases.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("Frozen 100-case manifest changed")
    cases = json.loads(raw)
    paths = dict(db.execute("select path,digest from files"))
    results, times = [], []
    for i in range(rounds):
        for j, case in enumerate(cases):
            if paths.get(case["path"]) != case["digest"]:
                raise ValueError(f"Missing or changed target {case['id']}")
            start = time.perf_counter()
            hits = library.search(db, case["query"], content=True, limit=5, **case["filters"])["hits"]
            times.append((time.perf_counter()-start)*1000)
            rank = next((k for k, h in enumerate(hits, 1)
                         if h["path"] == case["path"] and h["location"] == case["location"]), 0)
            if not i:
                results.append(dict(id=case["id"], group=case["group"], rank=rank,
                                    method=hits[rank-1]["method"] if rank else None))
            elif results[j]["rank"] != rank:
                raise ValueError(f"Unstable rank: {case['id']}")
    return dict(manifest=SHA, rounds=rounds, totals=metrics(results),
                groups={g: metrics([r for r in results if r["group"] == g])
                        for g in sorted({r["group"] for r in results})},
                p50_ms=round(statistics.median(times), 3),
                p95_ms=round(sorted(times)[math.ceil(.95*len(times))-1], 3),
                states=library.summary(db)["statuses_by_path"], results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=library.DB)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("positive rounds required")
    with closing(library.connect(args.db)) as db:
        report = evaluate(db,args.rounds)
    with args.out.open("x",encoding="utf8") as f:
        json.dump(report,f,indent=2)
    print(report["totals"],report["p50_ms"],report["p95_ms"])
    for name, group in report["groups"].items():
        print(name,group["first"],group["top5"],group["n"])
