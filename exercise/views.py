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
from .models import ExerciseSession, WorkoutRoutine


CATEGORY_COLORS = {
    WorkoutRoutine.CATEGORY_STRENGTH: '#3b82f6',
    WorkoutRoutine.CATEGORY_CARDIO: '#ef4444',
    WorkoutRoutine.CATEGORY_FLEXIBILITY: '#14b8a6',
    WorkoutRoutine.CATEGORY_HIIT: '#f97316',
    WorkoutRoutine.CATEGORY_SPORTS: '#8b5cf6',
    WorkoutRoutine.CATEGORY_OTHER: '#64748b',
}


def _serialize_routine(routine: WorkoutRoutine) -> dict:
    return {
        'id': routine.id,
        'name': routine.name,
        'category': routine.category,
        'category_label': routine.get_category_display(),
        'default_duration_minutes': routine.default_duration_minutes,
        'estimated_calories': routine.estimated_calories,
        'intensity': routine.intensity,
        'intensity_label': routine.get_intensity_display(),
        'exercises_description': routine.exercises_description,
    }


def _serialize_session(session: ExerciseSession) -> dict:
    eff_time = session.effective_time()
    start_dt = datetime.combine(session.scheduled_date, eff_time)
    end_dt = start_dt + timedelta(minutes=max(15, session.duration_minutes or 30))
    color = CATEGORY_COLORS.get(session.category, '#3b82f6')
    return {
        'id': session.id,
        'routine_id': session.routine_id,
        'routine_name': session.routine.name if session.routine else '',
        'title': session.title,
        'category': session.category,
        'category_label': session.get_category_display(),
        'scheduled_date': session.scheduled_date.isoformat(),
        'scheduled_time': session.scheduled_time.strftime('%H:%M') if session.scheduled_time else '',
        'duration_minutes': session.duration_minutes,
        'calories_burned': session.calories_burned,
        'intensity': session.intensity,
        'intensity_label': session.get_intensity_display(),
        'notes': session.notes,
        'is_completed': session.is_completed,
        # FullCalendar properties
        'start': start_dt.isoformat(),
        'end': end_dt.isoformat(),
        'backgroundColor': '#198754' if session.is_completed else color,
        'borderColor': '#198754' if session.is_completed else color,
        'classNames': ['fc-event-completed'] if session.is_completed else [],
    }


@login_required
def exercise_home(request):
    today = timezone.localdate()
    profile = UserProfile.for_user(request.user)
    stats = compute_section_stats(request.user, today, today)
    routines = WorkoutRoutine.objects.filter(user=request.user)
    return render(request, 'exercise/exercise_tracker.html', {
        'today': today.isoformat(),
        'category_choices': WorkoutRoutine.CATEGORY_CHOICES,
        'intensity_choices': WorkoutRoutine.INTENSITY_CHOICES,
        'routines': [_serialize_routine(r) for r in routines],
        'profile': profile,
        'initial_stats': stats['exercise'],
    })


def _apply_session_filters(qs, request):
    category = request.GET.get('category', '').strip()
    if category:
        qs = qs.filter(category=category)
    status = request.GET.get('status', '').strip()
    if status == 'completed':
        qs = qs.filter(is_completed=True)
    elif status == 'pending':
        qs = qs.filter(is_completed=False)
    query = request.GET.get('q', '').strip()
    if query:
        qs = qs.filter(Q(title__icontains=query) | Q(notes__icontains=query))
    return qs


@login_required
@never_cache
@require_GET
def exercise_events_api(request):
    start_date = parse_date_value(request.GET.get('start'))
    end_date = parse_date_value(request.GET.get('end'))
    qs = ExerciseSession.objects.select_related('routine').filter(user=request.user)
    if start_date and end_date:
        qs = qs.filter(scheduled_date__range=(start_date, end_date))
    qs = _apply_session_filters(qs, request)
    return JsonResponse([_serialize_session(s) for s in qs], safe=False)


