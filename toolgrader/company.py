"""Tarnholt AV, a fictional reseller of displays and LED walls.

Every product, price, stock figure, customer and policy here is invented. The
entries marked "examples only" are used in the example calls of descriptions.py
and in no task, so the examples cannot give away part of an answer.
"""

# LED panels are sold by the cabinet but priced per square metre.
PRODUCTS = {
    "VL-P125I": {"name": "Vela 1.25 Indoor", "category": "led_panel", "cabinet_width_mm": 600, "cabinet_height_mm": 337.5, "cabinet_pixels": [480, 270], "max_power_w": 135, "weight_kg": 5.6, "use": "indoor"},
    "VL-P18I": {"name": "Vela 1.8 Indoor", "category": "led_panel", "cabinet_width_mm": 600, "cabinet_height_mm": 337.5, "cabinet_pixels": [320, 180], "max_power_w": 120, "weight_kg": 5.4, "use": "indoor"},
    "VL-P25I": {"name": "Vela 2.5 Indoor", "category": "led_panel", "cabinet_width_mm": 500, "cabinet_height_mm": 500, "cabinet_pixels": [200, 200], "max_power_w": 150, "weight_kg": 7.2, "use": "indoor"},
    "VL-P25O": {"name": "Vela 2.5 Outdoor", "category": "led_panel", "cabinet_width_mm": 500, "cabinet_height_mm": 1000, "cabinet_pixels": [200, 400], "max_power_w": 390, "weight_kg": 13.8, "use": "outdoor"},
    "VL-P39O": {"name": "Vela 3.9 Outdoor", "category": "led_panel", "cabinet_width_mm": 500, "cabinet_height_mm": 1000, "cabinet_pixels": [128, 256], "max_power_w": 340, "weight_kg": 13.1, "use": "outdoor"},
    "LM-5500": {"name": "Lumo 55 Display", "category": "display", "diagonal_inch": 55, "brightness_nits": 500, "touch": False, "max_power_w": 145, "weight_kg": 17.4, "vesa_mm": 400},
    "LM-5500T": {"name": "Lumo 55 Touch Display", "category": "display", "diagonal_inch": 55, "brightness_nits": 400, "touch": True, "max_power_w": 170, "weight_kg": 26.3, "vesa_mm": 400},
    "LM-5550": {"name": "Lumo 55 High Bright Display", "category": "display", "diagonal_inch": 55, "brightness_nits": 2500, "touch": False, "max_power_w": 310, "weight_kg": 24.9, "vesa_mm": 400},
    "LM-6500": {"name": "Lumo 65 Display", "category": "display", "diagonal_inch": 65, "brightness_nits": 500, "touch": False, "max_power_w": 190, "weight_kg": 25.1, "vesa_mm": 400},
    "LM-6500T": {"name": "Lumo 65 Touch Display", "category": "display", "diagonal_inch": 65, "brightness_nits": 400, "touch": True, "max_power_w": 225, "weight_kg": 38.7, "vesa_mm": 600},
    "LM-8600T": {"name": "Lumo 86 Touch Display", "category": "display", "diagonal_inch": 86, "brightness_nits": 400, "touch": True, "max_power_w": 380, "weight_kg": 66.5, "vesa_mm": 800},
    "OR-7K": {"name": "Orla 7K Projector", "category": "projector", "lumens": 7000, "lens": "included, throw ratio 1.2-2.0", "max_power_w": 420, "weight_kg": 16.8},
    "OR-7KL": {"name": "Orla 7K Projector, body only", "category": "projector", "lumens": 7000, "lens": "not included", "max_power_w": 420, "weight_kg": 15.2},
    "OR-12KL": {"name": "Orla 12K Projector, body only", "category": "projector", "lumens": 12000, "lens": "not included", "max_power_w": 890, "weight_kg": 27.5},
    "NX-4": {"name": "Nexa 4 LED Controller", "category": "controller", "max_pixels": 2600000, "outputs": 4, "max_power_w": 35, "weight_kg": 3.1},
    "NX-4R": {"name": "Nexa 4 LED Controller with backup input", "category": "controller", "max_pixels": 2600000, "outputs": 4, "max_power_w": 48, "weight_kg": 3.9},
    "NX-8": {"name": "Nexa 8 LED Controller", "category": "controller", "max_pixels": 5200000, "outputs": 8, "max_power_w": 60, "weight_kg": 4.4},
    "MW-400": {"name": "Wall Mount VESA 400", "category": "mount", "vesa_mm": 400, "max_load_kg": 25, "weight_kg": 2.7},
    "MW-400H": {"name": "Wall Mount VESA 400 heavy duty", "category": "mount", "vesa_mm": 400, "max_load_kg": 45, "weight_kg": 4.2},
    "MW-600H": {"name": "Wall Mount VESA 600 heavy duty", "category": "mount", "vesa_mm": 600, "max_load_kg": 60, "weight_kg": 5.8},
    "MW-800H": {"name": "Wall Mount VESA 800 heavy duty", "category": "mount", "vesa_mm": 800, "max_load_kg": 90, "weight_kg": 8.3},
    "LN-08": {"name": "Orla Short Throw Lens 0.8", "category": "accessory", "weight_kg": 1.9},
    "LN-15": {"name": "Orla Standard Lens 1.5", "category": "accessory", "weight_kg": 1.6},
    "CB-DL1": {"name": "LED Data Link Cable 1 m", "category": "accessory", "weight_kg": 0.1},
    "CB-PL1": {"name": "LED Power Link Cable 1 m", "category": "accessory", "weight_kg": 0.3},
    "FC-6": {"name": "Flight Case for 6 LED cabinets", "category": "accessory", "weight_kg": 31.0},
    "PN-2": {"name": "Touch Pen, pack of 2", "category": "accessory", "weight_kg": 0.1},
    "CL-1": {"name": "Screen Cleaning Kit", "category": "accessory", "weight_kg": 0.4},  # examples only
}

