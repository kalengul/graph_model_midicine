import json
import os
import threading
from datetime import datetime
from xml.etree import ElementTree as ET
import logging
import re

from django.conf import settings

from logging_system.models import SystemState
from drugs.models import Drug

# --- настройки по умолчанию ---------------------------------------------------
LOG_DIR = settings.LOG_DIR
LOG_PATH = os.path.join(LOG_DIR, 'drug_report.logs')

ALLOWED_COMMENTS = {'Всё верно', 'Причина некорректности'}

_log_lock = threading.Lock()


class ValidationError(Exception):
    """Ошибка валидации входных данных."""
    pass


# --- проверка наличия препаратов ----------------------------------------------

class DrugNotFoundError(Exception):
    """Один или несколько препаратов не найдены в БД."""

    def __init__(self, missing: list[str], found: dict[int, str] | None = None):
        self.missing = missing
        self.found = found or {}
        super().__init__(f'Не найдены препараты: {missing}')

def _normalize_drug_name(name: str) -> str:
    """Нижний регистр, схлопывание пробелов, обрезка по краям."""
    return re.sub(r"\s+", " ", name.lower()).strip()

def resolve_drug_ids(drug_names: list[str]) -> dict[int, str]:
    """
    Проверяет, что все препараты есть в БД (по drug_name__iexact).

    Названия нормализуются перед поиском:
    - приведение к нижнему регистру
    - удаление пробелов в начале и в конце
    - схлопывание множественных пробелов внутри

    Args:
        drug_names: список названий препаратов (из сериализатора).

    Returns:
        {drug_id: drug_name} для всех найденных.

    Raises:
        DrugNotFoundError: если хотя бы один препарат не найден.
            В exc.missing — список ненайденных (в исходном виде, как передал пользователь),
            в exc.found — частично найденные.
    """
    found: dict[int, str] = {}
    missing: list[str] = []
    seen_ids: set[int] = set()

    for name in drug_names:
        normalized = _normalize_drug_name(name)
        drug = Drug.objects.filter(drug_name__iexact=normalized).first()
        if drug is None:
            missing.append(name)  # исходное имя — понятнее пользователю
        elif drug.id not in seen_ids:
            seen_ids.add(drug.id)
            found[drug.id] = drug.drug_name

    if missing:
        raise DrugNotFoundError(missing, found=found)

    return found

# --- настройка логгера для записи в .logs -------------------------------------

logger = logging.getLogger('drug_report')
logger.setLevel(logging.INFO)

if not logger.handlers:
    os.makedirs(os.path.dirname(LOG_PATH) or '.', exist_ok=True)
    file_handler = logging.FileHandler(LOG_PATH, mode='a', encoding='utf-8')
    formatter = logging.Formatter('%(message)s')
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.propagate = False


# --- парсеры ------------------------------------------------------------------

def _dict_no_duplicates(pairs):
    """Хук для JSON, проверяющий дублирование ключей."""
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValidationError(f'Ключ "{k}" указан несколько раз')
        d[k] = v
    return d


def parse_json(body: bytes) -> dict:
    """Парсит JSON. Ключи: drugs, comment."""
    try:
        return json.loads(body.decode('utf-8'), object_pairs_hook=_dict_no_duplicates)
    except ValidationError as exc:
        raise exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValidationError(f'Некорректный JSON: {exc}')


def parse_xml(body: bytes) -> dict:
    """
    Парсит XML в dict с английскими ключами (drugs, comment).
    Ожидается строго один тег для каждого ключа.
    """
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        raise ValidationError(f'Некорректный XML: {exc}')

    # --- Проверка на дубликаты -----------------------------------------------
    if len(root.findall('Drugs')) > 1:
        raise ValidationError('Тег <Drugs> должен быть указан только один раз')
    if len(root.findall('Comment')) > 1:
        raise ValidationError('Тег <Comment> должен быть указан только один раз')

    # --- Drugs ---------------------------------------------------------------
    drugs: list[str] = []
    drugs_node = root.find('Drugs')
    if drugs_node is not None:
        strings = drugs_node.findall('string')
        if strings:
            drugs = [s.text.strip() for s in strings if s.text and s.text.strip()]
        elif drugs_node.text and drugs_node.text.strip():
            drugs = [drugs_node.text.strip()]

    # --- Comment -------------------------------------------------------------
    comment = None
    comment_node = root.find('Comment')
    if comment_node is not None and comment_node.text:
        comment = comment_node.text.strip()

    return {
        'drugs': drugs,
        'comment': comment,
    }


# --- запись в лог -------------------------------------------------------------

def _sanitize(value: str) -> str:
    """Убираем переводы строк, чтобы не ломать формат лога."""
    return str(value).replace('\n', ' ').replace('\r', ' ')


def write_log(user, drugs: list[str], comment: str) -> str:
    """
    Дописывает строку в .logs.
    Формат: timestamp | User: | Drugs: | Comment: | DrugsFile: | WeightsFile:
    """
    from logging_system.models import SystemState
    
    try:
        state = SystemState.get_current_state()
        drugs_file = state.drugs_file_name or "N/A"
        weights_file = state.weights_file_name or "N/A"
    except Exception:
        drugs_file = "N/A"
        weights_file = "N/A"

    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    username = getattr(user, 'username', 'Anonymous') if user and user.is_authenticated else 'Anonymous'
    drugs_str = str(drugs)
    comment_str = comment or "N/A"

    # Собираем части строго в заданном порядке (Rank убран)
    parts = [
        timestamp,
        f"User: {username}",
        f"Drugs: {drugs_str}",
        f"Comment: {comment_str}",
        f"DrugsFile: {drugs_file}",
        f"WeightsFile: {weights_file}"
    ]

    logger.info(" | ".join(parts))
    
    return " | ".join(parts)