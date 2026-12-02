import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

os.environ.setdefault("DATABASE_URL", "postgresql://wangxu:wangxu-local-only@127.0.0.1:17924/wangxu")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
os.environ.setdefault("PROJECT_ID", "wangxu-0005")
os.environ.setdefault("JWT_SECRET", "local-demo-change-this-jwt-key-at-deployment")
