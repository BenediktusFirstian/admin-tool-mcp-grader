"""The Tarnholt AV tools as an MCP server.

    python -m toolgrader.server --style detailed      # serve over stdio

The tools behave the same for every description style. Only the description
text differs, see descriptions.py.
"""

import argparse
import copy
import math
import re

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from typing_extensions import TypedDict

from . import company as co
from .descriptions import STYLES


class Line(TypedDict):
    code: str
    quantity: int


def words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9.]+", text.lower()))


class Tools:
    """Tool implementations. One instance holds the quotations of one task run."""

    def __init__(self):
        self.quotations = copy.deepcopy(co.QUOTATIONS)

    # read-only tools

    def search_products(self, query: str, category: str | None = None) -> dict:
        categories = sorted({p["category"] for p in co.PRODUCTS.values()})
        if category is not None and category not in categories:
            raise ToolError(f"Unknown category '{category}'. Categories: {', '.join(categories)}.")
        wanted = words(query)
        hits = []
        for code, product in co.PRODUCTS.items():
            if category and product["category"] != category:
                continue
            score = len(wanted & (words(product["name"]) | words(product["category"].replace("_", " "))))
            if query.lower().strip() in code.lower():
                score += 5
            if score or not wanted:
                hits.append((-score, code))
        products = [{"code": c, "name": co.PRODUCTS[c]["name"], "category": co.PRODUCTS[c]["category"]} for _, c in sorted(hits)]
        return {"matches": len(products), "products": products}

    def get_product_specs(self, code: str) -> dict:
        return {"code": code, **self._product(code)}

    def check_stock(self, stock_label: str) -> dict:
        if stock_label not in co.STOCK:
            similar = [label for label in co.STOCK if words(label) & words(stock_label)]
            hint = f"Labels with a word in common: {', '.join(similar)}." if similar else f"Labels: {', '.join(co.STOCK)}."
            raise ToolError(f"No stock label '{stock_label}'. The warehouse uses its own labels, not product codes. {hint}")
        _, on_hand, reserved, incoming, date = co.STOCK[stock_label]
        return {"stock_label": stock_label, "on_hand": on_hand, "reserved": reserved, "incoming": incoming, "incoming_date": date}

    def get_price(self, code: str, tier: str, quantity: int = 1) -> dict:
        product = self._product(code)
        if tier not in co.PRICES[code]:
            raise ToolError(f"Unknown price tier '{tier}'. Tiers: retail, reseller, partner. The handbook says which customers get which tier.")
        if quantity < 1:
            raise ToolError("quantity must be at least 1.")
        percent = quantity_break(quantity)
        return {
            "code": code,
            "tier": tier,
            "quantity": quantity,
            "quantity_break_percent": percent,
            "price": round(co.PRICES[code][tier] * (1 - percent / 100), 2),
            "price_unit": "EUR per m2, without VAT" if product["category"] == "led_panel" else "EUR per piece, without VAT",
        }

    def convert_currency(self, amount: float, from_currency: str, to_currency: str, rate_type: str = "market") -> dict:
        if rate_type not in co.RATES:
            raise ToolError(f"Unknown rate_type '{rate_type}'. Rate types: market, quote.")
        rates = co.RATES[rate_type]
        for currency in (from_currency, to_currency):
            if currency not in rates:
                raise ToolError(f"Unknown currency '{currency}'. Currencies: {', '.join(rates)}.")
        rate = rates[to_currency] / rates[from_currency]
        return {"amount": round(amount * rate, 2), "currency": to_currency, "rate": round(rate, 6), "rate_type": rate_type}

    def size_led_wall(self, panel_code: str, width: float, height: float, fit: str = "inside") -> dict:
        panel = self._product(panel_code)
        if panel["category"] != "led_panel":
            raise ToolError(f"{panel_code} is not an LED panel.")
        if fit not in ("inside", "cover"):
            raise ToolError(f"Unknown fit '{fit}'. Use inside or cover.")
        cab_w, cab_h = panel["cabinet_width_mm"], panel["cabinet_height_mm"]
        if width < cab_w or height < cab_h:
            raise ToolError(f"{width:g} x {height:g} mm is smaller than one cabinet ({cab_w:g} x {cab_h:g} mm). Width and height are in millimetres.")
        whole = math.floor if fit == "inside" else math.ceil
        columns, rows = whole(width / cab_w), whole(height / cab_h)
        cabinets = columns * rows
        return {
            "panel_code": panel_code,
            "fit": fit,
            "columns": columns,
            "rows": rows,
            "cabinets": cabinets,
            "wall_width_mm": columns * cab_w,
            "wall_height_mm": rows * cab_h,
            "area_m2": round(cabinets * cabinet_area(panel), 4),
            "resolution": [columns * panel["cabinet_pixels"][0], rows * panel["cabinet_pixels"][1]],
            "max_power_w": cabinets * panel["max_power_w"],
            "weight_kg": round(cabinets * panel["weight_kg"], 1),
        }

    def list_accessories(self, code: str) -> dict:
        self._product(code)
        return {
            "code": code,
            "accessories": [
                {"code": c, "name": co.PRODUCTS[c]["name"], "required": required, "serves_units": units}
                for c, required, units in co.ACCESSORIES.get(code, [])
            ],
        }

    def find_customers(self, query: str) -> dict:
        wanted = words(query)
        hits = [
            {"customer_id": cid, "name": c["name"], "city": c["city"]}
            for cid, c in co.CUSTOMERS.items()
            if wanted & (words(c["name"]) | words(c["city"]))
        ]
        return {"matches": len(hits), "customers": hits}

    def get_customer(self, customer_id: str) -> dict:
        return {"customer_id": customer_id, **self._customer(customer_id)}

    def search_handbook(self, query: str) -> dict:
        wanted = {w.rstrip("s") for w in words(query) if len(w) > 2}
        scored = []
        for topic, text in co.HANDBOOK.items():
            in_topic = len(wanted & {w.rstrip("s") for w in words(topic)})
            in_text = len(wanted & {w.rstrip("s.") for w in words(text)})
            if in_topic or in_text:
                scored.append((-3 * in_topic - in_text, topic))
        sections = [{"topic": t, "text": co.HANDBOOK[t]} for _, t in sorted(scored)[:3]]
        return {"sections": sections, "all_topics": list(co.HANDBOOK)}

    def get_quotation(self, quotation_id: str) -> dict:
        return self._show(quotation_id)

    # tools that write

    def create_quotation(self, customer_id: str, lines: list[Line], currency: str, discount_percent: float = 0,
                         delivery: str = "standard", valid_days: int = 30) -> dict:
        customer = self._customer(customer_id)
        if customer["credit_hold"]:
            raise ToolError(f"{customer['name']} is on credit hold. No quotation was made. Finance has to release the customer first.")
        new = {"customer_id": customer_id, "status": "draft", "currency": currency, "discount_percent": discount_percent,
               "delivery": delivery, "valid_days": valid_days, "lines": lines}
        self._check(new)
        quotation_id = f"Q-{max(int(q[2:]) for q in self.quotations) + 1}"
        self.quotations[quotation_id] = new
        return self._show(quotation_id)

    def update_quotation(self, quotation_id: str, lines: list[Line] | None = None, discount_percent: float | None = None,
                         delivery: str | None = None, valid_days: int | None = None) -> dict:
        self._show(quotation_id)
        old = self.quotations[quotation_id]
        if old["status"] != "draft":
            raise ToolError(f"{quotation_id} was already sent and cannot be changed. Make a new draft instead.")
        changes = {"lines": lines, "discount_percent": discount_percent, "delivery": delivery, "valid_days": valid_days}
        new = {**old, **{k: v for k, v in changes.items() if v is not None}}
        self._check(new)
        self.quotations[quotation_id] = new
        return self._show(quotation_id)

    # helpers

    def _product(self, code: str) -> dict:
        if code not in co.PRODUCTS:
            raise ToolError(f"No product with code '{code}'. Use search_products to find the code.")
        return co.PRODUCTS[code]

    def _customer(self, customer_id: str) -> dict:
        if customer_id not in co.CUSTOMERS:
            raise ToolError(f"No customer with id '{customer_id}'. Use find_customers to find the id.")
        return co.CUSTOMERS[customer_id]

    def _check(self, quotation: dict) -> None:
        if not quotation["lines"]:
            raise ToolError("A quotation needs at least one line.")
        for line in quotation["lines"]:
            self._product(line["code"])
            if line["quantity"] < 1:
                raise ToolError("quantity must be at least 1.")
        if quotation["currency"] not in co.RATES["quote"]:
            raise ToolError(f"Unknown currency '{quotation['currency']}'. Currencies: {', '.join(co.RATES['quote'])}.")
        if not 0 <= quotation["discount_percent"] <= co.MAX_DISCOUNT:
            raise ToolError(f"discount_percent must be between 0 and {co.MAX_DISCOUNT}. Higher discounts need the approval of the sales manager.")
        if quotation["delivery"] not in co.DELIVERY:
            raise ToolError(f"Unknown delivery '{quotation['delivery']}'. Options: {', '.join(co.DELIVERY)}.")
        if not 1 <= quotation["valid_days"] <= co.MAX_VALID_DAYS:
            raise ToolError(f"valid_days must be between 1 and {co.MAX_VALID_DAYS}.")

    def _show(self, quotation_id: str) -> dict:
        if quotation_id not in self.quotations:
            raise ToolError(f"No quotation with id '{quotation_id}'.")
        quotation = self.quotations[quotation_id]
        return {"quotation_id": quotation_id, **quotation, "total_without_vat": quotation_total(quotation)}


