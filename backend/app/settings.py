from dataclasses import dataclass
import os

@dataclass(frozen=True)
class Settings:
    host: str = "0.0.0.0"
    port: int = 8000

    jwt_secret: str = os.getenv("JWT_SECRET", "u3i7SwNqe3pJOoVeIQpZuOTdct4URBWgM8Z4zk6fd60")
    jwt_ttl_sec: int = int(os.getenv("JWT_TTL_SEC", str(60 * 60 * 24 * 14)))  # 14 days


    # Postgres
    database_url: str = os.getenv("DATABASE_URL", "postgresql://localhost/poker")

    # pool tuning (MVP sane defaults)
    db_pool_min_size: int = int(os.getenv("DB_POOL_MIN_SIZE", "1"))
    db_pool_max_size: int = int(os.getenv("DB_POOL_MAX_SIZE", "10"))
    db_command_timeout: float = float(os.getenv("DB_COMMAND_TIMEOUT", "5.0"))

settings = Settings()
