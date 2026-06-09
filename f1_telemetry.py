#!/usr/bin/env python3
"""
F1 Telemetry Dashboard — Throttle, Brake, Speed, Gear + DRS zones + Track Map
Usage:
  python3 f1_telemetry.py                          # Monaco 2026 Race
  python3 f1_telemetry.py 2026 Monaco R
  python3 f1_telemetry.py 2026 Silverstone Q
  python3 f1_telemetry.py 2025 Spa R
"""
import sys
import warnings
import pandas as pd
import numpy as np
import fastf1
import plotly.graph_objects as go
from plotly.subplots import make_subplots

warnings.filterwarnings('ignore')
fastf1.Cache.enable_cache('/tmp/f1cache')

# ── Args ─────────────────────────────────────────────────────────────────────
year         = int(sys.argv[1]) if len(sys.argv) > 1 else 2026
gp           = sys.argv[2]      if len(sys.argv) > 2 else 'Monaco'
session_type = sys.argv[3]      if len(sys.argv) > 3 else 'R'
session_label = {'R': 'Race', 'Q': 'Qualifying', 'S': 'Sprint'}.get(session_type, session_type)

TARGET_TEAMS = {
    'Red Bull Racing': {'color': '#3671C6', 'short': 'Red Bull'},
    'Mercedes':        {'color': '#27F4D2', 'short': 'Mercedes'},
    'Ferrari':         {'color': '#E8002D', 'short': 'Ferrari'},
    'McLaren':         {'color': '#FF8000', 'short': 'McLaren'},
}

# ── Load main session ─────────────────────────────────────────────────────────
print(f"Loading {gp} {year} {session_label}...")
session = fastf1.get_session(year, gp, session_type)
session.load(telemetry=True, laps=True, weather=False, messages=False)

# ── Fetch track layout (try current year first, fall back to earlier years) ──
def get_track_map(gp_name):
    """Return (x, y, speed) arrays for a speed-coloured track map, or None."""
    for yr in [year, year - 1, year - 2, 2024, 2023]:
        for st in ['Q', 'R']:
            try:
                s = fastf1.get_session(yr, gp_name, st)
                s.load(telemetry=True, laps=True, weather=False, messages=False)
                fastest = s.laps.pick_fastest()
                pos = fastest.get_pos_data()
                if len(pos) == 0:
                    continue
                car = fastest.get_car_data().add_distance()
                merged = pd.merge_asof(
                    car[['Time', 'Speed']].sort_values('Time'),
                    pos[['Time', 'X', 'Y']].sort_values('Time'),
                    on='Time'
                ).dropna()
                if len(merged) < 50:
                    continue
                print(f"  Track map: using {gp_name} {yr} {st} ({len(merged)} points)")
                return merged['X'].values, merged['Y'].values, merged['Speed'].values
            except Exception:
                continue
    return None

track = get_track_map(gp)

# ── Pull telemetry for each team ──────────────────────────────────────────────
team_telemetry = {}
for team_name, meta in TARGET_TEAMS.items():
    team_laps = session.laps[session.laps['Team'] == team_name]
    if team_laps.empty:
        print(f"  SKIP {team_name}: no laps")
        continue
    fastest  = team_laps.pick_fastest()
    driver   = fastest['Driver']
    lap_time = fastest['LapTime']
    try:
        tel = fastest.get_car_data().add_distance()
    except Exception as e:
        print(f"  SKIP {team_name}: {e}")
        continue

    tel['Brake_pct'] = tel['Brake'].astype(float) * 100
    tel['DRS_on']    = tel['DRS'].isin([10, 12, 14])
    team_telemetry[team_name] = {
        'tel': tel, 'driver': driver, 'lap_time': lap_time,
        'color': meta['color'], 'short': meta['short'],
    }
    lap_fmt = str(lap_time).split(' ')[-1].split('.')[0]
    print(f"  {meta['short']:12s}  {driver}  {lap_fmt}")

if not team_telemetry:
    print("No telemetry found."); sys.exit(1)

# ── Build figure ──────────────────────────────────────────────────────────────
# Rows: throttle | brake | speed | gear | [track map]
has_map = track is not None
n_tel   = 4   # telemetry panels
n_rows  = n_tel + (1 if has_map else 0)

tel_heights  = [0.16, 0.12, 0.14, 0.08]
map_height   = [0.40]
row_heights  = tel_heights + (map_height if has_map else [])

tel_titles  = ['Throttle (%)', 'Brake (%)', 'Speed (km/h)', 'Gear']
map_title   = [f'Circuit Layout — {gp}  (speed-coloured)']
subplot_titles = tel_titles + (map_title if has_map else [])

specs = [[{'type': 'xy'}]] * n_tel
if has_map:
    specs.append([{'type': 'xy'}])

fig = make_subplots(
    rows=n_rows, cols=1,
    shared_xaxes=False,
    vertical_spacing=0.035,
    subplot_titles=subplot_titles,
    row_heights=row_heights,
    specs=specs,
)

