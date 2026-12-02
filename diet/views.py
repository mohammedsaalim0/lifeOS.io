from datetime import datetime, timedelta
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from accounts.models import UserProfile
from core.services import compute_chart_series, compute_section_stats, get_period_bounds
from core.utils import (
    parse_date_value,
    parse_json_body,
    parse_non_negative_int,
    parse_time_value,
)
from .models import MealEntry


MEAL_COLORS = {
    MealEntry.MEAL_BREAKFAST: '#f59e0b',
    MealEntry.MEAL_LUNCH: '#10b981',
    MealEntry.MEAL_DINNER: '#6366f1',
    MealEntry.MEAL_SNACK: '#ec4899',
}


def _serialize_meal(entry: MealEntry) -> dict:
    eff_time = entry.effective_time()
    start_dt = datetime.combine(entry.scheduled_date, eff_time)
    end_dt = start_dt + timedelta(minutes=30)
    color = MEAL_COLORS.get(entry.meal_type, '#10b981')
    return {
        'id': entry.id,
        'title': entry.title,
        'meal_type': entry.meal_type,
        'meal_type_label': entry.get_meal_type_display(),
        'scheduled_date': entry.scheduled_date.isoformat(),
        'scheduled_time': entry.scheduled_time.strftime('%H:%M') if entry.scheduled_time else '',
        'calories': entry.calories,
        'protein_grams': entry.protein_grams,
        'carbs_grams': entry.carbs_grams,
        'fat_grams': entry.fat_grams,
        'notes': entry.notes,
        'is_completed': entry.is_completed,
        # FullCalendar properties
        'start': start_dt.isoformat(),
        'end': end_dt.isoformat(),
        'backgroundColor': '#198754' if entry.is_completed else color,
        'borderColor': '#198754' if entry.is_completed else color,
        'classNames': ['fc-event-completed'] if entry.is_completed else [],
    }


@login_required
def diet_home(request):
    today = timezone.localdate()
    profile = UserProfile.for_user(request.user)
    stats = compute_section_stats(request.user, today, today)
    return render(request, 'diet/diet_tracker.html', {
        'today': today.isoformat(),
        'meal_choices': MealEntry.MEAL_CHOICES,
        'profile': profile,
        'initial_stats': stats['diet'],
    })


@login_required
@never_cache
@require_GET
def meal_events_api(request):
    start_date = parse_date_value(request.GET.get('start'))
    end_date = parse_date_value(request.GET.get('end'))
    qs = MealEntry.objects.filter(user=request.user)
    if start_date and end_date:
        qs = qs.filter(scheduled_date__range=(start_date, end_date))
    meal_type = request.GET.get('meal_type', '').strip()
    if meal_type:
        qs = qs.filter(meal_type=meal_type)
    status = request.GET.get('status', '').strip()
    if status == 'completed':
        qs = qs.filter(is_completed=True)
    elif status == 'pending':
        qs = qs.filter(is_completed=False)
    query = request.GET.get('q', '').strip()
    if query:
        qs = qs.filter(Q(title__icontains=query) | Q(notes__icontains=query))

    return JsonResponse([_serialize_meal(m) for m in qs], safe=False)


@login_required
@never_cache
@require_GET
def meal_summary_api(request):
    period = request.GET.get('period', 'daily')
    ref_date = parse_date_value(request.GET.get('date'), default=timezone.localdate())
    if ref_date is None:
        return JsonResponse({'error': 'Invalid date parameter.'}, status=400)

    start_date, end_date = get_period_bounds(period, ref_date)
    qs = MealEntry.objects.filter(user=request.user, scheduled_date__range=(start_date, end_date))

    meal_type = request.GET.get('meal_type', '').strip()
    if meal_type:
        qs = qs.filter(meal_type=meal_type)
    status = request.GET.get('status', '').strip()
    if status == 'completed':
        qs = qs.filter(is_completed=True)
    elif status == 'pending':
        qs = qs.filter(is_completed=False)
    query = request.GET.get('q', '').strip()
    if query:
        qs = qs.filter(Q(title__icontains=query) | Q(notes__icontains=query))

    stats = compute_section_stats(request.user, start_date, end_date)
    granularity = request.GET.get('granularity', period if period in ('daily', 'weekly', 'monthly') else 'daily')
    series = compute_chart_series(request.user, granularity=granularity, reference_date=ref_date)

    return JsonResponse({
        'period': period,
        'start_date': start_date.isoformat(),
        'end_date': end_date.isoformat(),
        'stats': stats['diet'],
        'entries': [_serialize_meal(m) for m in qs],
        'series': series,
    })


