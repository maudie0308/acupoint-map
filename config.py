import os

# --- Token Configuration ---
TS_TOKEN = "f0c78c2a10cd5a1e64c7ccb8ec3f3f7fb07774d01b672f626c5344f1"

# --- Directory Structure ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
RAW_DIR = os.path.join(DATA_DIR, 'raw')
DERIVED_DIR = os.path.join(DATA_DIR, 'derived')
REPORTS_DIR = os.path.join(BASE_DIR, 'reports')

# Create directories if not exist
for d in [DATA_DIR, RAW_DIR, DERIVED_DIR, REPORTS_DIR]:
    os.makedirs(d, exist_ok=True)

# --- Filter Constants ---
MIN_PRICE = 2.0
MAX_PRICE = 500.0
AMOUNT_PERCENTILE_LOW = 0.40  # P40
AMOUNT_PERCENTILE_HIGH = 0.60 # P60 (Hard filter >= P60 usually, but we keep P40-P60 as watch)
TARGET_CANDIDATES_MIN = 1500
TARGET_CANDIDATES_MAX = 3000

# --- Scoring Weights (Default / Fallback) ---
DEFAULT_WEIGHTS = {
    "mainline_score": 0.20,
    "moneyflow_score": 0.15,
    "technical_score": 0.25,
    "sentiment_score": 0.10,
    "value_score": 0.10,
    "risk_score": 0.20
}

# --- Pools ---
A_POOL_SIZE = 80
B_POOL_SIZE = 200
TOP_N_NEWS = 80
