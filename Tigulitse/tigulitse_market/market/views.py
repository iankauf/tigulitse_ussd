from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.shortcuts import get_object_or_404
from .models import Farmer, USSDSession, Listing, Order, MarketPrice
from . import ussd_logic as L
from .lang import PROMPTS

# --- small helpers ---------------------------------------------------------

def _resp(text: str):
    return HttpResponse(text, content_type="text/plain")

def _last(text: str):
    return text.split("*")[-1].strip() if text else ""

def _paged(items, page, per_page=4):
    start = page * per_page
    return items[start:start+per_page]

def _get_lang_code_from_str(val):
    if not val:
        return "en"
    v = val.lower()
    if v in ("en", "english", "eng"):
        return "en"
    if v in ("ny", "chichewa", "nyanja", "chi", "chichewa "):
        return "ny"
    # default
    return "en"

# Session field helpers (works for different USSDSession field names)
def sess_get_step(sess):
    return getattr(sess, "current_step", None) or getattr(sess, "step", "") or ""

def sess_set_step(sess, value):
    if hasattr(sess, "current_step"):
        sess.current_step = value
    if hasattr(sess, "step"):
        sess.step = value
    # don't save here; caller should save after setting other attrs

def sess_get_temp(sess):
    # return dict (never None)
    val = getattr(sess, "temp_data", None)
    if val is None:
        val = getattr(sess, "data", None)
    return val or {}

def sess_set_temp(sess, value: dict):
    if hasattr(sess, "temp_data"):
        sess.temp_data = value
    elif hasattr(sess, "data"):
        sess.data = value
    else:
        # fallback: create attribute
        setattr(sess, "temp_data", value)

def _main_menu_text(farmer):
    lang = _get_lang_code_from_str(getattr(farmer, "language", "en"))
    return PROMPTS["main_menu"][lang].format(name=farmer.full_name or "")

# --- registration handler -------------------------------------------------

def _handle_registration(sess, user_in):
    """
    Handles registration steps when farmer doesn't exist yet.
    Uses session attributes via sess_get_step / sess_set_temp etc.
    """
    step = sess_get_step(sess)
    temp = sess_get_temp(sess)

    # Step: initial welcome & ask language
    if step in ("", None) and user_in == "":
        sess_set_step(sess, "reg_lang")
        sess_set_temp(sess, {})
        sess.save()
        # show English prompt for first language selection
        return _resp(f"CON {PROMPTS['welcome']['en']}\n{PROMPTS['select_language']['en']}")

    # Step: language chosen
    if step == "reg_lang":
        if user_in not in ("1", "2"):
            return _resp(f"CON {PROMPTS['select_language']['en']}")
        lang = "en" if user_in == "1" else "ny"
        temp["lang"] = lang
        sess_set_temp(sess, temp)
        sess_set_step(sess, "reg_name")
        sess.save()
        return _resp(f"CON {PROMPTS['enter_name'][lang]}")

    # Step: name input
    if step == "reg_name":
        lang = temp.get("lang", "en")
        if not user_in:
            return _resp(f"CON {PROMPTS['enter_name'][lang]}")
        temp["name"] = user_in
        temp["district_page"] = 0
        sess_set_temp(sess, temp)
        sess_set_step(sess, "reg_district")
        sess.save()
        # show first district page
        items = _paged(L.DISTRICTS, 0)
        menu = "\n".join(f"{i+1}. {d}" for i, d in enumerate(items))
        return _resp(f"CON {PROMPTS['select_district'][lang]}\n{menu}\n99. More\n0. Back")

    # Step: district selection with paging
    if step == "reg_district":
        lang = temp.get("lang", "en")
        page = int(temp.get("district_page", 0))
        per_page = 4
        if user_in == "99":
            page += 1
            items = _paged(L.DISTRICTS, page, per_page)
            if not items:
                temp["district_page"] = page
                sess_set_temp(sess, temp)
                sess.save()
                return _resp(f"CON {PROMPTS['select_district'][lang]}\n0. Back")
            temp["district_page"] = page
            sess_set_temp(sess, temp)
            sess.save()
            menu = "\n".join(f"{i+1}. {d}" for i, d in enumerate(items, start=1))
            return _resp(f"CON {PROMPTS['select_district'][lang]}\n{menu}\n99. More\n0. Back")

        if user_in == "0":
            # go back to name
            sess_set_step(sess, "reg_name")
            sess.save()
            return _resp(f"CON {PROMPTS['enter_name'][lang]}")

        try:
            sel = int(user_in)
        except:
            return _resp(f"CON {PROMPTS['select_district'][lang]} Enter a valid number.")

        start = page * per_page
        index = start + sel - 1
        if index < 0 or index >= len(L.DISTRICTS):
            return _resp(f"CON {PROMPTS['select_district'][lang]} Invalid selection.")

        district = L.DISTRICTS[index]
        name = temp.get("name", "")
        # create farmer with language stored as 'en'/'ny'
        farmer = Farmer.objects.create(
            phone_number=sess.phone_number,
            full_name=name,
            district=district,
            language=temp.get("lang", "en")
        )
        # set session to main
        sess_set_step(sess, "main")
        sess_set_temp(sess, {})
        sess.save()
        return _resp(_main_menu_text(farmer))

    # fallback
    return _resp("END Registration error. Please try again.")