def cabinet_area(panel: dict) -> float:
    return panel["cabinet_width_mm"] * panel["cabinet_height_mm"] / 1e6


def quantity_break(quantity: int) -> int:
    return next((percent for minimum, percent in co.QUANTITY_BREAKS if quantity >= minimum), 0)


def quotation_total(quotation: dict) -> float:
    tier = co.PRICE_TIER[co.CUSTOMERS[quotation["customer_id"]]["level"]]
    total = 0.0
    for line in quotation["lines"]:
        product = co.PRODUCTS[line["code"]]
        price = round(co.PRICES[line["code"]][tier] * (1 - quantity_break(line["quantity"]) / 100), 2)
        size = cabinet_area(product) if product["category"] == "led_panel" else 1
        total += price * size * line["quantity"]
    return round(total * (1 - quotation["discount_percent"] / 100) * co.RATES["quote"][quotation["currency"]], 2)


TOOL_NAMES = [
    "search_products", "get_product_specs", "check_stock", "get_price", "convert_currency", "size_led_wall",
    "list_accessories", "find_customers", "get_customer", "search_handbook", "get_quotation",
    "create_quotation", "update_quotation",
]


def build_server(tools: Tools, descriptions: dict[str, str]) -> MCPServer:
    """An MCP server for one task run. `descriptions` maps every tool name to its text."""
    server = MCPServer("tarnholt-av", log_level="ERROR")
    for name in TOOL_NAMES:
        server.add_tool(getattr(tools, name), name=name, description=descriptions[name], structured_output=False)
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the Tarnholt AV tools over stdio.")
    parser.add_argument("--style", choices=STYLES, default="detailed")
    build_server(Tools(), STYLES[parser.parse_args().style]).run()


if __name__ == "__main__":
    main()
