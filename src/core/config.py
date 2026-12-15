from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache
from typing import Literal

class Settings(BaseSettings):
    
    app_name: str
    api_prefix: str
    database_url: str
    dev: bool = True
    jwt_secret_key: str
    jwt_algorithm: str
    access_token_expire_minutes: int
    refresh_token_expire_days: int
    # HttpOnly cookies that carry the JWTs. The browser attaches them; page
    # scripts cannot read them. Set COOKIE_SECURE=true when the API is on HTTPS.
    # SameSite=none is only accepted by browsers together with Secure.
    access_cookie_name: str = "access_token"
    refresh_cookie_name: str = "refresh_token"
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str | None = None
    cloudinary_cloud_name: str
    cloudinary_api_key: str
    cloudinary_api_secret: str
    redis_url: str
    # Redis list this process listens to. Tasks still publish to their own
    # queue_name label. Override per terminal to run a worker for another queue.
    taskiq_queue_name: str = "onboarding"
    mailtrap_api_key: str
    # Sandbox captures mail in a Mailtrap inbox. Production sending ignores sandbox_id.
    mailtrap_use_sandbox: bool = True
    mailtrap_sandbox_id: str | None = None
    mailtrap_sender_email: str
    mailtrap_sender_name: str
    postmark_server_token: str = "POSTMARK_API_TEST"
    postmark_sender_email: str = "no-reply@alis.gov.ng"
    postmark_sender_name: str = "ALIS Portal"
    postmark_message_stream: str = "outbound"
    frontend_url: str = "http://localhost:3000"
    # Consolidated payroll PDFs. 50 MB and 2,000 pages are the default caps.
    payslip_max_upload_bytes: int = 50 * 1024 * 1024
    payslip_max_pages: int = 3000
    # Labelled IPPIS number, for example "IPPIS NO: 123456". Override when a
    # real sample shows a different layout. Digits may contain spaces.
    payslip_ippis_pattern: str = (
        r"IPPIS(?:\s*(?:NO\.?|NUMBER|#)?)?\s*[:\-]?\s*([0-9][0-9\s]{3,20})"
    )
    # Salary files stay in the portal unless this is turned on deliberately.
    payslip_email_attach_pdf: bool = False
    payslip_signed_url_seconds: int = 60
    payslip_retention_days: int = 730
    payslip_download_rate_limit: int = 30
    payslip_resend_rate_limit: int = 5
    # Uploads left in GENERATED longer than this are retried by the scheduler.
    payslip_upload_stuck_minutes: int = 10

    model_config = SettingsConfigDict(
        env_file='.env',
        case_sensitive=False,
        env_file_encoding='utf-8'
    )


   

@lru_cache
def get_settings():
    """
    Return a cached Settings instance.

    @lru_cache means the .env file is parsed only once, no matter how many
    times this function is called. Import `get_settings` anywhere you need
    config, or use it as a FastAPI dependency.
    """
    return Settings()
    
settings = get_settings()