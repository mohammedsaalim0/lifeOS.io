import json
import re
import urllib.error
import urllib.request
from datetime import date, timedelta
from django.conf import settings
from django.utils import timezone

from accounts.models import UserProfile
from core.models import DailyRecord
from diet.models import MealEntry
from exercise.models import ExerciseSession, WorkoutRoutine
from work.models import WorkTask
from .services import (
    build_day_breakdown,
    compute_chart_series,
    compute_section_stats,
    get_period_bounds,
)

DEFAULT_MODELS = [
    'glm-5.3-flash',
    'gpt-oss:20b',
    'gemma4:31b',
    'deepseek-v4.1-flash',
    'kimi-k2.6',
    'hy4',
]

PRIORITY_ORDER = {
    WorkTask.PRIORITY_URGENT: 0,
    WorkTask.PRIORITY_HIGH: 1,
    WorkTask.PRIORITY_MEDIUM: 2,
    WorkTask.PRIORITY_LOW: 3,
}


def fetch_available_ollama_models(custom_api_key: str = '') -> list[str]:
    """Return available Ollama Cloud models, falling back to DEFAULT_MODELS."""
    api_key = (custom_api_key or getattr(settings, 'OLLAMA_API_KEY', '')).strip()
    base_url = getattr(settings, 'OLLAMA_BASE_URL', 'https://ollama.com')
    if not api_key:
        return DEFAULT_MODELS
    try:
        req = urllib.request.Request(
            f'{base_url}/api/tags',
            headers={'Authorization': f'Bearer {api_key}'},
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        names = [m.get('name') for m in data.get('models', []) if m.get('name')]
        return names or DEFAULT_MODELS
    except Exception:
        return DEFAULT_MODELS


def _resolve_target_date_and_period(prompt: str, today: date) -> tuple[date, str]:
    q = prompt.lower()
    iso_match = re.search(r'\b(20\d{2}-\d{2}-\d{2})\b', q)
    if iso_match:
        try:
            return date.fromisoformat(iso_match.group(1)), 'daily'
        except ValueError:
            pass
    if 'yesterday' in q:
        return today - timedelta(days=1), 'daily'
    if 'tomorrow' in q:
        return today + timedelta(days=1), 'daily'
    if any(w in q for w in ('this week', 'weekly', 'past 7 days', 'last 7 days', 'week')):
        return today, 'weekly'
    if any(w in q for w in ('this month', 'monthly', 'month')):
        return today, 'monthly'
    return today, 'daily'


def _collect_user_snapshot(user, target_date: date | None = None, period: str = 'daily') -> dict:
    now = timezone.now()
    today = timezone.localdate(now)
    focus_date = target_date or today
    profile = UserProfile.for_user(user)

    today_stats = compute_section_stats(user, today, today)
    week_start, week_end = get_period_bounds('weekly', today)
    week_stats = compute_section_stats(user, week_start, week_end)
    month_start, month_end = get_period_bounds('monthly', today)
    month_stats = compute_section_stats(user, month_start, month_end)

    if period == 'weekly':
        period_stats = week_stats
        p_start, p_end = week_start, week_end
    elif period == 'monthly':
        period_stats = month_stats
        p_start, p_end = month_start, month_end
    else:
        period_stats = compute_section_stats(user, focus_date, focus_date)
        p_start, p_end = focus_date, focus_date

    focus_breakdown = build_day_breakdown(user, focus_date)
    meals_on_focus = list(MealEntry.objects.filter(user=user, scheduled_date=focus_date))
    workouts_on_focus = list(ExerciseSession.objects.filter(user=user, scheduled_date=focus_date))
    tasks_on_focus = list(WorkTask.objects.filter(user=user, scheduled_date=focus_date))

    all_open_tasks = list(WorkTask.objects.filter(user=user, is_completed=False))
    overdue_tasks = [t for t in all_open_tasks if t.get_status(now=now) == WorkTask.STATUS_OVERDUE]
    pending_tasks = [t for t in all_open_tasks if t.get_status(now=now) == WorkTask.STATUS_PENDING]
    overdue_tasks.sort(key=lambda t: (PRIORITY_ORDER.get(t.priority, 2), t.scheduled_date))
    pending_tasks.sort(key=lambda t: (PRIORITY_ORDER.get(t.priority, 2), t.scheduled_date))

    routines = list(WorkoutRoutine.objects.filter(user=user))
    series_7d = compute_chart_series(user, granularity='daily', reference_date=today)
    recent_records = list(DailyRecord.objects.filter(user=user).order_by('-record_date')[:14])

    upcoming_meals = list(
        MealEntry.objects.filter(user=user, scheduled_date__range=(today, today + timedelta(days=7)))[:25]
    )
    upcoming_workouts = list(
        ExerciseSession.objects.filter(user=user, scheduled_date__range=(today, today + timedelta(days=7)))[:25]
    )

    return {
        'today': today,
        'focus_date': focus_date,
        'period': period,
        'period_start': p_start,
        'period_end': p_end,
        'profile': profile,
        'today_stats': today_stats,
        'week_stats': week_stats,
        'month_stats': month_stats,
        'period_stats': period_stats,
        'focus_breakdown': focus_breakdown,
        'meals_on_focus': meals_on_focus,
        'workouts_on_focus': workouts_on_focus,
        'tasks_on_focus': tasks_on_focus,
        'overdue_tasks': overdue_tasks,
        'pending_tasks': pending_tasks,
        'routines': routines,
        'series_7d': series_7d,
        'recent_records': recent_records,
        'upcoming_meals': upcoming_meals,
        'upcoming_workouts': upcoming_workouts,
    }


def _build_system_prompt(user, snapshot: dict, voice_mode: bool) -> str:
    st = snapshot['today_stats']
    wst = snapshot['week_stats']
    mst = snapshot['month_stats']

    meals_detail = ', '.join(
        f"{m.title} ({m.get_meal_type_display()}, {m.calories}kcal, P:{m.protein_grams}g, {'done' if m.is_completed else 'pending'})"
        for m in snapshot['meals_on_focus'][:12]
    ) or 'None'
    workouts_detail = ', '.join(
        f"{w.title} ({w.duration_minutes}m, {w.calories_burned}kcal, {w.get_intensity_display()}, {'done' if w.is_completed else 'pending'})"
        for w in snapshot['workouts_on_focus'][:10]
    ) or 'None'
    routines_detail = ', '.join(
        f"{r.name} ({r.get_category_display()}, {r.default_duration_minutes}m)"
        for r in snapshot['routines'][:8]
    ) or 'None'
    overdue_detail = ', '.join(
        f"{t.title} [prio={t.priority}, date={t.scheduled_date}]"
        for t in snapshot['overdue_tasks'][:10]
    ) or 'None'
    pending_detail = ', '.join(
        f"{t.title} [prio={t.priority}, date={t.scheduled_date}]"
        for t in snapshot['pending_tasks'][:10]
    ) or 'None'
    trend_detail = ', '.join(
        f"{b['label']}: {b['overall_pct']}% ({b['overall_completed']}/{b['overall_total']})"
        for b in snapshot['series_7d']
    )

    voice_instruction = (
        'You are on a live voice web call with the user. Answer the user question directly and conversationally '
        'in 2-4 clear spoken sentences with no markdown formatting, bullets, asterisks, or emojis.'
        if voice_mode
        else 'Answer the user question directly, thoughtfully, and concretely using their real LifeOS data above whenever relevant.'
    )

    display_name = user.first_name or user.username
    return (
        f"You are LifeOS AI, the personal productivity, nutrition, fitness, and work assistant for {display_name} (@{user.username}).\n"
        f"{voice_instruction}\n\n"
        f"Today ({snapshot['today'].isoformat()}):\n"
        f"- Overall: {st['overall']['percentage']}% ({st['overall']['completed']}/{st['overall']['total']})\n"
        f"- Diet: {st['diet']['completed']}/{st['diet']['total']} meals ({st['diet']['percentage']}%), "
        f"Calories {st['diet']['calories_completed']}/{st['diet']['calorie_goal']} kcal, "
        f"Protein {st['diet']['protein_completed']}/{st['diet']['protein_goal']}g, "
        f"Carbs {st['diet']['carbs_completed']}/{st['diet']['carbs_goal']}g, "
        f"Fat {st['diet']['fat_completed']}/{st['diet']['fat_goal']}g\n"
        f"- Exercise: {st['exercise']['completed']}/{st['exercise']['total']} workouts ({st['exercise']['percentage']}%), "
        f"{st['exercise']['duration_completed']}/{st['exercise']['duration_goal']} min, {st['exercise']['calories_burned']} kcal\n"
        f"- Work: {st['work']['completed']}/{st['work']['total']} tasks ({st['work']['percentage']}%), "
        f"{st['work']['pending']} pending, {st['work']['overdue']} overdue\n"
        f"This Week: {wst['overall']['percentage']}% ({wst['overall']['completed']}/{wst['overall']['total']}) | "
        f"This Month: {mst['overall']['percentage']}% ({mst['overall']['completed']}/{mst['overall']['total']})\n"
        f"Meals ({snapshot['focus_date']}): {meals_detail}\n"
        f"Workouts ({snapshot['focus_date']}): {workouts_detail}\n"
        f"Saved Workout Routines: {routines_detail}\n"
        f"Overdue Work Tasks: {overdue_detail}\n"
        f"Pending Work Tasks: {pending_detail}\n"
        f"7-Day Trend: {trend_detail}\n"
    )


def _find_matching_user_items(prompt: str, snapshot: dict) -> list[str]:
    tokens = [w for w in re.findall(r'[a-z0-9]{3,}', prompt.lower()) if w not in {
        'what', 'when', 'where', 'which', 'about', 'with', 'this', 'that', 'have', 'from',
        'your', 'mine', 'today', 'yesterday', 'tomorrow', 'week', 'month', 'does', 'should',
        'could', 'would', 'tell', 'show', 'give', 'help', 'please', 'lifeos', 'status',
    }]
    if not tokens:
        return []
    hits = []
    for m in snapshot['upcoming_meals'] + snapshot['meals_on_focus']:
        if any(tok in m.title.lower() or tok in (m.notes or '').lower() for tok in tokens):
            status = 'completed' if m.is_completed else 'pending'
            hits.append(f"Meal '{m.title}' on {m.scheduled_date} ({m.get_meal_type_display()}, {m.calories} kcal, {m.protein_grams}g protein — {status})")
    for s in snapshot['upcoming_workouts'] + snapshot['workouts_on_focus']:
        if any(tok in s.title.lower() or tok in (s.notes or '').lower() for tok in tokens):
            status = 'completed' if s.is_completed else 'pending'
            hits.append(f"Workout '{s.title}' on {s.scheduled_date} ({s.duration_minutes} min, {s.calories_burned} kcal — {status})")
    for r in snapshot['routines']:
        if any(tok in r.name.lower() or tok in (r.exercises_description or '').lower() for tok in tokens):
            hits.append(f"Routine '{r.name}' ({r.get_category_display()}, {r.default_duration_minutes} min, ~{r.estimated_calories} kcal)")
    for t in snapshot['overdue_tasks'] + snapshot['pending_tasks'] + snapshot['tasks_on_focus']:
        if any(tok in t.title.lower() or tok in (t.description or '').lower() or tok in (t.category or '').lower() for tok in tokens):
            hits.append(f"Task '{t.title}' ({t.get_priority_display()} priority, {t.status}, scheduled {t.scheduled_date})")
    return list(dict.fromkeys(hits))[:6]


def _build_meal_suggestions(rem_cal: int, rem_pro: int) -> str:
    if rem_cal <= 150:
        return (
            "Since you're almost at your daily calorie target, keep it light and high-protein: "
            "plain Greek yogurt (150g), boiled egg whites, or cucumber slices with cottage cheese."
        )
    if rem_cal <= 450:
        return (
            f"With {rem_cal} kcal and {rem_pro}g protein left, good options are: "
            "(1) Greek yogurt bowl with berries and chia seeds (~320 kcal, 24g protein), "
            "(2) 2-egg veggie omelette with 1 slice whole-grain toast (~340 kcal, 20g protein), or "
            "(3) Grilled chicken/tofu lettuce wraps (~360 kcal, 32g protein)."
        )
    return (
        f"With {rem_cal} kcal and {rem_pro}g protein remaining, solid options are: "
        "(1) Grilled chicken breast with quinoa and roasted veggies (~560 kcal, 45g protein), "
        "(2) Baked salmon with sweet potato and greens (~620 kcal, 42g protein), or "
        "(3) Paneer/tofu stir-fry bowl with brown rice (~580 kcal, 34g protein)."
    )


def _format_answer(parts: list[str], voice_mode: bool) -> str:
    if voice_mode:
        return ' '.join(p.strip().replace('\n', ' ') for p in parts if p.strip())
    return '\n\n'.join(p.strip() for p in parts if p.strip())


def _build_question_aware_reply(user, prompt: str, snapshot: dict, voice_mode: bool) -> str:
    q = prompt.lower().strip()
    display_name = user.first_name or user.username
    st = snapshot['period_stats']
    tst = snapshot['today_stats']
    focus_label = (
        'today' if snapshot['focus_date'] == snapshot['today'] and snapshot['period'] == 'daily'
        else ('this week' if snapshot['period'] == 'weekly'
              else ('this month' if snapshot['period'] == 'monthly'
                    else snapshot['focus_date'].strftime('%b %d, %Y')))
    )

    missed = snapshot['focus_breakdown']['missed_items']
    completed = snapshot['focus_breakdown']['completed_items']
    overdue = snapshot['overdue_tasks']
    pending = snapshot['pending_tasks']
    profile = snapshot['profile']

    # 1. Exact item search in user's website data
    item_hits = _find_matching_user_items(prompt, snapshot)
    if item_hits and any(k in q for k in ('when', 'status', 'check', 'detail', 'have i', 'did i', 'is my', 'find', 'about')):
        return _format_answer([
            f"Here is what I found in your LifeOS records: {'; '.join(item_hits)}.",
        ], voice_mode)

    # 2. Greetings / conversational
    if re.fullmatch(r'(hi|hello|hey|yo|sup|good morning|good afternoon|good evening|how are you|thanks|thank you)[!?. ]*', q):
        if 'thank' in q:
            return _format_answer([
                f"You're welcome, {display_name}! Keep going — you're at {tst['overall']['percentage']}% completion today.",
            ], voice_mode)
        return _format_answer([
            f"Hey {display_name}! Right now your overall completion today is {tst['overall']['percentage']}% "
            f"({tst['overall']['completed']} of {tst['overall']['total']} scheduled items).",
            f"Ask me anything about what you missed, what to eat for your remaining calories, which tasks to prioritize next, or your weekly trends.",
        ], voice_mode)

    # 3. Prioritize / Plan / What should I do next / Procrastination
    if any(k in q for k in ('what should i do', 'do next', 'do first', 'priorit', 'plan my', 'focus on', 'procrastin', 'overwhelm')):
        steps = []
        if overdue:
            top_ov = overdue[0]
            steps.append(f"1) Clear overdue task '{top_ov.title}' ({top_ov.get_priority_display()} priority, from {top_ov.scheduled_date}) first.")
        elif pending:
            top_p = pending[0]
            steps.append(f"1) Tackle '{top_p.title}' ({top_p.get_priority_display()} priority) in Work Manager.")
        pending_workouts = [w for w in snapshot['workouts_on_focus'] if not w.is_completed]
        if pending_workouts:
            pw = pending_workouts[0]
            steps.append(f"2) Complete your {pw.duration_minutes}-minute '{pw.title}' workout.")
        elif tst['exercise']['duration_completed'] < profile.daily_workout_minutes_goal:
            rem_m = profile.daily_workout_minutes_goal - tst['exercise']['duration_completed']
            steps.append(f"2) Log {rem_m} active minutes to hit your {profile.daily_workout_minutes_goal}-minute fitness goal.")
        pending_meals = [m for m in snapshot['meals_on_focus'] if not m.is_completed]
        if pending_meals:
            pm = pending_meals[0]
            steps.append(f"3) Log your {pm.get_meal_type_display().lower()} ('{pm.title}', {pm.calories} kcal).")
        if not steps:
            return _format_answer([
                f"You have no pending or overdue items right now, {display_name}! Your completion rate is {tst['overall']['percentage']}%.",
                "If you'd like to get ahead, open Work Manager or Exercise Tracker to schedule tomorrow's top priorities.",
            ], voice_mode)
        return _format_answer([
            f"Based on your live LifeOS schedule, here is your highest-impact order right now:",
            ' '.join(steps) if voice_mode else '\n'.join(steps),
        ], voice_mode)

    # 4. Missed items question
    if any(k in q for k in ('miss', 'skip', 'unfinish', 'incomplet', 'left today', 'remaining item')):
        if not missed and not overdue:
            return _format_answer([
                f"You haven't missed anything for {focus_label}! Completion is at {st['overall']['percentage']}% ({st['overall']['completed']}/{st['overall']['total']}).",
            ], voice_mode)
        lines = []
        if missed:
            lines.append(f"For {focus_label}, you have {len(missed)} uncompleted item(s): " + ', '.join(f"{m['title']} ({m['section']})" for m in missed[:6]) + '.')
        if overdue:
            lines.append(f"Across previous days, you also have {len(overdue)} overdue work task(s): " + ', '.join(f"{t.title} ({t.scheduled_date})" for t in overdue[:5]) + '.')
        return _format_answer(lines, voice_mode)

    # 5. Diet / Meals / Calories / Protein / What should I eat
    if any(k in q for k in ('eat', 'dinner', 'lunch', 'breakfast', 'snack', 'meal', 'calor', 'protein', 'carb', 'fat', 'diet', 'nutrition', 'cook', 'hungry')):
        rem_cal = max(0, profile.daily_calorie_goal - tst['diet']['calories_completed'])
        rem_pro = max(0, profile.daily_protein_goal - tst['diet']['protein_completed'])
        meals_txt = (
            'Scheduled meals: ' + ', '.join(
                f"{m.title} ({m.calories} kcal, {'done' if m.is_completed else 'pending'})"
                for m in snapshot['meals_on_focus']
            ) + '.'
            if snapshot['meals_on_focus']
            else f"You don't have any meals scheduled on {snapshot['focus_date']} yet."
        )
        summary = (
            f"Your Diet Tracker ({focus_label}) is at {st['diet']['percentage']}% "
            f"({st['diet']['completed']}/{st['diet']['total']} meals). "
            f"Today you've consumed {tst['diet']['calories_completed']} of {profile.daily_calorie_goal} kcal "
            f"and {tst['diet']['protein_completed']}g of {profile.daily_protein_goal}g protein."
        )
        if any(k in q for k in ('suggest', 'what should', 'idea', 'recommend', 'eat', 'cook', 'hungry', 'dinner', 'lunch', 'breakfast', 'snack')):
            return _format_answer([summary, _build_meal_suggestions(rem_cal, rem_pro), meals_txt], voice_mode)
        return _format_answer([
            summary,
            f"Remaining today: {rem_cal} kcal and {rem_pro}g protein.",
            meals_txt,
        ], voice_mode)

    # 6. Exercise / Workouts / Fitness / Routines
    if any(k in q for k in ('workout', 'exercise', 'gym', 'fitness', 'routine', 'cardio', 'strength', 'run', 'burn', 'active', 'tired')):
        rem_min = max(0, profile.daily_workout_minutes_goal - tst['exercise']['duration_completed'])
        routines = snapshot['routines']
        routine_names = ', '.join(f"{r.name} ({r.default_duration_minutes}m)" for r in routines[:4])
        base = (
            f"For {focus_label}, Exercise Tracker is at {st['exercise']['percentage']}% "
            f"({st['exercise']['completed']}/{st['exercise']['total']} workouts, "
            f"{st['exercise']['duration_completed']} active min, {st['exercise']['calories_burned']} kcal burned)."
        )
        if 'tired' in q or 'quick' in q or 'short' in q or 'suggest' in q or 'recommend' in q:
            rec = (
                f"Your saved routines include: {routine_names}. If you're short on energy, do a 15–20 minute low-intensity mobility walk or stretching flow so you keep momentum."
                if routines
                else "Try a quick 20-minute bodyweight circuit (squats, push-ups, planks, brisk walk) and log it in Exercise Tracker."
            )
            return _format_answer([base, rec], voice_mode)
        goal_line = (
            f"You have {rem_min} minutes left to reach your {profile.daily_workout_minutes_goal}-minute daily goal."
            if rem_min > 0
            else f"You've already hit your {profile.daily_workout_minutes_goal}-minute daily workout goal!"
        )
        return _format_answer([base, goal_line], voice_mode)

    # 7. Work Manager / Tasks / Overdue / Deadlines
    if any(k in q for k in ('work', 'task', 'overdue', 'deadline', 'reminder', 'job', 'project')):
        lines = [
            f"For {focus_label}, Work Manager is at {st['work']['percentage']}% "
            f"({st['work']['completed']}/{st['work']['total']} tasks, {st['work']['pending']} pending, {st['work']['overdue']} overdue)."
        ]
        if overdue:
            lines.append("Overdue tasks needing immediate attention: " + ', '.join(f"'{t.title}' ({t.get_priority_display()}, {t.scheduled_date})" for t in overdue[:5]) + '.')
        if pending:
            lines.append("Top upcoming pending tasks: " + ', '.join(f"'{t.title}' ({t.get_priority_display()}, {t.scheduled_date})" for t in pending[:5]) + '.')
        if not overdue and not pending:
            lines.append("All your work tasks are currently completed.")
        return _format_answer(lines, voice_mode)

    # 8. Trends / Comparison / Improvement / Weakest Section
    if any(k in q for k in ('trend', 'compar', 'improv', 'better', 'worse', 'weak', 'lowest', 'score', 'percent', 'overall', 'progress', 'summary', 'how am i')):
        wst = snapshot['week_stats']
        mst = snapshot['month_stats']
        section_scores = {
            'Diet': st['diet']['percentage'],
            'Exercise': st['exercise']['percentage'],
            'Work': st['work']['percentage'],
        }
        weakest = min(section_scores, key=section_scores.get)
        strongest = max(section_scores, key=section_scores.get)
        active_days = [b for b in snapshot['series_7d'] if b['overall_total'] > 0]
        avg_7d = round(sum(b['overall_pct'] for b in active_days) / len(active_days), 1) if active_days else 0.0
        return _format_answer([
            f"For {focus_label}, your overall completion is {st['overall']['percentage']}% ({st['overall']['completed']}/{st['overall']['total']}). "
            f"Weekly rate is {wst['overall']['percentage']}% and monthly rate is {mst['overall']['percentage']}% (7-day active average: {avg_7d}%).",
            f"Your strongest area is {strongest} ({section_scores[strongest]}%) while {weakest} ({section_scores[weakest]}%) has the biggest room to boost your overall score.",
        ], voice_mode)

    # 9. Per Day Record / Reports
    if any(k in q for k in ('report', 'record', 'download', 'pdf', 'export', 'history', 'archive')):
        rec_count = len(snapshot['recent_records'])
        return _format_answer([
            f"You currently have {rec_count} stored daily record(s) in Per Day Record.",
            "Open Per Day Record in the sidebar to inspect any date's completion rate, missed items, and statistic bar graphs, then click Download Report (or Print / PDF) to export it.",
        ], voice_mode)

    # 10. Specific general question + LifeOS tie-in (e.g., sleep, water, focus, study, coding, etc.)
    if item_hits:
        return _format_answer([
            f"From your LifeOS records: {'; '.join(item_hits)}.",
            f"Overall today you're at {tst['overall']['percentage']}% ({tst['overall']['completed']}/{tst['overall']['total']}).",
        ], voice_mode)

    # Helpful contextual answer acknowledging the exact question + offering concrete data context
    top_task = overdue[0] if overdue else (pending[0] if pending else None)
    context_hook = (
        f"Right now in your LifeOS workspace, you're at {tst['overall']['percentage']}% overall today"
        + (f", with '{top_task.title}' ({top_task.get_priority_display()} priority) next up in Work Manager." if top_task else ".")
    )
    return _format_answer([
        f"I received your question: \"{prompt.strip()}\".",
        context_hook,
        "Note: Open-ended LLM reasoning via Ollama Cloud currently returned 402 (credits needed at ollama.com/plans). Add Ollama Cloud credits or set a free Google Gemini / Groq key in AI Settings above for full conversational AI answers on general topics, or ask me directly about your meals, calories, workouts, tasks, missed items, or weekly progress!",
    ], voice_mode)


def _call_ollama(api_key: str, base_url: str, model: str, messages: list[dict]) -> str:
    payload = json.dumps({'model': model, 'messages': messages, 'stream': False}).encode('utf-8')
    req = urllib.request.Request(
        f'{base_url}/api/chat',
        data=payload,
        headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'},
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode('utf-8'))
    reply = (data.get('message') or {}).get('content', '').strip()
    if not reply:
        raise ValueError('Empty response from Ollama API.')
    return reply


def _call_gemini(api_key: str, model: str, system_prompt: str, messages: list[dict]) -> str:
    chosen = model or 'gemini-2.5-flash'
    contents = []
    for m in messages:
        if m['role'] == 'system':
            continue
        contents.append({
            'role': 'model' if m['role'] == 'assistant' else 'user',
            'parts': [{'text': m['content']}],
        })
    payload = json.dumps({
        'system_instruction': {'parts': [{'text': system_prompt}]},
        'contents': contents,
    }).encode('utf-8')
    req = urllib.request.Request(
        f'https://generativelanguage.googleapis.com/v1beta/models/{chosen}:generateContent?key={api_key}',
        data=payload,
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode('utf-8'))
    candidates = data.get('candidates') or []
    parts = ((candidates[0].get('content') or {}).get('parts') or []) if candidates else []
    reply = ''.join(p.get('text', '') for p in parts).strip()
    if not reply:
        raise ValueError('Empty response from Gemini API.')
    return reply


def _call_openai_compat(api_key: str, model: str, messages: list[dict], base_url: str = 'https://api.groq.com/openai/v1') -> str:
    chosen = model or 'llama-3.3-70b-versatile'
    payload = json.dumps({'model': chosen, 'messages': messages}).encode('utf-8')
    req = urllib.request.Request(
        f'{base_url.rstrip("/")}/chat/completions',
        data=payload,
        headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'},
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode('utf-8'))
    choices = data.get('choices') or []
    reply = ((choices[0].get('message') or {}).get('content', '') if choices else '').strip()
    if not reply:
        raise ValueError('Empty response from OpenAI-compatible API.')
    return reply


def ask_lifeos_assistant(
    user,
    user_prompt: str,
    history_messages: list[dict] | None = None,
    model: str | None = None,
    voice_mode: bool = False,
) -> dict:
    """Send query + rich user LifeOS data to configured AI provider, falling back cleanly."""
    now_today = timezone.localdate()
    target_date, period = _resolve_target_date_and_period(user_prompt, now_today)
    snapshot = _collect_user_snapshot(user, target_date=target_date, period=period)
    system_prompt = _build_system_prompt(user, snapshot, voice_mode=voice_mode)

    profile = snapshot['profile']
    provider = profile.ai_provider or UserProfile.AI_OLLAMA
    user_key = (profile.ai_api_key or '').strip()
    user_model = (profile.ai_model or '').strip()

    chosen_model = (model or user_model or getattr(settings, 'OLLAMA_MODEL', 'glm-5.3-flash')).strip() or 'glm-5.3-flash'
    api_key = user_key or getattr(settings, 'OLLAMA_API_KEY', '').strip()
    base_url = getattr(settings, 'OLLAMA_BASE_URL', 'https://ollama.com').rstrip('/')

    messages = [{'role': 'system', 'content': system_prompt}]
    for msg in (history_messages or [])[-8:]:
        if msg.get('role') in ('user', 'assistant') and msg.get('content'):
            messages.append({'role': msg['role'], 'content': msg['content']})
    messages.append({'role': 'user', 'content': user_prompt})

    if not api_key:
        return {
            'reply': _build_question_aware_reply(user, user_prompt, snapshot, voice_mode),
            'model': 'lifeos-data-engine',
            'source': 'fallback',
            'warning': 'No LLM API key configured — answered using LifeOS data engine.',
        }

    try:
        if provider == UserProfile.AI_GEMINI:
            used_model = user_model or 'gemini-2.5-flash'
            reply = _call_gemini(api_key, used_model, system_prompt, messages)
            return {'reply': reply, 'model': used_model, 'source': 'gemini', 'warning': ''}
        if provider == UserProfile.AI_OPENAI_COMPAT:
            used_model = user_model or 'llama-3.3-70b-versatile'
            reply = _call_openai_compat(api_key, used_model, messages)
            return {'reply': reply, 'model': used_model, 'source': 'openai_compat', 'warning': ''}
        reply = _call_ollama(api_key, base_url, chosen_model, messages)
        return {'reply': reply, 'model': chosen_model, 'source': 'ollama', 'warning': ''}
    except urllib.error.HTTPError as exc:
        if exc.code == 402:
            warn = 'Ollama Cloud returned 402 (credits required at ollama.com/plans) — using LifeOS data-aware assistant (or switch to a free Gemini/Groq key in AI Settings).'
        elif exc.code in (401, 403):
            warn = f'{provider} API key rejected (HTTP {exc.code}) — using LifeOS data-aware assistant.'
        else:
            warn = f'{provider} returned HTTP {exc.code} — using LifeOS data-aware assistant.'
        return {
            'reply': _build_question_aware_reply(user, user_prompt, snapshot, voice_mode),
            'model': 'lifeos-data-engine',
            'source': 'fallback',
            'warning': warn,
        }
    except Exception:
        return {
            'reply': _build_question_aware_reply(user, user_prompt, snapshot, voice_mode),
            'model': 'lifeos-data-engine',
            'source': 'fallback',
            'warning': f'{provider} unreachable — using LifeOS data-aware assistant.',
        }
