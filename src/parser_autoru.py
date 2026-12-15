"""
Универсальный асинхронный парсер Auto.ru
Позволяет выгружать любые автомобили по марке и городу (с опциональной моделью).

Использование через CLI:
    python universal_parser.py --mark bmw --city saratov
    python universal_parser.py --mark audi --city moskva --limit 30
    python universal_parser.py --mark "мерседес" --city "санкт-петербург"
    python universal_parser.py --mark toyota --model camry --city kazan

Или просто:
    python universal_parser.py
    (скрипт интерактивно запросит марку и город)
"""

import sys
import os
import asyncio
import time
import random
import json
import re
import csv
import argparse
from typing import List, Dict, Any, Optional, Tuple
from bs4 import BeautifulSoup
from curl_cffi.requests import AsyncSession
import pandas as pd

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

# Словари нормализации
FUEL_TYPES = {
    "GASOLINE": "Бензин",
    "DIESEL": "Дизель",
    "HYBRID": "Гибрид",
    "ELECTRO": "Электро",
    "LPG": "Газ",
}

TRANSMISSION_TYPES = {
    "MECHANICAL": "Механическая",
    "AUTOMATIC": "Автоматическая",
    "ROBOT": "Роботизированная",
    "VARIATOR": "Вариатор",
}

GEAR_TYPES = {
    "REAR_DRIVE": "Задний",
    "FORWARD_CONTROL": "Передний",
    "ALL_WHEEL_DRIVE": "Полный",
}

BODY_TYPES = {
    "SEDAN": "Седан",
    "ALLROAD_5_DOORS": "Внедорожник 5 дв.",
    "ALLROAD_3_DOORS": "Внедорожник 3 дв.",
    "ALLROAD": "Внедорожник",
    "WAGON_5_DOORS": "Универсал",
    "HATCHBACK_5_DOORS": "Хэтчбек 5 дв.",
    "HATCHBACK_3_DOORS": "Хэтчбек 3 дв.",
    "COUPE": "Купе",
    "CABRIO": "Кабриолет",
    "LIFTBACK": "Лифтбек",
    "MINIVAN": "Минивэн",
    "PICKUP": "Пикап",
}

COLORS_HEX = {
    "040001": "Чёрный",
    "97948F": "Серый",
    "FAFBFB": "Белый",
    "FFFFFF": "Белый",
    "0000CC": "Синий",
    "000077": "Тёмно-синий",
    "007F00": "Зелёный",
    "22A022": "Светло-зелёный",
    "EE1D19": "Красный",
    "FF0000": "Красный",
    "C4180C": "Вишнёвый",
    "200204": "Бордовый",
    "C49648": "Золотистый",
    "DEA522": "Жёлтый",
    "4A2197": "Фиолетовый",
    "660099": "Пурпурный",
    "473E35": "Коричневый",
    "331100": "Тёмно-коричневый",
    "CACECB": "Серебристый",
    "008080": "Бирюзовый",
    "FF8649": "Оранжевый",
    "FF40FF": "Розовый",
}

# Известные марки: русские названия -> slug на Auto.ru
MARK_ALIASES = {
    "бмв": "bmw",
    "мерседес": "mercedes",
    "мерседес-бенц": "mercedes",
    "мерседес бенц": "mercedes",
    "mercedes-benz": "mercedes",
    "ауди": "audi",
    "лада": "vaz",
    "ваз": "vaz",
    "жигули": "vaz",
    "тойота": "toyota",
    "фольксваген": "volkswagen",
    "хендай": "hyundai",
    "хёндай": "hyundai",
    "хюндай": "hyundai",
    "киа": "kia",
    "шкода": "skoda",
    "рено": "renault",
    "ниссан": "nissan",
    "мазда": "mazda",
    "форд": "ford",
    "шевроле": "chevrolet",
    "мицубиси": "mitsubishi",
    "мицубиши": "mitsubishi",
    "пежо": "peugeot",
    "ситроен": "citroen",
    "субару": "subaru",
    "сузуки": "suzuki",
    "хонда": "honda",
    "инфинити": "infiniti",
    "лексус": "lexus",
    "порше": "porsche",
    "порш": "porsche",
    "ленд ровер": "land_rover",
    "ленд-ровер": "land_rover",
    "ровер": "rover",
    "вольво": "volvo",
    "чери": "chery",
    "джили": "geely",
    "хавейл": "haval",
    "хавал": "haval",
    "чанган": "changan",
    "эксид": "exeed",
    "омода": "omoda",
    "джейку": "jaecoo",
    "москвич": "moscvich",
    "уаз": "uaz",
    "газ": "gaz",
    "тесла": "tesla",
    "додж": "dodge",
    "крайслер": "chrysler",
    "джип": "jeep",
    "кадиллак": "cadillac",
    "ягуар": "jaguar",
}

