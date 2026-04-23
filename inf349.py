import json
import re

from flask import Flask, jsonify, render_template, request
from peewee import PostgresqlDatabase
from playhouse.db_url import connect

import services
from config import Config
from errors import already_paid, missing_fields, not_found, out_of_inventory
from models import Order, OrderItem, Product, db
from redis_client import create_redis_client

TAX_RATES = {
    "QC": 0.15,
    "ON": 0.13,
    "AB": 0.05,
    "BC": 0.12,
    "NS": 0.14,
}


def get_order_cache_key(order_id: int) -> str:
    return f"order:{order_id}"


def compute_shipping_cents(total_weight_g: int) -> int:
    if total_weight_g <= 500:
        return 500
    if total_weight_g < 2000:
        return 1000
    return 2500


def build_database_url(database) -> str:
    if isinstance(database, PostgresqlDatabase):
        return (
            f"postgresql://{database.connect_params['user']}:{database.connect_params['password']}"
            f"@{database.connect_params['host']}:{database.connect_params['port']}/{database.database}"
        )
    return f"sqlite:///{database.database}"


def get_order_items(order: Order):
    return list(
        OrderItem.select()
        .where(OrderItem.order == order)
        .join(Product)
        .order_by(OrderItem.id)
    )


def compute_totals(order: Order):
    items = get_order_items(order)
    if not items:
        order.total_price = 0
        order.total_price_tax = 0
        order.shipping_price = 0
        return

    total_price = sum(int(item.product.price) * int(item.quantity) for item in items)
    total_weight = sum(int(item.product.weight) * int(item.quantity) for item in items)

    order.total_price = total_price
    order.shipping_price = compute_shipping_cents(total_weight)

    rate = TAX_RATES.get((order.ship_province or "").upper(), 0.0)
    # total_price est en centimes; total_price_tax est en dollars (comme l'enonce partie 1).
    order.total_price_tax = round((total_price / 100.0) * (1.0 + rate), 2)


def reconcile_total_price_tax_in_payload(payload: dict) -> dict:
    """Recalcule total_price_tax (dollars) a partir de total_price (centimes) et de la province.

    Les commandes payees mises en cache dans Redis peuvent contenir un total_price_tax
    errone (bug historique: centimes traites comme dollars). Cette fonction corrige la
    reponse sans toucher a Postgres.
    """
    if not isinstance(payload, dict):
        return payload
    order = payload.get("order")
    if not isinstance(order, dict):
        return payload
    total_price = order.get("total_price")
    province = str((order.get("shipping_information") or {}).get("province") or "").upper()
    rate = TAX_RATES.get(province, 0.0)
    if isinstance(total_price, (int, float)):
        order["total_price_tax"] = round((float(total_price) / 100.0) * (1.0 + rate), 2)
    return payload


def order_to_dict(order: Order):
    items = get_order_items(order)
    return {
        "id": order.id,
        "total_price": order.total_price,
        "total_price_tax": order.total_price_tax,
        "email": order.email,
        "credit_card": json.loads(order.credit_card_json or "{}"),
        "shipping_information": {
            "country": order.ship_country,
            "address": order.ship_address,
            "postal_code": order.ship_postal_code,
            "city": order.ship_city,
            "province": order.ship_province,
        }
        if order.ship_country or order.ship_province
        else {},
        "paid": order.paid,
        "transaction": json.loads(order.transaction_json or "{}"),
        "products": [
            {
                "id": item.product.product_id,
                "quantity": item.quantity,
            }
            for item in items
        ],
        "shipping_price": order.shipping_price,
    }


def cache_paid_order(redis_client, order: Order):
    redis_client.set(get_order_cache_key(order.id), json.dumps(order_to_dict(order)))


def product_to_dict(product: Product):
    return {
        "name": product.name,
        "id": product.product_id,
        "in_stock": product.in_stock,
        "description": product.description,
        "price": product.price / 100.0,
        "weight": product.weight,
        "image": product.image,
    }


def to_cents(value) -> int:
    if value is None:
        return 0
    try:
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(round(value * 100))

        s = str(value).strip().replace(",", ".")
        if "." in s:
            return int(round(float(s) * 100))
        return int(s)
    except (ValueError, TypeError):
        return 0


def sanitize_text(value):
    if value is None:
        return None
    return str(value).replace("\x00", "")


