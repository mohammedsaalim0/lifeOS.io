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
    parse_datetime_value,
    parse_json_body,
    parse_time_value,
)
from .models import WorkTask


PRIORITY_COLORS = {
    WorkTask.PRIORITY_LOW: '#64748b',
    WorkTask.PRIORITY_MEDIUM: '#3b82f6',
    WorkTask.PRIORITY_HIGH: '#f59e0b',
    WorkTask.PRIORITY_URGENT: '#ef4444',
}


def _serialize_task(task: WorkTask, now=None) -> dict:
    current_now = now or timezone.now()
    status = task.get_status(now=current_now)
    eff_time = task.effective_time()
    start_dt = datetime.combine(task.scheduled_date, eff_time)
    end_dt = start_dt + timedelta(minutes=45)
    color = '#198754' if status == WorkTask.STATUS_COMPLETED else (
        '#dc3545' if status == WorkTask.STATUS_OVERDUE else PRIORITY_COLORS.get(task.priority, '#3b82f6')
    )
    deadline_local = timezone.localtime(task.deadline).strftime('%Y-%m-%dT%H:%M') if task.deadline else ''
    reminder_local = timezone.localtime(task.reminder_at).strftime('%Y-%m-%dT%H:%M') if task.reminder_at else ''
    return {
        'id': task.id,
        'title': task.title,
        'description': task.description,
        'category': task.category or 'General',
        'priority': task.priority,
        'priority_label': task.get_priority_display(),
        'scheduled_date': task.scheduled_date.isoformat(),
        'scheduled_time': task.scheduled_time.strftime('%H:%M') if task.scheduled_time else '',
        'deadline': deadline_local,
        'deadline_display': timezone.localtime(task.deadline).strftime('%b %d, %Y %H:%M') if task.deadline else '',
        'reminder_at': reminder_local,
        'reminder_display': timezone.localtime(task.reminder_at).strftime('%b %d, %Y %H:%M') if task.reminder_at else '',
        'is_reminder_due': bool(task.reminder_at and not task.is_completed and task.reminder_at <= current_now),
        'is_completed': task.is_completed,
        'status': status,
        # FullCalendar properties
        'start': start_dt.isoformat(),
        'end': end_dt.isoformat(),
        'backgroundColor': color,
        'borderColor': color,
        'classNames': ['fc-event-completed'] if task.is_completed else (['fc-event-overdue'] if status == WorkTask.STATUS_OVERDUE else []),
    }


@login_required
def work_home(request):
    today = timezone.localdate()
    profile = UserProfile.for_user(request.user)
    stats = compute_section_stats(request.user, today, today)
    return render(request, 'work/work_manager.html', {
        'today': today.isoformat(),
        'priority_choices': WorkTask.PRIORITY_CHOICES,
        'profile': profile,
        'initial_stats': stats['work'],
    })


def _filter_tasks(qs, request, now=None):
    priority = request.GET.get('priority', '').strip()
    if priority:
        qs = qs.filter(priority=priority)
    category = request.GET.get('category', '').strip()
    if category:
        qs = qs.filter(category__iexact=category)
    query = request.GET.get('q', '').strip()
    if query:
        qs = qs.filter(
            Q(title__icontains=query)
            | Q(description__icontains=query)
            | Q(category__icontains=query)
        )

    status_filter = request.GET.get('status', '').strip()
    tasks = list(qs)
    if status_filter in (WorkTask.STATUS_PENDING, WorkTask.STATUS_COMPLETED, WorkTask.STATUS_OVERDUE):
        tasks = [t for t in tasks if t.get_status(now=now) == status_filter]
    return tasks


@login_required
@never_cache
@require_GET
def work_events_api(request):
    now = timezone.now()
    start_date = parse_date_value(request.GET.get('start'))
    end_date = parse_date_value(request.GET.get('end'))
    qs = WorkTask.objects.filter(user=request.user)
    if start_date and end_date:
        qs = qs.filter(scheduled_date__range=(start_date, end_date))
    tasks = _filter_tasks(qs, request, now=now)
    return JsonResponse([_serialize_task(t, now=now) for t in tasks], safe=False)