# Известные города: русские названия -> slug на Auto.ru
CITY_ALIASES = {
    "саратов": "saratov",
    "москва": "moskva",
    "мск": "moskva",
    "санкт-петербург": "sankt-peterburg",
    "спб": "spb",
    "питер": "sankt-peterburg",
    "самара": "samara",
    "казань": "kazan",
    "нижний новгород": "nizhniy_novgorod",
    "нижний-новгород": "nizhniy_novgorod",
    "екатеринбург": "ekaterinburg",
    "екб": "ekaterinburg",
    "краснодар": "krasnodar",
    "ростов-на-дону": "rostov-na-donu",
    "ростов": "rostov-na-donu",
    "воронеж": "voronezh",
    "волгоград": "volgograd",
    "уфа": "ufa",
    "челябинск": "chelyabinsk",
    "новосибирск": "novosibirsk",
    "новосиб": "novosibirsk",
    "красноярск": "krasnoyarsk",
    "пермь": "perm",
    "тюмень": "tyumen",
    "омск": "omsk",
    "тольятти": "tolyatti",
    "энгельс": "engels",
    "балаково": "balakovo",
    "пенза": "penza",
    "сочи": "sochi",
    "ярославль": "yaroslavl",
    "иркутск": "irkutsk",
    "хабаровск": "khabarovsk",
    "владивосток": "vladivostok",
    "калининград": "kaliningrad",
    "барнаул": "barnaul",
    "ульяновск": "ulyanovsk",
    "ижевск": "izhevsk",
    "рязань": "ryazan",
    "астрахань": "astrakhan",
    "набережные челны": "naberezhnye_chelny",
    "ставрополь": "stavropol",
    "белгород": "belgorod",
    "тверь": "tver",
    "иваново": "ivanovo",
    "брянск": "bryansk",
    "курск": "kursk",
    "тула": "tula",
    "орёл": "orel",
    "орел": "orel",
    "томск": "tomsk",
    "кемерово": "kemerovo",
    "оренбург": "orenburg",
    "липецк": "lipetsk",
    "киров": "kirov",
    "чебоксары": "cheboksary",
    "с賖товская область": "saratovskaya_oblast",
    "саратовская область": "saratovskaya_oblast",
    "московская область": "moskovskaya_oblast",
    "россия": "all",
    "все": "all",
}

TRANSLIT_TABLE = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'e',
    'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
    'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
    'ф': 'f', 'х': 'kh', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'shch',
    'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya', ' ': '_'
}


def slugify(text: str, aliases: Dict[str, str]) -> str:
    """Нормализует строку в slug для Auto.ru."""
    cleaned = text.strip().lower()
    if cleaned in aliases:
        return aliases[cleaned]
    # Если уже латиница
    if re.match(r'^[a-z0-9_-]+$', cleaned):
        return cleaned.replace("-", "_")
    # Транслитерация
    res = []
    for char in cleaned:
        res.append(TRANSLIT_TABLE.get(char, char))
    res_str = "".join(res)
    slug = re.sub(r'[^a-z0-9_]+', '_', res_str).strip('_')
    return slug


