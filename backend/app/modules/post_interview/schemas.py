from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from app.modules.ai.schemas import Provider


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ReviewSegment(StrictModel):
    source_id: str = Field(min_length=1, max_length=80)
    speaker: Literal["interviewer", "candidate"]
    text: str = Field(min_length=1, max_length=3000)


class ReviewInput(StrictModel):
    transcript_hash: str = Field(min_length=64, max_length=64)
    segments: list[ReviewSegment] = Field(min_length=1, max_length=1500)


class AnalysisInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Provider
    model: str = Field(min_length=1, max_length=200)
    timeout_seconds: int = Field(default=120, ge=5, le=600)
    max_attempts: int = Field(default=3, ge=1, le=5)


class Evidence(StrictModel):
    turn_id: str = Field(min_length=1, max_length=100)
    quote: str = Field(min_length=1, max_length=2000)


class Rating(StrictModel):
    score: int | None = Field(ge=0, le=100)
    reason: str = Field(min_length=1, max_length=1500)
    evidence: list[Evidence] = Field(max_length=10)


class Exchange(StrictModel):
    question: str = Field(min_length=1, max_length=2000)
    question_evidence: list[Evidence] = Field(min_length=1, max_length=10)
    answer: str | None = Field(max_length=3000)
    answer_evidence: list[Evidence] = Field(max_length=15)


class QuestionAnswer(Exchange):
    follow_ups: list[Exchange] = Field(max_length=10)
    relevance: Rating
    accuracy: Rating
    completeness: Rating
    clarity: Rating


class Coverage(StrictModel):
    requirement: str = Field(min_length=1, max_length=1500)
    status: Literal["explored", "unexplored"]
    evidence: list[Evidence] = Field(max_length=10)


class QAEvidence(StrictModel):
    turn_id: str | None = Field(default=None, max_length=100)
    quote: str | None = Field(default=None, max_length=2000)


class QARating(StrictModel):
    score: int | None = Field(default=None, ge=0, le=100)
    reason: str | None = Field(default=None, max_length=1500)
    evidence: list[QAEvidence] | None = Field(default=None, max_length=10)


class QAExchange(StrictModel):
    question: str | None = Field(default=None, max_length=2000)
    question_evidence: list[QAEvidence] | None = Field(default=None, max_length=10)
    answer: str | None = Field(default=None, max_length=3000)
    answer_evidence: list[QAEvidence] | None = Field(default=None, max_length=15)


class QAPair(QAExchange):
    follow_ups: list[QAExchange] | None = Field(default=None, max_length=10)
    relevance: QARating | None = None
    accuracy: QARating | None = None
    completeness: QARating | None = None
    clarity: QARating | None = None


class QACoverage(StrictModel):
    requirement: str | None = Field(default=None, max_length=1500)
    status: Literal["explored", "unexplored"] | None = None
    evidence: list[QAEvidence] | None = Field(default=None, max_length=10)


class QAOutput(StrictModel):
    summary: str | None = Field(default=None, max_length=2000)
    conversation_status: Literal["interview", "no_interview", "uncertain"] | None = None
    conversation_reason: str | None = Field(default=None, max_length=1500)
    conversation_evidence: list[QAEvidence] | None = Field(default=None, max_length=10)
    pairs: list[QAPair] | None = Field(default=None, max_length=50)
    coverage: list[QACoverage] | None = Field(default=None, max_length=50)


class CVEvidence(StrictModel):
    section_id: str = Field(min_length=1, max_length=40)
    quote: str = Field(min_length=1, max_length=2000)


class Claim(StrictModel):
    claim: str = Field(min_length=1, max_length=2000)
    status: Literal["supported", "contradiction", "unsupported", "undiscussed"]
    reason: str = Field(min_length=1, max_length=1500)
    cv_evidence: CVEvidence
    transcript_evidence: list[Evidence] = Field(max_length=10)
    follow_up: str | None = Field(max_length=1000)


class ClaimsOutput(StrictModel):
    summary: str = Field(min_length=1, max_length=2000)
    claims: list[Claim] = Field(min_length=1, max_length=50)


class InterviewScores(StrictModel):
    summary: str = Field(min_length=1, max_length=2000)
    technical_skill: Rating
    communication: Rating
    problem_solving: Rating
    response_relevance: Rating
    demonstrated_experience: Rating
    job_alignment: Rating


class QuestionQuality(StrictModel):
    question: str = Field(min_length=1, max_length=2000)
    value: Literal["high", "moderate", "low"]
    reason: str = Field(min_length=1, max_length=1500)
    evidence: list[Evidence] = Field(min_length=1, max_length=10)


class InteractionFinding(StrictModel):
    finding: str = Field(min_length=1, max_length=1500)
    evidence: list[Evidence] = Field(min_length=1, max_length=10)


class Improvement(StrictModel):
    recommendation: str = Field(min_length=1, max_length=1500)
    reason: str = Field(min_length=1, max_length=1500)
    evidence: list[Evidence] = Field(max_length=10)
    job_requirement: str | None = Field(max_length=1500)


class QualityOutput(StrictModel):
    summary: str = Field(min_length=1, max_length=2000)
    questions: list[QuestionQuality] = Field(min_length=1, max_length=50)
    coverage: list[Coverage] = Field(min_length=1, max_length=50)
    interaction: list[InteractionFinding] = Field(max_length=10)
    improvements: list[Improvement] = Field(min_length=1, max_length=15)
