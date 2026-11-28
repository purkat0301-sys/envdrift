import os

DB = os.environ["DATABASE_URL"]
STRIPE = os.getenv("STRIPE_SECRET_KEY")
REDIS = os.getenv("REDIS_URL", "redis://localhost:6379")
