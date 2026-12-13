#!/usr/bin/env python3
"""Бот: новые объявления OLX.pl по Golf 4 -> Telegram. Только стандартная библиотека.

Токен и chat ID берутся из переменных окружения TELEGRAM_TOKEN и TELEGRAM_CHAT_ID
(в GitHub: Settings -> Secrets and variables -> Actions).
Запуск: python olx_r32_bot.py --once  (одна проверка) или без --once (по кругу).
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

# ---------- НАСТРОЙКИ ----------
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

# Поиск по модели: query = что искать на OLX,
# words = в объявлении должно быть хотя бы одно слово из КАЖДОЙ группы
# * в конце слова = любое окончание (jubi* найдёт jubileusz)
G4 = ["golf 4", "golf4", "golf iv", "golfa 4", "golfa iv", "golf mk4", "golf mk 4"]


def g4(query, *words):
    return {"query": query, "words": [G4, list(words)] if words else [G4]}


MODELS = [
    g4("golf 4 r32", "r32", "r 32"),
    # продавцы часто пишут без "4"; Golf 5 отсеивается ниже
    {"query": "golf r32", "words": [["golf", "vw"], ["r32", "r 32"]]},
    g4("golf 4 jubi", "jubi*"),
    g4("golf 4 jahre", "jahre"),
    g4("hella magic golf 4", "magic"),
    g4("halogeny golf 4", "halogen*"),
    g4("aluminium golf 4", "aluminium"),
    g4("xenon golf 4", "xenon*", "ksenon*"),
    g4("hella celis golf 4", "celis"),
    g4("golf4 usa", "usa"),
    g4("tunel usa golf 4", "tunel*"),
]
# Номера деталей (ID), пробелы и дефисы не важны. Пример: "1J0 000 000"
PART_NUMBERS = []
ONLY_WORDS = []        # напр. ["zderzak", "fotel"]; пусто = любые запчасти
EXCLUDE = ["skyline", "nissan"]                   # стоп-слова
INTERVAL = 300         # секунд между проверками
# -------------------------------

SEEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seen.json")
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}


def fetch(query):
    params = urllib.parse.urlencode(
        {"offset": 0, "limit": 40, "query": query, "sort_by": "created_at:desc"})
    req = urllib.request.Request("https://www.olx.pl/api/v1/offers?" + params, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)["data"]


def price_of(offer):
    for p in offer.get("params", []):
        if p.get("key") == "price":
            v = p.get("value") or {}
            return v.get("value"), v.get("label", "")
    return None, "цена не указана"


def clean(s):
    return re.sub(r"[\s.\-]", "", s.lower())


def has(word, text):
    end = r"" if word.endswith("*") else r"(?!\w)"
    return re.search(r"(?<!\w)" + re.escape(word.lower().rstrip("*")) + end, text) is not None


def matches(offer):
    title = offer.get("title", "").lower()
    text = title + " " + offer.get("description", "").lower()
    # совпал номер детали - берём без остальных проверок
    if any(clean(n) in clean(text) for n in PART_NUMBERS):
        return True
    if any(w.lower() in text for w in EXCLUDE):
        return False
    if ONLY_WORDS and not any(w.lower() in text for w in ONLY_WORDS):
        return False
    # Golf 5 R32 отсекаем, если четвёрка не упомянута
    mk5 = re.search(r"golf\s*(5|v)\b|\bmk\s*5\b", title)
    mk4 = re.search(r"golf\s*(4|iv)\b|\bmk\s*4\b", text)
    if mk5 and not mk4:
        return False
    return any(all(any(has(w, text) for w in group) for group in m["words"]) for m in MODELS)


def send(text):
    data = urllib.parse.urlencode({"chat_id": TELEGRAM_CHAT_ID, "text": text}).encode()
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    urllib.request.urlopen(url, data=data, timeout=30).close()


def load_seen():
    try:
        with open(SEEN_FILE) as f:
            return set(json.load(f))
    except (OSError, ValueError):
        return None


def save_seen(seen):
    with open(SEEN_FILE, "w") as f:
        json.dump(sorted(seen), f)


def check():
    seen = load_seen()
    first_run = seen is None
    seen = seen or set()
    ok = 0
    for query in [m["query"] for m in MODELS] + PART_NUMBERS:
        try:
            offers = fetch(query)
            ok += 1
        except Exception as e:
            print(f"Ошибка поиска '{query}': {e}")
            continue
        for offer in offers:
            oid = offer["id"]
            if oid in seen or not matches(offer):
                continue
            if not first_run:
                city = offer.get("location", {}).get("city", {}).get("name", "")
                try:
                    send(f"{offer['title']}\n{price_of(offer)[1]} · {city}\n{offer['url']}")
                except Exception as e:
                    print(f"Telegram: {e}")
                    continue   # попробуем в следующий раз
                time.sleep(1)
            seen.add(oid)
        time.sleep(2)
    if not ok:
        raise RuntimeError("OLX не ответил ни на один запрос")
    if ok:
        save_seen(seen)
        if first_run:
            send(f"Бот запущен. Запомнил {len(seen)} объявлений, дальше пришлю только новые.")


if __name__ == "__main__":
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        sys.exit("Не заданы TELEGRAM_TOKEN и TELEGRAM_CHAT_ID")
    if "--once" in sys.argv:
        check()   # при ошибке запуск будет помечен красным
    else:
        while True:
            try:
                check()
            except Exception as e:
                print(f"Ошибка: {e}")
            time.sleep(INTERVAL)