def _validate_meal_payload(data: dict, existing: MealEntry | None = None):
    title = (data.get('title') if 'title' in data else (existing.title if existing else '')).strip()
    if not title:
        return None, JsonResponse({'error': 'Meal title is required.'}, status=400)

    meal_type = data.get('meal_type', existing.meal_type if existing else MealEntry.MEAL_BREAKFAST)
    valid_types = {c[0] for c in MealEntry.MEAL_CHOICES}
    if meal_type not in valid_types:
        return None, JsonResponse({'error': 'Invalid meal type.'}, status=400)

    sched_date = parse_date_value(
        data.get('scheduled_date'),
        default=existing.scheduled_date if existing else None,
    )
    if sched_date is None:
        return None, JsonResponse({'error': 'Valid scheduled_date (YYYY-MM-DD) is required.'}, status=400)

    sched_time = existing.scheduled_time if existing else None
    if 'scheduled_time' in data:
        raw_time = data.get('scheduled_time')
        if raw_time in ('', None):
            sched_time = None
        else:
            sched_time = parse_time_value(raw_time)
            if sched_time is None:
                return None, JsonResponse({'error': 'Invalid scheduled_time format (HH:MM).'}, status=400)

    calories = parse_non_negative_int(
        data.get('calories', existing.calories if existing else 0),
        default=0,
        maximum=20000,
    )
    protein = parse_non_negative_int(
        data.get('protein_grams', existing.protein_grams if existing else 0),
        default=0,
        maximum=2000,
    )
    carbs = parse_non_negative_int(
        data.get('carbs_grams', existing.carbs_grams if existing else 0),
        default=0,
        maximum=2000,
    )
    fat = parse_non_negative_int(
        data.get('fat_grams', existing.fat_grams if existing else 0),
        default=0,
        maximum=2000,
    )
    if None in (calories, protein, carbs, fat):
        return None, JsonResponse({'error': 'Nutrition numbers must be valid non-negative integers.'}, status=400)

    notes = (data.get('notes') if 'notes' in data else (existing.notes if existing else '')).strip()
    return {
        'title': title,
        'meal_type': meal_type,
        'scheduled_date': sched_date,
        'scheduled_time': sched_time,
        'calories': calories,
        'protein_grams': protein,
        'carbs_grams': carbs,
        'fat_grams': fat,
        'notes': notes,
    }, None


@login_required
@require_POST
def meal_create_api(request):
    data, err = parse_json_body(request)
    if err:
        return err
    cleaned, err = _validate_meal_payload(data)
    if err:
        return err
    is_completed = bool(data.get('is_completed', False))
    entry = MealEntry.objects.create(
        user=request.user,
        is_completed=is_completed,
        completed_at=timezone.now() if is_completed else None,
        **cleaned,
    )
    return JsonResponse({'entry': _serialize_meal(entry)}, status=201)


@login_required
@require_POST
def meal_update_api(request, pk: int):
    entry = get_object_or_404(MealEntry, pk=pk, user=request.user)
    data, err = parse_json_body(request)
    if err:
        return err
    cleaned, err = _validate_meal_payload(data, existing=entry)
    if err:
        return err
    for field, val in cleaned.items():
        setattr(entry, field, val)
    if 'is_completed' in data:
        new_completed = bool(data.get('is_completed'))
        if new_completed != entry.is_completed:
            entry.is_completed = new_completed
            entry.completed_at = timezone.now() if new_completed else None
    entry.save()
    return JsonResponse({'entry': _serialize_meal(entry)})


@login_required
@require_POST
def meal_toggle_api(request, pk: int):
    entry = get_object_or_404(MealEntry, pk=pk, user=request.user)
    entry.is_completed = not entry.is_completed
    entry.completed_at = timezone.now() if entry.is_completed else None
    entry.save(update_fields=['is_completed', 'completed_at', 'updated_at'])
    return JsonResponse({'entry': _serialize_meal(entry)})


@login_required
@require_POST
def meal_delete_api(request, pk: int):
    entry = get_object_or_404(MealEntry, pk=pk, user=request.user)
    entry.delete()
    return JsonResponse({'deleted': True, 'id': pk})


@login_required
@require_POST
def diet_goals_api(request):
    data, err = parse_json_body(request)
    if err:
        return err
    profile = UserProfile.for_user(request.user)
    cal = parse_non_negative_int(data.get('daily_calorie_goal', profile.daily_calorie_goal), default=2000, maximum=15000)
    pro = parse_non_negative_int(data.get('daily_protein_goal', profile.daily_protein_goal), default=120, maximum=1000)
    carb = parse_non_negative_int(data.get('daily_carbs_goal', profile.daily_carbs_goal), default=220, maximum=1500)
    fat = parse_non_negative_int(data.get('daily_fat_goal', profile.daily_fat_goal), default=65, maximum=500)
    if None in (cal, pro, carb, fat):
        return JsonResponse({'error': 'Invalid goal values.'}, status=400)
    profile.daily_calorie_goal = cal or 2000
    profile.daily_protein_goal = pro or 120
    profile.daily_carbs_goal = carb or 220
    profile.daily_fat_goal = fat or 65
    profile.save()
    return JsonResponse({
        'daily_calorie_goal': profile.daily_calorie_goal,
        'daily_protein_goal': profile.daily_protein_goal,
        'daily_carbs_goal': profile.daily_carbs_goal,
        'daily_fat_goal': profile.daily_fat_goal,
    })
