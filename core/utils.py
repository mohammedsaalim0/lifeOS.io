import json
from datetime import date, datetime, time
from django.http import JsonResponse
from django.utils import timezone


def parse_json_body(request):
    """Safely parse JSON request body, returning (data, error_response)."""
    try:
        raw = request.body.decode('utf-8') if request.body else '{}'
        data = json.loads(raw or '{}')
        if not isinstance(data, dict):
            return None, JsonResponse({'error': 'Expected a JSON object.'}, status=400)
        return data, None
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, JsonResponse({'error': 'Invalid JSON payload.'}, status=400)


def parse_date_value(value, default=None):
    """Parse YYYY-MM-DD string into a date object."""
    if not value:
        return default
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def parse_time_value(value):
    """Parse HH:MM or HH:MM:SS string into a time object."""
    if not value:
        return None
    if isinstance(value, time):
        return value
    raw = str(value).strip()
    for fmt in ('%H:%M:%S', '%H:%M'):
        try:
            return datetime.strptime(raw, fmt).time()
        except ValueError:
            continue
    return None


def parse_datetime_value(value):
    """Parse ISO datetime string (e.g. from datetime-local input) into aware datetime."""
    if not value:
        return None
    if isinstance(value, datetime):
        return timezone.make_aware(value) if timezone.is_naive(value) else value
    raw = str(value).strip()
    try:
        dt = datetime.fromisoformat(raw.replace('Z', '+00:00'))
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt, timezone.get_current_timezone())
        return dt
    except ValueError:
        return None


def parse_non_negative_int(value, default=0, maximum=100000):
    """Coerce value to a bounded non-negative integer."""
    if value in (None, ''):
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    if parsed < 0 or parsed > maximum:
        return None
    return parsed
