import calendar
from datetime import date, timedelta
from django.db.models import Sum
from django.utils import timezone

from accounts.models import UserProfile
from core.models import DailyRecord
from diet.models import MealEntry
from exercise.models import ExerciseSession
from work.models import WorkTask


def calc_completion_rate(completed: int, total: int) -> float:
    """Return completion percentage rounded to one decimal place."""
    if total <= 0:
        return 0.0
    return round((completed / total) * 100.0, 1)


def get_period_bounds(period: str, reference_date: date | None = None) -> tuple[date, date]:
    """Return (start_date, end_date) for 'daily', 'weekly', 'monthly', or 'all'."""
    ref = reference_date or timezone.localdate()
    if period == 'daily':
        return ref, ref
    if period == 'weekly':
        start = ref - timedelta(days=ref.weekday())
        end = start + timedelta(days=6)
        return start, end
    if period == 'monthly':
        last_day = calendar.monthrange(ref.year, ref.month)[1]
        return date(ref.year, ref.month, 1), date(ref.year, ref.month, last_day)
    return date(1970, 1, 1), date(2999, 12, 31)


def compute_section_stats(user, start_date: date | None = None, end_date: date | None = None) -> dict:
    """Compute per-section and combined overall statistics for a user and optional date range."""
    now = timezone.now()

    meals_qs = MealEntry.objects.filter(user=user)
    workouts_qs = ExerciseSession.objects.filter(user=user)
    tasks_qs = WorkTask.objects.filter(user=user)

    if start_date and end_date:
        meals_qs = meals_qs.filter(scheduled_date__range=(start_date, end_date))
        workouts_qs = workouts_qs.filter(scheduled_date__range=(start_date, end_date))
        tasks_qs = tasks_qs.filter(scheduled_date__range=(start_date, end_date))

    # Diet stats
    diet_total = meals_qs.count()
    diet_completed_qs = meals_qs.filter(is_completed=True)
    diet_completed = diet_completed_qs.count()
    diet_totals_agg = meals_qs.aggregate(calories=Sum('calories'))
    diet_done_agg = diet_completed_qs.aggregate(
        calories=Sum('calories'),
        protein=Sum('protein_grams'),
        carbs=Sum('carbs_grams'),
        fat=Sum('fat_grams'),
    )

    # Exercise stats
    exercise_total = workouts_qs.count()
    exercise_completed_qs = workouts_qs.filter(is_completed=True)
    exercise_completed = exercise_completed_qs.count()
    exercise_all_agg = workouts_qs.aggregate(duration=Sum('duration_minutes'))
    exercise_done_agg = exercise_completed_qs.aggregate(
        duration=Sum('duration_minutes'),
        calories=Sum('calories_burned'),
    )

    # Work stats
    work_tasks = list(tasks_qs)
    work_total = len(work_tasks)
    work_completed = 0
    work_overdue = 0
    work_pending = 0
    reminders_due = 0
    for task in work_tasks:
        st = task.get_status(now=now)
        if st == WorkTask.STATUS_COMPLETED:
            work_completed += 1
        elif st == WorkTask.STATUS_OVERDUE:
            work_overdue += 1
        else:
            work_pending += 1
        if task.reminder_at and not task.is_completed and task.reminder_at <= now:
            reminders_due += 1

    overall_total = diet_total + exercise_total + work_total
    overall_completed = diet_completed + exercise_completed + work_completed

    profile = UserProfile.for_user(user)

    return {
        'diet': {
            'total': diet_total,
            'completed': diet_completed,
            'pending': diet_total - diet_completed,
            'percentage': calc_completion_rate(diet_completed, diet_total),
            'calories_total': diet_totals_agg['calories'] or 0,
            'calories_completed': diet_done_agg['calories'] or 0,
            'protein_completed': diet_done_agg['protein'] or 0,
            'carbs_completed': diet_done_agg['carbs'] or 0,
            'fat_completed': diet_done_agg['fat'] or 0,
            'calorie_goal': profile.daily_calorie_goal,
            'protein_goal': profile.daily_protein_goal,
            'carbs_goal': profile.daily_carbs_goal,
            'fat_goal': profile.daily_fat_goal,
        },
        'exercise': {
            'total': exercise_total,
            'completed': exercise_completed,
            'pending': exercise_total - exercise_completed,
            'percentage': calc_completion_rate(exercise_completed, exercise_total),
            'duration_total': exercise_all_agg['duration'] or 0,
            'duration_completed': exercise_done_agg['duration'] or 0,
            'calories_burned': exercise_done_agg['calories'] or 0,
            'duration_goal': profile.daily_workout_minutes_goal,
        },
        'work': {
            'total': work_total,
            'completed': work_completed,
            'pending': work_pending,
            'overdue': work_overdue,
            'reminders_due': reminders_due,
            'percentage': calc_completion_rate(work_completed, work_total),
            'daily_goal': profile.daily_work_tasks_goal,
        },
        'overall': {
            'total': overall_total,
            'completed': overall_completed,
            'pending': overall_total - overall_completed,
            'percentage': calc_completion_rate(overall_completed, overall_total),
        },
    }