@login_required
@never_cache
@require_GET
def exercise_summary_api(request):
    period = request.GET.get('period', 'daily')
    ref_date = parse_date_value(request.GET.get('date'), default=timezone.localdate())
    if ref_date is None:
        return JsonResponse({'error': 'Invalid date parameter.'}, status=400)

    start_date, end_date = get_period_bounds(period, ref_date)
    qs = ExerciseSession.objects.select_related('routine').filter(
        user=request.user,
        scheduled_date__range=(start_date, end_date),
    )
    qs = _apply_session_filters(qs, request)

    stats = compute_section_stats(request.user, start_date, end_date)
    granularity = request.GET.get('granularity', period if period in ('daily', 'weekly', 'monthly') else 'daily')
    series = compute_chart_series(request.user, granularity=granularity, reference_date=ref_date)
    routines = WorkoutRoutine.objects.filter(user=request.user)

    return JsonResponse({
        'period': period,
        'start_date': start_date.isoformat(),
        'end_date': end_date.isoformat(),
        'stats': stats['exercise'],
        'sessions': [_serialize_session(s) for s in qs],
        'routines': [_serialize_routine(r) for r in routines],
        'series': series,
    })


def _validate_routine_payload(data: dict, existing: WorkoutRoutine | None = None):
    name = (data.get('name') if 'name' in data else (existing.name if existing else '')).strip()
    if not name:
        return None, JsonResponse({'error': 'Routine name is required.'}, status=400)
    category = data.get('category', existing.category if existing else WorkoutRoutine.CATEGORY_STRENGTH)
    if category not in {c[0] for c in WorkoutRoutine.CATEGORY_CHOICES}:
        return None, JsonResponse({'error': 'Invalid category.'}, status=400)
    intensity = data.get('intensity', existing.intensity if existing else WorkoutRoutine.INTENSITY_MODERATE)
    if intensity not in {c[0] for c in WorkoutRoutine.INTENSITY_CHOICES}:
        return None, JsonResponse({'error': 'Invalid intensity.'}, status=400)
    duration = parse_non_negative_int(
        data.get('default_duration_minutes', existing.default_duration_minutes if existing else 45),
        default=45,
        maximum=600,
    )
    calories = parse_non_negative_int(
        data.get('estimated_calories', existing.estimated_calories if existing else 300),
        default=300,
        maximum=10000,
    )
    if duration is None or duration == 0 or calories is None:
        return None, JsonResponse({'error': 'Duration (>0) and calories must be valid numbers.'}, status=400)
    desc = (data.get('exercises_description') if 'exercises_description' in data else (existing.exercises_description if existing else '')).strip()
    return {
        'name': name,
        'category': category,
        'intensity': intensity,
        'default_duration_minutes': duration,
        'estimated_calories': calories,
        'exercises_description': desc,
    }, None


@login_required
@require_POST
def routine_create_api(request):
    data, err = parse_json_body(request)
    if err:
        return err
    cleaned, err = _validate_routine_payload(data)
    if err:
        return err
    routine = WorkoutRoutine.objects.create(user=request.user, **cleaned)
    return JsonResponse({'routine': _serialize_routine(routine)}, status=201)


@login_required
@require_POST
def routine_update_api(request, pk: int):
    routine = get_object_or_404(WorkoutRoutine, pk=pk, user=request.user)
    data, err = parse_json_body(request)
    if err:
        return err
    cleaned, err = _validate_routine_payload(data, existing=routine)
    if err:
        return err
    for field, val in cleaned.items():
        setattr(routine, field, val)
    routine.save()
    return JsonResponse({'routine': _serialize_routine(routine)})


@login_required
@require_POST
def routine_delete_api(request, pk: int):
    routine = get_object_or_404(WorkoutRoutine, pk=pk, user=request.user)
    routine.delete()
    return JsonResponse({'deleted': True, 'id': pk})


