from datetime import date
from html import escape
from django.utils import timezone

from .services import sync_daily_record


def _svg_completion_bars(stats: dict) -> str:
    """Render a crisp inline SVG bar chart of completion percentages by section."""
    bars = [
        ('Overall', stats['overall']['percentage'], '#4f46e5'),
        ('Diet', stats['diet']['percentage'], '#10b981'),
        ('Exercise', stats['exercise']['percentage'], '#3b82f6'),
        ('Work', stats['work']['percentage'], '#f59e0b'),
    ]
    width = 520
    height = 220
    chart_top = 24
    chart_bottom = 175
    chart_height = chart_bottom - chart_top
    bar_width = 64
    gap = 44
    start_x = 64

    lines = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Section Completion Bar Graph">',
        f'<rect width="{width}" height="{height}" rx="12" fill="#f8fafc" stroke="#e2e8f0"/>',
    ]

    for pct_tick in (0, 25, 50, 75, 100):
        y = chart_bottom - (pct_tick / 100.0) * chart_height
        lines.append(
            f'<line x1="46" y1="{y:.1f}" x2="{width - 20}" y2="{y:.1f}" stroke="#e2e8f0" stroke-dasharray="3 3"/>'
        )
        lines.append(
            f'<text x="38" y="{y + 4:.1f}" text-anchor="end" font-size="11" fill="#64748b" font-family="Inter,Arial,sans-serif">{pct_tick}%</text>'
        )

    for idx, (label, pct, color) in enumerate(bars):
        x = start_x + idx * (bar_width + gap)
        h = max(2.0 if pct > 0 else 0.0, (pct / 100.0) * chart_height)
        y = chart_bottom - h
        lines.append(
            f'<rect x="{x}" y="{chart_top}" width="{bar_width}" height="{chart_height}" rx="8" fill="#e2e8f0" opacity="0.45"/>'
        )
        if h > 0:
            lines.append(
                f'<rect x="{x}" y="{y:.1f}" width="{bar_width}" height="{h:.1f}" rx="8" fill="{color}"/>'
            )
        lines.append(
            f'<text x="{x + bar_width / 2:.1f}" y="{max(16.0, y - 6):.1f}" text-anchor="middle" font-size="12" font-weight="700" fill="#0f172a" font-family="Inter,Arial,sans-serif">{pct:.1f}%</text>'
        )
        lines.append(
            f'<text x="{x + bar_width / 2:.1f}" y="{chart_bottom + 22}" text-anchor="middle" font-size="12" font-weight="600" fill="#334155" font-family="Inter,Arial,sans-serif">{escape(label)}</text>'
        )

    lines.append('</svg>')
    return ''.join(lines)


