from functools import lru_cache
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')
    database_url: str
    jwt_secret: str = Field(min_length=32)
    cors_origins: list[str] = ['http://localhost:5173']
    access_token_minutes: int = Field(default=60, ge=5, le=1440)
    ors_api_key: str = ''

    @field_validator('jwt_secret')
    @classmethod
    def valid_secret(cls, value: str) -> str:
        if value.startswith('REPLACE_'):
            raise ValueError('Genera un JWT_SECRET aleatorio antes de iniciar.')
        return value

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url
        for prefix in ('postgresql://', 'postgres://'):
            if url.startswith(prefix):
                return 'postgresql+psycopg://' + url[len(prefix):]
        return url

@lru_cache
def get_settings() -> Settings:
    return Settings()
