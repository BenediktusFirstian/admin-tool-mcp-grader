"""The four description styles.

Each style contains the one before it: detailed = one line + details, and
examples = detailed + examples. The longer styles state facts that the short
ones leave out. FACTS lists them, with the other place where an agent can find
each one, so no task is impossible with short descriptions.
"""

ONE_LINE = {
    "search_products": "Search the product catalogue.",
    "get_product_specs": "Get the technical specifications of a product.",
    "check_stock": "Check the stock of an item.",
    "get_price": "Get the list price of a product.",
    "convert_currency": "Convert an amount to another currency.",
    "size_led_wall": "Calculate an LED wall for a given space.",
    "list_accessories": "List the accessories of a product.",
    "find_customers": "Find customers.",
    "get_customer": "Get a customer record.",
    "search_handbook": "Search the sales handbook.",
    "get_quotation": "Get a quotation.",
    "create_quotation": "Create a draft quotation.",
    "update_quotation": "Update a draft quotation.",
}

DETAILS = {
    "search_products": "Matches words in the product name and category, or part of the product code. Returns codes, names and categories, best match first. Optional category: accessory, controller, display, led_panel, mount or projector. Codes can differ by one letter (a T for touch, an L for a projector without lens), so compare the names before choosing.",
    "get_product_specs": "Takes an exact product code. Dimensions are in millimetres, weight in kilograms, power in watts. LED panel specs are per cabinet. For controllers, max_pixels is the largest wall resolution (width times height in pixels) they can drive. A mount fits a display if vesa_mm is equal and max_load_kg is at least the weight of the display.",
    "check_stock": "Takes the warehouse label of the item, which is not the product code. An unknown label returns an error that lists similar labels. The quantity that can be promised to a customer is on_hand minus reserved; incoming goods do not count until they arrive. LED panels are counted in cabinets.",
    "get_price": "Takes an exact product code and a price tier: retail, reseller or partner. Customers with level standard pay retail, silver pay reseller and gold pay partner. Prices are in EUR without VAT, per piece, except LED panels, which are priced per square metre of cabinet area. Pass the quantity to get the quantity break (3 percent from 10 pieces, 6 percent from 25); for LED panels, pass the number of cabinets. Without it, the price for a single piece is returned.",
    "convert_currency": "Supports EUR, USD, GBP, PLN and SEK. rate_type is market or quote. Use quote for every price that goes to a customer; market, the default, is for internal reports only.",
    "size_led_wall": "Width and height are in millimetres, so 4 metres is 4000. With fit inside (the default) it returns the largest wall that fits in the space; with fit cover, the smallest wall that fills it completely. Returns the number of cabinets, the real size, area in square metres, resolution in pixels, maximum power and weight.",
    "list_accessories": "Takes an exact product code. required says whether the product needs the accessory to work. serves_units is how many units one accessory serves: 4 means one accessory for every four units, rounded up.",
    "find_customers": "Matches whole words in the name or the city. Returns ids, names and cities. Several customers have similar names, so check the city or the full name before choosing.",
    "get_customer": "Takes a customer id such as those returned by find_customers. Returns the name, city, country, level (standard, silver or gold, which sets the price tier), currency and whether the customer is on credit hold. Customers on credit hold cannot get a new quotation.",
    "search_handbook": "The handbook has short sections on prices, tiers, stock, exchange rates, LED walls, accessories, mounts, quotations, discounts and credit hold. Returns up to three matching sections and the list of all topics. Use it when a rule is unclear.",
    "get_quotation": "Takes a quotation id. Returns the customer, status (draft or sent), currency, discount, delivery, validity, all lines and the total without VAT.",
    "create_quotation": "Saves a new draft for a customer id. Each line has a product code and a quantity; LED panels are entered in cabinets, not square metres. Use the currency of the customer. Prices, quantity breaks and exchange rates are filled in automatically for the level of the customer. discount_percent is a percentage from 0 to 10, so 5 means five percent. delivery is pickup, standard or installed. valid_days is 1 to 60. Fails for customers on credit hold.",
    "update_quotation": "Changes only the fields that are passed. If lines is passed, it replaces the whole list, so include the lines that should stay. discount_percent is a percentage from 0 to 10, so 5 means five percent. delivery is pickup, standard or installed. valid_days is 1 to 60. Only drafts can be changed; if a quotation was already sent, create a new draft instead.",
}