# EUR without VAT. LED panels: per square metre. Everything else: per piece.
PRICES = {
    "VL-P125I": {"retail": 3480, "reseller": 2990, "partner": 2720},
    "VL-P18I": {"retail": 2350, "reseller": 2020, "partner": 1840},
    "VL-P25I": {"retail": 1420, "reseller": 1210, "partner": 1096},
    "VL-P25O": {"retail": 1980, "reseller": 1690, "partner": 1540},
    "VL-P39O": {"retail": 1360, "reseller": 1170, "partner": 1064},
    "LM-5500": {"retail": 749, "reseller": 642, "partner": 588},
    "LM-5500T": {"retail": 1290, "reseller": 1105, "partner": 1015},
    "LM-5550": {"retail": 1890, "reseller": 1620, "partner": 1485},
    "LM-6500": {"retail": 1045, "reseller": 895, "partner": 822},
    "LM-6500T": {"retail": 1790, "reseller": 1535, "partner": 1408},
    "LM-8600T": {"retail": 3150, "reseller": 2705, "partner": 2480},
    "OR-7K": {"retail": 4290, "reseller": 3680, "partner": 3375},
    "OR-7KL": {"retail": 3790, "reseller": 3250, "partner": 2980},
    "OR-12KL": {"retail": 9450, "reseller": 8120, "partner": 7440},
    "NX-4": {"retail": 890, "reseller": 765, "partner": 702},
    "NX-4R": {"retail": 1190, "reseller": 1020, "partner": 936},
    "NX-8": {"retail": 1690, "reseller": 1450, "partner": 1330},
    "MW-400": {"retail": 59, "reseller": 48, "partner": 43},
    "MW-400H": {"retail": 98, "reseller": 81, "partner": 74},
    "MW-600H": {"retail": 135, "reseller": 112, "partner": 102},
    "MW-800H": {"retail": 189, "reseller": 158, "partner": 144},
    "LN-08": {"retail": 1150, "reseller": 985, "partner": 905},
    "LN-15": {"retail": 690, "reseller": 590, "partner": 542},
    "CB-DL1": {"retail": 9.5, "reseller": 7.8, "partner": 7.1},
    "CB-PL1": {"retail": 14, "reseller": 11.5, "partner": 10.4},
    "FC-6": {"retail": 420, "reseller": 358, "partner": 328},
    "PN-2": {"retail": 39, "reseller": 32, "partner": 29},
    "CL-1": {"retail": 24, "reseller": 20, "partner": 18},
}

