import requests
import sqlite3
import time
import random
import subprocess

# ==========================================
# CONFIG
# ==========================================

DB_PATH = r"C:\Users\rahul\AppData\Roaming\Mozilla\Firefox\Profiles\hzw8qkp7.default-release\cookies.sqlite"
FIREFOX_EXE = r"C:\Users\rahul\AppData\Local\Mozilla Firefox\firefox.exe"
PROFILE_PATH = r"C:\Users\rahul\AppData\Roaming\Mozilla\Firefox\Profiles\hzw8qkp7.default-release"
TARGET_URL = "https://www.apple.com/in/shop/buy-iphone/iphone-17/6.3%22-display-256gb-white"

DOMAIN_FILTER = ".apple.com"
API_BASE_URL = "https://www.apple.com/in/shop/fulfillment-messages"

PRODUCTS = [
    ("iPhone 17 256GB White",     "MG6K4HN/A"),
    ("iPhone 17 256GB Black",     "MG6J4HN/A"),
    ("iPhone 17 256GB Mist Blue", "MG6L4HN/A"),
    ("iPhone 17 256GB Sage",      "MG6N4HN/A"),
    ("iPhone 17 256GB Lavender",  "MG6M4HN/A"),
]

# Stores to check by name, in addition to the default store (stores[0])
STORES_TO_CHECK_BY_NAME = [
    "R744" ,  # <-- UPDATED from "Apple BKC" to R744
    "R756"
]

BASE_PARAMS = {
    "fae": "true",
    "little": "false",
    "mts.0": "regular",
    "mts.1": "sticky",
    "fts": "true",
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:145.0) Gecko/20100101 Firefox/145.0",
    "Accept": "*/*",
    "Referer": TARGET_URL,
    "x-skip-redirect": "true",
}

# ==========================================
# TELEGRAM
# ==========================================

BOT_TOKEN = "8428862886:AAF0yZfs2z1b8UHkximmvobIbN5uWo67Xk8"

# group for pickup TODAY/TOMORROW alerts
GROUP_CHAT_ID = "-5015233395"

GROUP_CHAT_IDS = [
    "-5015233395",      # Your original group
    "-1003421607040"    # Your new group
]

# your personal chat (from screenshot)
PERSONAL_CHAT_ID = "7992845749"

TG_URL = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

def send_telegram(msg: str, chat_id: str):
    try:
        r = requests.post(
            TG_URL,
            data={"chat_id": chat_id, "text": msg, "parse_mode": "HTML"},
            timeout=10
        )
        print(f"📨 Telegram to {chat_id}: {r.status_code}")
    except Exception as e:
        print("❌ Telegram Error:", e)

def send_personal(msg: str):
    send_telegram(msg, PERSONAL_CHAT_ID)

def send_group(msg: str):
    print(f"📣 Sending group alert to {len(GROUP_CHAT_IDS)} channels...")
    # Loop through all chat IDs in the list
    for chat_id in GROUP_CHAT_IDS:
        send_telegram(msg, chat_id)

# ==========================================
# IP + WARP CONTROL
# ==========================================

def get_public_ip() -> str:
    try:
        r = requests.get("https://ipinfo.io/ip", timeout=10)
        return r.text.strip()
    except Exception:
        return "UNKNOWN_IP"

