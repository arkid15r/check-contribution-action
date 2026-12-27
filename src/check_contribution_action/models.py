"""Shared data models for contribution checks."""

from dataclasses import dataclass, field


@dataclass
class CommitInfo:
    """Parsed metadata for a single git commit."""

    sha: str
    author_name: str
    author_email: str
    message: str
    signed: bool
    sign_offs: list[tuple[str, str]] = field(default_factory=list)
    is_merge: bool = False


@dataclass
class CheckResult:
    """Result of a single contribution check.

    ``is_error`` marks a check that could not be completed (for example a
    GitHub API error), as opposed to a confirmed policy failure.
    """

    name: str
    passed: bool
    reason: str | None = None
    details: list[str] = field(default_factory=list)
    is_error: bool = False


@dataclass
class ValidationResult:
    """Aggregated result of all enabled contribution checks."""

    passed: bool
    results: list[CheckResult] = field(default_factory=list)

    @property
    def error_results(self) -> list[CheckResult]:
        """Return checks that could not be completed."""
        return [
            result for result in self.results if not result.passed and result.is_error
        ]

    @property
    def failed_results(self) -> list[CheckResult]:
        """Return confirmed policy failures, excluding incomplete checks."""
        return [
            result
            for result in self.results
            if not result.passed and not result.is_error
        ]