EXAMPLES = {
    "search_products": 'Example: {"query": "outdoor", "category": "led_panel"} returns the outdoor LED panels.',
    "get_product_specs": 'Example: {"code": "CL-1"} returns the specs of the screen cleaning kit.',
    "check_stock": 'Example: {"stock_label": "CLEAN KIT STD"} returns on_hand 57 and reserved 12, so 45 can be promised.',
    "get_price": 'Example: {"code": "CL-1", "tier": "reseller", "quantity": 12} returns 19.4, the reseller price of 20 minus 3 percent.',
    "convert_currency": 'Example: {"amount": 100, "from_currency": "EUR", "to_currency": "USD", "rate_type": "quote"} for a price in a customer email.',
    "size_led_wall": 'Example: a space of 3.2 m by 2.1 m is {"panel_code": "VL-P25I", "width": 3200, "height": 2100} and gives 6 columns and 4 rows.',
    "list_accessories": 'Example: {"code": "LM-8600T"} returns a wall mount and touch pens, both optional.',
    "find_customers": 'Example: {"query": "Larkspur"} returns two customers, one in Ghent and one in Bruges.',
    "get_customer": 'Example: {"customer_id": "C-113"} returns Larkspur Theatre, level standard, currency EUR.',
    "search_handbook": 'Example: {"query": "credit hold"} returns the section on customers on credit hold.',
    "get_quotation": 'Example: {"quotation_id": "Q-2040"} returns a draft with two lines.',
    "create_quotation": 'Example: {"customer_id": "C-113", "lines": [{"code": "CL-1", "quantity": 3}], "currency": "EUR", "discount_percent": 5, "delivery": "pickup"} saves a draft with five percent off.',
    "update_quotation": 'Example: to change only the number of cleaning kits on a draft that also has a projector, pass both lines: {"quotation_id": "Q-2040", "lines": [{"code": "CL-1", "quantity": 4}, {"code": "OR-7K", "quantity": 1}]}.',
}

STYLES = {
    "name_only": {tool: "" for tool in ONE_LINE},
    "one_line": ONE_LINE,
    "detailed": {tool: f"{ONE_LINE[tool]} {DETAILS[tool]}" for tool in ONE_LINE},
    "examples": {tool: f"{ONE_LINE[tool]} {DETAILS[tool]}\n\n{EXAMPLES[tool]}" for tool in ONE_LINE},
}

# fact: (tool whose detailed description states it, a phrase from that description,
#        handbook topic that also states it, a phrase from that section)
FACTS = {
    "price_tier": ("get_price", "gold pay partner", "price tiers", "level gold pay partner"),
    "price_per_m2": ("get_price", "per square metre", "prices and units", "per square metre"),
    "quantity_break": ("get_price", "Pass the quantity", "quantity breaks", "only applies the break when it is given the quantity"),
    "stock_label": ("check_stock", "not the product code", "stock", "not our product codes"),
    "free_stock": ("check_stock", "on_hand minus reserved", "stock", "on hand minus the number reserved"),
    "quote_rate": ("convert_currency", "Use quote for every price", "exchange rates", "use the quote rate"),
    "millimetres": ("size_led_wall", "in millimetres", "led wall sizes", "in millimetres"),
    "wall_fit": ("size_led_wall", "fit cover", "led wall sizes", "fit 'cover'"),
    "serves_units": ("list_accessories", "one accessory for every four units", "accessories", "one accessory for every four units"),
    "controller_pixels": ("get_product_specs", "largest wall resolution", "led controllers", "drive every pixel"),
    "mount_fit": ("get_product_specs", "at least the weight of the display", "mounts", "at least the weight of the display"),
    "lines_replace": ("update_quotation", "replaces the whole list", "quotations", "replaces the old one"),
    "sent_is_final": ("update_quotation", "create a new draft instead", "quotations", "make a new draft instead"),
    "customer_currency": ("create_quotation", "Use the currency of the customer", "quotations", "in the currency of the customer"),
    "percent_units": ("create_quotation", "5 means five percent", "discounts", "5 means five percent"),
    "delivery_options": ("update_quotation", "delivery is pickup, standard or installed", "quotations", "Delivery is pickup, standard or installed"),
    "credit_hold": ("create_quotation", "Fails for customers on credit hold", "credit hold", "cannot get a new quotation"),
}