# --- main menu handler ----------------------------------------------------

def _handle_main_menu(sess, farmer, user_in, lang):
    # user_in is last segment e.g. "1" or "2"
    if user_in == "1":
        sess_set_step(sess, "sell_category")
        sess_set_temp(sess, {})
        sess.save()
        menu = "\n".join(f"{k}. {v}" for k, v in L.CATEGORIES.items())
        return _resp(f"CON {PROMPTS['sell_category'][lang]}\n{menu}\n99. Next")

    if user_in == "2":
        # start My Listings flow
        return _handle_my_listings(sess, farmer, user_in="", lang=lang, first_time=True)

    if user_in == "3":
        return _handle_orders(sess, farmer, user_in="", lang=lang, first_time=True)

    if user_in == "4":
        sess_set_step(sess, "market_prices")
        sess.save()
        # show simple menu of produce (we will show first-level categories)
        menu = "\n".join(f"{i+1}. {name}" for i, name in enumerate(["Maize", "Soybeans", "Tomato"], start=1))
        return _resp(f"CON {PROMPTS['market_price'][lang].replace('{produce}', '...')}\n{menu}")

    if user_in == "5":
        sess_set_step(sess, "account")
        sess.save()
        return _resp(f"CON {PROMPTS['account_menu'][lang]}")

    # invalid
    return _resp("CON Invalid selection.\n" + _main_menu_text(farmer))

# --- sell produce handler -------------------------------------------------