def _month_shift(year: int, month: int, delta: int) -> tuple[int, int]:
    idx = (year * 12 + (month - 1)) + delta
    return idx // 12, (idx % 12) + 1


def compute_chart_series(user, granularity: str = 'daily', reference_date: date | None = None) -> list[dict]:
    """Return time-series statistics for 'daily' (7 days), 'weekly' (6 weeks), or 'monthly' (6 months)."""
    ref = reference_date or timezone.localdate()
    buckets: list[tuple[str, date, date]] = []

    if granularity == 'monthly':
        for offset in range(-5, 1):
            yr, mo = _month_shift(ref.year, ref.month, offset)
            last_day = calendar.monthrange(yr, mo)[1]
            start = date(yr, mo, 1)
            end = date(yr, mo, last_day)
            buckets.append((start.strftime('%b %Y'), start, end))
    elif granularity == 'weekly':
        week_start = ref - timedelta(days=ref.weekday())
        for offset in range(-5, 1):
            start = week_start + timedelta(weeks=offset)
            end = start + timedelta(days=6)
            buckets.append((f'{start.strftime("%b %d")}', start, end))
    else:
        # Daily: 7-day window ending on ref (or current week)
        for offset in range(-6, 1):
            day = ref + timedelta(days=offset)
            buckets.append((day.strftime('%a %d'), day, day))

    series = []
    for label, start, end in buckets:
        stats = compute_section_stats(user, start, end)
        series.append({
            'label': label,
            'start_date': start.isoformat(),
            'end_date': end.isoformat(),
            'overall_pct': stats['overall']['percentage'],
            'overall_completed': stats['overall']['completed'],
            'overall_total': stats['overall']['total'],
            'diet_pct': stats['diet']['percentage'],
            'diet_completed': stats['diet']['completed'],
            'diet_total': stats['diet']['total'],
            'calories_completed': stats['diet']['calories_completed'],
            'exercise_pct': stats['exercise']['percentage'],
            'exercise_completed': stats['exercise']['completed'],
            'exercise_total': stats['exercise']['total'],
            'exercise_minutes': stats['exercise']['duration_completed'],
            'work_pct': stats['work']['percentage'],
            'work_completed': stats['work']['completed'],
            'work_total': stats['work']['total'],
            'work_overdue': stats['work']['overdue'],
        })
    return series