def load_products_once(products_url: str):
    if Product.select().count() > 0:
        return

    data = services.http_get_json(products_url)
    products = data.get("products", [])

    with db.atomic():
        for item in products:
            Product.create(
                product_id=int(item["id"]),
                name=sanitize_text(item.get("name", "")),
                description=sanitize_text(item.get("description")),
                price=to_cents(item.get("price", 0)),
                weight=int(item.get("weight", 0)),
                in_stock=bool(item.get("in_stock", False)),
                image=sanitize_text(item.get("image")),
            )


def parse_order_products(payload):
    if isinstance(payload.get("products"), list):
        requested_products = payload.get("products") or []
    elif isinstance(payload.get("product"), dict):
        requested_products = [payload.get("product")]
    else:
        return None

    if not requested_products:
        return None

    parsed_products = []
    for product_obj in requested_products:
        if not isinstance(product_obj, dict):
            return None
        if "id" not in product_obj or "quantity" not in product_obj:
            return None

        try:
            product_id = int(product_obj["id"])
            quantity = int(product_obj["quantity"])
        except (ValueError, TypeError):
            return None

        if quantity < 1:
            return None

        product = Product.get_or_none(Product.product_id == product_id)
        if not product or not product.in_stock:
            raise ValueError("out-of-inventory")

        parsed_products.append((product, quantity))

    return parsed_products


def process_payment_job(database_url: str, redis_url: str, payment_url: str, order_id: int, credit_card: dict):
    job_db = connect(database_url)
    db.initialize(job_db)
    redis_client = create_redis_client(redis_url)

    db.connect(reuse_if_open=True)
    try:
        order = Order.get_or_none(Order.id == order_id)
        if not order:
            return

        compute_totals(order)
        order.save()

        normalized_credit_card = dict(credit_card or {})
        card_number = str(normalized_credit_card.get("number", "")).strip()
        card_digits = re.sub(r"\D", "", card_number)
        if len(card_digits) == 16:
            normalized_credit_card["number"] = " ".join(card_digits[i : i + 4] for i in range(0, 16, 4))
        else:
            normalized_credit_card["number"] = card_number

        amount_charged = int(order.total_price + order.shipping_price)
        status, remote = services.http_post_json(
            payment_url,
            {
                "credit_card": normalized_credit_card,
                "amount_charged": amount_charged,
            },
        )

        if status == 200:
            order.credit_card_json = json.dumps(remote.get("credit_card", {}))
            order.transaction_json = json.dumps(remote.get("transaction", {}))
            order.paid = True
            order.payment_pending = False
            order.save()
            cache_paid_order(redis_client, order)
            return

        error_payload = remote.get("errors", {})
        error_details = error_payload.get("credit_card")
        if not error_details and error_payload:
            error_details = next(iter(error_payload.values()))
        if not error_details:
            error_details = {"message": "Paiement refuse par le service distant", "http_status": status}

        order.credit_card_json = "{}"
        order.transaction_json = json.dumps(
            {
                "success": False,
                "error": error_details or {},
                "amount_charged": amount_charged,
            }
        )
        order.paid = False
        order.payment_pending = False
        order.save()
    except Exception as exc:
        
        order = Order.get_or_none(Order.id == order_id)
        if order:
            compute_totals(order)
            amount_charged = int(order.total_price + order.shipping_price)
            order.credit_card_json = "{}"
            order.transaction_json = json.dumps(
                {
                    "success": False,
                    "error": {
                        "code": "payment-processing-error",
                        "name": str(exc),
                    },
                    "amount_charged": amount_charged,
                }
            )
            order.paid = False
            order.payment_pending = False
            order.save()
    finally:
        if not db.is_closed():
            db.close()


def create_queue(redis_client):
    from rq import Queue

    return Queue("default", connection=redis_client)