# (minimum quantity, percent off), best match first
QUANTITY_BREAKS = [(25, 6), (10, 3)]

# The warehouse uses its own labels, not the product codes.
# label: (product code, on hand, reserved, incoming, incoming date)
STOCK = {
    "VELA125 IND CAB": ("VL-P125I", 48, 30, 0, None),
    "VELA18 IND CAB": ("VL-P18I", 120, 36, 60, "2027-02-10"),
    "VELA25 IND CAB": ("VL-P25I", 96, 40, 100, "2027-01-20"),
    "VELA25 OUT CAB": ("VL-P25O", 34, 4, 0, None),
    "VELA39 OUT CAB": ("VL-P39O", 60, 52, 40, "2027-01-28"),
    "LUMO55 STD BLK": ("LM-5500", 41, 6, 0, None),
    "LUMO55 TCH BLK": ("LM-5500T", 14, 9, 20, "2027-01-15"),
    "LUMO55 HB BLK": ("LM-5550", 7, 7, 12, "2027-02-03"),
    "LUMO65 STD BLK": ("LM-6500", 23, 11, 0, None),
    "LUMO65 TCH BLK": ("LM-6500T", 18, 5, 0, None),
    "LUMO86 TCH BLK": ("LM-8600T", 6, 4, 8, "2027-01-22"),
    "ORLA7 KIT": ("OR-7K", 9, 2, 0, None),
    "ORLA7 BODY": ("OR-7KL", 5, 4, 6, "2027-02-17"),
    "ORLA12 BODY": ("OR-12KL", 3, 1, 0, None),
    "NEXA4 CTRL": ("NX-4", 16, 3, 0, None),
    "NEXA4 CTRL RDN": ("NX-4R", 8, 6, 10, "2027-01-12"),
    "NEXA8 CTRL": ("NX-8", 11, 2, 0, None),
    "WMNT 400 L": ("MW-400", 75, 12, 0, None),
    "WMNT 400 XL": ("MW-400H", 32, 20, 50, "2027-01-08"),
    "WMNT 600 XL": ("MW-600H", 19, 3, 0, None),
    "WMNT 800 XL": ("MW-800H", 9, 1, 0, None),
    "ORLA LENS S": ("LN-08", 6, 1, 0, None),
    "ORLA LENS M": ("LN-15", 12, 5, 0, None),
    "LINK DATA 100": ("CB-DL1", 640, 150, 0, None),
    "LINK PWR 100": ("CB-PL1", 580, 210, 0, None),
    "CASE CAB 6": ("FC-6", 14, 10, 20, "2027-02-01"),
    "PEN TCH 2PK": ("PN-2", 88, 8, 0, None),
    "CLEAN KIT STD": ("CL-1", 57, 12, 0, None),
}

