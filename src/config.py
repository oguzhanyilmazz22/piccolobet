"""Konfigürasyon, yollar ve loglama."""
from __future__ import annotations

import logging
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "raw"
HIST = DATA / "historical"
DB_PATH = DATA / "db.sqlite"
REPORTS = ROOT / "reports"
LOGS = ROOT / "logs"
MODELS_DIR = DATA / "models"

load_dotenv(ROOT / ".env")

for _p in (RAW, HIST, REPORTS, LOGS, MODELS_DIR):
    _p.mkdir(parents=True, exist_ok=True)


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg.setdefault("threshold", None)
    cfg.setdefault("min_similar_odds_sample", 200)
    cfg.setdefault("odds_window", 0.03)
    cfg.setdefault("markets", ["MS", "CS", "KG", "O15", "O25", "O35"])
    cfg.setdefault("timezone", "Europe/Istanbul")
    cfg.setdefault("sort_by", "probability")
    cfg.setdefault("history_seasons", 5)
    cfg.setdefault("half_life_days", 180)
    cfg.setdefault("train_window_days", 900)
    cfg.setdefault("html_report", True)
    return cfg


def env(name: str) -> str | None:
    v = os.getenv(name, "").strip()
    if v.startswith("#"):  # satır içi açıklama değer sanılmasın
        return None
    return v or None


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
            handlers=[
                logging.StreamHandler(),
                logging.FileHandler(LOGS / "agent.log", encoding="utf-8"),
            ],
        )
    return logger
