import json
import time
import logging
import os
from datetime import datetime

class SnapshotManager:
    def __init__(self, date_str):
        self.date_str = date_str
        self.data = {
            "meta": {
                "date": date_str,
                "timestamp": datetime.now().isoformat(),
            },
            "api_stats": [],
            "missing_codes": [],
            "missing_fields": [],
            "downgrade_rules": [],
            "errors": [],
            "pipeline_status": "init"
        }
        self.logger = self._setup_logger()

    def _setup_logger(self):
        logger = logging.getLogger(f"pipeline_{self.date_str}")
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            ch = logging.StreamHandler()
            formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
            ch.setFormatter(formatter)
            logger.addHandler(ch)
        return logger

    def record_api(self, api_name, rows, duration, attempts=1):
        self.data["api_stats"].append({
            "api": api_name,
            "rows": rows,
            "duration_sec": round(duration, 4),
            "attempts": attempts
        })
        self.logger.info(f"API {api_name}: {rows} rows in {duration:.2f}s")

    def record_error(self, step, error_msg):
        self.data["errors"].append({
            "step": step,
            "msg": str(error_msg),
            "time": datetime.now().isoformat()
        })
        self.logger.error(f"Error in {step}: {error_msg}")

    def record_downgrade(self, rule_name, reason):
        self.data["downgrade_rules"].append({
            "rule": rule_name,
            "reason": reason
        })
        self.logger.warning(f"Downgrade: {rule_name} due to {reason}")

    def save(self, filepath):
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)
        self.logger.info(f"Snapshot saved to {filepath}")

def get_latest_trade_date(pro, target_date_str):
    """
    Check if target_date is a trading day. If not, return the nearest previous trading day.
    """
    df = pro.trade_cal(exchange='', start_date='20200101', end_date=target_date_str, is_open='1')
    if df.empty:
        return target_date_str # Fallback

    # Sort by cal_date desc
    df = df.sort_values('cal_date', ascending=False)
    latest = df.iloc[0]['cal_date']

    if latest != target_date_str:
        print(f"Target date {target_date_str} is not a trading day. Using {latest}.")
    return latest
