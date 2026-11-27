import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import List, Dict, Any, Optional

SECRET_PATTERNS = [
    # OpenAI & LLM API keys
    (re.compile(r'\bsk-[a-zA-Z0-9_\-]{20,}\b'), '[REDACTED_API_KEY]'),
    # Stripe Keys
    (re.compile(r'\b(sk|rk)_(live|test)_[0-9a-zA-Z]{24,}\b'), '[REDACTED_STRIPE_KEY]'),
    # Google AI / Maps / Cloud API keys
    (re.compile(r'\bAIza[0-9A-Za-z\-_]{30,45}\b'), '[REDACTED_GOOGLE_KEY]'),
    # GitHub Tokens
    (re.compile(r'\bgh[pousr][\-_][0-9a-zA-Z]{30,45}\b'), '[REDACTED_GITHUB_TOKEN]'),
    (re.compile(r'\bgithub_pat_[0-9a-zA-Z_]{22,}\b'), '[REDACTED_GITHUB_TOKEN]'),
    # AWS Keys
    (re.compile(r'\b(AKIA|ABIA|ACCA)[0-9A-Z]{16}\b'), '[REDACTED_AWS_KEY]'),
    (re.compile(r'(?i)(aws_secret_access_key\s*=\s*)[a-zA-Z0-9/+=]{40}'), r'\1[REDACTED_AWS_SECRET]'),
    # Slack Tokens
    (re.compile(r'\bxox[baprs]-[0-9a-zA-Z]{10,48}\b'), '[REDACTED_SLACK_TOKEN]'),
    # RSA / Private Keys
    (re.compile(r'-----BEGIN [A-Z ]+ PRIVATE KEY-----[\s\S]*?-----END [A-Z ]+ PRIVATE KEY-----'), '[REDACTED_PRIVATE_KEY]'),
    # Database connection URLs with passwords (postgres, mysql, redis, etc.)
    (re.compile(r'(?i)\b((?:postgres|postgresql|mysql|mongodb(?:\+srv)?|redis|amqp):\/\/[^:\s\/]+:)[^@\s\/]+(@[^\s\/]+)'), r'\1[REDACTED_PASSWORD]\2'),
    # JWT Tokens (raw or Bearer)
    (re.compile(r'\beyJ[a-zA-Z0-9_\-]{10,}\.eyJ[a-zA-Z0-9_\-]{10,}\.[a-zA-Z0-9_\-]{10,}\b'), '[REDACTED_JWT_TOKEN]'),
    # Generic Bearer Tokens
    (re.compile(r'(?i)\b(bearer\s+)[a-zA-Z0-9_\-\.]{25,}\b'), r'\1[REDACTED_BEARER_TOKEN]'),
    # Generic Key/Secret in env lines (quoted or unquoted, e.g. API_KEY="xyz" or API_KEY=xyz)
    (re.compile(r'(?i)\b(api_key|apikey|secret_key|private_key|auth_token|client_secret|password|access_token)\s*([:=])\s*(?:["\']([^"\']{8,})["\']|([^\s#"\'`]{8,}))'), r'\1\2[REDACTED_SECRET]'),
]

def redact_secrets(text: str) -> str:
    """Sanitizes text by masking known API keys, tokens, and credentials."""
    if not text:
        return ""
    sanitized = text
    for pattern, replacement in SECRET_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized

class BaseExtractor(ABC):
    """Abstract base class for AI coding agent session extractors."""

    @abstractmethod
    def name(self) -> str:
        """Name of the AI agent source (e.g. 'antigravity', 'cursor')."""
        pass

    @abstractmethod
    def discover_sessions(self) -> List[Path]:
        """Discover existing session directories or files."""
        pass

    @abstractmethod
    def parse_session(self, session_path: Path) -> Optional[Dict[str, Any]]:
        """
        Parses a single session and returns a normalized dictionary:
        {
            'title': str,
            'turns': [
                {
                    'timestamp': str,
                    'prompt': str,
                    'responses': [str],
                    'files': set(),
                    'commands': set()
                }
            ],
            'all_files': [str],
            'all_commands': [str]
        }
        """
        pass
