from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List, Optional

class Settings(BaseSettings):
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8"
    )
     
    # App information
    APP_NAME: str
    APP_VERSION: str
    # File upload restrications
    FILE_ALLOWED_TYPES: list[str]
    FILE_MAX_SIZE: int
    FILE_DEFAULT_CHUNK_SIZE: int
    # Postgres coneection scredentials
    POSTGRES_USERNAME: str
    POSTGRES_PASSWORD: str
    POSTGRES_HOST: str
    POSTGRES_PORT: int
    POSTGRES_MAIN_DATABASE: str
    # Llms for generation and embedding
    GENERATION_BACKEND: str
    EMBEDDING_BACKEND: str
    # API credentials and configuration
    OPENAI_API_KEY: Optional[str] = None
    OPENAI_API_URL: Optional[str] = None
    COHERE_API_KEY: Optional[str] = None

    GENERATION_MODEL_ID_LITERAL: Optional[List[str]] = None
    GENERATION_MODEL_ID: Optional[str] = None
    EMBEDDING_MODEL_ID: Optional[str] = None
    EMBEDDING_MODEL_SIZE: Optional[int] = None # Number of dimensions in an embedding

    INPUT_DEFAULT_MAX_CHARACTERS: Optional[int] = None
    GENERATION_DEFAULT_MAX_TOKENS: Optional[int] = None
    GENERATION_DEFAULT_TEMPERATURE: Optional[float] = None
    # Vector database configuration
    VECTOR_DB_BACKEND_LITERAL: Optional[List[str]] = None
    VECTOR_DB_BACKEND : str
    VECTOR_DB_PATH : str = "qdrant_db"
    VECTOR_DB_DISTANCE_METHOD : Optional[str] = None
    VECTOR_DB_PGVEC_INDEX_THRESHOLD : int = 100
    # Language configuration
    DEFAULT_LANG : str = "en"
    PRIMARY_LANG : str = "en"

    

def get_settings():
    return Settings()