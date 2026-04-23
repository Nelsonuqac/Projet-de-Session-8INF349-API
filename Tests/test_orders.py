def test_post_order_missing_fields(client):
    r = client.post("/order", json={})
    assert r.status_code == 422
    assert r.get_json()["errors"]["product"]["code"] == "missing-fields"


def test_post_order_out_of_inventory(client):
    r = client.post("/order", json={"product": {"id": 3, "quantity": 1}})
    assert r.status_code == 422
    assert r.get_json()["errors"]["product"]["code"] == "out-of-inventory"


def test_post_order_success_302(client):
    r = client.post("/order", json={"product": {"id": 1, "quantity": 2}})
    assert r.status_code == 302
    assert r.headers.get("Location", "").startswith("/order/")


def test_post_order_multiple_products_supported(client):
    r = client.post(
        "/order",
        json={
            "products": [
                {"id": 1, "quantity": 2},
                {"id": 2, "quantity": 1},
            ]
        },
    )
    assert r.status_code == 302

    order_id = int(r.headers["Location"].split("/")[-1])
    r2 = client.get(f"/order/{order_id}")
    assert r2.status_code == 200

    order = r2.get_json()["order"]
    assert order["products"] == [
        {"id": 1, "quantity": 2},
        {"id": 2, "quantity": 1},
    ]
    assert order["total_price"] == 4000
    assert order["shipping_price"] == 2500


def test_put_order_customer_info_missing(client):
    r = client.post("/order", json={"product": {"id": 1, "quantity": 1}})
    loc = r.headers["Location"]
    order_id = int(loc.split("/")[-1])

    r2 = client.put(f"/order/{order_id}", json={"order": {"shipping_information": {"country": "Canada"}}})
    assert r2.status_code == 422
    assert r2.get_json()["errors"]["order"]["code"] == "missing-fields"


def test_shipping_computation_thresholds(client):
    r = client.post("/order", json={"product": {"id": 1, "quantity": 2}})
    order_id = int(r.headers["Location"].split("/")[-1])

    r2 = client.put(
        f"/order/{order_id}",
        json={
            "order": {
                "email": "a@b.com",
                "shipping_information": {
                    "country": "Canada",
                    "address": "201",
                    "postal_code": "G7X",
                    "city": "Chicoutimi",
                    "province": "QC",
                },
            }
        },
    )
    assert r2.status_code == 200
    order = r2.get_json()["order"]
    assert order["shipping_price"] == 1000
    assert order["products"] == [{"id": 1, "quantity": 2}]


def _add_customer_info(client, order_id):
    return client.put(
        f"/order/{order_id}",
        json={
            "order": {
                "email": "user@example.com",
                "shipping_information": {
                    "country": "Canada",
                    "address": "101",
                    "postal_code": "A1A",
                    "city": "Test",
                    "province": "QC",
                },
            }
        },
    )


def _fake_payment(monkeypatch, status=200, body=None):
    def fake(url, payload):
        if body is not None:
            return status, body
        return 200, {
            "credit_card": {
                "name": payload["credit_card"].get("name"),
                "first_digits": payload["credit_card"]["number"][:4],
                "last_digits": payload["credit_card"]["number"][-4:],
                "expiration_year": payload["credit_card"].get("expiration_year"),
                "expiration_month": payload["credit_card"].get("expiration_month"),
            },
            "transaction": {
                "id": "tx123",
                "success": True,
                "error": {},
                "amount_charged": payload.get("amount_charged"),
            },
        }

    monkeypatch.setattr("services.http_post_json", fake)


def _run_next_job(client):
    queue = client.application.extensions["queue"]
    assert queue.jobs
    return queue.jobs.pop(0).perform()


def test_put_order_simultaneous_fields(client):
    r = client.post("/order", json={"product": {"id": 1, "quantity": 1}})
    oid = int(r.headers["Location"].split("/")[-1])
    r2 = client.put(f"/order/{oid}", json={"order": {"email": "a@b.com"}, "credit_card": {}})
    assert r2.status_code == 422
    assert r2.get_json()["errors"]["order"]["code"] == "missing-fields"


