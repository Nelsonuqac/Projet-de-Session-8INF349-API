import json

from peewee import (
    Model,
    DatabaseProxy,
    IntegerField,
    CharField,
    BooleanField,
    TextField,
    ForeignKeyField,
    FloatField,
)

db = DatabaseProxy()


class BaseModel(Model):
    class Meta:
        database = db


class Product(BaseModel):
    product_id = IntegerField(unique=True)
    name = CharField()
    description = TextField(null=True)
    price = IntegerField()
    weight = IntegerField()
    in_stock = BooleanField()
    image = CharField(null=True)


class Order(BaseModel):
    email = CharField(null=True)
    ship_country = CharField(null=True)
    ship_address = CharField(null=True)
    ship_postal_code = CharField(null=True)
    ship_city = CharField(null=True)
    ship_province = CharField(null=True)
    total_price = IntegerField(default=0)
    total_price_tax = FloatField(default=0)
    shipping_price = IntegerField(default=0)
    paid = BooleanField(default=False)
    payment_pending = BooleanField(default=False)
    credit_card_json = TextField(default="{}")
    transaction_json = TextField(default="{}")

    def credit_card(self):
        return json.loads(self.credit_card_json or "{}")

    def transaction(self):
        return json.loads(self.transaction_json or "{}")


class OrderItem(BaseModel):
    order = ForeignKeyField(Order, backref="items", on_delete="CASCADE")
    product = ForeignKeyField(Product, backref="order_items")
    quantity = IntegerField()
