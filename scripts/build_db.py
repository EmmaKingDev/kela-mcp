#!/usr/bin/env python3
"""
Build script to validate and prepare benefit data.

Currently just validates JSON files.
Future: could build SQLite FTS index for faster search.
"""

import json
import sys
from pathlib import Path


def validate_benefit(filepath: Path) -> list[str]:
    """Validate a single benefit JSON file. Returns list of errors."""
    errors = []

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        return [f"Invalid JSON: {e}"]

    # Required fields
    required = ["name_fi", "name_en", "category", "description"]
    for field in required:
        if field not in data:
            errors.append(f"Missing required field: {field}")

    # Recommended fields
    recommended = ["keywords", "eligibility", "amounts", "application", "source_urls", "last_updated"]
    for field in recommended:
        if field not in data:
            errors.append(f"Warning: Missing recommended field: {field}")

    # Validate source URLs
    if "source_urls" in data:
        for url in data["source_urls"]:
            if not url.startswith("https://"):
                errors.append(f"Source URL should use HTTPS: {url}")

    return errors


def main():
    data_dir = Path(__file__).parent.parent / "data" / "benefits"

    if not data_dir.exists():
        print(f"Error: Benefits directory not found at {data_dir}")
        sys.exit(1)

    json_files = list(data_dir.glob("*.json"))

    if not json_files:
        print("No benefit JSON files found.")
        sys.exit(1)

    print(f"Validating {len(json_files)} benefit files...\n")

    total_errors = 0
    total_warnings = 0

    for filepath in sorted(json_files):
        errors = validate_benefit(filepath)
        actual_errors = [e for e in errors if not e.startswith("Warning:")]
        warnings = [e for e in errors if e.startswith("Warning:")]

        status = "✓" if not actual_errors else "✗"
        print(f"{status} {filepath.name}")

        for error in actual_errors:
            print(f"    ERROR: {error}")
            total_errors += 1

        for warning in warnings:
            print(f"    {warning}")
            total_warnings += 1

    print(f"\n{'='*50}")
    print(f"Files checked: {len(json_files)}")
    print(f"Errors: {total_errors}")
    print(f"Warnings: {total_warnings}")

    if total_errors > 0:
        print("\nFix errors before proceeding.")
        sys.exit(1)
    else:
        print("\nAll files valid!")


if __name__ == "__main__":
    main()