# product: [(accessory, required, one accessory serves this many units)]
ACCESSORIES = {
    "VL-P125I": [("CB-DL1", True, 1), ("CB-PL1", True, 2), ("FC-6", False, 6)],
    "VL-P18I": [("CB-DL1", True, 1), ("CB-PL1", True, 2), ("FC-6", False, 6)],
    "VL-P25I": [("CB-DL1", True, 1), ("CB-PL1", True, 4), ("FC-6", False, 6)],
    "VL-P25O": [("CB-DL1", True, 1), ("CB-PL1", True, 2), ("FC-6", False, 6)],
    "VL-P39O": [("CB-DL1", True, 1), ("CB-PL1", True, 3), ("FC-6", False, 6)],
    "LM-5500": [("MW-400", False, 1), ("MW-400H", False, 1)],
    "LM-5500T": [("MW-400H", False, 1), ("PN-2", False, 1)],
    "LM-5550": [("MW-400", False, 1), ("MW-400H", False, 1)],
    "LM-6500": [("MW-400H", False, 1)],
    "LM-6500T": [("MW-600H", False, 1), ("PN-2", False, 1)],
    "LM-8600T": [("MW-800H", False, 1), ("PN-2", False, 1)],
    "OR-7KL": [("LN-08", False, 1), ("LN-15", False, 1)],
    "OR-12KL": [("LN-08", False, 1), ("LN-15", False, 1)],
}

CUSTOMERS = {
    "C-101": {"name": "Brightwater Events BV", "city": "Rotterdam", "country": "NL", "level": "silver", "currency": "EUR", "credit_hold": False},
    "C-102": {"name": "Brightwater Event Rentals Ltd", "city": "Leeds", "country": "GB", "level": "gold", "currency": "GBP", "credit_hold": False},
    "C-103": {"name": "Brightwater Hotels", "city": "Bristol", "country": "GB", "level": "standard", "currency": "GBP", "credit_hold": False},
    "C-104": {"name": "Kestrel Stage and Sound", "city": "Dublin", "country": "IE", "level": "gold", "currency": "EUR", "credit_hold": False},
    "C-105": {"name": "Osprey Retail Group", "city": "Warsaw", "country": "PL", "level": "silver", "currency": "PLN", "credit_hold": False},
    "C-106": {"name": "Osprey Retail Interiors", "city": "Krakow", "country": "PL", "level": "standard", "currency": "PLN", "credit_hold": True},
    "C-107": {"name": "Mirefield College", "city": "Utrecht", "country": "NL", "level": "standard", "currency": "EUR", "credit_hold": False},
    "C-108": {"name": "Mirefield Congress Centre", "city": "Maastricht", "country": "NL", "level": "silver", "currency": "EUR", "credit_hold": False},
    "C-109": {"name": "Halvard Arena", "city": "Gothenburg", "country": "SE", "level": "gold", "currency": "SEK", "credit_hold": False},
    "C-110": {"name": "Halvard Media", "city": "Malmo", "country": "SE", "level": "silver", "currency": "SEK", "credit_hold": True},
    "C-111": {"name": "Pinecrest Fitness", "city": "Boston", "country": "US", "level": "standard", "currency": "USD", "credit_hold": False},
    "C-112": {"name": "Pinecrest Studios", "city": "Chicago", "country": "US", "level": "gold", "currency": "USD", "credit_hold": False},
    # examples only
    "C-113": {"name": "Larkspur Theatre", "city": "Ghent", "country": "BE", "level": "standard", "currency": "EUR", "credit_hold": False},
    "C-114": {"name": "Larkspur Dance School", "city": "Bruges", "country": "BE", "level": "silver", "currency": "EUR", "credit_hold": False},
}

PRICE_TIER = {"standard": "retail", "silver": "reseller", "gold": "partner"}

# One EUR in each currency. "quote" rates are fixed for the month, "market" rates move daily.
RATES = {
    "market": {"EUR": 1.0, "USD": 1.1642, "GBP": 0.8731, "PLN": 4.2415, "SEK": 10.9620},
    "quote": {"EUR": 1.0, "USD": 1.19, "GBP": 0.89, "PLN": 4.35, "SEK": 11.25},
}

MAX_DISCOUNT = 10
MAX_VALID_DAYS = 60
DELIVERY = ["pickup", "standard", "installed"]

