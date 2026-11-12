#!/usr/bin/env python3
# Copyright (C) 2023-2026 Davide Gessa
# This file is part of Qlasskit
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""Benchmark: expression counts per optimizer step and circuit size for a set of qlassf

Usage:
    python benchmarks/expr_benchmark.py                  # print table
    python benchmarks/expr_benchmark.py --save base.json # save baseline
    python benchmarks/expr_benchmark.py --compare base.json
"""

import argparse
import ast
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qlasskit import qlassf  # noqa: E402
from qlasskit.ast2logic import preprocess_ast, translate_ast  # noqa: E402
from qlasskit.boolopt import SympyTransformer, defaultOptimizer  # noqa: E402
from qlasskit.types import Qfixed, Qint  # noqa: E402

CASES = {
    "arith": (
        "def f(a: Qint[2], b: Qint[2]) -> Qint[2]:\n"
        "\tx = (a + b) * 2 - (a & b) | (a ^ b)\n"
        "\treturn x + (x >> 1)"
    ),
    "ifelse": (
        "def f(a: Qint[2], b: Qint[2], c: bool) -> Qint[2]:\n"
        "\tx = a + b\n"
        "\tif c:\n\t\tx = x - a\n\telse:\n\t\tx = x + a\n"
        "\treturn x"
    ),
    "for_range": (
        "def f(a: Qint[2]) -> Qint[2]:\n"
        "\tc = 0\n"
        "\tfor i in range(3):\n\t\tc += i * a\n"
        "\treturn c"
    ),
    "for_list": (
        "def f(a: Qint[2]) -> Qint[2]:\n"
        "\tc = 0\n"
        "\tfor x in [1, 2, 3]:\n\t\tc += x + a\n"
        "\treturn c"
    ),
    "matrix": (
        "def f(a: Qint[2]) -> Qint[2]:\n"
        "\tc = 0\n"
        "\tfor x in [[1, 2], [3, 4]]:\n\t\tfor y in x:\n\t\t\tc += y + a\n"
        "\treturn c"
    ),
    "bool_ops": (
        "def f(a: bool, b: bool, c: bool) -> bool:\n"
        "\treturn (a & b) | (c ^ (a | b)) & (not (a & c))"
    ),
    "selfref": (
        "def f(a: Qint[2]) -> Qint[2]:\n" "\ta = a + 1\n" "\ta += a\n" "\treturn a ** 2"
    ),
    "const_prop": (
        "def f(a: Qint[2]) -> Qint[2]:\n" "\tb = 3\n" "\tc = b * 2\n" "\treturn a + c"
    ),
}


def step_name(step) -> str:
    return getattr(step, "__name__", type(step).__name__)


def run_case(src: str) -> dict:
    fun = preprocess_ast(ast.parse(src).body[0])
    _, _, _, raw = translate_ast(fun, [Qint, Qfixed])

    counts = [("raw", len(raw))]
    cur = raw
    for step in defaultOptimizer.steps:
        if isinstance(step, SympyTransformer):
            cur = [(s, step.visit(e)) for s, e in cur]
        else:
            cur = step(cur)
        counts.append((step_name(step), len(cur)))

    qc = qlassf(src, to_compile=True).circuit()
    return {
        "raw": len(raw),
        "final": len(cur),
        "qubits": qc.num_qubits,
        "gates": qc.num_gates,
        "steps": counts,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--save", metavar="FILE", help="save results as JSON baseline")
    ap.add_argument(
        "--compare", metavar="FILE", help="compare against a saved baseline"
    )
    args = ap.parse_args()

    results = {name: run_case(src) for name, src in CASES.items()}

    if args.save:
        Path(args.save).write_text(json.dumps(results, indent=2))
        print(f"saved baseline to {args.save}")

    hdr = f"{'case':<12} {'raw':>4} {'final':>5} {'qubits':>6} {'gates':>6}  steps"
    print(hdr)
    print("-" * len(hdr))
    tot = {"raw": 0, "final": 0, "qubits": 0, "gates": 0}
    for name, r in results.items():
        steps = " -> ".join(f"{n}:{c}" for n, c in r["steps"])
        print(
            f"{name:<12} {r['raw']:>4} {r['final']:>5} {r['qubits']:>6} {r['gates']:>6}  {steps}"
        )
        for k in tot:
            tot[k] += r[k]
    print("-" * len(hdr))
    print(
        f"{'TOTAL':<12} {tot['raw']:>4} {tot['final']:>5} {tot['qubits']:>6} {tot['gates']:>6}"
    )

    if args.compare:
        base = json.loads(Path(args.compare).read_text())
        print(f"\ncomparison vs {args.compare} (negative final = fewer expressions):")
        for name, r in results.items():
            b = base[name]
            print(
                f"  {name:<12} exps {b['final']:>4} -> {r['final']:>4} "
                f"({r['final'] - b['final']:+d})  qubits {b['qubits']} -> {r['qubits']} "
                f"({r['qubits'] - b['qubits']:+d})  gates {b['gates']} -> {r['gates']} "
                f"({r['gates'] - b['gates']:+d})"
            )


if __name__ == "__main__":
    main()
