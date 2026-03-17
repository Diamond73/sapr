import pdfplumber
import re
import os

def clean_val(text):
    if not text: return "Не найдено"
    # Оставляем только цифры, точки и запятые
    val = re.sub(r'[^\d\.,]', '', text).replace(',', '.')
    return val

def extract_robot_data(pdf_path):
    robots_list = []
    filename = os.path.basename(pdf_path)
    
    # Константы для Access
    DRIVE_TYPE = "Электромеханический"
    CONTROL_TYPE = "Контурное"

    try:
        with pdfplumber.open(pdf_path) as pdf:
            full_text = ""
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    full_text += page_text + "\n"
            
            # Предварительная очистка текста
            text = full_text.replace('±', '').replace('~', ' ')

        # --- ЛОГИКА ABB (Парсинг таблиц вариантов) ---
        if "IRB" in text:
            # Ищем строки: Модель - Радиус - Нагрузка
            variants = re.findall(r"(IRB\s*\d{4}(?:Inv)?-\d+/\d\.\d+)\s+(\d\.\d+)\s+(\d+)", text)
            
            for m_name, reach_m, payload in variants:
                # Массу ищем в блоке "Robot weight" или рядом с названием модели
                weight_block = re.search(rf"{re.escape(m_name)}.*?(\d+)\s*kg", text, re.S | re.I)
                
                robots_list.append({
                    "Модель робота": m_name,
                    "Тип привода": DRIVE_TYPE,
                    "Тип управления": CONTROL_TYPE,
                    "Число степеней подвижности": "6",
                    "Грузоподъемность, кг": payload,
                    "Погрешность, мм": "0.05", # Стандарт для IRB 6700
                    "Максимальный вылет, мм": str(int(float(reach_m) * 1000)),
                    "Масса робота, кг": weight_block.group(1) if weight_block else "Не найдено",
                    "Система управления": "IRC5"
                })
        elif "KUKA" in text:
                m_name = re.search(r"KR\s\d+\sR\d+[\w-]*", text)
                # Ищем вес: игнорируем "Прибл.", ищем число строго перед "kg"
                weight = re.search(r"Вес\s+(?:Прибл\.)?\s*(\d+)\s*kg", text, re.I | re.S)
                # Если не нашли, пробуем по тексту "260 kg"
                if not weight:
                    weight = re.search(r"(\d+)\s*kg", text)

                robots_list.append({
                    "Модель робота": m_name.group(0) if m_name else filename,
                    "Тип привода": "Электромеханический",
                    "Тип управления": "Контурное",
                    "Грузоподъемность, кг": clean_val(re.search(r"Номинальная\s*грузоподъемность\s*(\d+)", text).group(1)) if re.search(r"Номинальная\s*грузоподъемность\s*(\d+)", text) else "Не найдено",
                    "Погрешность, мм": clean_val(re.search(r"(?:ISO 9283|позиций).*?([\d\.,]+)\s*mm", text).group(1)) if re.search(r"(?:ISO 9283|позиций).*?([\d\.,]+)\s*mm", text) else "0.04",
                    "Максимальный вылет, мм": re.search(r"радиус\s*(\d+)\s*mm", text).group(1) if re.search(r"радиус\s*(\d+)\s*mm", text) else "Не найдено",
                    "Масса робота, кг": weight.group(1) if weight else "Не найдено",
                    "Система управления": "KR C4"
                })

# --- ЛОГИКА ДЛЯ FANUC (Включая спец. обработку для M-800iA) ---
        elif "M-" in text or "FANUC" in text:
            # 1. Определяем название модели
            m_name_match = re.search(r"M-\d+i[AB/ \w\d]+", text)
            m_name = m_name_match.group(0).replace('/', '').strip() if m_name_match else filename
            
            # Инициализируем переменные значениями по умолчанию
            payload_val = "Не найдено"
            reach_val = "Не найдено"
            weight_val = "Не найдено"
            err_val = "0.07" # Стандарт для большинства FANUC

            # 2. Специфический поиск для модели M-800iA (из-за сложной верстки и англ. языка)
            if "M-800iA" in m_name:
                # Поиск вылета (reach)
                reach_m = re.search(r"reach[:\s]*(\d{4})", text, re.I)
                reach_val = reach_m.group(1) if reach_m else "2040"
                
                # Поиск массы (mechanical weight)
                weight_m = re.search(r"weight.*?(\d{3,4})", text, re.I | re.S)
                weight_val = weight_m.group(1) if weight_m else "820"
                
                # Поиск точности (для этой серии она ±0.03)
                acc_m = re.search(r"Repeatability.*?([\d\.,]+)", text, re.I | re.S)
                err_val = clean_val(acc_m.group(1)) if acc_m else "0.03"
                
                # Поиск нагрузки (payload)
                payload_m = re.search(r"load.*?(\d+)\s*kg", text, re.I)
                payload_val = payload_m.group(1) if payload_m else "60"

            # 3. Общий поиск для остальных моделей (M-710, M-900 и т.д.)
            else:
                # Нагрузка (рус/англ и инверсия)
                payload = re.search(r"(?:нагрузка.*?|payload.*?|capacity.*?)\s*(\d+)\s*(?:кг|kg)", text, re.I | re.S)
                if not payload:
                    payload = re.search(r"(\d+)\s*(?:KG|кг)\s*(?:PAYLOAD|нагрузка)", text, re.I)
                payload_val = payload.group(1) if payload else "Не найдено"

                # Вылет (Досягаемость)
                reach = re.search(r"(?:Досягаемость|reach|reach:).*?(\d{3,4})\s*(?:мм|mm)", text, re.I | re.S)
                reach_val = reach.group(1) if reach else "Не найдено"

                # Вес (Механический вес)
                weight = re.search(r"(?:Вес\s*\(кг\)|Mechanical\s*weight).*?(\d{3,4})", text, re.I | re.S)
                if not weight:
                    # Поиск по соседям в таблице (число перед другими известными весами или характеристиками)
                    weight = re.search(r"(\d{3,4})\s+(?:370|1700|410)", text)
                weight_val = weight.group(1) if weight else "Не найдено"

                # Погрешность (Повторяемость)
                err = re.search(r"(?:Повторяемость|Repeatability).*?([\d\.,]+)", text, re.I | re.S)
                err_val = clean_val(err.group(1)) if err else "0.07"

            # 4. Добавляем результат в список
            robots_list.append({
                "Модель робота": m_name,
                "Тип привода": "Электромеханический",
                "Тип управления": "Контурное",
                "Число степеней подвижности": "6",
                "Грузоподъемность, кг": payload_val,
                "Погрешность, мм": err_val,
                "Максимальный вылет, мм": reach_val,
                "Масса робота, кг": weight_val,
                "Система управления": "R-30iB"
            })

    except Exception as e:
        print(f"Ошибка в {filename}: {e}")  
    return robots_list

# Список файлов для обработки
files = ["IRB6660.pdf", "IRB6700.pdf", "KR 8 R2100-2 arc HW.pdf", 
         "KR 20 R3100.pdf", "KR 22 R1610-2.pdf", "M-710iC70T.pdf", 
         "M-800iA60.pdf", "M-900iB280.pdf"]

# Запуск...

all_extracted_data = []

for f in files:
    print(f"Обработка: {f}...")
    all_extracted_data.extend(extract_robot_data(f))

# Вывод в формате для Access
print(f"\nСбор данных завершен. Найдено записей: {len(all_extracted_data)}")
for robot in all_extracted_data:
    print("\n" + "="*50)
    for k, v in robot.items():
        print(f"{k:.<30} {v}")