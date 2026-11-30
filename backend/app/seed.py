import json
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select

from app.database import SessionLocal
from app.models import (
    Batch,
    FormVersion,
    LicensePlate,
    Location,
    Material,
    MaterialTransformationMap,
    ProcessOrder,
    ProcessOrderLP,
    ProcessOrderProductionOrder,
    ProductionOrder,
    User,
)
from app.security import hash_password

DEMO_USERS = [
    ("admin", "Steri Admin", "ADMINISTRATOR", "SteriAdmin!2026"),
    ("operator", "Avery Operator", "PRODUCTION_OPERATOR", "SteriOperator!2026"),
    ("qa", "Jordan QA", "QA_SUPERVISOR", "SteriQA!2026"),
    ("production", "Morgan Production", "PRODUCTION_SUPERVISOR", "SteriProd!2026"),
    ("qa-viewer", "Taylor QA Officer", "QA_OFFICER", "SteriView!2026"),
]


def by_code(db, model, field, value):
    return db.scalar(select(model).where(field == value))


def seed() -> None:
    with SessionLocal() as db:
        users = {}
        for username, display, role, password in DEMO_USERS:
            user = by_code(db, User, User.username, username)
            if not user:
                user = User(username=username, display_name=display, role=role, password_hash=hash_password(password))
                db.add(user)
                db.flush()
            users[username] = user

        locations = [("ROOM_1", "Room 1 - Precell", 1), ("ROOM_2", "Room 2 - Sterilization", 2),
                     ("ROOM_3", "Room 3 - Postcell", 3)]
        for code, name, sequence in locations:
            if not by_code(db, Location, Location.code, code):
                db.add(Location(code=code, name=name, sequence=sequence))

        material_specs = [
            ("NSCBRS350", "Syringe assembly - non-sterilized"),
            ("CBRS350", "Syringe assembly - sterilized"),
        ]
        materials = {}
        for code, description in material_specs:
            material = by_code(db, Material, Material.code, code)
            if not material:
                material = Material(code=code, description=description)
                db.add(material)
                db.flush()
            materials[code] = material
        if not db.scalar(select(MaterialTransformationMap.id).where(
            MaterialTransformationMap.from_material_id == materials["NSCBRS350"].id,
            MaterialTransformationMap.to_material_id == materials["CBRS350"].id,
        )):
            db.add(MaterialTransformationMap(from_material_id=materials["NSCBRS350"].id,
                                             to_material_id=materials["CBRS350"].id))

        batch = by_code(db, Batch, Batch.lot_code, "LOT-CBRS-26001")
        if not batch:
            batch = Batch(lot_code="LOT-CBRS-26001", expiry_date=datetime(2028, 12, 31, tzinfo=UTC))
            db.add(batch)
            db.flush()

        prod_orders = []
        for number, qty in [("PROD-26001", Decimal("450.000")), ("PROD-26002", Decimal("300.000"))]:
            po = by_code(db, ProductionOrder, ProductionOrder.order_number, number)
            if not po:
                po = ProductionOrder(order_number=number, status="COMPLETED", planned_quantity=qty, actual_quantity=qty)
                db.add(po)
                db.flush()
            prod_orders.append(po)

        lp_specs = [("LP-10001", Decimal("250.000")), ("LP-10002", Decimal("200.000"))]
        lps = []
        for number, qty in lp_specs:
            lp = by_code(db, LicensePlate, LicensePlate.lp_number, number)
            if not lp:
                lp = LicensePlate(lp_number=number, material_id=materials["NSCBRS350"].id,
                                  batch_id=batch.id, quantity=qty, unit="EA", location_code="ROOM_1", status="AVAILABLE")
                db.add(lp)
                db.flush()
            lps.append(lp)

        orders = []
        for number in ["PROC-26001", "PROC-26002"]:
            order = by_code(db, ProcessOrder, ProcessOrder.order_number, number)
            if not order:
                order = ProcessOrder(order_number=number, created_by=users["admin"].id)
                db.add(order)
                db.flush()
            orders.append(order)
        for order, linked_pos in zip(orders, ([prod_orders[0]], [prod_orders[1]]), strict=True):
            for po in linked_pos:
                if not db.scalar(select(ProcessOrderProductionOrder.id).where(
                    ProcessOrderProductionOrder.process_order_id == order.id,
                    ProcessOrderProductionOrder.production_order_id == po.id,
                )):
                    db.add(ProcessOrderProductionOrder(process_order_id=order.id, production_order_id=po.id))
            for lp in lps:
                if not db.scalar(select(ProcessOrderLP.id).where(
                    ProcessOrderLP.process_order_id == order.id, ProcessOrderLP.lp_id == lp.id
                )):
                    db.add(ProcessOrderLP(process_order_id=order.id, lp_id=lp.id))

        if not db.scalar(select(FormVersion.id).where(FormVersion.name == "Sterile Pack Checklist", FormVersion.version == 1)):
            definition = {
                "fields": [
                    {"key": "visual_check", "label": "Visual inspection", "type": "pass_fail", "required": True},
                    {"key": "packaging_check", "label": "Packaging integrity", "type": "pass_fail", "required": True},
                    {"key": "count_confirmed", "label": "Pack count confirmed", "type": "checkbox", "required": True},
                    {"key": "operator_note", "label": "Operator note", "type": "text", "required": True},
                ]
            }
            db.add(FormVersion(name="Sterile Pack Checklist", version=1, definition_json=json.dumps(definition), published=True))

        db.commit()
    print("Seed data is ready. Demo passwords are documented in README.md; use fictional data only.")


if __name__ == "__main__":
    seed()

