import calendar
from collections import defaultdict
from datetime import date, timedelta
from django.db.models import Count, Q, Sum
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
    """Compute per-section and combined overall statistics using single-query aggregates."""
    now = timezone.now()
    today = timezone.localdate(now)

    meals_qs = MealEntry.objects.filter(user=user)
    workouts_qs = ExerciseSession.objects.filter(user=user)
    tasks_qs = WorkTask.objects.filter(user=user)

    if start_date and end_date:
        meals_qs = meals_qs.filter(scheduled_date__range=(start_date, end_date))
        workouts_qs = workouts_qs.filter(scheduled_date__range=(start_date, end_date))
        tasks_qs = tasks_qs.filter(scheduled_date__range=(start_date, end_date))

    diet_agg = meals_qs.aggregate(
        total=Count('id'),
        completed=Count('id', filter=Q(is_completed=True)),
        calories_total=Sum('calories'),
        calories_completed=Sum('calories', filter=Q(is_completed=True)),
        protein_completed=Sum('protein_grams', filter=Q(is_completed=True)),
        carbs_completed=Sum('carbs_grams', filter=Q(is_completed=True)),
        fat_completed=Sum('fat_grams', filter=Q(is_completed=True)),
    )
    diet_total = diet_agg['total'] or 0
    diet_completed = diet_agg['completed'] or 0

    ex_agg = workouts_qs.aggregate(
        total=Count('id'),
        completed=Count('id', filter=Q(is_completed=True)),
        duration_total=Sum('duration_minutes'),
        duration_completed=Sum('duration_minutes', filter=Q(is_completed=True)),
        calories_burned=Sum('calories_burned', filter=Q(is_completed=True)),
    )
    exercise_total = ex_agg['total'] or 0
    exercise_completed = ex_agg['completed'] or 0

    work_overdue_q = (
        Q(is_completed=False)
        & (
            Q(deadline__lt=now)
            | (Q(deadline__isnull=True) & Q(scheduled_date__lt=today))
        )
    )
    work_agg = tasks_qs.aggregate(
        total=Count('id'),
        completed=Count('id', filter=Q(is_completed=True)),
        overdue=Count('id', filter=work_overdue_q),
        reminders_due=Count('id', filter=Q(is_completed=False, reminder_at__isnull=False, reminder_at__lte=now)),
    )
    work_total = work_agg['total'] or 0
    work_completed = work_agg['completed'] or 0
    work_overdue = work_agg['overdue'] or 0
    work_pending = max(0, work_total - work_completed - work_overdue)

    overall_total = diet_total + exercise_total + work_total
    overall_completed = diet_completed + exercise_completed + work_completed

    profile = UserProfile.for_user(user)

    return {
        'diet': {
            'total': diet_total,
            'completed': diet_completed,
            'pending': diet_total - diet_completed,
            'percentage': calc_completion_rate(diet_completed, diet_total),
            'calories_total': diet_agg['calories_total'] or 0,
            'calories_completed': diet_agg['calories_completed'] or 0,
            'protein_completed': diet_agg['protein_completed'] or 0,
            'carbs_completed': diet_agg['carbs_completed'] or 0,
            'fat_completed': diet_agg['fat_completed'] or 0,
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
            'duration_total': ex_agg['duration_total'] or 0,
            'duration_completed': ex_agg['duration_completed'] or 0,
            'calories_burned': ex_agg['calories_burned'] or 0,
            'duration_goal': profile.daily_workout_minutes_goal,
        },
        'work': {
            'total': work_total,
            'completed': work_completed,
            'pending': work_pending,
            'overdue': work_overdue,
            'reminders_due': work_agg['reminders_due'] or 0,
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
    """Return time-series stats using 3 bulk queries across the full date window."""
    ref = reference_date or timezone.localdate()
    now = timezone.now()
    today = timezone.localdate(now)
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
        for offset in range(-6, 1):
            day = ref + timedelta(days=offset)
            buckets.append((day.strftime('%a %d'), day, day))

    win_start = buckets[0][1]
    win_end = buckets[-1][2]

    meals = list(
        MealEntry.objects.filter(user=user, scheduled_date__range=(win_start, win_end))
        .values('scheduled_date', 'is_completed', 'calories')
    )
    exercises = list(
        ExerciseSession.objects.filter(user=user, scheduled_date__range=(win_start, win_end))
        .values('scheduled_date', 'is_completed', 'duration_minutes')
    )
    tasks = list(
        WorkTask.objects.filter(user=user, scheduled_date__range=(win_start, win_end))
        .values('scheduled_date', 'is_completed', 'deadline')
    )

    series = []
    for label, start, end in buckets:
        d_tot = d_done = d_cal = 0
        for m in meals:
            if start <= m['scheduled_date'] <= end:
                d_tot += 1
                if m['is_completed']:
                    d_done += 1
                    d_cal += m['calories'] or 0

        e_tot = e_done = e_min = 0
        for ex in exercises:
            if start <= ex['scheduled_date'] <= end:
                e_tot += 1
                if ex['is_completed']:
                    e_done += 1
                    e_min += ex['duration_minutes'] or 0

        w_tot = w_done = w_over = 0
        for t in tasks:
            if start <= t['scheduled_date'] <= end:
                w_tot += 1
                if t['is_completed']:
                    w_done += 1
                elif (t['deadline'] is not None and t['deadline'] < now) or (
                    t['deadline'] is None and t['scheduled_date'] < today
                ):
                    w_over += 1

        ov_tot = d_tot + e_tot + w_tot
        ov_done = d_done + e_done + w_done

        series.append({
            'label': label,
            'start_date': start.isoformat(),
            'end_date': end.isoformat(),
            'overall_pct': calc_completion_rate(ov_done, ov_tot),
            'overall_completed': ov_done,
            'overall_total': ov_tot,
            'diet_pct': calc_completion_rate(d_done, d_tot),
            'diet_completed': d_done,
            'diet_total': d_tot,
            'calories_completed': d_cal,
            'exercise_pct': calc_completion_rate(e_done, e_tot),
            'exercise_completed': e_done,
            'exercise_total': e_tot,
            'exercise_minutes': e_min,
            'work_pct': calc_completion_rate(w_done, w_tot),
            'work_completed': w_done,
            'work_total': w_tot,
            'work_overdue': w_over,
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
    """Sync all DailyRecord snapshots for a user in 4 bulk queries instead of per-date N+1 queries."""
    now = timezone.now()
    today = timezone.localdate(now)

    meals_by_date = defaultdict(list)
    for m in MealEntry.objects.filter(user=user):
        meals_by_date[m.scheduled_date].append(m)

    ex_by_date = defaultdict(list)
    for s in ExerciseSession.objects.filter(user=user):
        ex_by_date[s.scheduled_date].append(s)

    work_by_date = defaultdict(list)
    for t in WorkTask.objects.filter(user=user):
        work_by_date[t.scheduled_date].append(t)

    existing_map = {
        r.record_date: r
        for r in DailyRecord.objects.filter(user=user)
    }

    all_dates = sorted(
        set(meals_by_date) | set(ex_by_date) | set(work_by_date) | set(existing_map),
        reverse=True,
    )

    to_create = []
    to_update = []
    update_fields = [
        'overall_total', 'overall_completed', 'overall_percentage',
        'diet_total', 'diet_completed', 'diet_percentage', 'calories_consumed',
        'exercise_total', 'exercise_completed', 'exercise_percentage', 'workout_minutes',
        'work_total', 'work_completed', 'work_overdue', 'work_percentage',
        'missed_items',
    ]

    for d in all_dates:
        m_list = meals_by_date.get(d, [])
        e_list = ex_by_date.get(d, [])
        w_list = work_by_date.get(d, [])

        d_tot = len(m_list)
        d_done = sum(1 for m in m_list if m.is_completed)
        d_cal = sum(m.calories for m in m_list if m.is_completed)

        e_tot = len(e_list)
        e_done = sum(1 for s in e_list if s.is_completed)
        e_min = sum(s.duration_minutes for s in e_list if s.is_completed)

        w_tot = len(w_list)
        w_done = sum(1 for t in w_list if t.is_completed)
        w_over = sum(
            1 for t in w_list
            if not t.is_completed and (
                (t.deadline is not None and t.deadline < now)
                or (t.deadline is None and t.scheduled_date < today)
            )
        )

        ov_tot = d_tot + e_tot + w_tot
        ov_done = d_done + e_done + w_done

        missed = []
        for m in m_list:
            if not m.is_completed:
                missed.append({
                    'section': 'Diet',
                    'badge': m.get_meal_type_display(),
                    'title': m.title,
                    'detail': f'{m.calories} kcal (P:{m.protein_grams}g C:{m.carbs_grams}g F:{m.fat_grams}g)',
                    'time': m.scheduled_time.strftime('%H:%M') if m.scheduled_time else '',
                    'status': 'missed',
                })
        for s in e_list:
            if not s.is_completed:
                missed.append({
                    'section': 'Exercise',
                    'badge': s.get_category_display(),
                    'title': s.title,
                    'detail': f'{s.duration_minutes} min • {s.calories_burned} kcal • {s.get_intensity_display()}',
                    'time': s.scheduled_time.strftime('%H:%M') if s.scheduled_time else '',
                    'status': 'missed',
                })
        for t in w_list:
            if not t.is_completed:
                st = t.get_status(now=now)
                missed.append({
                    'section': 'Work',
                    'badge': f'{t.get_priority_display()} • {t.category or "General"}',
                    'title': t.title,
                    'detail': t.description or (f'Deadline: {timezone.localtime(t.deadline).strftime("%b %d %H:%M")}' if t.deadline else 'Scheduled work task'),
                    'time': t.scheduled_time.strftime('%H:%M') if t.scheduled_time else '',
                    'status': 'overdue' if st == WorkTask.STATUS_OVERDUE else 'missed',
                })

        vals = {
            'overall_total': ov_tot,
            'overall_completed': ov_done,
            'overall_percentage': calc_completion_rate(ov_done, ov_tot),
            'diet_total': d_tot,
            'diet_completed': d_done,
            'diet_percentage': calc_completion_rate(d_done, d_tot),
            'calories_consumed': d_cal,
            'exercise_total': e_tot,
            'exercise_completed': e_done,
            'exercise_percentage': calc_completion_rate(e_done, e_tot),
            'workout_minutes': e_min,
            'work_total': w_tot,
            'work_completed': w_done,
            'work_overdue': w_over,
            'work_percentage': calc_completion_rate(w_done, w_tot),
            'missed_items': missed,
        }

        if d in existing_map:
            rec = existing_map[d]
            changed = any(getattr(rec, k) != v for k, v in vals.items())
            if changed:
                for k, v in vals.items():
                    setattr(rec, k, v)
                to_update.append(rec)
        else:
            rec = DailyRecord(user=user, record_date=d, **vals)
            existing_map[d] = rec
            to_create.append(rec)

    if to_create:
        DailyRecord.objects.bulk_create(to_create)
    if to_update:
        DailyRecord.objects.bulk_update(to_update, update_fields)

    return [existing_map[d] for d in all_dates]