def _svg_counts_bars(stats: dict) -> str:
    """Render an inline SVG grouped bar chart comparing completed vs missed counts per section."""
    groups = [
        ('Diet', stats['diet']['completed'], stats['diet']['pending']),
        ('Exercise', stats['exercise']['completed'], stats['exercise']['pending']),
        ('Work', stats['work']['completed'], stats['work']['pending'] + stats['work']['overdue']),
    ]
    max_val = max(1, *(max(c, m) for _, c, m in groups))
    width = 520
    height = 220
    chart_top = 28
    chart_bottom = 175
    chart_height = chart_bottom - chart_top
    bar_w = 36
    group_step = 148
    start_x = 84

    lines = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Completed vs Missed Bar Graph">',
        f'<rect width="{width}" height="{height}" rx="12" fill="#f8fafc" stroke="#e2e8f0"/>',
        '<circle cx="345" cy="16" r="5" fill="#10b981"/><text x="355" y="20" font-size="11" fill="#334155" font-family="Inter,Arial,sans-serif">Completed</text>',
        '<circle cx="430" cy="16" r="5" fill="#ef4444"/><text x="440" y="20" font-size="11" fill="#334155" font-family="Inter,Arial,sans-serif">Missed</text>',
        f'<line x1="40" y1="{chart_bottom}" x2="{width - 20}" y2="{chart_bottom}" stroke="#cbd5e1"/>',
    ]

    for idx, (label, comp, missed) in enumerate(groups):
        gx = start_x + idx * group_step
        ch = (comp / max_val) * chart_height
        mh = (missed / max_val) * chart_height
        cy = chart_bottom - ch
        my = chart_bottom - mh
        if ch > 0:
            lines.append(f'<rect x="{gx}" y="{cy:.1f}" width="{bar_w}" height="{ch:.1f}" rx="6" fill="#10b981"/>')
        if mh > 0:
            lines.append(f'<rect x="{gx + bar_w + 10}" y="{my:.1f}" width="{bar_w}" height="{mh:.1f}" rx="6" fill="#ef4444"/>')
        lines.append(
            f'<text x="{gx + bar_w / 2:.1f}" y="{cy - 5:.1f}" text-anchor="middle" font-size="11" font-weight="700" fill="#065f46" font-family="Inter,Arial,sans-serif">{comp}</text>'
        )
        lines.append(
            f'<text x="{gx + bar_w + 10 + bar_w / 2:.1f}" y="{my - 5:.1f}" text-anchor="middle" font-size="11" font-weight="700" fill="#991b1b" font-family="Inter,Arial,sans-serif">{missed}</text>'
        )
        lines.append(
            f'<text x="{gx + bar_w + 5:.1f}" y="{chart_bottom + 22}" text-anchor="middle" font-size="12" font-weight="600" fill="#334155" font-family="Inter,Arial,sans-serif">{escape(label)}</text>'
        )

    lines.append('</svg>')
    return ''.join(lines)


