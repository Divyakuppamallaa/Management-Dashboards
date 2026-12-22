from math import isfinite
import re

from pydantic import BaseModel, Field


class MatchFactor(BaseModel):
    criterion: str
    weight: int = Field(gt=0, le=100)
    earnedPercent: float = Field(ge=0, le=100)
    explanation: str


class CandidateMatch(BaseModel):
    candidateId: str
    jobId: str
    score: float | None = Field(ge=0, le=100)
    matchedSkills: list[str]
    missingSkills: list[str]
    matchedPreferredSkills: list[str]
    missingPreferredSkills: list[str]
    factors: list[MatchFactor]
    meetsThreshold: bool | None
    threshold: int = 75


def skills(value):
    if isinstance(value, str):
        value = re.split(r"[,;\n]+", value)
    if not isinstance(value, list):
        return []
    result = {}
    for item in value:
        if isinstance(item, str) and item.strip():
            label = " ".join(item.split())
            result.setdefault(label.casefold(), label)
    return list(result.values())


def reported_years(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) and number >= 0 else None


def candidate_match(candidate, job, weights=(60, 20, 15, 5)):
    stated = {item.casefold() for item in skills(candidate.get("skills"))}
    required = skills(job.get("skills"))
    required_keys = {skill.casefold() for skill in required}
    preferred = [item for item in skills(job.get("preferredSkills"))
                 if item.casefold() not in required_keys]
    factors = []

    def skill_factor(criterion, items, weight):
        matched = [item for item in items if item.casefold() in stated]
        missing = [item for item in items if item.casefold() not in stated]
        if items:
            factors.append(MatchFactor(criterion=criterion, weight=weight,
                earnedPercent=100 * len(matched) / len(items),
                explanation=f"{len(matched)} of {len(items)} listed skills match the candidate profile"))
        return matched, missing

    matched, missing = skill_factor("Required skills", required, weights[0])
    matched_preferred, missing_preferred = skill_factor("Preferred skills", preferred, weights[1])
    minimum = reported_years(job.get("experienceMin"))
    if minimum is not None and minimum > 0:
        experience = reported_years(candidate.get("experience"))
        earned = min(100, 100 * experience / minimum) if experience is not None else 0
        factors.append(MatchFactor(criterion="Minimum experience", weight=weights[2], earnedPercent=earned,
            explanation=f"{experience:g} years reported; {minimum:g} years required" if experience is not None else "Experience is missing from the candidate profile"))
    qualification = job.get("qualification")
    if qualification:
        actual = candidate.get("qualification")
        matches = bool(actual and " ".join(actual.casefold().split()) == " ".join(qualification.casefold().split()))
        factors.append(MatchFactor(criterion="Required qualification", weight=weights[3], earnedPercent=100 if matches else 0,
            explanation="Qualification matches exactly" if matches else f"Required qualification: {qualification}. Confirm equivalent qualifications manually."))

    total_weight = sum(factor.weight for factor in factors)
    score = round(sum(factor.weight * factor.earnedPercent for factor in factors) / total_weight, 2) if total_weight else None
    return CandidateMatch(candidateId=candidate["id"], jobId=job["id"], score=score,
        matchedSkills=matched, missingSkills=missing, matchedPreferredSkills=matched_preferred,
        missingPreferredSkills=missing_preferred, factors=factors,
        meetsThreshold=score >= 75 if score is not None else None)
