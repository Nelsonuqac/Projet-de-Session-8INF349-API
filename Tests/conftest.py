import os
import pytest
from peewee import SqliteDatabase

from inf349 import create_app
from models import db, Order, OrderItem, Product


class FakeRedis:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value):
        self.data[key] = value
        return True


class FakeJob:
    def __init__(self, func, args, kwargs):
        self.func = func
        self.args = args
        self.kwargs = kwargs

    def perform(self):
        return self.func(*self.args, **self.kwargs)


class FakeQueue:
    def __init__(self):
        self.jobs = []

    def enqueue(self, func, *args, **kwargs):
        job = FakeJob(func, args, kwargs)
        self.jobs.append(job)
        return job


@pytest.fixture
def app(tmp_path, monkeypatch):
    test_db = tmp_path / "test.sqlite3"
    test_database = SqliteDatabase(str(test_db))
    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    fake_redis = FakeRedis()
    fake_queue = FakeQueue()
    monkeypatch.setattr("inf349.create_redis_client", lambda _url: fake_redis)

    app = create_app(database=test_database, redis_client=fake_redis, queue=fake_queue)
    app.config["TESTING"] = True

    with app.app_context():
        db.connect(reuse_if_open=True)
        db.create_tables([Product, Order, OrderItem])

        # Produits de test (évite d'appeler le service distant pendant les tests)
        
        Product.create(product_id=1, name="P1", description="d", price=1000, weight=400, in_stock=True, image="0.jpg")
        Product.create(product_id=2, name="P2", description="d", price=2000, weight=2100, in_stock=True, image="1.jpg")
        Product.create(product_id=3, name="P3", description="d", price=1500, weight=300, in_stock=False, image="2.jpg")

        db.close()

    yield app