def _validate_session_payload(request, data: dict, existing: ExerciseSession | None = None):
    routine = existing.routine if existing else None
    if 'routine_id' in data:
        rid = data.get('routine_id')
        if rid in ('', None):
            routine = None
        else:
            routine = get_object_or_404(WorkoutRoutine, pk=rid, user=request.user)

    title = (data.get('title') if 'title' in data else (existing.title if existing else (routine.name if routine else ''))).strip()
    if not title:
        return None, JsonResponse({'error': 'Workout title is required.'}, status=400)

    category = data.get('category', existing.category if existing else (routine.category if routine else WorkoutRoutine.CATEGORY_STRENGTH))
    if category not in {c[0] for c in WorkoutRoutine.CATEGORY_CHOICES}:
        return None, JsonResponse({'error': 'Invalid workout category.'}, status=400)

    intensity = data.get('intensity', existing.intensity if existing else (routine.intensity if routine else WorkoutRoutine.INTENSITY_MODERATE))
    if intensity not in {c[0] for c in WorkoutRoutine.INTENSITY_CHOICES}:
        return None, JsonResponse({'error': 'Invalid intensity.'}, status=400)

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

    duration = parse_non_negative_int(
        data.get('duration_minutes', existing.duration_minutes if existing else (routine.default_duration_minutes if routine else 30)),
        default=30,
        maximum=600,
    )
    calories = parse_non_negative_int(
        data.get('calories_burned', existing.calories_burned if existing else (routine.estimated_calories if routine else 0)),
        default=0,
        maximum=10000,
    )
    if duration is None or duration == 0 or calories is None:
        return None, JsonResponse({'error': 'Duration (>0) and calories must be valid numbers.'}, status=400)

    notes = (data.get('notes') if 'notes' in data else (existing.notes if existing else (routine.exercises_description if routine else ''))).strip()

    return {
        'routine': routine,
        'title': title,
        'category': category,
        'intensity': intensity,
        'scheduled_date': sched_date,
        'scheduled_time': sched_time,
        'duration_minutes': duration,
        'calories_burned': calories,
        'notes': notes,
    }, None


@login_required
@require_POST
def session_create_api(request):
    data, err = parse_json_body(request)
    if err:
        return err
    cleaned, err = _validate_session_payload(request, data)
    if err:
        return err
    is_completed = bool(data.get('is_completed', False))
    session = ExerciseSession.objects.create(
        user=request.user,
        is_completed=is_completed,
        completed_at=timezone.now() if is_completed else None,
        **cleaned,
    )
    return JsonResponse({'session': _serialize_session(session)}, status=201)


@login_required
@require_POST
def session_update_api(request, pk: int):
    session = get_object_or_404(ExerciseSession, pk=pk, user=request.user)
    data, err = parse_json_body(request)
    if err:
        return err
    cleaned, err = _validate_session_payload(request, data, existing=session)
    if err:
        return err
    for field, val in cleaned.items():
        setattr(session, field, val)
    if 'is_completed' in data:
        new_completed = bool(data.get('is_completed'))
        if new_completed != session.is_completed:
            session.is_completed = new_completed
            session.completed_at = timezone.now() if new_completed else None
    session.save()
    return JsonResponse({'session': _serialize_session(session)})


@login_required
@require_POST
def session_toggle_api(request, pk: int):
    session = get_object_or_404(ExerciseSession, pk=pk, user=request.user)
    session.is_completed = not session.is_completed
    session.completed_at = timezone.now() if session.is_completed else None
    session.save(update_fields=['is_completed', 'completed_at', 'updated_at'])
    return JsonResponse({'session': _serialize_session(session)})


@login_required
@require_POST
def session_delete_api(request, pk: int):
    session = get_object_or_404(ExerciseSession, pk=pk, user=request.user)
    session.delete()
    return JsonResponse({'deleted': True, 'id': pk})
