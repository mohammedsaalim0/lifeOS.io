import json
import urllib.error
import urllib.request
from django.conf import settings
from django.utils import timezone

from work.models import WorkTask
from .services import build_day_breakdown, compute_section_stats

DEFAULT_MODELS = [
    'glm-5.3-flash',
    'gpt-oss:20b',
    'gemma4:31b',
    'deepseek-v4.1-flash',
    'kimi-k2.6',
    'hy4',
]


def fetch_available_ollama_models() -> list[str]:
    """Return available Ollama Cloud models, falling back to DEFAULT_MODELS."""
    api_key = getattr(settings, 'OLLAMA_API_KEY', '')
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


def _collect_user_snapshot(user) -> dict:
    today = timezone.localdate()
    now = timezone.now()
    stats = compute_section_stats(user, today, today)
    breakdown = build_day_breakdown(user, today)
    overdue_tasks = [
        t for t in WorkTask.objects.filter(user=user, is_completed=False)
        if t.get_status(now=now) == WorkTask.STATUS_OVERDUE
    ]
    return {
        'today': today.isoformat(),
        'stats': stats,
        'missed_today': breakdown['missed_items'],
        'completed_today': breakdown['completed_items'],
        'overdue_tasks': overdue_tasks,
    }


def _build_system_prompt(user, snapshot: dict, voice_mode: bool) -> str:
    st = snapshot['stats']
    missed_lines = ', '.join(
        f"{m['section']}: {m['title']}" for m in snapshot['missed_today'][:12]
    ) or 'None'
    overdue_lines = ', '.join(
        f"{t.title} ({t.scheduled_date})" for t in snapshot['overdue_tasks'][:8]
    ) or 'None'

    voice_instruction = (
        'You are on a live voice web call with the user. Respond in clear, natural spoken sentences '
        '(2-4 concise sentences, no markdown bullets, asterisks, tables, or emojis) so speech synthesis reads naturally.'
        if voice_mode
        else 'Provide clear, actionable, concise answers with practical next steps.'
    )

    return (
        f"You are LifeOS AI, a supportive personal productivity, diet, fitness, and work coach for @{user.username}.\n"
        f"{voice_instruction}\n\n"
        f"Live User Snapshot for {snapshot['today']}:\n"
        f"- Overall Completion: {st['overall']['percentage']}% ({st['overall']['completed']}/{st['overall']['total']} items)\n"
        f"- Diet: {st['diet']['completed']}/{st['diet']['total']} meals ({st['diet']['percentage']}%), "
        f"Calories: {st['diet']['calories_completed']}/{st['diet']['calorie_goal']} kcal, "
        f"Protein: {st['diet']['protein_completed']}/{st['diet']['protein_goal']}g\n"
        f"- Exercise: {st['exercise']['completed']}/{st['exercise']['total']} workouts ({st['exercise']['percentage']}%), "
        f"{st['exercise']['duration_completed']}/{st['exercise']['duration_goal']} min, "
        f"{st['exercise']['calories_burned']} kcal burned\n"
        f"- Work: {st['work']['completed']}/{st['work']['total']} tasks ({st['work']['percentage']}%), "
        f"{st['work']['pending']} pending, {st['work']['overdue']} overdue today\n"
        f"- Missed/Remaining Today: {missed_lines}\n"
        f"- All Overdue Work Tasks: {overdue_lines}\n"
    )