def test_put_order_payment_async_flow(client, monkeypatch):
    r = client.post("/order", json={"product": {"id": 2, "quantity": 3}})
    oid = int(r.headers["Location"].split("/")[-1])
    _add_customer_info(client, oid)
    _fake_payment(monkeypatch)

    r2 = client.put(
        f"/order/{oid}",
        json={
            "credit_card": {
                "name": "Foo",
                "number": "4242424242424242",
                "expiration_year": 2025,
                "expiration_month": 12,
                "cvv": "123",
            }
        },
    )
    assert r2.status_code == 202
    assert r2.data == b""

    r3 = client.get(f"/order/{oid}")
    assert r3.status_code == 202
    assert r3.data == b""

    r4 = client.put(
        f"/order/{oid}",
        json={
            "order": {
                "email": "other@example.com",
                "shipping_information": {
                    "country": "Canada",
                    "address": "102",
                    "postal_code": "B2B",
                    "city": "Test",
                    "province": "QC",
                },
            }
        },
    )
    assert r4.status_code == 409

    _run_next_job(client)

    r5 = client.get(f"/order/{oid}")
    assert r5.status_code == 200
    order = r5.get_json()["order"]
    assert order["paid"] is True
    assert order["credit_card"]["first_digits"] == "4242"
    assert order["transaction"]["success"] is True
    assert order["products"] == [{"id": 2, "quantity": 3}]

    r6 = client.put(
        f"/order/{oid}",
        json={
            "credit_card": {
                "name": "Foo",
                "number": "4242424242424242",
                "expiration_year": 2025,
                "expiration_month": 12,
                "cvv": "123",
            }
        },
    )
    assert r6.status_code == 422
    assert r6.get_json()["errors"]["order"]["code"] == "already-paid"


def test_get_paid_order_prefers_redis_cache(client, monkeypatch):
    r = client.post("/order", json={"product": {"id": 1, "quantity": 1}})
    oid = int(r.headers["Location"].split("/")[-1])
    _add_customer_info(client, oid)
    _fake_payment(monkeypatch)

    r2 = client.put(
        f"/order/{oid}",
        json={
            "credit_card": {
                "name": "Foo",
                "number": "4242424242424242",
                "expiration_year": 2025,
                "expiration_month": 12,
                "cvv": "123",
            }
        },
    )
    assert r2.status_code == 202
    _run_next_job(client)

    def fail_if_db_used(*args, **kwargs):
        raise AssertionError("Postgres should not be used when the paid order is cached in Redis")

    monkeypatch.setattr("inf349.Order.get_or_none", fail_if_db_used)

    r3 = client.get(f"/order/{oid}")
    assert r3.status_code == 200
    order = r3.get_json()["order"]
    assert order["paid"] is True
    assert order["products"] == [{"id": 1, "quantity": 1}]
    assert order["transaction"]["success"] is True


def test_put_order_payment_missing_info(client, monkeypatch):
    r = client.post("/order", json={"product": {"id": 1, "quantity": 1}})
    oid = int(r.headers["Location"].split("/")[-1])
    _fake_payment(monkeypatch)
    r2 = client.put(
        f"/order/{oid}",
        json={
            "credit_card": {
                "name": "Foo",
                "number": "4242424242424242",
                "expiration_year": 2025,
                "expiration_month": 12,
                "cvv": "123",
            }
        },
    )
    assert r2.status_code == 422
    assert r2.get_json()["errors"]["order"]["code"] == "missing-fields"


def test_put_order_card_declined_is_persisted(client, monkeypatch):
    r = client.post("/order", json={"product": {"id": 1, "quantity": 1}})
    oid = int(r.headers["Location"].split("/")[-1])
    _add_customer_info(client, oid)
    _fake_payment(
        monkeypatch,
        status=422,
        body={"errors": {"credit_card": {"code": "card-declined", "name": "La carte de crédit a été déclinée."}}},
    )
    r2 = client.put(
        f"/order/{oid}",
        json={
            "credit_card": {
                "name": "Bar",
                "number": "4000000000000002",
                "expiration_year": 2025,
                "expiration_month": 12,
                "cvv": "123",
            }
        },
    )
    assert r2.status_code == 202

    _run_next_job(client)

    r3 = client.get(f"/order/{oid}")
    assert r3.status_code == 200
    order = r3.get_json()["order"]
    assert order["paid"] is False
    assert order["transaction"]["success"] is False
    assert order["transaction"]["error"]["code"] == "card-declined"