def build_day_breakdown(user, target_date: date) -> dict:
    """Build exact statistics plus completed and missed item lists for a single date."""
    now = timezone.now()
    stats = compute_section_stats(user, target_date, target_date)

    missed_items = []
    completed_items = []

    for m in MealEntry.objects.filter(user=user, scheduled_date=target_date):
        entry = {
            'section': 'Diet',
            'badge': m.get_meal_type_display(),
            'title': m.title,
            'detail': f'{m.calories} kcal (P:{m.protein_grams}g C:{m.carbs_grams}g F:{m.fat_grams}g)',
            'time': m.scheduled_time.strftime('%H:%M') if m.scheduled_time else '',
            'status': 'completed' if m.is_completed else 'missed',
        }
        (completed_items if m.is_completed else missed_items).append(entry)

    for s in ExerciseSession.objects.filter(user=user, scheduled_date=target_date):
        entry = {
            'section': 'Exercise',
            'badge': s.get_category_display(),
            'title': s.title,
            'detail': f'{s.duration_minutes} min • {s.calories_burned} kcal • {s.get_intensity_display()}',
            'time': s.scheduled_time.strftime('%H:%M') if s.scheduled_time else '',
            'status': 'completed' if s.is_completed else 'missed',
        }
        (completed_items if s.is_completed else missed_items).append(entry)

    for t in WorkTask.objects.filter(user=user, scheduled_date=target_date):
        task_status = t.get_status(now=now)
        entry = {
            'section': 'Work',
            'badge': f'{t.get_priority_display()} • {t.category or "General"}',
            'title': t.title,
            'detail': t.description or (f'Deadline: {timezone.localtime(t.deadline).strftime("%b %d %H:%M")}' if t.deadline else 'Scheduled work task'),
            'time': t.scheduled_time.strftime('%H:%M') if t.scheduled_time else '',
            'status': 'completed' if t.is_completed else ('overdue' if task_status == WorkTask.STATUS_OVERDUE else 'missed'),
        }
        (completed_items if t.is_completed else missed_items).append(entry)

    return {
        'date': target_date,
        'stats': stats,
        'missed_items': missed_items,
        'completed_items': completed_items,
    }


def sync_daily_record(user, target_date: date, reflection_note: str | None = None) -> tuple[DailyRecord, dict]:
    """Persist or refresh the DailyRecord snapshot for user and target_date."""
    breakdown = build_day_breakdown(user, target_date)
    st = breakdown['stats']
    defaults = {
        'overall_total': st['overall']['total'],
        'overall_completed': st['overall']['completed'],
        'overall_percentage': st['overall']['percentage'],
        'diet_total': st['diet']['total'],
        'diet_completed': st['diet']['completed'],
        'diet_percentage': st['diet']['percentage'],
        'calories_consumed': st['diet']['calories_completed'],
        'exercise_total': st['exercise']['total'],
        'exercise_completed': st['exercise']['completed'],
        'exercise_percentage': st['exercise']['percentage'],
        'workout_minutes': st['exercise']['duration_completed'],
        'work_total': st['work']['total'],
        'work_completed': st['work']['completed'],
        'work_overdue': st['work']['overdue'],
        'work_percentage': st['work']['percentage'],
        'missed_items': breakdown['missed_items'],
    }
    if reflection_note is not None:
        defaults['reflection_note'] = reflection_note

    record, _ = DailyRecord.objects.update_or_create(
        user=user,
        record_date=target_date,
        defaults=defaults,
    )
    return record, breakdown


def sync_all_user_daily_records(user) -> list[DailyRecord]:
    """Discover all dates with activity or saved records and sync persistent DailyRecord rows."""
    dates = set()
    dates.update(MealEntry.objects.filter(user=user).values_list('scheduled_date', flat=True))
    dates.update(ExerciseSession.objects.filter(user=user).values_list('scheduled_date', flat=True))
    dates.update(WorkTask.objects.filter(user=user).values_list('scheduled_date', flat=True))
    dates.update(DailyRecord.objects.filter(user=user).values_list('record_date', flat=True))

    for d in sorted(dates, reverse=True):
        sync_daily_record(user, d)

    return list(DailyRecord.objects.filter(user=user).order_by('-record_date'))

