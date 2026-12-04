class LLMProviderError(Exception):
    """Base exception for external LLM/embedding provider failures."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class LLMAuthenticationError(LLMProviderError):
    """Raised when the configured upstream provider rejects credentials."""

    def __init__(self, message: str = "External LLM provider authentication failed"):
        super().__init__(message=message, status_code=502)


class LLMRateLimitError(LLMProviderError):
    """Raised when the upstream provider returns a rate-limit error."""

    def __init__(self, message: str = "External LLM provider rate limit exceeded"):
        super().__init__(message=message, status_code=503)


class LLMUnavailableError(LLMProviderError):
    """Raised when the upstream provider cannot be reached or times out."""

    def __init__(self, message: str = "External LLM provider is unavailable"):
        super().__init__(message=message, status_code=503)


class LLMUpstreamError(LLMProviderError):
    """Raised for other upstream provider API errors."""

    def __init__(self, message: str = "External LLM provider returned an error"):
        super().__init__(message=message, status_code=502)
