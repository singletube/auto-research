import sys
import time
import random
import re
from typing import List, Dict, Any, Optional, Tuple
from bs4 import BeautifulSoup
from curl_cffi import requests
import pandas as pd

# Настройка кодировки консоли Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


class DromUniversalParser:
    """Универсальный парсер Drom.ru для любых марок и моделей автомобилей."""

    def __init__(self, region: str = "auto", delay_range: Tuple[float, float] = (2.0, 4.0)):
        # region="auto" — вся Россия. Для конкретного города пишите, например, "saratov"
        self.region = region
        self.delay_range = delay_range
        self.session = requests.Session(impersonate="chrome124")
        self.headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            "Cache-Control": "max-age=0",
            "Sec-Ch-Ua": '"Chromium";v="124", "Google Chrome";v="124"',
            "Sec-Ch-Ua-Mobile": "?0",
            "Sec-Ch-Ua-Platform": '"Windows"',
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Upgrade-Insecure-Requests": "1",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        }

    def _sleep(self):
        t = random.uniform(*self.delay_range)
        time.sleep(t)

    def fetch_page(self, url: str) -> Optional[str]:
        """Выполняет HTTP-запрос к странице."""
        try:
            resp = self.session.get(url, headers=self.headers, timeout=20)
            if resp.status_code == 200:
                return resp.text
            elif resp.status_code == 404:
                print(f"[*] Страница не найдена (404): {url}. Сбор завершен.")
                return None
            else:
                print(f"[!] Ошибка запроса к {url}: HTTP {resp.status_code}")
                return None
        except Exception as e:
            print(f"[!] Ошибка соединения с {url}: {e}")
            return None

    def parse_card_details(self, card_url: str) -> Dict[str, Any]:
        """Парсит страницу конкретного объявления для извлечения подробных характеристик."""
        details: Dict[str, Any] = {
            "fuel_type": None, "engine_size": None, "horsepower": None,
            "transmission": None, "drivetrain": None, "color": None,
            "body_type": None, "owners": None, "accident_status": "Нет данных",
            "description": "", "year": None, "mileage": None
        }

        self._sleep()
        html = self.fetch_page(card_url)
        if not html:
            return details

        soup = BeautifulSoup(html, "html.parser")

        # 1. Характеристики берём из таблицы спецификации.
        # Актуальная разметка Drom:
        #   <tr data-ftid="specification-*">
        #       <th data-ftid="property">Двигатель</th>
        #       <td data-ftid="value">бензин, 3.0 л, гибрид</td>
        #   </tr>
        for tr in soup.select('tr[data-ftid^="specification"]'):
            prop_tag = tr.find(attrs={"data-ftid": "property"})
            val_tag = tr.find(attrs={"data-ftid": "value"})
            if not prop_tag or not val_tag:
                continue

            prop = prop_tag.get_text(" ", strip=True).lower()
            val = val_tag.get_text(" ", strip=True)

            if "двигател" in prop:
                fuel_match = re.search(r'(бензин|дизель|гибрид|электро|газ)', val, re.IGNORECASE)
                size_match = re.search(r'(\d+[.,]?\d*)\s*л', val)
                if fuel_match:
                    details["fuel_type"] = fuel_match.group(1).capitalize()
                if size_match:
                    details["engine_size"] = float(size_match.group(1).replace(",", "."))
            elif "мощност" in prop:
                hp_match = re.search(r'(\d+)\s*л\.\s*с\.', val, re.IGNORECASE)
                if hp_match:
                    details["horsepower"] = int(hp_match.group(1))
            elif "коробка" in prop or "трансмиссия" in prop:
                details["transmission"] = val
            elif "привод" in prop:
                details["drivetrain"] = val
            elif "тип кузова" in prop:
                details["body_type"] = val
            elif "цвет" in prop:
                details["color"] = val
            elif "владельц" in prop:
                owners_match = re.search(r'(\d+)', val)
                if owners_match:
                    details["owners"] = int(owners_match.group(1))
            elif "пробег" in prop:
                mileage_match = re.search(r'(\d[\d\s\u00a0]*)\s*км', val)
                if mileage_match:
                    details["mileage"] = int(re.sub(r'[^\d]', '', mileage_match.group(1)))
            elif "год выпуска" in prop:
                year_match = re.search(r'(\d{4})', val)
                if year_match:
                    details["year"] = int(year_match.group(1))

        # 2. Описание объявления (актуальный атрибут data-ftid="bulletin-description").
        desc_tag = (
            soup.find(attrs={"data-ftid": "bulletin-description"})
            or soup.find(attrs={"data-ftid": "bulletin_description"})
            or soup.find("div", {"data-field": "description"})
        )
        if desc_tag:
            details["description"] = desc_tag.get_text(" ", strip=True)

        return details

    def get_any_offers(self, max_cars: int = 30, max_pages: int = 50) -> List[Dict[str, Any]]:
        """Собирает вообще любые объявления с Дрома до достижения лимита max_cars."""
        all_parsed_cars: List[Dict[str, Any]] = []
        seen_urls: set = set()
        page = 1

        print(f"[*] Начало универсального сбора на Drom.ru (Регион/База: '{self.region}')...")

        while len(all_parsed_cars) < max_cars and page <= max_pages:
            # Формируем базовый домен: "auto" — вся Россия, иначе — город.
            if self.region in ("auto", "all", "russia"):
                base = "https://auto.drom.ru"
            else:
                base = f"https://{self.region}.drom.ru"

            url = f"{base}/all/" if page == 1 else f"{base}/all/page{page}/"

            print(f"[*] Загрузка списочной страницы {page}: {url}")

            html = self.fetch_page(url)
            if not html:
                break

            soup = BeautifulSoup(html, "html.parser")

            # Актуальная разметка: блок объявления имеет data-ftid="bulls-list_bull".
            offers_tags = soup.find_all(attrs={"data-ftid": "bulls-list_bull"})

            # Запасной вариант — прямые ссылки на карточки объявлений.
            if not offers_tags:
                offers_tags = soup.find_all("a", href=re.compile(r"/\d+\.html$"))

            if not offers_tags:
                print("[*] Объявления на странице не найдены или сменилась разметка.")
                break

            print(f"[+] Найдено {len(offers_tags)} потенциальных объявлений на странице {page}")

            added_on_page = 0
            for tag in offers_tags:
                if len(all_parsed_cars) >= max_cars:
                    break

                link = tag if tag.name == "a" else tag.find("a")
                href = link.get("href") if link else None
                if not href or "drom.ru" not in href:
                    continue

                # Защита от дубликатов строк
                if href in seen_urls:
                    continue
                seen_urls.add(href)

                try:
                    # Заголовок вида "Mercedes-Benz GLE-Class, 2019"
                    title_tag = tag.find(attrs={"data-ftid": "bull_title"})
                    title_text = title_tag.get_text(" ", strip=True) if title_tag else "Автомобиль"

                    # Разделяем марку/модель и год по запятой
                    make_model = title_text.split(",")[0].strip()

                    # Год берём из конца заголовка, чтобы "ВАЗ (Lada) 2110, 2007"
                    # давало 2007, а не 2110 из названия модели.
                    year = None
                    year_match = re.search(r'(\d{4})\s*$', title_text)
                    if year_match:
                        year_value = int(year_match.group(1))
                        if 1900 <= year_value <= 2100:
                            year = year_value

                    # Парсинг цены
                    price = None
                    price_tag = tag.find(attrs={"data-ftid": "bull_price"})
                    if price_tag:
                        price_match = re.search(r'(\d[\d\s\u00a0]*)', price_tag.get_text(" ", strip=True))
                        if price_match:
                            price = int(re.sub(r'[^\d]', '', price_match.group(1)))

                    # Парсинг пробега со страницы списка
                    mileage = None
                    mileage_match = re.search(r'(\d[\d\s\u00a0]*)\s*км', tag.get_text(" ", strip=True))
                    if mileage_match:
                        mileage = int(re.sub(r'[^\d]', '', mileage_match.group(1)))

                    print(f"   [-] ({len(all_parsed_cars) + 1}/{max_cars}) Парсинг карточки: {make_model} -> {href}")
                    detail_data = self.parse_card_details(href)

                    car_data = {
                        "Car Name": make_model,
                        "Year": detail_data["year"] or year,
                        "Mileage": detail_data["mileage"] or mileage,
                        "Fuel Type": detail_data["fuel_type"],
                        "Engine Size": detail_data["engine_size"],
                        "Horsepower": detail_data["horsepower"],
                        "Transmission": detail_data["transmission"],
                        "Drivetrain": detail_data["drivetrain"],
                        "Color": detail_data["color"],
                        "Body Type": detail_data["body_type"],
                        "Owners": detail_data["owners"],
                        "Accident Status": detail_data["accident_status"],
                        "Price": price,
                        "City": self.region.capitalize() if self.region != "auto" else "Россия",
                        "URL": href,
                        "Description": detail_data["description"]
                    }

                    all_parsed_cars.append(car_data)
                    added_on_page += 1

                except Exception as e:
                    print(f"[!] Ошибка обработки объявления: {e}")
                    continue

            if added_on_page == 0:
                print("[*] Новых объявлений на странице нет. Сбор завершён.")
                break

            page += 1
            self._sleep()

        return all_parsed_cars

    def save_to_formats(self, data: List[Dict[str, Any]], base_filename: str = "drom_any_cars"):
        """Сохраняет результаты в CSV и Excel."""
        if not data:
            print("[!] Нет данных для сохранения.")
            return

        df = pd.DataFrame(data)

        csv_path = f"{base_filename}.csv"
        df.to_csv(csv_path, index=False, encoding="utf-8-sig")
        print(f"[+] Данные успешно сохранены в CSV: {csv_path}")

        excel_path = f"{base_filename}.xlsx"
        df.to_excel(excel_path, index=False)
        print(f"[+] Данные успешно сохранены в Excel: {excel_path}")


if __name__ == "__main__":
    # НАСТРОЙКА ПАРАМЕТРОВ ЗДЕСЬ:
    # 1. Чтобы искать только в Саратове, замените "auto" на "saratov"
    # 2. Параметр max_cars указывает, сколько всего объявлений собрать (сейчас стоит лимит 30)
    parser = DromUniversalParser(region="auto", delay_range=(2.0, 3.5))
    cars = parser.get_any_offers(max_cars=5)

    print(f"\n[*] Сбор завершен! Всего сохранено объявлений: {len(cars)}")
    parser.save_to_formats(cars)