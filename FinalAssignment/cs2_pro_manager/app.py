"""CS2 Pro Manager: a scouting and roster-decision support system (Flask).

Run:  python app.py      then open http://127.0.0.1:5000
Routes validate input at the boundary and raise AppError subclasses; the error
handlers below turn those into friendly pages without exposing stack traces.
"""
import functools
import hmac
import logging
import os
import secrets
from contextlib import closing

import pandas as pd
from flask import (Flask, Response, g, redirect, render_template, request, session, url_for)
from werkzeug.exceptions import HTTPException

import config
from cs2pm import analysis, auth, charts, cito, db, importers, report, scraper
from cs2pm.errors import (AppError, AuthenticationError, ForbiddenError, LockedOutError, NotFoundError,
                          ValidationError)

logger = logging.getLogger("cs2pm")


def create_app(overrides=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=config.SECRET_KEY,
        SESSION_COOKIE_SECURE=os.environ.get("CS2PM_SECURE_COOKIES") == "1",
        PERMANENT_SESSION_LIFETIME=auth.ABSOLUTE_HOURS * 3600,
        DB_PATH=str(config.DB_PATH),
        MAX_CONTENT_LENGTH=config.MAX_UPLOAD_BYTES,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if overrides:
        app.config.update(overrides)
    if not app.config.get("SECRET_KEY"):          # stable across restarts so people stay logged in
        app.config["SECRET_KEY"] = auth.load_or_create_secret(config.INSTANCE_DIR / "secret_key")
    with closing(db.connect(app.config["DB_PATH"])) as conn:
        db.init_db(conn)

    # ------------------------------------------------------------ plumbing
    def conn():
        if "db" not in g:
            g.db = db.connect(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        c = g.pop("db", None)
        if c is not None:
            c.close()

    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return session["csrf"]

    @app.before_request
    def require_login():
        """Deny by default: every page except the login form needs a live session."""
        g.user = None
        if request.endpoint == "static":
            return None
        token = session.get("sid")
        if token:
            g.user = auth.lookup_session(conn(), token)
            if g.user is None:
                session.pop("sid", None)
        if request.endpoint == "login" or g.user is not None:
            return None
        target = request.full_path if request.query_string else request.path
        return redirect(url_for("login", next=target if request.method == "GET" else None))

    @app.before_request
    def check_csrf():
        if request.method == "POST":
            sent = request.form.get("csrf_token", "").encode()
            expected = session.get("csrf", "").encode()
            # An empty expected token means no form was ever served to this browser, so nothing can match.
            if not expected or not hmac.compare_digest(sent, expected):
                raise ValidationError("This form has expired. Reload the page and try again.")

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com; form-action 'self'")
        return resp

    app.jinja_env.globals["csrf_token"] = csrf_token
    missing = lambda v: v is None or v != v          # None or NaN
    app.jinja_env.filters["pct"] = lambda v: "n/a" if missing(v) else f"{v:.1f}%"
    app.jinja_env.filters["signed"] = lambda v, d=1: "n/a" if missing(v) else f"{v:+.{d}f}"

    # ------------------------------------------------------------ input helpers
    def arg(key, default=""):
        return (request.values.get(key) or default).strip()

    def require_team(key):
        name = arg(key)
        if not name:
            raise ValidationError("Choose a team.", {"field": key})
        team = db.find_team(conn(), name)          # any capitalisation works; the stored spelling is returned
        if team is None:
            raise NotFoundError(f"No team named '{name}' in the database.")
        return team[1]

    def int_arg(key, default, lo, hi):
        raw = arg(key)
        if not raw:
            return default
        try:
            value = int(raw)
        except ValueError as exc:
            raise ValidationError(f"{key} must be a whole number.", {"field": key}) from exc
        if not lo <= value <= hi:
            raise ValidationError(f"{key} must be between {lo} and {hi}.", {"field": key})
        return value

    def load_all():
        return analysis.load_long(conn()), analysis.load_changes(conn())

    def page(template, **ctx):
        ctx.setdefault("counts", db.counts(conn()))
        ctx.setdefault("teams", db.team_names(conn()))
        ctx.setdefault("ai_available", report.default_llm() is not None and g.user["role"] == "admin")
        return render_template(template, **ctx)

    # ------------------------------------------------------------ login, logout, roles
    @app.context_processor
    def inject_user():
        return {"current_user": getattr(g, "user", None)}

    def admin_required(view):
        """Authorization: authentication says who you are, this says what you may do."""
        @functools.wraps(view)
        def wrapper(*args, **kwargs):
            if g.user["role"] != "admin":
                logger.warning("denied user=%s role=%s endpoint=%s", g.user["username"], g.user["role"], request.endpoint)
                raise ForbiddenError("Only an admin can do that. Ask an admin, or log in with an admin account.")
            return view(*args, **kwargs)
        return wrapper

    def login_page(error=None, status=200, username=""):
        return render_template("login.html", error=error, username=username,
                               next=auth.safe_next(request.values.get("next")),
                               no_users=(auth.user_count(conn()) == 0)), status

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.user is not None:
            return redirect(auth.safe_next(request.values.get("next")))
        if request.method == "GET":
            return login_page()
        username = request.form.get("username", "")[:64]
        password = request.form.get("password", "")[:auth.MAX_PASSWORD + 1]
        try:
            user = auth.authenticate(conn(), username, password, request.remote_addr or "")
        except (AuthenticationError, LockedOutError) as exc:
            return login_page(exc.message, exc.status, username)
        token = auth.create_session(conn(), user["user_id"], request.remote_addr or "")
        session.clear()                                   # new session id and new CSRF token: no fixation
        session["sid"], session["csrf"], session.permanent = token, secrets.token_hex(16), True
        return redirect(auth.safe_next(request.form.get("next")))

    @app.post("/logout")
    def logout():
        if session.get("sid"):
            auth.end_session(conn(), session["sid"])      # the server forgets the session, not just the cookie
        session.clear()
        return redirect(url_for("login"))

    # ------------------------------------------------------------ pages
    @app.get("/")
    def index():
        recent = [dict(r) for r in conn().execute(
            "SELECT t.name AS team, r.changed_on, r.player_in, r.player_out FROM roster_changes r"
            " JOIN teams t ON t.team_id = r.team_id ORDER BY r.changed_on DESC, t.name LIMIT 6")]
        return page("index.html", recent_changes=recent)

    @app.get("/team")
    def team():
        name = arg("name")
        long_df, changes = load_all()
        if not name:
            rows = []
            for t, df in long_df.groupby("team"):
                last = analysis.last_change_before(changes, t, long_df["played_on"].max())
                s = analysis.summarize(df)
                rows.append({"team": t, "n": s["n"], "win_rate_pct": s["win_rate_pct"],
                             "last_change": None if last is None else last.date().isoformat()})
            return page("team.html", detail=None, rows=rows)
        name = require_team("name")
        t_changes = changes[changes["team"] == name]
        all_maps = long_df[long_df["team"] == name]
        last = analysis.last_change_before(changes, name, long_df["played_on"].max())
        since = all_maps if last is None else all_maps[all_maps["played_on"] >= last]
        form = analysis.rolling_form(long_df, name)
        return page("team.html", detail={
            "name": name, "all": analysis.summarize(all_maps), "since": analysis.summarize(since),
            "last_change": None if last is None else last.date().isoformat(),
            "changes": t_changes.assign(day=t_changes["changed_on"].dt.date.astype(str)).to_dict("records"),
            "chart": charts.form_chart(form, list(t_changes["changed_on"])),
            "maps": [{**m, "win_rate_pct": analysis._none_if_nan(m["win_rate_pct"])}
                     for m in analysis.map_breakdown(since, retired=True).to_dict("records")]}, rows=None)

    @app.get("/impact")
    def impact():
        name = arg("team")
        if not name:
            return page("impact.html", team_name=None, changes=[], result=None)
        name = require_team("team")
        long_df, changes = load_all()
        t_changes = changes[changes["team"] == name]
        listing = t_changes.assign(day=t_changes["changed_on"].dt.date.astype(str)).to_dict("records")
        day = arg("date")
        if not day:
            return page("impact.html", team_name=name, changes=listing, result=None)
        if day not in {c["day"] for c in listing}:
            raise ValidationError("That date is not a recorded roster change for this team.")
        window = int_arg("window", config.DEFAULT_WINDOW, 5, 100)
        result = analysis.roster_impact(long_df, changes, name, day, window)
        focus = pd.Timestamp(day)
        charts_ = {
            "timeline": charts.form_chart(analysis.rolling_form(long_df, name), list(t_changes["changed_on"]),
                                          focus_date=focus),
            "bars": charts.impact_chart(result)}
        return page("impact.html", team_name=name, changes=listing, result=result,
                    charts=charts_, window=window, day=day)

    @app.get("/scout")
    def scout():
        if not arg("team_a") and not arg("team_b"):
            return page("scout.html", result=None, scope="latest")
        a, b = require_team("team_a"), require_team("team_b")
        if a == b:
            raise ValidationError("Choose two different teams.")
        scope = arg("scope", "latest")
        if scope not in ("latest", "all"):
            raise ValidationError("scope must be 'latest' or 'all'.")
        long_df, changes = load_all()
        result = analysis.scouting(long_df, changes, a, b, since_last_change=(scope == "latest"))
        return page("scout.html", result=result, scope=scope, team_a=a, team_b=b,
                    chart=charts.edge_chart(result))

    @app.post("/report")
    def make_report():
        kind = arg("kind")
        long_df, changes = load_all()
        if kind == "impact":
            name = require_team("team")
            window = int_arg("window", config.DEFAULT_WINDOW, 5, 100)
            if arg("date") not in set(changes[changes["team"] == name]["changed_on"].dt.date.astype(str)):
                raise ValidationError("That date is not a recorded roster change for this team.")
            facts = analysis.roster_impact(long_df, changes, name, arg("date"), window)
            back = url_for("impact", team=name, date=arg("date"), window=window)
        elif kind == "scout":
            a, b = require_team("team_a"), require_team("team_b")
            if a == b:
                raise ValidationError("Choose two different teams.")
            scope = arg("scope", "latest")
            facts = analysis.scouting(long_df, changes, a, b, since_last_change=(scope == "latest"))
            back = url_for("scout", team_a=a, team_b=b, scope=scope)
        else:
            raise ValidationError("Unknown report type.")
        result = report.generate_report(facts, use_llm=(arg("use_ai") == "yes" and g.user["role"] == "admin"))
        logger.info("report kind=%s source=%s numbers_checked=%d unverified=%d",
                    kind, result.source, result.verification.checked, len(result.verification.unverified))
        return page("report.html", rep=result, back=back,
                    paragraphs=[p for p in result.text.split("\n\n") if p.strip()],
                    ai_available=report.default_llm() is not None and g.user["role"] == "admin")

    # ------------------------------------------------------------ data management
    def data_page(results=None, error=None, status=200, notes=None):
        return page("data.html", results=results or [], error=error, notes=notes or [],
                    scraper_ready=bool(config.SCRAPER_CONTACT), cito_ready=bool(os.environ.get("CITO_API_KEY")),
                    ai_available=report.default_llm() is not None and g.user["role"] == "admin",
                    maps=config.MAP_POOL, active_maps=config.ACTIVE_POOL), status

    @app.get("/data")
    def data():
        return data_page()

    @app.post("/data/import")
    @admin_required
    def data_import():
        kind, upload = arg("kind"), request.files.get("file")
        if kind not in ("maps", "roster"):
            raise ValidationError("Choose what the file contains.")
        if upload is None or not upload.filename:
            raise ValidationError("Choose a CSV file to upload.")
        if not upload.filename.lower().endswith(".csv"):
            raise ValidationError("Only .csv files are accepted.")
        raw = upload.read()
        importer = importers.import_maps_csv if kind == "maps" else importers.import_roster_csv
        try:
            result = importer(conn(), raw)
        except ValidationError as exc:
            return data_page(error=exc.message, status=400)
        logger.info("import kind=%s read=%d inserted=%d rejected=%d",
                    kind, result.rows_read, result.inserted, result.rejected)
        return data_page(results=[result])

    @app.post("/data/scrape")
    @admin_required
    def data_scrape():
        team_name, title = arg("team_name"), arg("page_title")
        if not team_name:
            raise ValidationError("Enter the team name exactly as it appears on the page.")
        try:
            result = scraper.scrape_team(conn(), team_name, title)
        except AppError as exc:
            return data_page(error=exc.message, status=exc.status)
        logger.info("scrape team=%s inserted=%d", team_name, result.inserted)
        return data_page(results=[result])

    @app.post("/data/cito")
    @admin_required
    def data_cito():
        try:
            teams = cito.parse_team_list(arg("teams"))
            days = int_arg("days", 30, 1, 90)
            budget = int_arg("max_requests", config.API_DEFAULT_MAX_REQUESTS, 1, 100)
            client = cito.CitoClient(session=app.config.get("CITO_SESSION"), max_requests=budget)
            outcome = cito.sync(conn(), client, teams, days, include_roster=(arg("roster") == "yes"))
        except AppError as exc:
            return data_page(error=exc.message, status=exc.status)
        notes = list(outcome.notes) + [f"Used {outcome.requests_used} API requests"
                                       + (f"; Cito reports {outcome.credits_remaining} credits left this month."
                                          if outcome.credits_remaining is not None else ".")]
        logger.info("cito sync teams=%d days=%d requests=%d imported=%s", len(teams), days, outcome.requests_used,
                    [r.inserted for r in outcome.results])
        return data_page(results=outcome.results, notes=notes)

    @app.post("/data/clear")
    @admin_required
    def data_clear():
        if arg("confirm") != "yes":
            raise ValidationError("Tick the box to confirm that you want to delete all data.")
        db.clear_all(conn())
        return redirect(url_for("data"))

    @app.get("/export/<kind>.csv")
    def export(kind):
        if kind not in ("maps", "roster"):
            raise NotFoundError("Unknown export.")
        text = importers.export_maps_csv(conn()) if kind == "maps" else importers.export_roster_csv(conn())
        return Response(text, mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename=cs2pm_{kind}.csv"})

    # ------------------------------------------------------------ errors
    def show_error(status, code, message):
        return render_template("error.html", status=status, code=code, message=message,
                               counts=None, teams=[]), status

    @app.errorhandler(AppError)
    def handle_app_error(exc):
        if exc.status >= 500:
            logger.error("app error code=%s", exc.code, exc_info=True)
        return show_error(exc.status, exc.code, exc.message)

    @app.errorhandler(HTTPException)
    def handle_http_error(exc):
        messages = {404: "That page does not exist.",
                    413: f"That file is too large. The limit is {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB."}
        return show_error(exc.code, exc.name.upper().replace(" ", "_"),
                          messages.get(exc.code, exc.description))

    @app.errorhandler(Exception)
    def handle_unexpected(exc):
        logger.exception("unhandled error")
        return show_error(500, "INTERNAL_ERROR", "Something went wrong on our side. The details were logged.")

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    create_app().run(host="127.0.0.1", port=5000, debug=False)
