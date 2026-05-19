#!/usr/bin/env python3
"""Validate the agent-extracted SA Transnet rule pack against the SUDESTADA brief.

The take-home test brief specifies six per-charge ground-truth amounts for the
SUDESTADA bulk carrier calling at Durban. This script runs that vessel through
whatever Transnet rule pack is currently active (extracted by the LLM, not a
hardcoded fixture) and prints a per-charge diff table. Treat as a regression
harness: a clean run requires a Transnet rule pack to be active first (upload
the PDF through the UI, or pass --rules pointing at the persisted pack file).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


VESSEL_SUDESTADA: dict = {
    "vessel_metadata": {
        "name": "SUDESTADA",
        "built_year": 2010,
        "flag": "MLT - Malta",
        "classification_society": "Registro Italiano Navale",
        "call_sign": None,
    },
    "technical_specs": {
        "imo_number": None,
        "type": "Bulk Carrier",
        "dwt": 93274,
        "gross_tonnage": 51300,
        "net_tonnage": 31192,
        "loa_meters": 229.2,
        "beam_meters": 38.0,
        "moulded_depth_meters": 20.7,
        "lbp_meters": 222.0,
        "draft_sw_s_w_t": [14.9, 0.0, 0.0],
        "suez_gt": None,
        "suez_nt": 49069,
    },
    "operational_data": {
        "port": "Durban",
        "cargo_quantity_mt": 40000,
        "days_alongside": 3.39,
        "arrival_time": "2024-11-15T10:12:00",
        "departure_time": "2024-11-22T13:00:00",
        "activity": "Exporting Iron Ore",
        "num_operations": 2,
        "num_holds": 7,
    },
}


EXPECTED_CHARGES: list[dict] = [
    {"name": "Light Dues",     "expected": 60_062.04, "match": [r"light\s*dues"]},
    {"name": "Port Dues",      "expected": 199_549.22, "match": [r"port\s*dues"]},
    {"name": "Towage Dues",    "expected": 147_074.38, "match": [r"towage"]},
    {"name": "VTS Dues",       "expected": 33_315.75, "match": [r"\bvts\b", r"vessel\s*traffic"]},
    {"name": "Pilotage Dues",  "expected": 47_189.94, "match": [r"pilotage"]},
    {"name": "Running Lines",  "expected": 19_639.50, "match": [r"running\s*(of\s*vessel\s*)?lines"]},
]
EXPECTED_TOTAL = sum(c["expected"] for c in EXPECTED_CHARGES)


def find_default_pack() -> Path | None:
    """Locate the most likely Transnet rule pack on disk."""
    candidates = sorted((ROOT / ".runtime" / "rule_packs").glob("*transnet*.json"))
    if not candidates:
        candidates = sorted((ROOT / ".runtime" / "rule_packs").glob("*south_africa*.json"))
    if not candidates:
        candidates = sorted((ROOT / ".runtime" / "rule_packs").glob("*za_tariff*.json"))
    return candidates[-1] if candidates else None


def run_core(core: Path, rule_pack_path: Path, vessel: dict) -> dict:
    """Invoke port_tariff_core --mode calculate with the given vessel + pack."""
    rule_pack = json.loads(rule_pack_path.read_text())
    payload = {"vessel": vessel, "rule_pack": rule_pack}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as temp:
        json.dump(payload, temp)
        input_path = Path(temp.name)
    try:
        completed = subprocess.run(
            [
                str(core), "--mode", "calculate",
                "--rules", str(rule_pack_path),
                "--fixture", str(ROOT / "data" / "empty_vessel.template.json"),
                "--providers", str(ROOT / "data" / "model_providers.example.json"),
                "--input", str(input_path),
            ],
            check=False, text=True, capture_output=True,
        )
    finally:
        input_path.unlink(missing_ok=True)
    if completed.returncode != 0:
        raise SystemExit(f"core failed: {completed.stderr.strip() or completed.stdout.strip()}")
    return json.loads(completed.stdout)


def aggregate_results(result: dict) -> tuple[list[dict], dict[str, float]]:
    """Map result rows onto the six expected charge buckets using regex hints."""
    rows = result.get("results") or []
    by_bucket: dict[str, list[dict]] = {c["name"]: [] for c in EXPECTED_CHARGES}
    leftovers: list[dict] = []

    for row in rows:
        if row.get("error"):
            continue
        label = " ".join(filter(None, [row.get("charge_name", ""), row.get("rule_id", "")]))
        label_lc = label.lower()
        matched = None
        for charge in EXPECTED_CHARGES:
            if any(re.search(pattern, label_lc) for pattern in charge["match"]):
                matched = charge["name"]
                break
        if matched:
            by_bucket[matched].append(row)
        else:
            leftovers.append(row)

    totals = {name: round(sum(r.get("amount", 0) or 0 for r in rows), 2) for name, rows in by_bucket.items()}
    return leftovers, totals


def main() -> int:
    """Run SUDESTADA at Durban through the active Transnet pack, diff per charge."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path, default=ROOT / "build" / "port_tariff_core")
    parser.add_argument("--rules", type=Path, default=None, help="Rule pack JSON path (defaults to most recent Transnet pack in .runtime/rule_packs/)")
    parser.add_argument("--tolerance", type=float, default=0.05, help="Per-charge tolerance in ZAR (default 0.05)")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON instead of a table")
    args = parser.parse_args()

    if not args.core.exists():
        raise SystemExit(f"port_tariff_core binary missing at {args.core}. Run scripts/dev.sh or build first.")

    rules_path = args.rules or find_default_pack()
    if rules_path is None or not rules_path.exists():
        raise SystemExit(
            "No Transnet rule pack found. Upload data/Port Tariff.pdf via the UI first,\n"
            "or pass --rules <pack.json> pointing at an extracted pack file."
        )

    result = run_core(args.core, rules_path, VESSEL_SUDESTADA)
    leftovers, bucket_totals = aggregate_results(result)
    sum_buckets = round(sum(bucket_totals.values()), 2)
    total_actual = round(float(result.get("total", 0)), 2)

    if args.json:
        payload = {
            "rule_pack": str(rules_path),
            "rule_pack_rule_count": len(json.loads(rules_path.read_text()).get("rules", [])),
            "actual_total": total_actual,
            "expected_total": round(EXPECTED_TOTAL, 2),
            "charges": [
                {
                    "name": c["name"],
                    "expected": c["expected"],
                    "actual": bucket_totals[c["name"]],
                    "diff": round(bucket_totals[c["name"]] - c["expected"], 2),
                    "pass": abs(bucket_totals[c["name"]] - c["expected"]) <= args.tolerance,
                }
                for c in EXPECTED_CHARGES
            ],
            "unbucketed_count": len(leftovers),
            "unbucketed": [{"rule_id": r.get("rule_id"), "charge_name": r.get("charge_name"), "amount": r.get("amount")} for r in leftovers],
        }
        print(json.dumps(payload, indent=2))
        return 0 if all(c["pass"] for c in payload["charges"]) else 1

    print(f"Rule pack: {rules_path.name}")
    pack_doc = json.loads(rules_path.read_text())
    print(f"           {len(pack_doc.get('rules', []))} rules in pack")
    print()
    print(f"  {'Charge':<18}  {'Expected':>14}  {'Actual':>14}  {'Diff':>12}  {'OK':>4}")
    print(f"  {'-' * 18}  {'-' * 14}  {'-' * 14}  {'-' * 12}  {'-' * 4}")
    all_pass = True
    for c in EXPECTED_CHARGES:
        actual = bucket_totals[c["name"]]
        diff = round(actual - c["expected"], 2)
        ok = abs(diff) <= args.tolerance
        all_pass = all_pass and ok
        flag = "✓" if ok else "✗"
        print(f"  {c['name']:<18}  ZAR {c['expected']:>10,.2f}  ZAR {actual:>10,.2f}  {diff:>+12,.2f}  {flag:>4}")
    print(f"  {'-' * 18}  {'-' * 14}  {'-' * 14}  {'-' * 12}  {'-' * 4}")
    print(f"  {'Sum of buckets':<18}  ZAR {EXPECTED_TOTAL:>10,.2f}  ZAR {sum_buckets:>10,.2f}  {sum_buckets - EXPECTED_TOTAL:>+12,.2f}")
    print(f"  {'Core total':<18}  {'':>14}  ZAR {total_actual:>10,.2f}")
    if leftovers:
        print()
        print(f"  {len(leftovers)} charge row(s) did not map to any expected bucket:")
        for row in leftovers[:8]:
            print(f"    - {row.get('rule_id'):<50}  {row.get('charge_name', '')[:40]:<40}  ZAR {row.get('amount', 0):>10,.2f}")
        if len(leftovers) > 8:
            print(f"    ... and {len(leftovers) - 8} more")

    skipped = result.get("skipped_rules") or []
    if skipped or not all_pass:
        print()
        print("  Diagnostic — why charges returned zero or partial values:")
        print(f"  Total rules in pack:   {len(pack_doc.get('rules', []))}")
        print(f"  Rules that fired:      {len([r for r in result.get('results', []) if not r.get('error')])}")
        print(f"  Rules skipped:         {len(skipped)} (applicability condition failed)")
        print(f"  Rules with errors:     {len([r for r in result.get('results', []) if r.get('error')])}")
        if skipped:
            print()
            print("  First 8 skipped rules (the brief's vessel JSON may not match what the LLM expected):")
            for s in skipped[:8]:
                print(f"    - {s.get('rule_id'):<50}  reason: {s.get('reason', '')[:120]}")
            if len(skipped) > 8:
                print(f"    ... and {len(skipped) - 8} more")
    print()
    print("PASS" if all_pass else "FAIL — agent-extracted rule pack does not yet reproduce the brief's per-charge ground truth.")
    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
