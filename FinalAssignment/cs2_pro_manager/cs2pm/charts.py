"""Statistical charts, drawn with matplotlib and returned as base64 PNG strings.

Uses the Figure class directly (not pyplot) so it is safe inside a web server.
Colors follow the game: Terrorist amber for 'before', Counter-Terrorist blue for 'after'.
"""
import base64
import io

from matplotlib.figure import Figure

INK, MUTED, GRID = "#0F1B26", "#5B6B79", "#E6EBEF"
AMBER, BLUE = "#C98A2B", "#2A6CB0"


def _encode(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=140, bbox_inches="tight", facecolor="white")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _style(ax):
    ax.set_facecolor("white")
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#CBD5DD")
    ax.tick_params(colors=MUTED, labelsize=9, length=0, pad=6)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def form_chart(form_df, change_dates, focus_date=None, title=""):
    """Rolling win rate over time with a marker for each roster change."""
    fig = Figure(figsize=(9, 3.4))
    ax = fig.subplots()
    _style(ax)
    if form_df.empty:
        ax.text(0.5, 0.5, "Not enough maps for a rolling average", ha="center", color=MUTED,
                transform=ax.transAxes)
    elif focus_date is not None:
        before = form_df[form_df["played_on"] < focus_date]
        after = form_df[form_df["played_on"] >= focus_date]
        ax.plot(before["played_on"], before["rolling_win_pct"], color=AMBER, lw=2, label="Before the change")
        ax.plot(after["played_on"], after["rolling_win_pct"], color=BLUE, lw=2, label="After the change")
        ax.legend(frameon=False, fontsize=9, loc="upper left")
    else:
        ax.plot(form_df["played_on"], form_df["rolling_win_pct"], color=BLUE, lw=2)
    for d in change_dates:
        is_focus = focus_date is not None and d == focus_date
        ax.axvline(d, color=INK if is_focus else MUTED, ls="-" if is_focus else ":", lw=1.4 if is_focus else 1)
    ax.axhline(50, color=MUTED, lw=0.8, ls="--")
    ax.set_ylim(0, 100)
    ax.set_ylabel("Win rate, last 10 maps (%)", color=MUTED, fontsize=9)
    # The page's card heading acts as the chart title, so none is drawn inside the image.
    fig.autofmt_xdate()
    return _encode(fig)


def impact_chart(impact):
    """Before/after win rates with 95% intervals, so overlap is visible at a glance."""
    fig = Figure(figsize=(4.6, 3.4))
    ax = fig.subplots()
    _style(ax)
    for x, key, color, label in ((0, "before", AMBER, "Before"), (1, "after", BLUE, "After")):
        s = impact[key]
        if not s["n"]:
            continue
        err = [[s["win_rate_pct"] - s["ci_low_pct"]], [s["ci_high_pct"] - s["win_rate_pct"]]]
        ax.bar(x, s["win_rate_pct"], color=color, width=0.55)
        ax.errorbar(x, s["win_rate_pct"], yerr=err, color=INK, capsize=5, lw=1.4)
        ax.text(x, 3, f"{s['wins']}/{s['n']} maps", ha="center", color="white", fontsize=9, fontweight="bold")
    ax.axhline(50, color=MUTED, lw=0.8, ls="--")
    ax.set_xticks([0, 1], ["Before", "After"])
    ax.set_ylim(0, 100)
    ax.set_ylabel("Win rate (%) with 95% interval", color=MUTED, fontsize=9)
    return _encode(fig)


def edge_chart(scout):
    """Per-map edge for team A: bars to the right favor us, bars to the left favor them."""
    edges = list(reversed(scout["map_edges"]))
    fig = Figure(figsize=(8, 3.8))
    ax = fig.subplots()
    _style(ax)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.grid(axis="y", visible=False)
    for i, e in enumerate(edges):
        color = BLUE if e["edge_pts"] >= 0 else AMBER
        ax.barh(i, e["edge_pts"], color=color, alpha=0.45 if e["low_sample"] else 1,
                hatch="//" if e["low_sample"] else None, edgecolor="white")
        side = "left" if e["edge_pts"] >= 0 else "right"
        pad = 1.5 if e["edge_pts"] >= 0 else -1.5
        ax.text(e["edge_pts"] + pad, i, f"{e['a_n']} vs {e['b_n']} maps", va="center",
                ha=side, color=MUTED, fontsize=8)
    ax.set_yticks(range(len(edges)), [e["map"] for e in edges])
    ax.axvline(0, color=INK, lw=1)
    lim = max(30, max(abs(e["edge_pts"]) for e in edges) + 15)
    ax.set_xlim(-lim, lim)
    ax.set_xlabel(f"Edge in percentage points  (favors {scout['team_b']}  <  0  >  favors {scout['team_a']})",
                  color=MUTED, fontsize=9)
    return _encode(fig)
