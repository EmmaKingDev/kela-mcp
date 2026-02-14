"""Database interface for Kela benefits data."""

import json
import sys
from pathlib import Path


class BenefitDatabase:
    """Simple in-memory database loaded from JSON files."""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.benefits: dict[str, dict] = {}

    async def initialize(self):
        """Load all benefit data from JSON files."""
        benefits_dir = self.data_dir / "benefits"

        if not benefits_dir.exists():
            print(f"Warning: Benefits directory not found at {benefits_dir}", file=sys.stderr)
            return

        for json_file in benefits_dir.glob("*.json"):
            try:
                with open(json_file, "r", encoding="utf-8") as f:
                    benefit = json.load(f)
                    benefit_id = json_file.stem  # filename without extension
                    benefit["id"] = benefit_id
                    self.benefits[benefit_id] = benefit
                    print(f"Loaded benefit: {benefit_id}", file=sys.stderr)
            except Exception as e:
                print(f"Error loading {json_file}: {e}", file=sys.stderr)

        print(f"Loaded {len(self.benefits)} benefits", file=sys.stderr)

    async def search_benefits(self, query: str, limit: int = 5) -> list[dict]:
        """
        Search benefits by keyword matching.

        Simple implementation: matches against name, description, and keywords.
        """
        query_lower = query.lower()
        results = []

        for benefit_id, benefit in self.benefits.items():
            score = 0

            # Check name match
            if query_lower in benefit.get("name_fi", "").lower():
                score += 10
            if query_lower in benefit.get("name_en", "").lower():
                score += 10

            # Check description match
            if query_lower in benefit.get("description", "").lower():
                score += 5

            # Check keywords
            for keyword in benefit.get("keywords", []):
                if query_lower in keyword.lower():
                    score += 3

            # Check category
            if query_lower in benefit.get("category", "").lower():
                score += 2

            if score > 0:
                results.append({
                    "id": benefit_id,
                    "name_fi": benefit.get("name_fi", ""),
                    "name_en": benefit.get("name_en", ""),
                    "description": benefit.get("description", ""),
                    "score": score,
                })

        # Sort by score descending
        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:limit]

    async def get_benefit(self, benefit_id: str) -> dict | None:
        """Get a single benefit by ID."""
        # Try exact match
        if benefit_id in self.benefits:
            return self.benefits[benefit_id]

        # Try case-insensitive match
        benefit_id_lower = benefit_id.lower()
        for bid, benefit in self.benefits.items():
            if bid.lower() == benefit_id_lower:
                return benefit

        return None

    async def list_all_benefits(self) -> list[dict]:
        """List all benefits with basic info."""
        return [
            {
                "id": benefit_id,
                "name_fi": benefit.get("name_fi", ""),
                "name_en": benefit.get("name_en", ""),
                "category": benefit.get("category", ""),
            }
            for benefit_id, benefit in self.benefits.items()
        ]

    async def check_eligibility(
        self,
        benefit_id: str,
        monthly_income: float | None = None,
        city: str | None = None,
        age: int | None = None,
        is_student: bool | None = None,
        is_employed: bool | None = None,
        household_size: int | None = None,
    ) -> dict:
        """
        Check eligibility based on provided parameters.

        This is a simplified rule engine - not a replacement for official Kela assessment.
        """
        benefit = await self.get_benefit(benefit_id)

        if benefit is None:
            return {
                "benefit_name": benefit_id,
                "likely_eligible": None,
                "confidence": "none",
                "reasons": [f"Benefit '{benefit_id}' not found"],
            }

        result = {
            "benefit_name": benefit.get("name_fi", benefit_id),
            "likely_eligible": None,
            "confidence": "low",
            "reasons": [],
        }

        eligibility = benefit.get("eligibility", {})
        rules_checked = 0

        # Check age requirements
        if age is not None and "min_age" in eligibility:
            rules_checked += 1
            if age < eligibility["min_age"]:
                result["reasons"].append(
                    f"Age requirement: must be at least {eligibility['min_age']} years old"
                )
                result["likely_eligible"] = False
            else:
                result["reasons"].append(f"Age requirement met (min {eligibility['min_age']})")

        if age is not None and "max_age" in eligibility:
            rules_checked += 1
            if age > eligibility["max_age"]:
                result["reasons"].append(
                    f"Age requirement: must be under {eligibility['max_age']} years old"
                )
                result["likely_eligible"] = False

        # Check student requirement
        if is_student is not None and "requires_student" in eligibility:
            rules_checked += 1
            if eligibility["requires_student"] and not is_student:
                result["reasons"].append("This benefit requires being enrolled as a student")
                result["likely_eligible"] = False
            elif eligibility["requires_student"] and is_student:
                result["reasons"].append("Student requirement met")

        # Check income limits
        if monthly_income is not None and "income_limits" in eligibility:
            rules_checked += 1
            income_limits = eligibility["income_limits"]

            if "max_monthly" in income_limits:
                if monthly_income > income_limits["max_monthly"]:
                    result["reasons"].append(
                        f"Income too high: max €{income_limits['max_monthly']}/month"
                    )
                    result["likely_eligible"] = False
                else:
                    result["reasons"].append(
                        f"Income within limits (max €{income_limits['max_monthly']}/month)"
                    )

        # Check employment status
        if is_employed is not None and "requires_unemployed" in eligibility:
            rules_checked += 1
            if eligibility["requires_unemployed"] and is_employed:
                result["reasons"].append("This benefit requires being unemployed")
                result["likely_eligible"] = False

        # Set confidence based on rules checked
        if rules_checked == 0:
            result["confidence"] = "low"
            result["reasons"].append("Not enough information to check eligibility rules")
        elif rules_checked >= 3:
            result["confidence"] = "medium"
        else:
            result["confidence"] = "low"

        # If no disqualifying rules found and we checked some rules
        if result["likely_eligible"] is None and rules_checked > 0:
            result["likely_eligible"] = True
            result["reasons"].append("No disqualifying factors found based on provided information")

        # Try to estimate amount
        amounts = benefit.get("amounts", {})
        if "base" in amounts:
            result["estimated_amount"] = amounts["base"]

        return result
