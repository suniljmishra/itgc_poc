"""
OpenAI client initialization and configuration.
"""
import os
from openai import OpenAI


def get_openai_client():
    """Initialize and return an OpenAI client with API key validation."""
    api_key = os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        raise ValueError("OPENAI_API_KEY is not set. Add it to your environment or .env.")
    return OpenAI(api_key=api_key)


def get_model_name():
    """Get the OpenAI model name from environment, defaulting to gpt-4o-mini."""
    return os.getenv("OPENAI_MODEL", "gpt-4o-mini")

