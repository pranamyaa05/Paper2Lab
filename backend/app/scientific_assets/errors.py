"""Domain error type for scientific asset retrieval and validation."""
from __future__ import annotations


class PipelineError(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False, status: int = 422):
        super().__init__(message)
        self.code, self.message, self.retryable, self.status = code, message, retryable, status