def _handle_sell(sess, farmer, user_in, lang):
    step = sess_get_step(sess)
    temp = sess_get_temp(sess)

    if step == "sell_category":
        if user_in not in L.CATEGORIES:
            menu = "\n".join(f"{k}. {v}" for k, v in L.CATEGORIES.items())
            return _resp(f"CON Invalid selection.\n{menu}")
        temp["category"] = L.CATEGORIES[user_in]
        sess_set_temp(sess, temp)
        sess_set_step(sess, "sell_item")
        sess.save()
        items = L.PRODUCE_BY_CATEGORY.get(temp["category"], [])
        menu = "\n".join(f"{i+1}. {n}" for i, n in enumerate(items))
        return _resp(f"CON {PROMPTS['sell_item'][lang].format(category=temp['category'])}\n{menu}\n99. Next")

    if step == "sell_item":
        items = L.PRODUCE_BY_CATEGORY.get(temp.get("category",""), [])
        if not user_in.isdigit() or not (1 <= int(user_in) <= len(items)):
            return _resp("CON Invalid selection. Enter the number of the produce.")
        temp["item"] = items[int(user_in)-1]
        sess_set_temp(sess, temp)
        sess_set_step(sess, "sell_qty")
        sess.save()
        return _resp(f"CON {PROMPTS['enter_quantity'][lang]}")

    if step == "sell_qty":
        if not user_in.isdigit() or int(user_in) <= 0:
            return _resp(f"CON {PROMPTS['enter_quantity'][lang]}")
        temp["qty"] = int(user_in)
        sess_set_temp(sess, temp)
        sess_set_step(sess, "sell_unit")
        sess.save()
        menu = "\n".join(f"{k}. {v}" for k, v in L.UNIT_MAP.items())
        return _resp(f"CON {PROMPTS['select_unit'][lang]}\n{menu}")

    if step == "sell_unit":
        if user_in not in L.UNIT_MAP:
            menu = "\n".join(f"{k}. {v}" for k, v in L.UNIT_MAP.items())
            return _resp(f"CON {PROMPTS['select_unit'][lang]}\n{menu}")
        temp["unit"] = L.UNIT_MAP[user_in]
        sess_set_temp(sess, temp)
        sess_set_step(sess, "sell_price")
        sess.save()
        return _resp(f"CON {PROMPTS['enter_price'][lang].format(unit=temp['unit'])}")

    if step == "sell_price":
        if not user_in.isdigit() or int(user_in) <= 0:
            return _resp(f"CON {PROMPTS['enter_price'][lang].format(unit=temp.get('unit',''))}")
        temp["price"] = int(user_in)
        sess_set_temp(sess, temp)
        sess_set_step(sess, "sell_confirm")
        sess.save()
        msg = PROMPTS["confirm_listing"][lang].format(qty=temp["qty"], unit=temp["unit"], item=temp["item"], price=temp["price"])
        return _resp("CON " + msg)

    if step == "sell_confirm":
        if user_in == "1":
            # create listing
            Listing.objects.create(
                farmer=farmer,
                item_category=temp.get("category",""),
                item_name=temp.get("item",""),
                quantity=temp.get("qty",0),
                unit=temp.get("unit",""),
                price=temp.get("price",0),
                status="active"
            )
            # clear session
            sess_set_step(sess, "")
            sess_set_temp(sess, {})
            sess.save()
            return _resp("END " + PROMPTS["listing_live"][lang])
        else:
            # cancel
            sess_set_step(sess, "")
            sess_set_temp(sess, {})
            sess.save()
            return _resp("END " + ("You cancelled the listing." if lang=="en" else "Mwadzimutsira kuonjezera."))

    # fallback
    return _resp("END Sell flow error. Please try again.")

# --- my listings handler --------------------------------------------------

def _handle_my_listings(sess, farmer, user_in, lang, first_time=False):
    active = farmer.listings.filter(status="active").order_by("-created_at")
    if not active.exists():
        return _resp(f"END {PROMPTS['no_listings'][lang]}")

    if first_time or sess_get_step(sess) == "main":
        # initialize listing navigation
        ids = [l.id for l in active]
        sess_set_temp(sess, {"listing_ids": ids})
        sess_set_step(sess, "my_listings_view")
        sess.save()
        lines = [f"{i+1}. {l.quantity} {l.unit} {l.item_name} @ {l.price}/{l.unit}" for i, l in enumerate(active)]
        return _resp("CON " + "\n".join(lines) + "\n0. Back")

    step = sess_get_step(sess)
    temp = sess_get_temp(sess)

    if step == "my_listings_view":
        if user_in == "0":
            sess_set_step(sess, "main")
            sess_set_temp(sess, {})
            sess.save()
            return _resp(_main_menu_text(farmer))
        if not user_in.isdigit():
            return _resp("CON Invalid selection. 0 to go back.")
        idx = int(user_in)-1
        ids = temp.get("listing_ids", [])
        if idx < 0 or idx >= len(ids):
            return _resp("CON Invalid selection. 0 to go back.")
        lid = ids[idx]
        listing = get_object_or_404(Listing, pk=lid, farmer=farmer)
        temp["selected_listing"] = lid
        sess_set_temp(sess, temp)
        sess_set_step(sess, "my_listings_manage")
        sess.save()
        return _resp(f"CON Listing: {listing.quantity} {listing.unit} {listing.item_name} @ {listing.price}/{listing.unit}\n1. Mark as Sold\n2. Remove Listing\n0. Back")

    if step == "my_listings_manage":
        if user_in == "0":
            return _handle_my_listings(sess, farmer, "", lang, first_time=True)
        lid = temp.get("selected_listing")
        listing = get_object_or_404(Listing, pk=lid, farmer=farmer)
        if user_in == "1":
            listing.status = "sold"
            listing.save()
            sess_set_step(sess, "")
            sess_set_temp(sess, {})
            sess.save()
            return _resp("END " + ( "Your listing has been marked as sold." if lang=="en" else "Zogulitsa zanu zasindikizidwa kuti zogulitsidwa." ))
        if user_in == "2":
            listing.status = "removed"
            listing.save()
            sess_set_step(sess, "")
            sess_set_temp(sess, {})
            sess.save()
            return _resp("END " + ( "Your listing has been removed successfully." if lang=="en" else "Zowonjezera zanu zachotsedwa." ))
        return _resp("CON Invalid selection. 0 Back")

    return _resp("END Listings flow error.")

