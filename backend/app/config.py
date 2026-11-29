from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "UniRide API"
    api_v1_prefix: str = "/api/v1"
    database_url: str
    supabase_url: str = ""
    supabase_anon_key: str = ""
    cors_origins: str = "http://localhost:5173"
    # Emails ending in @<this domain> get permanent access. Everyone else needs a guest
    # invitation code from an admin. Leave empty to switch guest mode off (any email is
    # treated like an institute email, the old behaviour).
    institute_email_domain: str = "iitrpr.ac.in"
    auto_create_tables: bool = False
    # Outgoing email (guest invitation codes are emailed to the guest). Leave SMTP_HOST empty
    # to switch it off: the admin then copies the code and sends it by hand.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""            # the "From" address; defaults to SMTP_USER
    smtp_from_name: str = "UniRide"
    smtp_security: str = "auto"    # auto (port 465 = ssl, otherwise starttls) | starttls | ssl | none
    smtp_timeout_seconds: int = 15
    # Public address of the website, put in the invitation email. Defaults to the first CORS origin.
    app_url: str = ""
    # Basic per-client rate limit (requests per minute). Set 0 to disable.
    rate_limit_per_minute: int = 240
    rate_limit_write_per_minute: int = 60

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def institute_domain(self) -> str:
        return self.institute_email_domain.strip().lower().lstrip("@")

    @property
    def frontend_url(self) -> str:
        url = self.app_url.strip().rstrip("/")
        if url:
            return url
        origins = self.cors_origin_list
        return origins[0].rstrip("/") if origins else ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

@lru_cache
def get_settings() -> Settings:
    return Settings()