# Quotations that exist before a task starts.
QUOTATIONS = {
    # examples only
    "Q-2040": {"customer_id": "C-114", "status": "draft", "currency": "EUR", "discount_percent": 0, "delivery": "standard", "valid_days": 30,
               "lines": [{"code": "CL-1", "quantity": 2}, {"code": "OR-7K", "quantity": 1}]},
    "Q-2041": {"customer_id": "C-101", "status": "draft", "currency": "EUR", "discount_percent": 0, "delivery": "standard", "valid_days": 30,
               "lines": [{"code": "LM-5500", "quantity": 6}, {"code": "MW-400", "quantity": 6}]},
    "Q-2042": {"customer_id": "C-104", "status": "draft", "currency": "EUR", "discount_percent": 5, "delivery": "pickup", "valid_days": 30,
               "lines": [{"code": "VL-P25I", "quantity": 24}, {"code": "NX-4", "quantity": 1}, {"code": "CB-DL1", "quantity": 24}, {"code": "CB-PL1", "quantity": 6}]},
    "Q-2043": {"customer_id": "C-108", "status": "sent", "currency": "EUR", "discount_percent": 0, "delivery": "installed", "valid_days": 30,
               "lines": [{"code": "OR-7K", "quantity": 2}]},
    "Q-2044": {"customer_id": "C-112", "status": "draft", "currency": "USD", "discount_percent": 3, "delivery": "standard", "valid_days": 45,
               "lines": [{"code": "LM-6500T", "quantity": 4}, {"code": "MW-600H", "quantity": 4}, {"code": "PN-2", "quantity": 4}]},
    "Q-2045": {"customer_id": "C-107", "status": "draft", "currency": "EUR", "discount_percent": 0, "delivery": "installed", "valid_days": 30,
               "lines": [{"code": "LM-8600T", "quantity": 3}, {"code": "MW-800H", "quantity": 3}]},
}

HANDBOOK = {
    "price tiers": "The price list has three tiers: retail, reseller and partner. Customers with level standard pay retail, level silver pay reseller and level gold pay partner prices.",
    "prices and units": "All list prices are in EUR without VAT. LED panels are priced per square metre of cabinet area, although they are counted, stocked and quoted in cabinets. All other products are priced per piece.",
    "quantity breaks": "From 10 pieces of one product the price drops 3 percent, from 25 pieces 6 percent. For LED panels the number of cabinets counts. The price tool only applies the break when it is given the quantity.",
    "stock": "The warehouse uses its own labels (for example 'CLEAN KIT STD'), not our product codes. What we can promise a customer is the number on hand minus the number reserved. Incoming goods do not count until they have arrived.",
    "exchange rates": "Prices given to customers use the quote rate, which is fixed for the month. The market rate is for internal reports only.",
    "led wall sizes": "The sizing tool works in millimetres. With fit 'inside' it returns the largest wall that fits in the given space; with fit 'cover' it returns the smallest wall that fills it completely. Unless told otherwise it uses 'inside'.",
    "led controllers": "A controller must be able to drive every pixel of the wall. Compare the resolution of the wall (width times height in pixels) with max_pixels in the controller specs and take the smallest one that is enough. Use a model with backup input only if the customer asks for it.",
    "accessories": "In the accessory list, serves_units is the number of units that one accessory serves. A value of 4 means one accessory for every four units, rounded up.",
    "mounts": "A mount must have the same VESA size as the display and a maximum load of at least the weight of the display.",
    "quotations": "Quotations are made as drafts, in the currency of the customer. LED panels are entered in cabinets. The system fills in the prices for the level of the customer. A draft can be changed; a quotation that was sent cannot, so make a new draft instead. When the lines of a draft are updated, the new list replaces the old one, so it must include the lines that stay. Delivery is pickup, standard or installed. A quotation is valid for 30 days unless agreed otherwise, and for 60 days at most.",
    "discounts": "Discounts are entered as a percentage, so 5 means five percent. Sales can give up to 10 percent. Anything above that needs the approval of the sales manager and cannot be entered by the assistant.",
    "credit hold": "Customers on credit hold cannot get a new quotation until finance has released them.",
}
