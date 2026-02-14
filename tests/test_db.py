"""Tests for the benefit database."""

import pytest
from pathlib import Path
from kela_mcp.db import BenefitDatabase


@pytest.fixture
async def db():
    """Create a test database."""
    data_dir = Path(__file__).parent.parent / "data"
    database = BenefitDatabase(data_dir)
    await database.initialize()
    return database


async def test_load_benefits(db):
    """Test that benefits are loaded from JSON files."""
    assert len(db.benefits) > 0, "Should load at least one benefit"


async def test_get_benefit_exists(db):
    """Test getting a benefit that exists."""
    benefit = await db.get_benefit("asumistuki")
    assert benefit is not None
    assert benefit["name_fi"] == "Yleinen asumistuki"
    assert benefit["name_en"] == "General housing allowance"


async def test_get_benefit_not_found(db):
    """Test getting a benefit that doesn't exist."""
    benefit = await db.get_benefit("nonexistent")
    assert benefit is None


async def test_get_benefit_case_insensitive(db):
    """Test that benefit lookup is case-insensitive."""
    benefit = await db.get_benefit("ASUMISTUKI")
    assert benefit is not None


async def test_search_benefits_finds_match(db):
    """Test that search finds matching benefits."""
    results = await db.search_benefits("housing")
    assert len(results) > 0
    assert any(r["id"] == "asumistuki" for r in results)


async def test_search_benefits_finnish(db):
    """Test that search works with Finnish terms."""
    results = await db.search_benefits("opiskelija")
    assert len(results) > 0
    assert any(r["id"] == "opintotuki" for r in results)


async def test_search_benefits_no_match(db):
    """Test that search returns empty for no match."""
    results = await db.search_benefits("xyznonexistent123")
    assert len(results) == 0


async def test_list_all_benefits(db):
    """Test listing all benefits."""
    benefits = await db.list_all_benefits()
    assert len(benefits) > 0
    for b in benefits:
        assert "id" in b
        assert "name_fi" in b
        assert "name_en" in b


async def test_check_eligibility_age_requirement(db):
    """Test eligibility check with age requirement."""
    result = await db.check_eligibility(
        benefit_id="asumistuki",
        age=25,
    )
    assert result["likely_eligible"] is True
    assert "Age requirement met" in str(result["reasons"])


async def test_check_eligibility_too_young(db):
    """Test eligibility check when too young."""
    result = await db.check_eligibility(
        benefit_id="asumistuki",
        age=15,
    )
    assert result["likely_eligible"] is False


async def test_check_eligibility_student_requirement(db):
    """Test eligibility check for student-only benefit."""
    result = await db.check_eligibility(
        benefit_id="opintotuki",
        is_student=True,
    )
    assert "Student requirement met" in str(result["reasons"])


async def test_check_eligibility_not_student(db):
    """Test eligibility check when student required but not a student."""
    result = await db.check_eligibility(
        benefit_id="opintotuki",
        is_student=False,
    )
    assert result["likely_eligible"] is False
