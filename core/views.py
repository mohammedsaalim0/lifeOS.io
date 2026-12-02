from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from diet.models import MealEntry
from diet.views import _serialize_meal
from exercise.models import ExerciseSession
from exercise.views import _serialize_session
from work.models import WorkTask
from work.views import _serialize_task
from .reports import build_daily_report_html
from .services import (
    build_day_breakdown,
    compute_chart_series,
    compute_section_stats,
    get_period_bounds,
    sync_all_user_daily_records,
    sync_daily_record,
)
from .utils import parse_date_value, parse_json_body


@login_required
def dashboard_view(request):
    today = timezone.localdate()
    stats = compute_section_stats(request.user, today, today)
    return render(request, 'core/dashboard.html', {
        'today': today.isoformat(),
        'initial_stats': stats,
    })


@login_required
@never_cache
@require_GET
def dashboard_stats_api(request):
    now = timezone.now()
    period = request.GET.get('period', 'daily')
    ref_date = parse_date_value(request.GET.get('date'), default=timezone.localdate())
    if ref_date is None:
        return JsonResponse({'error': 'Invalid date parameter.'}, status=400)

    if period == 'all':
        stats = compute_section_stats(request.user)
        start_date, end_date = ref_date, ref_date
    else:
        start_date, end_date = get_period_bounds(period, ref_date)
        stats = compute_section_stats(request.user, start_date, end_date)

    granularity = request.GET.get('granularity', period if period in ('daily', 'weekly', 'monthly') else 'daily')
    series = compute_chart_series(request.user, granularity=granularity, reference_date=ref_date)

    meals = MealEntry.objects.filter(user=request.user, scheduled_date=ref_date)
    sessions = ExerciseSession.objects.select_related('routine').filter(user=request.user, scheduled_date=ref_date)
    tasks = WorkTask.objects.filter(user=request.user, scheduled_date=ref_date)

    agenda = []
    for m in meals:
        item = _serialize_meal(m)
        item['section'] = 'diet'
        item['subtitle'] = f"{item['meal_type_label']} • {item['calories']} kcal"
        agenda.append(item)
    for s in sessions:
        item = _serialize_session(s)
        item['section'] = 'exercise'
        item['subtitle'] = f"{item['category_label']} • {item['duration_minutes']} min"
        agenda.append(item)
    for t in tasks:
        item = _serialize_task(t, now=now)
        item['section'] = 'work'
        item['subtitle'] = f"{item['priority_label']} • {item['category']}"
        agenda.append(item)

    agenda.sort(key=lambda x: (x['is_completed'], x['start']))

    due_reminders = [
        _serialize_task(t, now=now)
        for t in WorkTask.objects.filter(
            user=request.user,
            is_completed=False,
            reminder_at__isnull=False,
            reminder_at__lte=now,
        )
    ]

    return JsonResponse({
        'period': period,
        'date': ref_date.isoformat(),
        'start_date': start_date.isoformat(),
        'end_date': end_date.isoformat(),
        'stats': stats,
        'series': series,
        'agenda': agenda,
        'due_reminders': due_reminders,
    })


@login_required
def daily_records_view(request):
    today = timezone.localdate()
    return render(request, 'core/daily_records.html', {
        'today': today.isoformat(),
    })


@login_required
@never_cache
@require_GET
def daily_records_api(request):
    ref_date = parse_date_value(request.GET.get('date'), default=timezone.localdate())
    if ref_date is None:
        return JsonResponse({'error': 'Invalid date parameter.'}, status=400)

    records = sync_all_user_daily_records(request.user)
    selected_record = next((r for r in records if r.record_date == ref_date), None)
    if selected_record is None:
        selected_record, breakdown = sync_daily_record(request.user, ref_date)
    else:
        breakdown = build_day_breakdown(request.user, ref_date)

    history = [
        {
            'date': r.record_date.isoformat(),
            'day_name': r.record_date.strftime('%a, %b %d, %Y'),
            'overall_percentage': r.overall_percentage,
            'overall_completed': r.overall_completed,
            'overall_total': r.overall_total,
            'diet_percentage': r.diet_percentage,
            'exercise_percentage': r.exercise_percentage,
            'work_percentage': r.work_percentage,
            'missed_count': len(r.missed_items or []),
            'has_note': bool(r.reflection_note.strip()),
        }
        for r in records
    ]

    return JsonResponse({
        'date': ref_date.isoformat(),
        'history': history,
        'selected': {
            'date': ref_date.isoformat(),
            'date_display': ref_date.strftime('%A, %b %d, %Y'),
            'stats': breakdown['stats'],
            'missed_items': breakdown['missed_items'],
            'completed_items': breakdown['completed_items'],
            'reflection_note': selected_record.reflection_note,
        },
    })


@login_required
@require_POST
def save_daily_note_api(request):
    data, err = parse_json_body(request)
    if err:
        return err
    target_date = parse_date_value(data.get('date'), default=timezone.localdate())
    if target_date is None:
        return JsonResponse({'error': 'Valid date (YYYY-MM-DD) is required.'}, status=400)
    note = str(data.get('reflection_note', '')).strip()
    record, _ = sync_daily_record(request.user, target_date, reflection_note=note)
    return JsonResponse({'saved': True, 'date': record.record_date.isoformat(), 'reflection_note': record.reflection_note})


@login_required
@never_cache
@require_GET
def download_daily_report(request):
    target_date = parse_date_value(request.GET.get('date'), default=timezone.localdate())
    if target_date is None:
        return JsonResponse({'error': 'Invalid date parameter.'}, status=400)
    html_report = build_daily_report_html(request.user, target_date)
    response = HttpResponse(html_report, content_type='text/html; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="lifeos-daily-report-{target_date.isoformat()}.html"'
    return response
