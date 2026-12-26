"""Default constants, categories, and safety limits for Money Tracker."""

APP_NAME = "Money Tracker"
CURRENCY_SYMBOL = "₹"
DATE_FORMAT_DISPLAY = "%d/%m/%Y"

CATEGORIES = [
    "Food",
    "Groceries",
    "Transport",
    "Rent",
    "Bills",
    "Shopping",
    "Entertainment",
    "Health",
    "Education",
    "Subscriptions",
    "Income",
    "Transfers",
    "Other",
]

# Upload safety limits
MAX_STATEMENT_SIZE_MB = 10
MAX_STATEMENT_SIZE_BYTES = MAX_STATEMENT_SIZE_MB * 1024 * 1024
ALLOWED_STATEMENT_EXTENSIONS = {".csv", ".xlsx", ".xls"}

MAX_RECEIPT_SIZE_MB = 10
MAX_RECEIPT_SIZE_BYTES = MAX_RECEIPT_SIZE_MB * 1024 * 1024
ALLOWED_RECEIPT_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

# Alert defaults (used in Step 4)
CATEGORY_SPIKE_THRESHOLD_PCT = 25.0
SMALL_PURCHASE_MAX_PAISE = 300 * 100  # ₹300
SMALL_PURCHASE_MIN_COUNT = 5
DUPLICATE_WINDOW_DAYS = 3

BILLING_CYCLES = ["weekly", "monthly", "quarterly", "yearly"]

SUBSCRIPTION_TYPES = [
    "Video Streaming",
    "Music",
    "Cloud & Software",
    "Fitness",
    "News & Reading",
    "Telecom",
    "Other",
]

# Default keyword rules: (keyword, category, direction_filter, priority)
# Higher priority runs first.
DEFAULT_CATEGORY_RULES: list[tuple[str, str, str, int]] = [
    # Transfers (check early so self-transfers are never counted as income/spending)
    ("SELF TRANSFER", "Transfers", "any", 100),
    ("OWN ACCOUNT", "Transfers", "any", 100),
    ("TRANSFER TO SELF", "Transfers", "any", 100),
    ("TRANSFER FROM", "Transfers", "any", 95),
    ("CC BILL PAY", "Transfers", "debit", 95),
    ("CREDIT CARD PAYMENT", "Transfers", "debit", 95),
    # Income
    ("SALARY", "Income", "credit", 90),
    ("FREELANCE", "Income", "credit", 90),
    ("CLIENT CONSULTING", "Income", "credit", 90),
    ("STIPEND", "Income", "credit", 90),
    ("DIVIDEND", "Income", "credit", 85),
    ("INTEREST CR", "Income", "credit", 85),
    ("REFUND", "Income", "credit", 80),
    # Subscriptions (before general bills/entertainment)
    ("NETFLIX", "Subscriptions", "debit", 85),
    ("SPOTIFY", "Subscriptions", "debit", 85),
    ("HOTSTAR", "Subscriptions", "debit", 85),
    ("PRIME VIDEO", "Subscriptions", "debit", 85),
    ("YOUTUBE PREMIUM", "Subscriptions", "debit", 85),
    ("APPLE.COM/BILL", "Subscriptions", "debit", 85),
    ("GOOGLE ONE", "Subscriptions", "debit", 85),
    ("ICLOUD", "Subscriptions", "debit", 85),
    # Rent
    ("RENT", "Rent", "debit", 80),
    ("LANDLORD", "Rent", "debit", 80),
    ("NOBROKER", "Rent", "debit", 75),
    # Groceries
    ("BLINKIT", "Groceries", "debit", 75),
    ("BIGBASKET", "Groceries", "debit", 75),
    ("ZEPTO", "Groceries", "debit", 75),
    ("INSTAMART", "Groceries", "debit", 75),
    ("DMART", "Groceries", "debit", 75),
    ("RELIANCE FRESH", "Groceries", "debit", 75),
    ("MORESTORE", "Groceries", "debit", 70),
    ("GROCER", "Groceries", "debit", 65),
    # Food
    ("SWIGGY", "Food", "debit", 70),
    ("ZOMATO", "Food", "debit", 70),
    ("CHAI POINT", "Food", "debit", 70),
    ("STARBUCKS", "Food", "debit", 70),
    ("DOMINOS", "Food", "debit", 70),
    ("MCDONALD", "Food", "debit", 70),
    ("KFC", "Food", "debit", 70),
    ("RESTAURANT", "Food", "debit", 65),
    ("CAFE", "Food", "debit", 65),
    # Transport
    ("UBER", "Transport", "debit", 70),
    ("OLA", "Transport", "debit", 70),
    ("RAPIDO", "Transport", "debit", 70),
    ("METRO", "Transport", "debit", 70),
    ("IRCTC", "Transport", "debit", 70),
    ("PETROL", "Transport", "debit", 70),
    ("FASTAG", "Transport", "debit", 70),
    # Bills
    ("BESCOM", "Bills", "debit", 70),
    ("ELECTRICITY", "Bills", "debit", 70),
    ("AIRTEL", "Bills", "debit", 70),
    ("JIO", "Bills", "debit", 65),
    ("VODAFONE", "Bills", "debit", 70),
    ("POSTPAID", "Bills", "debit", 70),
    ("BROADBAND", "Bills", "debit", 70),
    ("WATER BILL", "Bills", "debit", 70),
    ("GAS BILL", "Bills", "debit", 70),
    # Health
    ("APOLLO", "Health", "debit", 70),
    ("PHARMACY", "Health", "debit", 70),
    ("PHARMEASY", "Health", "debit", 70),
    ("1MG", "Health", "debit", 70),
    ("HOSPITAL", "Health", "debit", 70),
    ("CLINIC", "Health", "debit", 70),
    # Education
    ("UDEMY", "Education", "debit", 70),
    ("COURSERA", "Education", "debit", 70),
    ("UNACADEMY", "Education", "debit", 70),
    ("TUITION", "Education", "debit", 70),
    ("BOOKS", "Education", "debit", 65),
    ("COLLEGE", "Education", "debit", 65),
    # Entertainment
    ("PVR", "Entertainment", "debit", 70),
    ("INOX", "Entertainment", "debit", 70),
    ("BOOKMYSHOW", "Entertainment", "debit", 70),
    ("STEAM", "Entertainment", "debit", 65),
    # Shopping
    ("AMAZON", "Shopping", "debit", 65),
    ("FLIPKART", "Shopping", "debit", 65),
    ("MYNTRA", "Shopping", "debit", 65),
    ("AJIO", "Shopping", "debit", 65),
    ("NYKAA", "Shopping", "debit", 65),
]