def _build_smart_fallback(user, prompt: str, snapshot: dict, voice_mode: bool) -> str:
    """Answer user productivity, diet, exercise, or work questions using live LifeOS data."""
    q = prompt.lower()
    st = snapshot['stats']
    missed = snapshot['missed_today']
    overdue = snapshot['overdue_tasks']

    if any(k in q for k in ('miss', 'pending', 'left', 'remain', 'todo', 'unfinished')):
        if not missed and not overdue:
            return (
                f"You have zero missed items today and your overall completion is {st['overall']['percentage']}%. "
                "Great job staying on top of your schedule!"
            )
        parts = []
        if missed:
            names = ', '.join(f"{m['title']} ({m['section']})" for m in missed[:5])
            parts.append(f"Today you still have {len(missed)} uncompleted item(s): {names}.")
        if overdue:
            ov_names = ', '.join(t.title for t in overdue[:4])
            parts.append(f"You also have {len(overdue)} overdue work task(s): {ov_names}.")
        return ' '.join(parts)

    if any(k in q for k in ('diet', 'meal', 'calor', 'protein', 'eat', 'food', 'nutrition', 'goal')):
        rem_cal = max(0, st['diet']['calorie_goal'] - st['diet']['calories_completed'])
        rem_pro = max(0, st['diet']['protein_goal'] - st['diet']['protein_completed'])
        return (
            f"Today in Diet Tracker you've completed {st['diet']['completed']} of {st['diet']['total']} meals "
            f"({st['diet']['calories_completed']} of {st['diet']['calorie_goal']} kcal and "
            f"{st['diet']['protein_completed']}g of {st['diet']['protein_goal']}g protein). "
            f"You have {rem_cal} kcal and {rem_pro}g protein remaining toward your daily target."
        )

    if any(k in q for k in ('exercise', 'workout', 'fitness', 'gym', 'run', 'cardio', 'duration')):
        rem_min = max(0, st['exercise']['duration_goal'] - st['exercise']['duration_completed'])
        return (
            f"In Exercise Tracker today, you've completed {st['exercise']['completed']} of {st['exercise']['total']} "
            f"workouts totaling {st['exercise']['duration_completed']} minutes and {st['exercise']['calories_burned']} kcal burned. "
            f"You need {rem_min} more active minutes to hit your {st['exercise']['duration_goal']}-minute daily goal."
        )

    if any(k in q for k in ('work', 'task', 'overdue', 'deadline', 'priority', 'remind')):
        ov_text = f" Focus first on overdue tasks: {', '.join(t.title for t in overdue[:3])}." if overdue else ''
        return (
            f"In Work Manager today, you've finished {st['work']['completed']} of {st['work']['total']} tasks "
            f"({st['work']['pending']} pending, {st['work']['overdue']} overdue).{ov_text}"
        )

    if any(k in q for k in ('report', 'record', 'download', 'history')):
        return (
            "You can open Per Day Record in the sidebar to inspect any previous day's completion rate, "
            "missed items, statistic bar graphs, and click Download Report for an offline performance report."
        )

    summary = (
        f"Here is your live LifeOS summary for {snapshot['today']}: your overall completion rate is "
        f"{st['overall']['percentage']}% ({st['overall']['completed']} of {st['overall']['total']} items). "
        f"Diet is at {st['diet']['percentage']}%, Exercise is at {st['exercise']['percentage']}%, and Work is at {st['work']['percentage']}%."
    )
    if missed:
        summary += f" You currently have {len(missed)} uncompleted item(s) today, starting with {missed[0]['title']}."
    if not voice_mode:
        summary += " Ask me about your missed items, calories left, workouts, overdue tasks, or daily records!"
    return summary


def ask_lifeos_assistant(
    user,
    user_prompt: str,
    history_messages: list[dict] | None = None,
    model: str | None = None,
    voice_mode: bool = False,
) -> dict:
    """Send query to Ollama Cloud API with live LifeOS context, falling back cleanly if unavailable."""
    snapshot = _collect_user_snapshot(user)
    system_prompt = _build_system_prompt(user, snapshot, voice_mode=voice_mode)

    chosen_model = (model or getattr(settings, 'OLLAMA_MODEL', 'glm-5.3-flash')).strip() or 'glm-5.3-flash'
    api_key = getattr(settings, 'OLLAMA_API_KEY', '').strip()
    base_url = getattr(settings, 'OLLAMA_BASE_URL', 'https://ollama.com').rstrip('/')

    messages = [{'role': 'system', 'content': system_prompt}]
    for msg in (history_messages or [])[-8:]:
        if msg.get('role') in ('user', 'assistant') and msg.get('content'):
            messages.append({'role': msg['role'], 'content': msg['content']})
    messages.append({'role': 'user', 'content': user_prompt})

    if not api_key:
        return {
            'reply': _build_smart_fallback(user, user_prompt, snapshot, voice_mode),
            'model': 'lifeos-context',
            'source': 'fallback',
            'warning': 'OLLAMA_API_KEY is not configured — using LifeOS built-in assistant.',
        }

    payload = json.dumps({
        'model': chosen_model,
        'messages': messages,
        'stream': False,
    }).encode('utf-8')

    req = urllib.request.Request(
        f'{base_url}/api/chat',
        data=payload,
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
        },
        method='POST',
    )

    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        reply = (data.get('message') or {}).get('content', '').strip()
        if reply:
            return {
                'reply': reply,
                'model': chosen_model,
                'source': 'ollama',
                'warning': '',
            }
        raise ValueError('Empty response from Ollama API.')
    except urllib.error.HTTPError as exc:
        if exc.code == 402:
            warn = 'Ollama Cloud returned 402 (credits required at ollama.com/plans) — answered with LifeOS live context assistant.'
        elif exc.code == 401:
            warn = 'Ollama API key was rejected (401) — answered with LifeOS live context assistant.'
        else:
            warn = f'Ollama Cloud returned HTTP {exc.code} — answered with LifeOS live context assistant.'
        return {
            'reply': _build_smart_fallback(user, user_prompt, snapshot, voice_mode),
            'model': chosen_model,
            'source': 'fallback',
            'warning': warn,
        }
    except Exception:
        return {
            'reply': _build_smart_fallback(user, user_prompt, snapshot, voice_mode),
            'model': chosen_model,
            'source': 'fallback',
            'warning': 'Ollama Cloud unreachable — answered with LifeOS live context assistant.',
        }