# --- orders handler -------------------------------------------------------

def _handle_orders(sess, farmer, user_in, lang, first_time=False):
    orders = Order.objects.filter(listing__farmer=farmer).order_by("-created_at")
    if not orders.exists():
        return _resp(f"END {PROMPTS['no_orders'][lang]}")

    if first_time or sess_get_step(sess) == "main":
        ids = [o.id for o in orders]
        sess_set_temp(sess, {"order_ids": ids})
        sess_set_step(sess, "orders_view")
        sess.save()
        lines = [f"{i+1}. Order #{o.id}: {o.quantity} x {o.listing.item_name} - Status: {o.status}" for i, o in enumerate(orders)]
        return _resp("CON " + "\n".join(lines) + "\n0. Back")

    step = sess_get_step(sess)
    temp = sess_get_temp(sess)

    if step == "orders_view":
        if user_in == "0":
            sess_set_step(sess, "main")
            sess_set_temp(sess, {})
            sess.save()
            return _resp(_main_menu_text(farmer))
        if not user_in.isdigit():
            return _resp("CON Invalid selection. 0 to back")
        idx = int(user_in)-1
        ids = temp.get("order_ids", [])
        if idx < 0 or idx >= len(ids):
            return _resp("CON Invalid selection. 0 to back")
        oid = ids[idx]
        order = get_object_or_404(Order, pk=oid)
        sess_set_step(sess, "orders_detail")
        sess.save()
        return _resp(f"CON Order #{order.id} Details:\nBuyer: {order.buyer_name or 'Unknown'}\nItem: {order.quantity} x {order.listing.item_name}\nStatus: {order.status}\nCall Buyer: {order.buyer_phone}\n0. Back")

    if step == "orders_detail":
        # only option: go back
        sess_set_step(sess, "orders_view")
        sess.save()
        return _resp("CON Back to orders list.")

    return _resp("END Orders flow error.")

# --- market prices handler ------------------------------------------------

def _handle_market_prices(sess, farmer, user_in, lang):
    if not user_in:
        # show produce list
        menu = "\n".join(f"{i+1}. {n}" for i, n in enumerate(["Maize","Soybeans","Tomato"], start=1))
        return _resp(f"CON {PROMPTS['market_price'][lang].replace('{produce}', '...')}\n{menu}")

    mapping = {"1": "Maize", "2": "Soybeans", "3": "Tomato"}
    if user_in not in mapping:
        return _resp("CON Invalid selection.")
    produce = mapping[user_in]

    # Query MarketPrice: expecting fields produce_name, location, unit, price (as in earlier model)
    price_obj = MarketPrice.objects.filter(produce_name__iexact=produce, location__iexact=farmer.district).order_by("-updated_at").first()
    if not price_obj:
        price_obj = MarketPrice.objects.filter(produce_name__iexact=produce).order_by("-updated_at").first()
        if not price_obj:
            return _resp(f"END No price data available for {produce} at the moment.")
    unit = getattr(price_obj, "unit", "unit")
    loc = getattr(price_obj, "location", farmer.district or "your area")
    price = getattr(price_obj, "price", "N/A")
    return _resp("END " + PROMPTS["market_price"][lang].format(produce=produce, unit=unit, location=loc, price=price))

# --- account handler ------------------------------------------------------