def create_app(database=None, redis_client=None, queue=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    app.config["PRODUCTS_URL"] = Config.get_products_url()
    app.config["PAYMENT_URL"] = Config.get_payment_url()
    app.config["REDIS_URL"] = Config.get_redis_url()

    if database is None:
        app.config["DB_CONFIG"] = Config.get_database_config()
        database = PostgresqlDatabase(**app.config["DB_CONFIG"])
    db.initialize(database)
    app.config["DATABASE_URL"] = build_database_url(database)

    if redis_client is None:
        redis_client = create_redis_client(app.config["REDIS_URL"])
    app.extensions["redis"] = redis_client

    if queue is None:
        queue = create_queue(redis_client)
    app.extensions["queue"] = queue

    @app.before_first_request
    def _startup():
        db.connect(reuse_if_open=True)
        db.create_tables([Product, Order, OrderItem], safe=True)
        load_products_once(app.config["PRODUCTS_URL"])

    @app.teardown_appcontext
    def _shutdown(_exc):
        if not db.is_closed():
            db.close()

    @app.cli.command("init-db")
    def init_db_command():
        db.connect(reuse_if_open=True)
        db.create_tables([Product, Order, OrderItem], safe=True)
        db.close()
        print("Database initialized.")

    @app.cli.command("worker")
    def worker_command():
        import os
        from rq import SimpleWorker, Worker
        from rq.timeouts import TimerDeathPenalty

        worker_cls = Worker
        if not hasattr(os, "fork"):
            class WindowsSimpleWorker(SimpleWorker):
                death_penalty_class = TimerDeathPenalty

            worker_cls = WindowsSimpleWorker
        worker = worker_cls([app.extensions["queue"]], connection=app.extensions["redis"])
        worker.work()

    @app.route("/", methods=["GET"])
    def list_products():
        products = [product_to_dict(product) for product in Product.select().order_by(Product.product_id)]
        return jsonify({"products": products}), 200

    @app.route("/ui", methods=["GET"])
    def ui_index():
        return render_template("index.html")

    @app.route("/ui/order/<int:order_id>", methods=["GET"])
    def ui_order(order_id):
        return render_template("order.html", order_id=order_id)

    @app.route("/order", methods=["POST"])
    def create_order():
        payload = request.get_json(silent=True) or {}

        try:
            products = parse_order_products(payload)
        except ValueError:
            return out_of_inventory()

        if not products:
            return missing_fields("product", "La création d'une commande nécessite un produit")

        order = Order.create()
        for product, quantity in products:
            OrderItem.create(order=order, product=product, quantity=quantity)

        compute_totals(order)
        order.save()

        resp = app.response_class(status=302)
        resp.autocorrect_location_header = False
        resp.headers["Location"] = f"/order/{order.id}"
        return resp

    @app.route("/order/<int:order_id>", methods=["GET"])
    def get_order(order_id):
        cached_order = app.extensions["redis"].get(get_order_cache_key(order_id))
        if cached_order:
            if isinstance(cached_order, bytes):
                cached_order = cached_order.decode("utf-8")
            data = json.loads(cached_order)
            # Le cache stocke souvent l'objet commande seul; l'API expose {"order": ...}.
            payload = data if isinstance(data, dict) and "order" in data else {"order": data}
            reconcile_total_price_tax_in_payload(payload)
            return jsonify(payload), 200

        order = Order.get_or_none(Order.id == order_id)
        if not order:
            return not_found()

        if order.payment_pending:
            return app.response_class(status=202)

        compute_totals(order)
        order.save()
        return jsonify({"order": order_to_dict(order)}), 200

    @app.route("/order/<int:order_id>", methods=["PUT"])
    def update_order(order_id):
        order = Order.get_or_none(Order.id == order_id)
        if not order:
            return not_found()

        if order.payment_pending:
            return app.response_class(status=409)

        if order.paid:
            return already_paid()

        payload = request.get_json(silent=True) or {}
        has_credit = "credit_card" in payload
        has_order_obj = "order" in payload

        if has_credit and has_order_obj:
            return missing_fields(
                "order",
                "Les informations du client sont nécessaire avant d'appliquer une carte de crédit",
            )

        if has_order_obj:
            order_obj = payload.get("order") or {}
            email = order_obj.get("email")
            ship = order_obj.get("shipping_information") or {}

            required_ship = ["country", "address", "postal_code", "city", "province"]
            if not email or any(key not in ship or not ship.get(key) for key in required_ship):
                return missing_fields("order", "Il manque un ou plusieurs champs qui sont obligatoires")

            order.email = email
            order.ship_country = ship["country"]
            order.ship_address = ship["address"]
            order.ship_postal_code = ship["postal_code"]
            order.ship_city = ship["city"]
            order.ship_province = ship["province"]

            compute_totals(order)
            order.save()
            return jsonify({"order": order_to_dict(order)}), 200

        if has_credit:
            if not order.email or not all(
                [
                    order.ship_country,
                    order.ship_address,
                    order.ship_postal_code,
                    order.ship_city,
                    order.ship_province,
                ]
            ):
                return missing_fields(
                    "order",
                    "Les informations du client sont nécessaire avant d'appliquer une carte de crédit",
                )

            order.payment_pending = True
            order.save()

            app.extensions["queue"].enqueue(
                process_payment_job,
                app.config["DATABASE_URL"],
                app.config["REDIS_URL"],
                app.config["PAYMENT_URL"],
                order.id,
                payload.get("credit_card") or {},
            )
            return app.response_class(status=202)

        return missing_fields("order", "Il manque un ou plusieurs champs qui sont obligatoires")

    return app
