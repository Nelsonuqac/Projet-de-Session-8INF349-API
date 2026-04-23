import os


class Config:
    DEFAULT_PRODUCTS_URL = "http://dimensweb.uqac.ca/~jgnault/shops/products/"
    DEFAULT_PAYMENT_URL = "https://dimensweb.uqac.ca/~jgnault/shops/pay/"
    DEFAULT_REDIS_URL = "redis://localhost:6379/0"
    # Valeurs de dev. locales (voir README) — surcharger avec DB_* en prod.
    DEFAULT_DB_NAME = "api8inf349"
    DEFAULT_DB_USER = "user"
    DEFAULT_DB_PASSWORD = "pass"
    DEFAULT_DB_HOST = "localhost"
    DEFAULT_DB_PORT = "5432"

    PRODUCTS_URL = os.environ.get("INF349_PRODUCTS_URL", DEFAULT_PRODUCTS_URL)
    PAYMENT_URL = os.environ.get("INF349_PAYMENT_URL", DEFAULT_PAYMENT_URL)

    @classmethod
    def get_products_url(cls):
        return os.environ.get("INF349_PRODUCTS_URL", cls.DEFAULT_PRODUCTS_URL)

    @classmethod
    def get_payment_url(cls):
        return os.environ.get("INF349_PAYMENT_URL", cls.DEFAULT_PAYMENT_URL)

    @classmethod
    def get_redis_url(cls):
        return os.environ.get("REDIS_URL", cls.DEFAULT_REDIS_URL)

    @classmethod
    def get_database_config(cls):
        return {
            "database": os.environ.get("DB_NAME", cls.DEFAULT_DB_NAME),
            "user": os.environ.get("DB_USER", cls.DEFAULT_DB_USER),
            "password": os.environ.get("DB_PASSWORD", cls.DEFAULT_DB_PASSWORD),
            "host": os.environ.get("DB_HOST", cls.DEFAULT_DB_HOST),
            "port": int(os.environ.get("DB_PORT", cls.DEFAULT_DB_PORT)),
        }