# ── Telemetry traces ──────────────────────────────────────────────────────────
for team_name, data in team_telemetry.items():
    tel   = data['tel']
    color = data['color']
    short = data['short']
    lap_fmt = str(data['lap_time']).split(' ')[-1].split('.')[0]
    label   = f"{short} ({data['driver']})  {lap_fmt}"

    dist     = tel['Distance'].values
    throttle = tel['Throttle'].values
    brake    = tel['Brake_pct'].values
    speed    = tel['Speed'].values
    gear     = tel['nGear'].values

    def trace(y, row, show_legend, hover_suffix):
        return go.Scatter(
            x=dist, y=y, mode='lines',
            line=dict(color=color, width=1.8),
            legendgroup=team_name, name=label,
            showlegend=show_legend,
            hovertemplate=f"<b>{short}</b>  %{{x:.0f}} m → %{{y:.1f}}{hover_suffix}<extra></extra>",
        )

    fig.add_trace(trace(throttle, 1, True,  '%'),      row=1, col=1)
    fig.add_trace(trace(brake,    2, False, '%'),      row=2, col=1)
    fig.add_trace(trace(speed,    3, False, ' km/h'),  row=3, col=1)

    fig.add_trace(go.Scatter(
        x=dist, y=gear, mode='lines',
        line=dict(color=color, width=1.8, shape='hv'),
        legendgroup=team_name, name=label, showlegend=False,
        hovertemplate=f"<b>{short}</b>  %{{x:.0f}} m → Gear %{{y}}<extra></extra>",
    ), row=4, col=1)

    # DRS highlight bands on throttle panel
    drs_on = tel['DRS_on'].values
    in_zone, zstart = False, 0
    for i, on in enumerate(drs_on):
        if on and not in_zone:
            zstart = dist[i]; in_zone = True
        elif not on and in_zone:
            fig.add_vrect(x0=zstart, x1=dist[i], row=1, col=1,
                fillcolor='rgba(255,255,50,0.08)', line_width=0, layer='below')
            in_zone = False

# ── Track map ─────────────────────────────────────────────────────────────────
if has_map:
    tx, ty, tspd = track

    # Grey outline (full track)
    fig.add_trace(go.Scatter(
        x=tx, y=ty, mode='lines',
        line=dict(color='#3a3a4a', width=14),
        showlegend=False, hoverinfo='skip',
    ), row=n_rows, col=1)

    # Speed-coloured overlay (segmented by colour)
    fig.add_trace(go.Scatter(
        x=tx, y=ty, mode='markers',
        marker=dict(
            color=tspd,
            colorscale=[
                [0.0,  '#1a1aff'],   # slow  → blue
                [0.35, '#00e5ff'],   # mid   → cyan
                [0.65, '#00ff88'],   # fast  → green
                [0.85, '#ffcc00'],   # faster→ yellow
                [1.0,  '#ff2200'],   # top   → red
            ],
            size=6,
            colorbar=dict(
                thickness=10, len=0.28,
                x=1.01, y=(map_height[0] / 2),
                tickfont=dict(size=9, color='#aaa'),
                title=dict(text='Speed<br>(km/h)', font=dict(size=10, color='#aaa')),
            ),
            showscale=True,
        ),
        showlegend=False,
        hovertemplate='Speed: %{marker.color:.0f} km/h<extra></extra>',
    ), row=n_rows, col=1)

# ── Layout styling ────────────────────────────────────────────────────────────
fastest_team = min(team_telemetry.values(), key=lambda d: d['lap_time'])
drs_any = any(d['tel']['DRS_on'].any() for d in team_telemetry.values())
subtitle = (
    f"Red Bull · Mercedes · Ferrari · McLaren  |  "
    f"Fastest: {fastest_team['short']} {fastest_team['driver']}  "
    f"{'|  DRS zones in yellow' if drs_any else ''}"
)

fig.update_layout(
    title=dict(
        text=(f"<b>{gp} GP {year} · {session_label} Telemetry</b><br>"
              f"<span style='font-size:12px;color:#888'>{subtitle}</span>"),
        x=0.5, xanchor='center', font=dict(size=20, color='white'),
    ),
    paper_bgcolor='#0f0f14',
    plot_bgcolor='#191923',
    font=dict(color='#cccccc', family='Inter, Segoe UI, Arial, sans-serif', size=12),
    legend=dict(
        bgcolor='rgba(18,18,28,0.95)', bordercolor='#3a3a4a', borderwidth=1,
        font=dict(size=13), x=1.01, y=0.99, xanchor='left', yanchor='top',
    ),
    height=1300 if has_map else 820,
    hovermode='x unified',
    margin=dict(l=65, r=210, t=115, b=55),
)

ax_style = dict(gridcolor='#252535', gridwidth=0.5, zeroline=False,
                tickfont=dict(size=10), showline=True, linecolor='#3a3a4a')
for r in range(1, n_tel + 1):
    fig.update_xaxes(**ax_style, title_text='Distance (m)' if r == n_tel else '',
                     title_font=dict(size=11), row=r, col=1)
    fig.update_yaxes(**ax_style, row=r, col=1)

fig.update_yaxes(title_text='Throttle %', range=[-2, 105],          row=1, col=1)
fig.update_yaxes(title_text='Brake %',    range=[-5, 108],          row=2, col=1)
fig.update_yaxes(title_text='km/h',                                  row=3, col=1)
fig.update_yaxes(title_text='Gear', tickvals=list(range(1, 9)),      row=4, col=1)

if has_map:
    fig.update_xaxes(showticklabels=False, showgrid=False, zeroline=False,
                     showline=False, row=n_rows, col=1)
    fig.update_yaxes(showticklabels=False, showgrid=False, zeroline=False,
                     showline=False, scaleanchor=f'x{n_rows}', scaleratio=1,
                     row=n_rows, col=1)
    fig.update_layout(**{f'xaxis{n_rows}': dict(showgrid=False, showline=False),
                         f'yaxis{n_rows}': dict(showgrid=False, showline=False,
                                                scaleanchor=f'x{n_rows}', scaleratio=1)})

for ann in fig.layout.annotations:
    ann.font.update(color='#888888', size=11)

# ── Save ──────────────────────────────────────────────────────────────────────
out = f"/Users/tusharsehgal/f1_{gp.replace(' ','_')}_{year}_{session_type}_telemetry.html"
fig.write_html(out, include_plotlyjs='cdn')
print(f"\nSaved → {out}")