@login_required
@never_cache
@require_GET
def work_summary_api(request):
    now = timezone.now()
    period = request.GET.get('period', 'daily')
    ref_date = parse_date_value(request.GET.get('date'), default=timezone.localdate())
    if ref_date is None:
        return JsonResponse({'error': 'Invalid date parameter.'}, status=400)

    if period == 'all':
        qs = WorkTask.objects.filter(user=request.user)
        stats = compute_section_stats(request.user)
        start_date, end_date = None, None
    else:
        start_date, end_date = get_period_bounds(period, ref_date)
        qs = WorkTask.objects.filter(user=request.user, scheduled_date__range=(start_date, end_date))
        stats = compute_section_stats(request.user, start_date, end_date)

    tasks = _filter_tasks(qs, request, now=now)

    # Also surface any overdue tasks and due reminders globally for awareness
    all_user_tasks = WorkTask.objects.filter(user=request.user, is_completed=False)
    due_reminders = [
        _serialize_task(t, now=now)
        for t in all_user_tasks.filter(reminder_at__isnull=False, reminder_at__lte=now)
    ]
    categories = list(
        WorkTask.objects.filter(user=request.user)
        .exclude(category='')
        .values_list('category', flat=True)
        .distinct()
        .order_by('category')
    )

    granularity = request.GET.get('granularity', period if period in ('daily', 'weekly', 'monthly') else 'daily')
    series = compute_chart_series(request.user, granularity=granularity, reference_date=ref_date)

    return JsonResponse({
        'period': period,
        'start_date': start_date.isoformat() if start_date else '',
        'end_date': end_date.isoformat() if end_date else '',
        'stats': stats['work'],
        'tasks': [_serialize_task(t, now=now) for t in tasks],
        'due_reminders': due_reminders,
        'categories': categories,
        'series': series,
    })


def _validate_task_payload(data: dict, existing: WorkTask | None = None):
    title = (data.get('title') if 'title' in data else (existing.title if existing else '')).strip()
    if not title:
        return None, JsonResponse({'error': 'Task title is required.'}, status=400)

    priority = data.get('priority', existing.priority if existing else WorkTask.PRIORITY_MEDIUM)
    if priority not in {c[0] for c in WorkTask.PRIORITY_CHOICES}:
        return None, JsonResponse({'error': 'Invalid priority level.'}, status=400)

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

    deadline = existing.deadline if existing else None
    if 'deadline' in data:
        raw_deadline = data.get('deadline')
        if raw_deadline in ('', None):
            deadline = None
        else:
            deadline = parse_datetime_value(raw_deadline)
            if deadline is None:
                return None, JsonResponse({'error': 'Invalid deadline format.'}, status=400)

    reminder_at = existing.reminder_at if existing else None
    if 'reminder_at' in data:
        raw_reminder = data.get('reminder_at')
        if raw_reminder in ('', None):
            reminder_at = None
        else:
            reminder_at = parse_datetime_value(raw_reminder)
            if reminder_at is None:
                return None, JsonResponse({'error': 'Invalid reminder format.'}, status=400)

    description = (data.get('description') if 'description' in data else (existing.description if existing else '')).strip()
    category = (data.get('category') if 'category' in data else (existing.category if existing else 'General')).strip() or 'General'

    return {
        'title': title,
        'description': description,
        'category': category,
        'priority': priority,
        'scheduled_date': sched_date,
        'scheduled_time': sched_time,
        'deadline': deadline,
        'reminder_at': reminder_at,
    }, None


@login_required
@require_POST
def task_create_api(request):
    data, err = parse_json_body(request)
    if err:
        return err
    cleaned, err = _validate_task_payload(data)
    if err:
        return err
    is_completed = bool(data.get('is_completed', False))
    task = WorkTask.objects.create(
        user=request.user,
        is_completed=is_completed,
        completed_at=timezone.now() if is_completed else None,
        **cleaned,
    )
    return JsonResponse({'task': _serialize_task(task)}, status=201)


@login_required
@require_POST
def task_update_api(request, pk: int):
    task = get_object_or_404(WorkTask, pk=pk, user=request.user)
    data, err = parse_json_body(request)
    if err:
        return err
    cleaned, err = _validate_task_payload(data, existing=task)
    if err:
        return err
    for field, val in cleaned.items():
        setattr(task, field, val)
    if 'is_completed' in data:
        new_completed = bool(data.get('is_completed'))
        if new_completed != task.is_completed:
            task.is_completed = new_completed
            task.completed_at = timezone.now() if new_completed else None
    task.save()
    return JsonResponse({'task': _serialize_task(task)})


@login_required
@require_POST
def task_toggle_api(request, pk: int):
    task = get_object_or_404(WorkTask, pk=pk, user=request.user)
    task.is_completed = not task.is_completed
    task.completed_at = timezone.now() if task.is_completed else None
    task.save(update_fields=['is_completed', 'completed_at', 'updated_at'])
    return JsonResponse({'task': _serialize_task(task)})


@login_required
@require_POST
def task_delete_api(request, pk: int):
    task = get_object_or_404(WorkTask, pk=pk, user=request.user)
    task.delete()
    return JsonResponse({'deleted': True, 'id': pk})