def _handle_account(sess, farmer, user_in, lang):
    # show account or process selection
    if not user_in:
        return _resp(f"CON {PROMPTS['account_menu'][lang]}")

    if user_in == "0":
        sess_set_step(sess, "main")
        sess.save()
        return _resp(_main_menu_text(farmer))

    if user_in == "1":
        # toggle or set language: show explicit options
        sess_set_step(sess, "account_change_lang")
        sess.save()
        return _resp("CON 1. English\n2. Chichewa")

    if sess_get_step(sess) == "account_change_lang":
        if user_in not in ("1","2"):
            return _resp("CON Invalid selection. 1 English 2 Chichewa")
        new_lang = "en" if user_in == "1" else "ny"
        farmer.language = new_lang
        farmer.save()
        sess_set_step(sess, "")
        sess_set_temp(sess, {})
        sess.save()
        return _resp("END " + PROMPTS["language_changed"][new_lang])

    if user_in == "2":
        # start change location flow (simple: show first page)
        sess_set_step(sess, "account_change_loc")
        sess.set_temp = sess_get_temp(sess)  # ensure dict exists
        temp = sess_get_temp(sess)
        temp["district_page"] = 0
        sess_set_temp(sess, temp)
        sess.save()
        items = _paged(L.DISTRICTS, 0)
        menu = "\n".join(f"{i+1}. {d}" for i, d in enumerate(items))
        return _resp(f"CON {PROMPTS['select_district'][lang]}\n{menu}\n99. More\n0. Back")

    if sess_get_step(sess) == "account_change_loc":
        temp = sess_get_temp(sess)
        page = int(temp.get("district_page", 0))
        per_page = 4
        if user_in == "99":
            page += 1
            items = _paged(L.DISTRICTS, page, per_page)
            if not items:
                return _resp(f"CON {PROMPTS['select_district'][lang]}\n0. Back")
            temp["district_page"] = page
            sess_set_temp(sess, temp)
            sess.save()
            menu = "\n".join(f"{i+1}. {d}" for i, d in enumerate(items, start=1))
            return _resp(f"CON {PROMPTS['select_district'][lang]}\n{menu}\n99. More\n0. Back")
        if user_in == "0":
            sess_set_step(sess, "account")
            sess.save()
            return _resp(f"CON {PROMPTS['account_menu'][lang]}")

        try:
            sel = int(user_in)
        except:
            return _resp(f"CON {PROMPTS['select_district'][lang]} Enter a valid number.")
        start = page * per_page
        idx = start + sel - 1
        if idx < 0 or idx >= len(L.DISTRICTS):
            return _resp(f"CON {PROMPTS['select_district'][lang]} Invalid selection.")
        farmer.district = L.DISTRICTS[idx]
        farmer.save()
        sess_set_step(sess, "")
        sess_set_temp(sess, {})
        sess.save()
        return _resp("END " + PROMPTS["location_changed"][lang])

    return _resp(f"CON {PROMPTS['account_menu'][lang]}")

# --- main view ------------------------------------------------------------

@csrf_exempt
def ussd_callback(request):
    p = request.POST if request.method == "POST" else request.GET
    session_id = p.get("sessionId") or p.get("session_id") or ""
    phone = p.get("phoneNumber") or p.get("msisdn") or p.get("phone") or ""
    text = (p.get("text") or "").strip()

    if not phone:
        return _resp("END Missing phone number")

    # create/get session (use minimal defaults to avoid model mismatch)
    sess, created = USSDSession.objects.get_or_create(session_id=session_id or phone, defaults={"phone_number": phone})
    # Ensure session has step/temp fields set
    if created:
        sess_set_step(sess, "")
        sess_set_temp(sess, {})
        sess.phone_number = phone
        sess.save()

    user_in = _last(text)
    farmer = Farmer.objects.filter(phone_number=phone).first()

    # If farmer not registered => registration
    if not farmer:
        return _handle_registration(sess, user_in)

    # ensure farmer.language normalized to 'en'/'ny'
    lang = _get_lang_code_from_str(getattr(farmer, "language", "en"))

    # If fresh session or step empty -> show main menu
    if sess_get_step(sess) in ("", None):
        sess_set_step(sess, "main")
        sess.save()
        return _resp(_main_menu_text(farmer))

    # route by session step prefix
    step = sess_get_step(sess)
    # SELL flows
    if step.startswith("sell_"):
        return _handle_sell(sess, farmer, user_in, lang)

    if step.startswith("my_listings") or step.startswith("my_listings"):
        return _handle_my_listings(sess, farmer, user_in, lang)

    if step.startswith("orders"):
        return _handle_orders(sess, farmer, user_in, lang)

    if step.startswith("market_prices"):
        return _handle_market_prices(sess, farmer, user_in, lang)

    if step.startswith("account"):
        return _handle_account(sess, farmer, user_in, lang)

    # main menu choices
    if step == "main":
        return _handle_main_menu(sess, farmer, user_in, lang)

    # fallback
    return _resp("END Something went wrong. Please try again.")