def reset_warp_windows():
    """
    Restart Cloudflare WARP Windows service.
    Requires script to run as Administrator.
    """
    print("🔄 Restarting Cloudflare WARP service...")
    try:
        subprocess.run(
            'net stop "Cloudflare WARP"',
            shell=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        time.sleep(3)

        subprocess.run(
            'net start "Cloudflare WARP"',
            shell=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        time.sleep(6)

        new_ip = get_public_ip()
        msg = f"🌐 WARP restarted.\nCurrent IP: <code>{new_ip}</code>"
        print(msg)
        send_personal(msg)
    except Exception as e:
        print("❌ Failed to restart WARP:", e)
        send_personal(f"❌ Failed to restart WARP: {e}")

# ==========================================
# COOKIE REFRESH (your working logic)
# ==========================================

def refresh_cookies_headless():
    print("\n--- Refreshing cookies via headless Firefox ---")

    cmd = [
        FIREFOX_EXE,
        "-headless",
        "-new-instance",
        "-profile",
        PROFILE_PATH,
        TARGET_URL
    ]

    proc = subprocess.Popen(cmd)
    time.sleep(12)      # allow page load + cookies write
    proc.kill()
    time.sleep(3)       # allow SQLite commit

    print("✔ Cookie refresh complete.\n")
    send_personal("✔ Cookies refreshed via headless Firefox.")

# ==========================================
# LOAD COOKIES
# ==========================================

def load_cookies():
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT name, value FROM moz_cookies WHERE host LIKE ?",
            (f"%{DOMAIN_FILTER}",)
        )
        cookies = {name: value for name, value in cursor.fetchall()}
        conn.close()

        if cookies:
            print(f"🍪 Loaded {len(cookies)} cookies")
            return cookies

        print("⚠️ No cookies found.")
        return None

    except sqlite3.OperationalError:
        print("⚠️ Cookie DB locked")
        return None

# ==========================================
# CHECK A PRODUCT
# ==========================================

def check_product(cookies, name, sku):
    """
    Checks product availability.
    Returns: (name, status, alert_info, log_info)
    status: "ALERT", "NO", "ERR", "NO STORES", "HTTP..."
    alert_info: Formatted string for alerts (only if status="ALERT")
    log_info: Formatted string for logging all store statuses
    """
    
    # This will hold all unique store results: {"Store Name": "Quote"}
    all_store_results = {}
    
    # We will check the default location (empty string)
    # + each specific location from your config list
    locations_to_check = [""] + STORES_TO_CHECK_BY_NAME
    
    http_error_code = None

    for location_name in locations_to_check:
        params = BASE_PARAMS.copy()
        params["parts.0"] = sku
        
        if location_name:
            # Add the store parameter for specific store checks
            params["store"] = location_name # <-- CHANGED from "location" to "store"

        try:
            # --- NEW: Create a fresh session for THIS query ---
            s = requests.Session()
            s.cookies.update(cookies)
            # --- END NEW ---

            # DEBUG: Print which location is being queried
            print(f"    -> Querying for {sku} with location param: '{location_name}'")

            r = s.get(API_BASE_URL, params=params, headers=HEADERS, timeout=15) # Use s, not session

            if r.status_code != 200:
                # Store the error, but continue in case other calls work
                http_error_code = r.status_code
                continue # Try next location

            data = r.json()
            stores = data.get("body", {}).get("content", {}).get("pickupMessage", {}).get("stores", [])

            if not stores:
                continue # No stores found for this location

            # Iterate through ALL stores returned by this API call
            for store in stores:
                try:
                    store_name = store.get("storeName", "Unknown Store")
                    # DEBUG: Print stores found in the response
                    print(f"        Found store in response: {store_name}")
                    quote = store["partsAvailability"][sku]["pickupSearchQuote"]
                    
                    # Add to our master dictionary (this handles duplicates)
                    all_store_results[store_name] = quote
                    
                except Exception:
                    # This store might not have this part, or API is weird
                    pass

        except Exception as e:
            # Handle request errors
            return name, "ERR", str(e), None

    # --- All location checks are done, now process the results ---

    if not all_store_results:
        # No stores found across ALL API calls
        if http_error_code:
            # If we got an error (like 541), report that
            return name, f"HTTP {http_error_code}", None, None
        return name, "NO STORES", None, None

    alert_quotes = []  # Stores with "today" or "tomorrow"
    all_quotes_log = []    # All stores and their quotes for logging

    for store_name, quote in all_store_results.items():
        all_quotes_log.append(f"{store_name}: {quote}")

        lower = quote.lower()
        if "today" in lower or "tomorrow" in lower:
            alert_quotes.append(f"<b>{store_name}</b>: {quote}")

    # Now, check results for alerts
    all_quotes_str = " | ".join(all_quotes_log)

    if alert_quotes:
        alert_str = "\n".join(alert_quotes)
        # Return name, "ALERT", the alert string, and all quotes for logging
        return name, "ALERT", alert_str, all_quotes_str

    # No alert, just return info
    return name, "NO", None, all_quotes_str


# ==========================================
# MAIN LOOP
# ==========================================

def main():
    # last_alert = {}  # sku -> last quote <-- REMOVED, no longer needed
    cycle = 0
    script_start = time.time()
    last_heartbeat = time.time()

    send_personal("🚀 Apple pickup watcher started.")

    while True:
        cycle += 1
        print(f"\n======= NEW CYCLE #{cycle} =======")

        cookies = load_cookies()
        if not cookies:
            msg = "⚠️ No cookies, refreshing via headless Firefox..."
            print(msg)
            send_personal(msg)
            refresh_cookies_headless()
            time.sleep(8)
            continue

        # --- REMOVED session creation from here ---
        # session = requests.Session()
        # session.cookies.update(cookies)

        all_541 = True
        personal_lines = [f"📒 Cycle #{cycle} results:\n"]

        for name, sku in PRODUCTS:
            pname, status, alert_info, log_info = check_product(cookies, name, sku) # Pass cookies, not session
            print(f"{pname}: {status} | {log_info or alert_info or 'N/A'}") # Modified print

            if status != "HTTP 541":
                all_541 = False

            # log for personal chat
            line = f"• <b>{name}</b> — <code>{status}</code>"
            if status == "ALERT":
                line += f"\n   {alert_info}" # Use alert_info (already bold)
            elif log_info:
                line += f"\n   {log_info}" # Use log_info
            personal_lines.append(line)

            # ALERT — today or tomorrow
            if status == "ALERT":
                # We use alert_info, which is already formatted with store name
                # if last_alert.get(sku) != alert_info:  # <-- USER WANTS SPAM, SO CHECK REMOVED
                product_url = f"https://www.apple.com/in/shop/product/{sku}"
                alert_msg = (
                    f"🚨 <b>{name}</b>\n"
                    f"📦 {alert_info}\n"  # This now contains the store name(s)
                    f"🔗 <a href=\"{product_url}\">View Product</a>"
                )
                # send to group and personal
                send_group(alert_msg)
                send_personal("📣 Sent ALERT to group:\n" + alert_msg)
                    # last_alert[sku] = alert_info  # <-- REMOVED, no longer needed
            # else: # <-- REMOVED
            #     last_alert[sku] = None # <-- REMOVED

        # send cycle summary to personal chat
        send_personal("\n".join(personal_lines))

        # FULL 541 flood -> reset WARP + refresh cookies
        if all_541:
            warn = "⚠️ 541 flood detected for all products — resetting WARP and refreshing cookies..."
            print(warn)
            send_personal(warn)

            reset_warp_windows()
            refresh_cookies_headless()
            time.sleep(10)
            continue

        # Daily heartbeat (every 24h)
        now = time.time()
        if now - last_heartbeat > 24 * 3600:
            uptime_hours = (now - script_start) / 3600.0
            ip = get_public_ip()
            hb = (
                "🟢 Daily heartbeat\n"
                f"• Cycles run: {cycle}\n"
                f"• Uptime: {uptime_hours:.1f} hours\n"
                f"• Current IP: <code>{ip}</code>"
            )
            send_personal(hb)
            last_heartbeat = now

        # safe random delay
        delay = random.randint(30, 120)
        print(f"⏳ Sleeping {delay} seconds...\n")
        time.sleep(delay)


if __name__ == "__main__":
    main()