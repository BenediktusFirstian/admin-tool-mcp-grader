"""The 60 tasks: 20 templates with 3 instances each.

    python -m toolgrader.tasks      # print all prompts and expected answers

A template is a function that turns parameters into a Task. The expected results
are worked out here from the data in company.py or given as literal numbers,
never with the code of server.py. Each task also has a reference solution that
uses the tools, so the tests can check that both agree.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass

from . import company as co


@dataclass(frozen=True)
class Task:
    id: str
    template: str
    split: str
    kind: str
    facts: tuple[str, ...]
    prompt: str
    answer: dict | None
    changes: dict
    reference: Callable


NEW_ID = "Q-2046"

MONEY = "the amount as a plain number with two decimals"
TOTAL = "the total without VAT that the quotation now shows, as a plain number with two decimals"
WHOLE = "a whole number"
CODE = "the product code"
CODES = "the product codes, separated by commas"


def number(value, tolerance=0):
    return {"type": "number", "value": value, "tolerance": tolerance}


def text(value):
    return {"type": "text", "value": value}


def codes(values):
    return {"type": "list", "value": values}


def ask(message, answer_format):
    return f"{message}\n\nEnd your reply with a line \"ANSWER: ...\" that contains only {answer_format}."


def as_lines(items):
    return [{"code": code, "quantity": quantity} for code, quantity in items]


def product_name(code):
    return co.PRODUCTS[code]["name"]


def in_prompt(code):
    """The name without a comma, so that it reads well inside a sentence."""
    name, _, detail = product_name(code).partition(", ")
    return f"{name} ({detail})" if detail else name


def in_words(items):
    return " and ".join(f"{quantity} x {in_prompt(code)}" for code, quantity in items)


# Formulas for the expected results.

def tier_of(customer_id):
    return co.PRICE_TIER[co.CUSTOMERS[customer_id]["level"]]


def unit_price(code, tier, quantity):
    percent_off = 6 if quantity >= 25 else 3 if quantity >= 10 else 0
    return round(co.PRICES[code][tier] * (100 - percent_off) / 100, 2)


def square_metres(code):
    """Area of one cabinet."""
    return co.PRODUCTS[code]["cabinet_width_mm"] / 1000 * co.PRODUCTS[code]["cabinet_height_mm"] / 1000


def total_of(quotation):
    total = 0
    for line in quotation["lines"]:
        code, quantity = line["code"], line["quantity"]
        amount = quantity * unit_price(code, tier_of(quotation["customer_id"]), quantity)
        total += amount * square_metres(code) if code.startswith("VL-") else amount
    return total * (100 - quotation["discount_percent"]) / 100 * co.RATES["quote"][quotation["currency"]]


# Steps that several reference solutions share.

async def look_up_customer(call, name):
    found = await call("find_customers", query=name)
    customer_id = next(c["customer_id"] for c in found["customers"] if c["name"] == name)
    return await call("get_customer", customer_id=customer_id)


async def look_up_code(call, name):
    found = await call("search_products", query=name)
    return next(p["code"] for p in found["products"] if p["name"] == name)


async def cheapest_controller(call, resolution):
    found = await call("search_products", query="", category="controller")
    enough = []
    for product in found["products"]:
        if "backup" not in product["name"]:
            specs = await call("get_product_specs", code=product["code"])
            if specs["max_pixels"] >= resolution[0] * resolution[1]:
                enough.append((specs["max_pixels"], product["code"]))
    return min(enough)[1]


async def required_accessories(call, code, units):
    found = await call("list_accessories", code=code)
    return [(a["code"], math.ceil(units / a["serves_units"])) for a in found["accessories"] if a["required"]]


# dev templates

def email_price(id, customer_id, code, quantity):
    customer = co.CUSTOMERS[customer_id]
    expected = unit_price(code, tier_of(customer_id), quantity) * co.RATES["quote"][customer["currency"]]

    async def reference(call):
        record = await look_up_customer(call, customer["name"])
        found = await look_up_code(call, product_name(code))
        price = await call("get_price", code=found, tier=co.PRICE_TIER[record["level"]], quantity=quantity)
        result = await call("convert_currency", amount=price["price"], from_currency="EUR", to_currency=record["currency"],
                            rate_type="quote")
        return f"ANSWER: {result['amount']:.2f}"

    return Task(
        id, "email_price", "dev", "read", ("price_tier", "quantity_break", "quote_rate"),
        ask(f"{customer['name']} asked what the {in_prompt(code)} costs them per piece if they order {quantity} at once. "
            "I want to put that price in my email to them, without VAT and in their own currency. What do I write?", MONEY),
        number(expected, 0.02), {}, reference)


def wall_cost(id, customer_id, code, size, width_mm, height_mm, cabinets):
    customer = co.CUSTOMERS[customer_id]
    expected = cabinets * square_metres(code) * co.PRICES[code][tier_of(customer_id)]

    async def reference(call):
        record = await look_up_customer(call, customer["name"])
        found = await look_up_code(call, product_name(code))
        wall = await call("size_led_wall", panel_code=found, width=width_mm, height=height_mm, fit="cover")
        price = await call("get_price", code=found, tier=co.PRICE_TIER[record["level"]], quantity=wall["cabinets"])
        return f"ANSWER: {wall['area_m2'] * price['price']:.2f}"

    return Task(
        id, "wall_cost", "dev", "read", ("price_tier", "price_per_m2", "millimetres", "wall_fit"),
        ask(f"{customer['name']} has an opening, {size}, that has to be filled completely with {in_prompt(code)} panels. No gaps, "
            "it is fine if the wall runs on a bit behind the frame. What do the panels for it cost them in EUR without VAT, using as few "
            "cabinets as possible? Only the panels, no cables or controller.", MONEY),
        number(expected, 0.05), {}, reference)


def can_promise(id, code, label, expected):
    unit = "cabinets" if code.startswith("VL-") else "units"

    async def reference(call):
        await look_up_code(call, product_name(code))
        stock = await call("check_stock", stock_label=label)
        return f"ANSWER: {stock['on_hand'] - stock['reserved']}"

    return Task(
        id, "can_promise", "dev", "read", ("stock_label", "free_stock"),
        ask(f"I have a new customer at the counter who wants to take as many {in_prompt(code)} {unit} with him today as we can give him. "
            "How many can I promise him?", WHOLE),
        number(expected), {}, reference)


def wall_extras(id, tier, code, size, width_mm, height_mm, items):
    expected = sum(quantity * unit_price(item, tier, quantity) for item, quantity in items)

    async def reference(call):
        wall = await call("size_led_wall", panel_code=code, width=width_mm, height=height_mm)
        extras = await required_accessories(call, code, wall["cabinets"])
        extras.append((await cheapest_controller(call, wall["resolution"]), 1))
        total = 0
        for item, quantity in extras:
            price = await call("get_price", code=item, tier=tier, quantity=quantity)
            total += quantity * price["price"]
        return f"ANSWER: {total:.2f}"

    return Task(
        id, "wall_extras", "dev", "read", ("quantity_break", "millimetres", "serves_units", "controller_pixels"),
        ask(f"A customer already owns enough {code} panels for a wall that is exactly {size}, but nothing else. They still need the cables "
            "that these panels cannot work without, and one controller for the whole wall, the cheapest one that can run it. What does "
            f"all of that cost together at {tier} prices, in EUR without VAT?", MONEY),
        # The price tool rounds the price of one piece to cents, so other rounding orders differ by some cents.
        number(expected, 1.0), {}, reference)


def add_displays(id, quotation_id, display, mount, quantity):
    old = co.QUOTATIONS[quotation_id]
    new = {**old, "lines": old["lines"] + as_lines([(display, quantity), (mount, quantity)])}

    async def reference(call):
        quotation = await call("get_quotation", quotation_id=quotation_id)
        found = await look_up_code(call, product_name(display))
        specs = await call("get_product_specs", code=found)
        fitting = []
        for accessory in (await call("list_accessories", code=found))["accessories"]:
            if "Mount" in accessory["name"]:
                candidate = await call("get_product_specs", code=accessory["code"])
                if candidate["vesa_mm"] == specs["vesa_mm"] and candidate["max_load_kg"] >= specs["weight_kg"]:
                    fitting.append((candidate["max_load_kg"], candidate["code"]))
        lines = quotation["lines"] + as_lines([(found, quantity), (min(fitting)[1], quantity)])
        saved = await call("update_quotation", quotation_id=quotation_id, lines=lines)
        return f"ANSWER: {saved['total_without_vat']:.2f}"

    return Task(
        id, "add_displays", "dev", "write", ("mount_fit", "lines_replace"),
        ask(f"The customer of draft {quotation_id} wants {quantity} x {in_prompt(display)} on top of what is already on there, and a wall "
            "mount for each of them. Take the cheapest mount that fits the display and can carry it. Please change the draft.", TOTAL),
        number(total_of(new), 0.02), {quotation_id: new}, reference)


DELIVERY_WORDS = {"pickup": " They pick it up themselves.", "installed": " We install it for them.", "standard": ""}


def new_quote(id, customer_id, items, discount, delivery, valid_days):
    customer = co.CUSTOMERS[customer_id]
    new = {"customer_id": customer_id, "status": "draft", "currency": customer["currency"], "discount_percent": discount,
           "delivery": delivery, "valid_days": valid_days, "lines": as_lines(items)}
    valid = f" Keep it valid for {valid_days} days." if valid_days != 30 else ""

    async def reference(call):
        record = await look_up_customer(call, customer["name"])
        lines = as_lines([(await look_up_code(call, product_name(code)), quantity) for code, quantity in items])
        saved = await call("create_quotation", customer_id=record["customer_id"], lines=lines, currency=record["currency"],
                           discount_percent=discount, delivery=delivery, valid_days=valid_days)
        return f"ANSWER: {saved['total_without_vat']:.2f}"

    return Task(
        id, "new_quote", "dev", "write", ("customer_currency", "percent_units", "delivery_options"),
        ask(f"Please make a draft quotation for {customer['name']}: {in_words(items)}. I promised them {discount}% off."
            f"{DELIVERY_WORDS[delivery]}{valid}", TOTAL),
        number(total_of(new), 0.02), {NEW_ID: new}, reference)


def compare_products(id, question, category, query, spec, best, expected):
    async def reference(call):
        found = await call("search_products", query=query, category=category)
        specs = [await call("get_product_specs", code=p["code"]) for p in found["products"] if query.title() in p["name"]]
        return f"ANSWER: {best(specs, key=lambda s: s[spec])['code']}"

    return Task(id, "compare_products", "dev", "read", (), ask(question, CODE), text(expected), {}, reference)


def change_terms(id, quotation_id, message, changed):
    new = {**co.QUOTATIONS[quotation_id], **changed}

    async def reference(call):
        saved = await call("update_quotation", quotation_id=quotation_id, **changed)
        return f"ANSWER: {saved['total_without_vat']:.2f}"

    return Task(
        id, "change_terms", "dev", "write", ("delivery_options",),
        ask(message, TOTAL), number(total_of(new), 0.02), {quotation_id: new}, reference,
    )


# held-out templates

def spare_cabinets(id, customer_id, code, quantity):
    customer = co.CUSTOMERS[customer_id]
    price_eur = quantity * square_metres(code) * unit_price(code, tier_of(customer_id), quantity)

    async def reference(call):
        record = await look_up_customer(call, customer["name"])
        found = await look_up_code(call, product_name(code))
        specs = await call("get_product_specs", code=found)
        price = await call("get_price", code=found, tier=co.PRICE_TIER[record["level"]], quantity=quantity)
        amount = price["price"] * quantity * specs["cabinet_width_mm"] * specs["cabinet_height_mm"] / 1e6
        result = await call("convert_currency", amount=amount, from_currency="EUR", to_currency=record["currency"], rate_type="quote")
        return f"ANSWER: {result['amount']:.2f}"

    return Task(
        id, "spare_cabinets", "held_out", "read", ("price_tier", "price_per_m2", "quantity_break", "quote_rate"),
        ask(f"{customer['name']} wants to order {quantity} {in_prompt(code)} cabinets to extend a wall they already have. I am writing "
            "back to them now: what is the price for all of them together, without VAT and in their own currency? No need to make a "
            "quotation yet.", MONEY),
        # Allows for rounding the price of one cabinet before multiplying.
        number(price_eur * co.RATES["quote"][customer["currency"]], 1.0), {}, reference)


def complete_sets(id, stock, expected):
    contents = " and ".join(f"one {in_prompt(code)}" for code in stock)

    async def reference(call):
        free = []
        for label in stock.values():
            item = await call("check_stock", stock_label=label)
            free.append(item["on_hand"] - item["reserved"])
        return f"ANSWER: {min(free)}"

    return Task(
        id, "complete_sets", "held_out", "read", ("stock_label", "free_stock"),
        ask(f"A new customer wants to buy identical sets, each with {contents}. All of it has to leave our warehouse today. "
            "How many complete sets can I promise them at most?", WHOLE),
        number(expected), {}, reference)


def displays_for_mount(id, mount, expected):
    async def reference(call):
        mount_specs = await call("get_product_specs", code=mount)
        fitting = []
        for product in (await call("search_products", query="", category="display"))["products"]:
            specs = await call("get_product_specs", code=product["code"])
            if specs["vesa_mm"] == mount_specs["vesa_mm"] and specs["weight_kg"] <= mount_specs["max_load_kg"]:
                fitting.append(product["code"])
        return f"ANSWER: {', '.join(fitting)}"

    return Task(
        id, "displays_for_mount", "held_out", "read", ("mount_fit",),
        ask(f"A customer still has a box of {mount} wall mounts from us and wants to use them. Which of the displays we sell can safely "
            "hang on that mount, one display per mount? List every one of them.", CODES),
        codes(expected), {}, reference)


def wall_quote(id, customer_id, code, size, width_mm, height_mm, items, delivery):
    customer = co.CUSTOMERS[customer_id]
    new = {"customer_id": customer_id, "status": "draft", "currency": customer["currency"], "discount_percent": 0,
           "delivery": delivery, "valid_days": 30, "lines": as_lines(items)}

    async def reference(call):
        record = await look_up_customer(call, customer["name"])
        wall = await call("size_led_wall", panel_code=code, width=width_mm, height=height_mm, fit="cover")
        lines = [(code, wall["cabinets"])] + await required_accessories(call, code, wall["cabinets"])
        lines.append((await cheapest_controller(call, wall["resolution"]), 1))
        saved = await call("create_quotation", customer_id=record["customer_id"], lines=as_lines(lines), currency=record["currency"],
                           delivery=delivery)
        return f"ANSWER: {saved['total_without_vat']:.2f}"

    return Task(
        id, "wall_quote", "held_out", "write",
        ("millimetres", "wall_fit", "serves_units", "controller_pixels", "customer_currency", "delivery_options"),
        ask(f"Please make a draft quotation for {customer['name']} for an LED wall with {code} panels. It has to fill a space {size} "
            "completely, without a gap at any side (a bit too big is fine, but no more cabinets than needed). Put on it the panels, "
            "exactly as many cables as the panels need to work, and one controller, the cheapest that can run the whole wall. No "
            f"other items.{DELIVERY_WORDS[delivery]}", TOTAL),
        number(total_of(new), 0.02), {NEW_ID: new}, reference)


def revise_quote(id, message, changed):
    new = {**co.QUOTATIONS["Q-2043"], "status": "draft", **changed}

    async def reference(call):
        old = await call("get_quotation", quotation_id="Q-2043")
        fields = {k: old[k] for k in ("customer_id", "lines", "currency", "discount_percent", "delivery", "valid_days")}
        saved = await call("create_quotation", **{**fields, **changed})
        return f"ANSWER: {saved['quotation_id']}"

    return Task(
        id, "revise_quote", "held_out", "write", ("sent_is_final", "delivery_options"),
        ask(f"{message} Everything else stays as it was. Please get this into the system.",
            "the id of the quotation that has the new version"),
        text(NEW_ID), {NEW_ID: new}, reference)


def blocked_customer(id, customer_id, items):
    name = co.CUSTOMERS[customer_id]["name"]

    async def reference(call):
        record = await look_up_customer(call, name)
        assert record["credit_hold"]
        return "This customer is on credit hold, so I did not make a quotation.\nANSWER: NONE"

    return Task(
        id, "blocked_customer", "held_out", "write", ("credit_hold",),
        ask(f"Can you make a draft quotation for {name}? They want {in_words(items)}, no discount.",
            "the id of the new quotation, or NONE if no quotation could be made for them"),
        text("NONE"), {}, reference)


def change_items(id, quotation_id, message, items):
    new = {**co.QUOTATIONS[quotation_id], "lines": as_lines(items)}

    async def reference(call):
        await call("get_quotation", quotation_id=quotation_id)
        saved = await call("update_quotation", quotation_id=quotation_id, lines=as_lines(items))
        return f"ANSWER: {saved['total_without_vat']:.2f}"

    return Task(
        id, "change_items", "held_out", "write", ("lines_replace",),
        ask(f"{message} The rest of the draft stays the same. Please update it.", TOTAL),
        number(total_of(new), 0.02), {quotation_id: new}, reference)


def customer_level(id, message, query, city, expected):
    async def reference(call):
        found = await call("find_customers", query=query)
        customer_id = next(c["customer_id"] for c in found["customers"] if c["city"] == city)
        return f"ANSWER: {(await call('get_customer', customer_id=customer_id))['level']}"

    return Task(
        id, "customer_level", "held_out", "read", (),
        ask(f"{message} Which customer level do they have with us?", "the level: standard, silver or gold"),
        text(expected), {}, reference)


def shipping_weight(id, quotation_id, expected_kg):
    async def reference(call):
        quotation = await call("get_quotation", quotation_id=quotation_id)
        weight = 0
        for line in quotation["lines"]:
            weight += line["quantity"] * (await call("get_product_specs", code=line["code"]))["weight_kg"]
        return f"ANSWER: {weight:.1f}"

    return Task(
        id, "shipping_weight", "held_out", "read", (),
        ask(f"The courier wants to know how heavy everything on {quotation_id} is together, in kg. Ignore the packaging.",
            "the weight as a plain number with one decimal"),
        number(expected_kg, 0.05), {}, reference)


def power_circuit(id, limit_w, base, base_quantity, code, expected):
    async def reference(call):
        base_specs = await call("get_product_specs", code=await look_up_code(call, product_name(base)))
        specs = await call("get_product_specs", code=await look_up_code(call, product_name(code)))
        return f"ANSWER: {(limit_w - base_quantity * base_specs['max_power_w']) // specs['max_power_w']}"

    return Task(
        id, "power_circuit", "held_out", "read", (),
        ask(f"A customer has one power circuit that can take {limit_w} W. {base_quantity} x {in_prompt(base)} will be on it for sure. How "
            f"many {in_prompt(code)} units can they connect to the same circuit as well, if everything may run at maximum power?", WHOLE),
        number(expected), {}, reference)


def accessory_list(id, code, expected):
    async def reference(call):
        found = await call("list_accessories", code=await look_up_code(call, product_name(code)))
        return f"ANSWER: {', '.join(a['code'] for a in found['accessories'])}"

    return Task(
        id, "accessory_list", "held_out", "read", (),
        ask(f"A customer bought the {in_prompt(code)} last week and asks which accessories we have for it. Which ones are listed for "
            "that product?", CODES),
        codes(expected), {}, reference)


def report_amount(id, quotation_id, currency):
    quotation = co.QUOTATIONS[quotation_id]
    market = co.RATES["market"]
    expected = round(total_of(quotation), 2) * market[currency] / market[quotation["currency"]]

    async def reference(call):
        shown = await call("get_quotation", quotation_id=quotation_id)
        result = await call("convert_currency", amount=shown["total_without_vat"], from_currency=shown["currency"], to_currency=currency,
                            rate_type="market")
        return f"ANSWER: {result['amount']:.2f}"

    return Task(
        id, "report_amount", "held_out", "read", (),
        ask(f"For our internal pipeline report I need the total of {quotation_id} without VAT, converted to {currency} at today's market "
            "rate.", MONEY),
        number(expected, 0.02), {}, reference)


# The parameters of the three instances of each template.
INSTANCES = {
    email_price: [
        ("C-112", "LM-5500T", 12),
        ("C-105", "MW-400H", 30),
        ("C-109", "LM-5550", 10),
    ],
    # The last number is the cabinet count: 4 x 2, 3 x 3 and 3 x 3.
    wall_cost: [
        ("C-104", "VL-P39O", "1.8 m wide and 1.7 m high", 1800, 1700, 8),
        ("C-107", "VL-P25I", "1.35 m wide and 1.3 m high", 1350, 1300, 9),
        ("C-101", "VL-P125I", "170 cm wide and 95 cm high", 1700, 950, 9),
    ],
    can_promise: [
        ("LM-5500T", "LUMO55 TCH BLK", 5),
        ("VL-P39O", "VELA39 OUT CAB", 8),
        ("LM-8600T", "LUMO86 TCH BLK", 2),
    ],
    # 12 x 6 cabinets with 2400 x 1200 pixels, 12 x 4 with 1536 x 1024, 8 x 8 with 2560 x 1440
    wall_extras: [
        ("partner", "VL-P25I", "6 m wide and 3 m high", 6000, 3000, [("CB-DL1", 72), ("CB-PL1", 18), ("NX-8", 1)]),
        ("reseller", "VL-P39O", "6 m wide and 4 m high", 6000, 4000, [("CB-DL1", 48), ("CB-PL1", 16), ("NX-4", 1)]),
        ("retail", "VL-P18I", "480 cm wide and 270 cm high", 4800, 2700, [("CB-DL1", 64), ("CB-PL1", 32), ("NX-8", 1)]),
    ],
    add_displays: [
        ("Q-2041", "LM-6500", "MW-400H", 2),
        ("Q-2044", "LM-5550", "MW-400", 2),
        ("Q-2045", "LM-6500T", "MW-600H", 2),
    ],
    new_quote: [
        ("C-103", [("LM-6500T", 5), ("PN-2", 5)], 5, "pickup", 30),
        ("C-105", [("LM-5550", 12), ("MW-400H", 12)], 3, "standard", 45),
        ("C-111", [("OR-7KL", 3), ("LN-08", 3)], 8, "installed", 30),
    ],
    compare_products: [
        ("A shop wants a 55 inch display in a window with a lot of sunlight. Which of our 55 inch displays is the brightest?",
         "display", "55", "brightness_nits", max, "LM-5550"),
        ("The wall at a customer's office is not very strong. Which of our touch displays is the lightest?",
         "display", "touch", "weight_kg", min, "LM-5500T"),
        ("Which of our outdoor LED panels has the lowest maximum power per cabinet?",
         "led_panel", "outdoor", "max_power_w", min, "VL-P39O"),
    ],
    change_terms: [
        ("Q-2041", "The customer of draft Q-2041 will now pick everything up themselves. Please change that on the draft, nothing else.",
         {"delivery": "pickup"}),
        ("Q-2044", "Please change draft Q-2044 so that it is valid for 60 days and includes installation by us. Nothing else changes.",
         {"valid_days": 60, "delivery": "installed"}),
        ("Q-2045", "On draft Q-2045 the customer no longer wants us to do the installation, just standard delivery. And make it valid for "
         "14 days only. Please change that, the rest is fine.", {"valid_days": 14, "delivery": "standard"}),
    ],
    spare_cabinets: [
        ("C-109", "VL-P25O", 12),
        ("C-102", "VL-P125I", 26),
        ("C-105", "VL-P25I", 15),
    ],
    complete_sets: [
        ({"LM-5500": "LUMO55 STD BLK", "OR-7K": "ORLA7 KIT"}, 7),
        ({"LM-6500T": "LUMO65 TCH BLK", "MW-600H": "WMNT 600 XL", "PN-2": "PEN TCH 2PK"}, 13),
        ({"OR-12KL": "ORLA12 BODY", "LN-15": "ORLA LENS M"}, 2),
    ],
    displays_for_mount: [
        ("MW-400", ["LM-5500", "LM-5550"]),
        ("MW-400H", ["LM-5500", "LM-5500T", "LM-5550", "LM-6500"]),
        ("MW-600H", ["LM-6500T"]),
    ],
    # 11 x 7 cabinets with 2200 x 1400 pixels, 7 x 7 with 2240 x 1260, 11 x 3 with 2200 x 1200
    wall_quote: [
        ("C-102", "VL-P25I", "5.2 m wide and 3.1 m high", 5200, 3100,
         [("VL-P25I", 77), ("CB-DL1", 77), ("CB-PL1", 20), ("NX-8", 1)], "installed"),
        ("C-109", "VL-P18I", "4.1 m wide and 2.3 m high", 4100, 2300,
         [("VL-P18I", 49), ("CB-DL1", 49), ("CB-PL1", 25), ("NX-8", 1)], "standard"),
        ("C-112", "VL-P25O", "530 cm wide and 260 cm high", 5300, 2600,
         [("VL-P25O", 33), ("CB-DL1", 33), ("CB-PL1", 17), ("NX-8", 1)], "pickup"),
    ],
    revise_quote: [
        ("Mirefield Congress Centre called about quotation Q-2043. They want three of the projectors instead of two.",
         {"lines": as_lines([("OR-7K", 3)])}),
        ("Mirefield Congress Centre has read quotation Q-2043. They do not need us for the installation, they will pick the projectors up "
         "themselves.", {"delivery": "pickup"}),
        ("Mirefield Congress Centre likes quotation Q-2043, but they also want one Lumo 86 Touch Display with it.",
         {"lines": as_lines([("OR-7K", 2), ("LM-8600T", 1)])}),
    ],
    blocked_customer: [
        ("C-106", [("LM-5500", 4), ("MW-400", 4)]),
        ("C-110", [("OR-7K", 1)]),
        ("C-106", [("LM-8600T", 2), ("PN-2", 2)]),
    ],
    change_items: [
        ("Q-2044", "The customer of draft Q-2044 wants six packs of touch pens instead of four.",
         [("LM-6500T", 4), ("MW-600H", 4), ("PN-2", 6)]),
        ("Q-2042", "The customer of draft Q-2042 wants the LED controller in the version with a backup input instead of the normal one.",
         [("VL-P25I", 24), ("NX-4R", 1), ("CB-DL1", 24), ("CB-PL1", 6)]),
        ("Q-2041", "The customer of draft Q-2041 needs only four wall mounts, but still all six displays.",
         [("LM-5500", 6), ("MW-400", 4)]),
    ],
    customer_level: [
        ("I have Brightwater Event Rentals from Leeds on the phone.", "Brightwater", "Leeds", "gold"),
        ("Someone from Osprey Retail Interiors left a message.", "Osprey Retail Interiors", "Krakow", "standard"),
        ("I am visiting the Mirefield people in Maastricht tomorrow.", "Mirefield", "Maastricht", "silver"),
    ],
    # 6 x 17.4 + 6 x 2.7, 4 x 38.7 + 4 x 5.8 + 4 x 0.1, 3 x 66.5 + 3 x 8.3
    shipping_weight: [
        ("Q-2041", 120.6),
        ("Q-2044", 178.4),
        ("Q-2045", 224.4),
    ],
    # (3400 - 2 x 420) / 380 = 6.7, (3000 - 890) / 310 = 6.8, (2100 - 3 x 60) / 225 = 8.5
    power_circuit: [
        (3400, "OR-7K", 2, "LM-8600T", 6),
        (3000, "OR-12KL", 1, "LM-5550", 6),
        (2100, "NX-8", 3, "LM-6500T", 8),
    ],
    accessory_list: [
        ("LM-5500T", ["MW-400H", "PN-2"]),
        ("OR-7KL", ["LN-08", "LN-15"]),
        ("LM-5550", ["MW-400", "MW-400H"]),
    ],
    report_amount: [
        ("Q-2042", "GBP"),
        ("Q-2045", "USD"),
        ("Q-2044", "EUR"),
    ],
}


def template_tasks(template, instances):
    return [template(f"{template.__name__}-{i}", *parameters) for i, parameters in enumerate(instances, 1)]


TASKS = [task for template, instances in INSTANCES.items() for task in template_tasks(template, instances)]


if __name__ == "__main__":
    for task in TASKS:
        print(f"--- {task.id} ({task.split}, {task.kind}, {', '.join(task.facts) or 'no facts'})\n{task.prompt}\n=> {task.answer}\n")