def build_daily_report_html(user, target_date: date) -> str:
    """Generate a standalone offline-ready HTML performance report for target_date."""
    record, breakdown = sync_daily_record(user, target_date)
    st = breakdown['stats']
    missed = breakdown['missed_items']
    completed = breakdown['completed_items']
    generated_at = timezone.localtime(timezone.now()).strftime('%Y-%m-%d %H:%M')

    missed_rows = ''.join(
        f"""
        <tr>
            <td><span class="pill pill-missed">{escape(item['section'])}</span></td>
            <td>{escape(item['badge'])}</td>
            <td><strong>{escape(item['title'])}</strong><div class="muted">{escape(item['detail'])}</div></td>
            <td>{escape(item['time'] or '—')}</td>
            <td><span class="status-tag">{escape(item['status'].upper())}</span></td>
        </tr>
        """
        for item in missed
    ) or '<tr><td colspan="5" class="empty">Zero missed items for this day! Great execution.</td></tr>'

    completed_rows = ''.join(
        f"""
        <tr>
            <td><span class="pill pill-done">{escape(item['section'])}</span></td>
            <td>{escape(item['badge'])}</td>
            <td><strong>{escape(item['title'])}</strong><div class="muted">{escape(item['detail'])}</div></td>
            <td>{escape(item['time'] or '—')}</td>
        </tr>
        """
        for item in completed
    ) or '<tr><td colspan="4" class="empty">No completed items recorded on this date.</td></tr>'

    reflection_block = (
        f'<div class="card"><h3>Daily Reflection</h3><p>{escape(record.reflection_note)}</p></div>'
        if record.reflection_note
        else ''
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>LifeOS Daily Report — {target_date.isoformat()}</title>
<style>
  body {{ font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f4f7fb; color: #0f172a; margin: 0; padding: 28px; }}
  .container {{ max-width: 1020px; margin: 0 auto; }}
  .header {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 16px; background: #0f172a; color: #fff; padding: 24px 28px; border-radius: 16px; margin-bottom: 20px; }}
  .header h1 {{ margin: 0 0 4px; font-size: 22px; }}
  .header small {{ color: #cbd5e1; }}
  .print-btn {{ background: #4f46e5; color: #fff; border: none; padding: 10px 16px; border-radius: 8px; font-weight: 600; cursor: pointer; }}
  .grid-4 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 14px; margin-bottom: 20px; }}
  .grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 16px; margin-bottom: 20px; }}
  .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 18px 20px; margin-bottom: 20px; }}
  .kpi-label {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: #64748b; font-weight: 700; }}
  .kpi-value {{ font-size: 28px; font-weight: 800; margin: 6px 0 4px; }}
  .muted {{ font-size: 12px; color: #64748b; }}
  h2, h3 {{ margin: 0 0 12px; font-size: 16px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 10px 8px; border-bottom: 1px solid #e2e8f0; vertical-align: top; }}
  th {{ font-size: 11px; text-transform: uppercase; color: #64748b; }}
  .pill {{ display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
  .pill-missed {{ background: #fee2e2; color: #b91c1c; }}
  .pill-done {{ background: #dcfce7; color: #15803d; }}
  .status-tag {{ font-size: 11px; font-weight: 700; color: #dc2626; }}
  .empty {{ text-align: center; color: #64748b; padding: 20px; }}
  @media print {{ body {{ background: #fff; padding: 0; }} .print-btn {{ display: none; }} .card {{ break-inside: avoid; }} }}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <div>
      <h1>LifeOS Daily Performance Report — {escape(target_date.strftime('%A, %b %d, %Y'))}</h1>
      <small>User: @{escape(user.username)} • Generated: {escape(generated_at)}</small>
    </div>
    <button class="print-btn" onclick="window.print()">Print / Save PDF</button>
  </div>

  <div class="grid-4">
    <div class="card" style="margin:0;">
      <div class="kpi-label">Overall Completion Rate</div>
      <div class="kpi-value" style="color:#4f46e5;">{st['overall']['percentage']}%</div>
      <div class="muted">{st['overall']['completed']} / {st['overall']['total']} total items completed</div>
    </div>
    <div class="card" style="margin:0;">
      <div class="kpi-label">Diet Tracker</div>
      <div class="kpi-value" style="color:#10b981;">{st['diet']['percentage']}%</div>
      <div class="muted">{st['diet']['completed']} / {st['diet']['total']} meals • {st['diet']['calories_completed']} kcal</div>
    </div>
    <div class="card" style="margin:0;">
      <div class="kpi-label">Exercise Tracker</div>
      <div class="kpi-value" style="color:#3b82f6;">{st['exercise']['percentage']}%</div>
      <div class="muted">{st['exercise']['completed']} / {st['exercise']['total']} workouts • {st['exercise']['duration_completed']} min</div>
    </div>
    <div class="card" style="margin:0;">
      <div class="kpi-label">Work Manager</div>
      <div class="kpi-value" style="color:#d97706;">{st['work']['percentage']}%</div>
      <div class="muted">{st['work']['completed']} / {st['work']['total']} tasks • {st['work']['overdue']} overdue</div>
    </div>
  </div>

  <div class="grid-2">
    <div class="card" style="margin:0;">
      <h3>Statistic Bars — Completion %</h3>
      {_svg_completion_bars(st)}
    </div>
    <div class="card" style="margin:0;">
      <h3>Statistic Bars — Completed vs Missed</h3>
      {_svg_counts_bars(st)}
    </div>
  </div>

  <div class="card">
    <h2>Missed Items ({len(missed)})</h2>
    <table>
      <thead><tr><th>Section</th><th>Category</th><th>Item</th><th>Time</th><th>Status</th></tr></thead>
      <tbody>{missed_rows}</tbody>
    </table>
  </div>

  <div class="card">
    <h2>Completed Items ({len(completed)})</h2>
    <table>
      <thead><tr><th>Section</th><th>Category</th><th>Item</th><th>Time</th></tr></thead>
      <tbody>{completed_rows}</tbody>
    </table>
  </div>

  {reflection_block}
</div>
</body>
</html>
"""