class AsyncAutoRuParser:
    """Универсальный асинхронный парсер объявлений Auto.ru."""

    def __init__(self, mark: str, city: str, model: Optional[str] = None, concurrency: int = 5):
        self.raw_mark = mark
        self.raw_city = city
        self.raw_model = model

        self.mark_slug = slugify(mark, MARK_ALIASES)
        self.city_slug = slugify(city, CITY_ALIASES)
        self.model_slug = slugify(model, {}) if model else None

        self.concurrency = concurrency
        self.semaphore = asyncio.Semaphore(concurrency)
        self.headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            "Sec-Ch-Ua": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
            "Sec-Ch-Ua-Mobile": "?0",
            "Sec-Ch-Ua-Platform": '"Windows"',
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Upgrade-Insecure-Requests": "1",
        }

    def _build_search_url(self, page: int = 1) -> str:
        """Формирует URL поисковой выдачи."""
        if self.city_slug and self.city_slug != "all":
            base = f"https://auto.ru/{self.city_slug}/cars/{self.mark_slug}/"
        else:
            base = f"https://auto.ru/cars/{self.mark_slug}/"

        if self.model_slug:
            base += f"{self.model_slug}/"

        base += f"all/?page={page}"
        return base

    def extract_redux_state(self, html: str) -> Optional[Dict[str, Any]]:
        """Извлекает и объединяет отсортированные фрагменты Redux Initial State."""
        soup = BeautifulSoup(html, "html.parser")
        ris_scripts = soup.find_all("script", class_="RIS")
        if not ris_scripts:
            return None
        try:
            sorted_scripts = sorted(ris_scripts, key=lambda tag: int(tag.get("data-webpack-chunk-id", 0)))
            combined_json_str = "".join([s.text for s in sorted_scripts])
            return json.loads(combined_json_str)
        except Exception as e:
            return None

    async def fetch_card_details(self, session: AsyncSession, card_url: str) -> Dict[str, Any]:
        """Асинхронно парсит отдельную карточку автомобиля."""
        details = {
            "color_name": None,
            "body_condition": None,
            "interior_condition": None,
        }

        async with self.semaphore:
            # Небольшой jitter для вежливости к серверу
            await asyncio.sleep(random.uniform(0.3, 0.9))
            try:
                resp = await session.get(card_url, headers=self.headers, timeout=20)
                if resp.status_code != 200:
                    return details

                soup = BeautifulSoup(resp.text, "html.parser")

                # Цвет в блоке характеристик
                for li in soup.find_all(["li", "div", "tr"]):
                    txt = li.get_text(separator=" ", strip=True)
                    if txt.startswith("Цвет") and len(txt) < 40:
                        val = txt.replace("Цвет", "").strip()
                        if val:
                            details["color_name"] = val.capitalize()
                            break

                # Оценка кузова / салона в тексте
                page_text = soup.get_text(separator="\n", strip=True)
                body_eval = re.search(r'кузов[а-я\s]*[:—]\s*([^\n,.]+)', page_text, re.IGNORECASE)
                if body_eval and len(body_eval.group(1).strip()) < 50:
                    val = body_eval.group(1).strip()
                    if not any(w in val.lower() for w in ['седан', 'универсал', 'хэтчбек', 'купе']):
                        details["body_condition"] = val

                salon_eval = re.search(r'салон[а-я\s]*[:—]\s*([^\n,.]+)', page_text, re.IGNORECASE)
                if salon_eval and len(salon_eval.group(1).strip()) < 50:
                    details["interior_condition"] = salon_eval.group(1).strip()

            except Exception:
                pass

        return details

    async def parse(self, max_pages: int = 10, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Главный метод запуска асинхронного сбора данных."""
        all_cars = []
        page = 1

        print(f"\n[🚀] Запуск асинхронного парсера Auto.ru")
        print(f"    Марка:  {self.raw_mark} (slug: {self.mark_slug})")
        if self.raw_model:
            print(f"    Модель: {self.raw_model} (slug: {self.model_slug})")
        print(f"    Город:  {self.raw_city} (slug: {self.city_slug})")
        print(f"    Потоков конкурентности: {self.concurrency}")

        async with AsyncSession(impersonate="chrome124") as session:
            while page <= max_pages:
                search_url = self._build_search_url(page=page)
                print(f"\n[*] Загрузка страницы {page}: {search_url}")

                try:
                    resp = await session.get(search_url, headers=self.headers, timeout=25)
                    if resp.status_code != 200:
                        print(f"[!] Статус ответа: {resp.status_code}. Прерывание.")
                        break
                except Exception as e:
                    print(f"[!] Ошибка подключения: {e}")
                    break

                state = self.extract_redux_state(resp.text)
                if not state:
                    print("[!] Не удалось найти или декодировать состояние Redux State.")
                    break

                listing = state.get("listing", {}).get("data", {})
                offers = listing.get("offers", [])
                pagination = listing.get("pagination", {})
                total_offers = pagination.get("total_offers_count", len(offers))
                total_pages = pagination.get("total_page_count", 1)

                print(f"[+] Найдено {len(offers)} объявлений на странице {page} (Всего в категории: {total_offers})")
                if not offers:
                    break

                # Если указан лимит, берем только нужное количество
                remaining = None
                if limit:
                    remaining = limit - len(all_cars)
                    if remaining <= 0:
                        break
                    offers = offers[:remaining]

                print(f"[*] Асинхронная выгрузка детальных карточек ({len(offers)} шт.)...")
                card_tasks = []
                for o in offers:
                    o_url = o.get("url") or f"https://auto.ru/cars/used/sale/{self.mark_slug}/offer/{o.get('id')}-{o.get('hash')}/"
                    card_tasks.append(self.fetch_card_details(session, o_url))

                # Конкурентный запуск сбора карточек
                cards_details = await asyncio.gather(*card_tasks)

                # Объединяем данные
                for offer, c_detail in zip(offers, cards_details):
                    car = self._format_car_data(offer, c_detail)
                    all_cars.append(car)

                print(f"[✔] Обработано объявлений суммарно: {len(all_cars)}")

                if limit and len(all_cars) >= limit:
                    print(f"[*] Достигнут лимит в {limit} объявлений.")
                    break

                if page >= total_pages:
                    break

                page += 1
                await asyncio.sleep(random.uniform(1.0, 2.0))

        return all_cars

    def _format_car_data(self, offer: Dict[str, Any], card_details: Dict[str, Any]) -> Dict[str, Any]:
        """Форматирует сырые данные в финальную унифицированную структуру."""
        offer_id = offer.get("id")
        offer_url = offer.get("url") or f"https://auto.ru/cars/used/sale/{self.mark_slug}/offer/{offer_id}-{offer.get('hash')}/"

        vinfo = offer.get("vehicle_info", {})
        tech = vinfo.get("tech_param", {})
        docs = offer.get("documents", {})
        state = offer.get("state", {})
        config = vinfo.get("configuration", {})

        # Марка и Модель
        make = vinfo.get("mark_info", {}).get("name") or self.raw_mark.upper()
        model_name = vinfo.get("model_info", {}).get("name", "")
        nameplate = tech.get("nameplate") or tech.get("name", "")
        model_full = f"{model_name} {nameplate}".strip() if nameplate else model_name

        year = docs.get("year")
        mileage = state.get("mileage")

        # Двигатель
        raw_fuel = tech.get("engine_type") or vinfo.get("engine_type", "")
        fuel_type = FUEL_TYPES.get(raw_fuel, raw_fuel or "Не указано")

        displacement_cc = tech.get("displacement")
        engine_size_l = f"{round(displacement_cc / 1000, 1)} л ({displacement_cc} см³)" if displacement_cc else "Не указан"
        power_str = f"{tech.get('power')} л.с." if tech.get('power') else "Не указана"

        # Коробка и привод
        transmission = TRANSMISSION_TYPES.get(tech.get("transmission", ""), tech.get("transmission", "Не указана"))
        drivetrain = GEAR_TYPES.get(tech.get("gear_type", ""), tech.get("gear_type", "Не указан"))

        # Владельцы
        owners_num = docs.get("owners_number")
        if owners_num == 3:
            owners_str = "3 или более"
        elif owners_num:
            owners_str = str(owners_num)
        else:
            owners_str = "Не указано"

        # ДТП (Clean Title / Salvage)
        tags = offer.get("tags", [])
        accidents_res = docs.get("accidents_resolution")
        if state.get("beaten", False) or state.get("damage"):
            accident_status = "Битая / Требует ремонта (Salvage)"
        elif "no_accidents" in tags or accidents_res == "OK":
            accident_status = "ДТП не найдены (Clean Title)"
        elif "accidents_found" in tags:
            accident_status = "Участвовала в ДТП"
        else:
            accident_status = "Не зафиксировано в базах"

        # Состояние
        condition_raw = state.get("condition", "")
        base_condition = "Не требует ремонта" if condition_raw == "CONDITION_OK" else "Требует ремонта"

        # Цвет
        color_hex = offer.get("color_hex", "").upper()
        color_name = card_details.get("color_name") or COLORS_HEX.get(color_hex, f"#{color_hex}" if color_hex else "Не указан")

        # Кузов
        raw_body = config.get("body_type", "")
        body_type = BODY_TYPES.get(raw_body, config.get("human_name", raw_body or "Не указан"))

        # Страна
        country_id = vinfo.get("mark_info", {}).get("country_id", [])
        country_name = "Германия" if 96 in country_id else (vinfo.get("vendor", "Импортное производство"))

        # Оценка
        eval_parts = [f"Общее: {base_condition}"]
        if card_details.get("body_condition"):
            eval_parts.append(f"Кузов: {card_details['body_condition']}")
        if card_details.get("interior_condition"):
            eval_parts.append(f"Салон: {card_details['interior_condition']}")
        body_interior_str = "; ".join(eval_parts)

        # Цена и Город
        price = offer.get("price_info", {}).get("price")
        location = offer.get("seller", {}).get("location", {})
        city = location.get("region_info", {}).get("name") or self.raw_city.capitalize()

        return {
            # Технические
            "Марка (Make)": make,
            "Модель (Model)": model_full,
            "Год выпуска (Year)": year,
            "Пробег (Mileage, км)": mileage,
            "Тип топлива (Fuel Type)": fuel_type,
            "Объем двигателя (Engine Size)": engine_size_l,
            "Мощность (Horsepower)": power_str,
            "Тип коробки передач (Transmission)": transmission,
            "Привод (Drivetrain)": drivetrain,
            # Состояние и история
            "Количество владельцев": owners_str,
            "Наличие ДТП (Clean Title/Salvage)": accident_status,
            "Состояние салона/кузова": body_interior_str,
            # Дополнительно
            "Цвет (Color)": color_name,
            "Тип кузова (Body Type)": body_type,
            "Страна производства": country_name,
            # Дополнительные поля
            "Цена (руб.)": price,
            "Город": city,
            "Ссылка (URL)": offer_url,
        }


def save_dataset(cars: List[Dict[str, Any]], filename_prefix: str):
    """Сохраняет выгрузку в JSON, CSV и Excel в папку скрипта."""
    if not cars:
        print("\n[!] Нет данных для сохранения.")
        return

    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_path = os.path.join(script_dir, filename_prefix)

    # 1. JSON
    json_path = f"{base_path}.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(cars, f, ensure_ascii=False, indent=2)
    print(f"\n[+] Сохранено в JSON: {json_path}")

    # 2. CSV
    csv_path = f"{base_path}.csv"
    keys = list(cars[0].keys())
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=keys, delimiter=";")
        writer.writeheader()
        writer.writerows(cars)
    print(f"[+] Сохранено в CSV:  {csv_path}")

    # 3. Excel
    try:
        excel_path = f"{base_path}.xlsx"
        df = pd.DataFrame(cars)
        df.to_excel(excel_path, index=False)
        print(f"[+] Сохранено в Excel: {excel_path}")
    except Exception as e:
        print(f"[-] Ошибка сохранения в Excel: {e}")


async def async_main():
    arg_parser = argparse.ArgumentParser(description="Универсальный асинхронный парсер Auto.ru")
    arg_parser.add_argument("--mark", "-m", type=str, help="Марка автомобиля (например: bmw, audi, lada, тойота)")
    arg_parser.add_argument("--city", "-c", type=str, help="Город поиска (например: saratov, moskva, спб, казань)")
    arg_parser.add_argument("--model", type=str, default=None, help="Модель автомобиля (опционально, например: 5er, camry, a6)")
    arg_parser.add_argument("--limit", "-l", type=int, default=None, help="Максимальное количество объявлений")
    arg_parser.add_argument("--max-pages", "-p", type=int, default=5, help="Максимальное количество страниц выдачи")
    arg_parser.add_argument("--concurrency", type=int, default=6, help="Количество параллельных асинхронных запросов")

    args = arg_parser.parse_args()

    # Интерактивный ввод, если аргументы не переданы
    mark = args.mark
    if not mark:
        print("=== Универсальный асинхронный парсер Auto.ru ===")
        mark = input("Введите марку машины (например, BMW, Audi, Lada, Toyota): ").strip()
        while not mark:
            mark = input("Марка не может быть пустой. Введите марку: ").strip()

    city = args.city
    if not city:
        city = input("Введите город (например, Саратов, Москва, Санкт-Петербург): ").strip()
        while not city:
            city = input("Город не может быть пустым. Введите город: ").strip()

    model = args.model
    if model is None and not args.mark:
        model_input = input("Введите модель (нажмите Enter, чтобы искать все модели марки): ").strip()
        model = model_input if model_input else None

    limit = args.limit
    if limit is None and not args.mark:
        limit_input = input("Лимит объявлений (нажмите Enter, чтобы собрать все): ").strip()
        limit = int(limit_input) if limit_input.isdigit() else None

    start_time = time.time()
    parser = AsyncAutoRuParser(mark=mark, city=city, model=model, concurrency=args.concurrency)
    cars = await parser.parse(max_pages=args.max_pages, limit=limit)
    elapsed = round(time.time() - start_time, 2)

    print("\n" + "=" * 60)
    print(f" Сбор завершён за {elapsed} сек.! Собрано объявлений: {len(cars)}")
    print("=" * 60)

    # Превью первых нескольких записей
    for i, car in enumerate(cars[:5], 1):
        print(f"\n[{i}] {car['Марка (Make)']} {car['Модель (Model)']} ({car['Год выпуска (Year)']})")
        print(f"    Цена: {car['Цена (руб.)']} руб. | Пробег: {car['Пробег (Mileage, км)']} км")
        print(f"    Двигатель: {car['Объем двигателя (Engine Size)']}, {car['Мощность (Horsepower)']}, {car['Тип топлива (Fuel Type)']}")
        print(f"    Коробка: {car['Тип коробки передач (Transmission)']}, Привод: {car['Привод (Drivetrain)']}")
        print(f"    Владельцев: {car['Количество владельцев']} | ДТП: {car['Наличие ДТП (Clean Title/Salvage)']}")
        print(f"    Цвет: {car['Цвет (Color)']}, Кузов: {car['Тип кузова (Body Type)']}")
        print(f"    Ссылка: {car['Ссылка (URL)']}")

    if len(cars) > 5:
        print(f"\n... и ещё {len(cars) - 5} объявлений в итоговом файле.")

    # Формируем имя файла
    file_prefix = f"{parser.mark_slug}_{parser.city_slug}"
    if parser.model_slug:
        file_prefix += f"_{parser.model_slug}"

    save_dataset(cars, filename_prefix=file_prefix)


def main():
    try:
        asyncio.run(async_main())
    except KeyboardInterrupt:
        print("\n[!] Работа парсера прервана пользователем.")


if __name__ == "__main__":
    main()
