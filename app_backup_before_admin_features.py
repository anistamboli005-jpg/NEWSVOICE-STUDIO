
import os
import uuid
import hmac
from pathlib import Path
from functools import wraps

from dotenv import load_dotenv

from flask import (
    Flask, render_template, redirect, url_for,
    flash, request, send_file, abort, session
)

from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    logout_user,
    login_required,
    current_user
)

from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy.exc import IntegrityError

from voice_service import generate_audio


# LOAD ENVIRONMENT
load_dotenv()


# APP CONFIGURATION
app = Flask(__name__, instance_relative_config=True)

BASE_DIR = Path(__file__).resolve().parent
GENERATED_DIR = BASE_DIR / "generated"
GENERATED_DIR.mkdir(parents=True, exist_ok=True)

os.makedirs(app.instance_path, exist_ok=True)

app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY")

if not app.config["SECRET_KEY"]:
    raise RuntimeError("SECRET_KEY missing in .env file")

app.config["SQLALCHEMY_DATABASE_URI"] = (
    "sqlite:///" + os.path.join(app.instance_path, "newsvoice.db")
)

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

db = SQLAlchemy(app)

login_manager = LoginManager(app)
csrf = CSRFProtect(app)

login_manager.login_view = "login"
login_manager.login_message = "Please login to access your dashboard."


# SUBSCRIPTION PLANS
SUBSCRIPTION_PLANS = {
    "monthly": {
        "name": "Monthly Plan",
        "price": 500,
        "duration": "1 Month",
        "description": "Unlimited audio generations"
    },
    "quarterly": {
        "name": "Quarterly Plan",
        "price": 1400,
        "duration": "3 Months",
        "description": "Unlimited audio generations"
    },
    "yearly": {
        "name": "Yearly Plan",
        "price": 5999,
        "duration": "12 Months",
        "description": "Unlimited audio generations"
    }
}


# DATABASE MODELS

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)

    username = db.Column(db.String(80), nullable=False)

    email = db.Column(
        db.String(120),
        unique=True,
        nullable=False,
        index=True
    )

    password_hash = db.Column(db.String(255), nullable=False)

    free_credits = db.Column(
        db.Integer,
        nullable=False,
        default=7
    )

    plan = db.Column(
        db.String(20),
        nullable=False,
        default="Free"
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class GeneratedAudio(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False,
        index=True
    )

    filename = db.Column(
        db.String(100),
        nullable=False,
        unique=True
    )

    script = db.Column(db.Text, nullable=False)

    language = db.Column(db.String(30), nullable=False)
    voice = db.Column(db.String(30), nullable=False)
    style = db.Column(db.String(50), nullable=False)

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# ADMIN AUTHENTICATION

def admin_required(function):
    @wraps(function)
    def decorated_function(*args, **kwargs):

        if not session.get("is_admin"):
            flash("Admin login required.", "error")
            return redirect(url_for("admin_login"))

        return function(*args, **kwargs)

    return decorated_function


# HOME PAGE

@app.route("/")
def home():
    return render_template("index.html")


# SIGNUP

@app.route("/signup", methods=["GET", "POST"])
def signup():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not username or not email or not password:
            flash("Please fill all required fields.", "error")
            return redirect(url_for("signup"))

        if len(username) < 3:
            flash("Username must contain at least 3 characters.", "error")
            return redirect(url_for("signup"))

        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
            return redirect(url_for("signup"))

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return redirect(url_for("signup"))

        existing_user = User.query.filter_by(email=email).first()

        if existing_user:
            flash("This email is already registered.", "error")
            return redirect(url_for("signup"))

        user = User(
            username=username,
            email=email,
            free_credits=7,
            plan="Free"
        )

        user.set_password(password)

        try:
            db.session.add(user)
            db.session.commit()

        except IntegrityError:
            db.session.rollback()
            flash("This email is already registered.", "error")
            return redirect(url_for("signup"))

        flash("Account created successfully! Please login.", "success")
        return redirect(url_for("login"))

    return render_template("signup.html")


# LOGIN

@app.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()

        if user and user.check_password(password):

            login_user(user)

            flash("Welcome back!", "success")

            next_page = request.args.get("next")

            if (
                next_page
                and next_page.startswith("/")
                and not next_page.startswith("//")
            ):
                return redirect(next_page)

            return redirect(url_for("dashboard"))

        flash("Invalid email or password.", "error")

    return render_template("login.html")


# DASHBOARD

@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html")


# NEWSVOICE STUDIO - AUDIO GENERATION

@app.route("/studio", methods=["GET", "POST"])
@login_required
def studio():

    if request.method == "POST":

        script = request.form.get("script", "").strip()
        language = request.form.get("language", "")
        voice = request.form.get("voice", "")
        style = request.form.get("style", "")

        allowed_styles = [
            "Breaking News",
            "Professional News",
            "Normal News",
            "Emotional News",
            "Urgent News",
            "Documentary",
            "Storytelling"
        ]

        if not script:
            flash("Please enter your news script.", "error")
            return redirect(url_for("studio"))

        if len(script) > 1000:
            flash("Maximum 1000 characters allowed.", "error")
            return redirect(url_for("studio"))

        if language != "Marathi":
            flash("Currently only Marathi language is available.", "error")
            return redirect(url_for("studio"))

        if voice != "Female":
            flash("Currently only Female voice is available.", "error")
            return redirect(url_for("studio"))

        if style not in allowed_styles:
            flash("Invalid news style selected.", "error")
            return redirect(url_for("studio"))

        if current_user.plan == "Free" and current_user.free_credits <= 0:
            flash(
                "Your 7 free generations are finished. Please upgrade your plan.",
                "error"
            )
            return redirect(url_for("plans"))

        user_folder = GENERATED_DIR / str(current_user.id)
        user_folder.mkdir(parents=True, exist_ok=True)

        filename = f"{uuid.uuid4().hex}.wav"
        output_path = user_folder / filename

        try:

            generate_audio(script, output_path)

            if not output_path.exists() or output_path.stat().st_size == 0:
                raise RuntimeError("Audio file was not generated.")

            audio_record = GeneratedAudio(
                user_id=current_user.id,
                filename=filename,
                script=script,
                language=language,
                voice=voice,
                style=style
            )

            db.session.add(audio_record)

            if current_user.plan == "Free":

                updated = User.query.filter(
                    User.id == current_user.id,
                    User.free_credits > 0
                ).update(
                    {
                        User.free_credits: User.free_credits - 1
                    },
                    synchronize_session=False
                )

                if updated != 1:
                    db.session.rollback()
                    output_path.unlink(missing_ok=True)

                    flash("No free credits remaining.", "error")
                    return redirect(url_for("plans"))

            db.session.commit()
            db.session.refresh(current_user)

            flash("Your news audio was generated successfully!", "success")

            return render_template(
                "studio.html",
                submitted=True,
                script=script,
                language=language,
                voice=voice,
                style=style,
                audio_id=audio_record.id
            )

        except Exception:

            db.session.rollback()

            if output_path.exists():
                output_path.unlink(missing_ok=True)

            app.logger.exception("Audio generation failed")

            flash(
                "Audio generation failed. Your free credit was not deducted. Please try again.",
                "error"
            )

            return redirect(url_for("studio"))

    return render_template("studio.html", submitted=False)


# PLAY GENERATED AUDIO

@app.route("/audio/<int:audio_id>")
@login_required
def play_audio(audio_id):

    audio = GeneratedAudio.query.filter_by(
        id=audio_id,
        user_id=current_user.id
    ).first_or_404()

    audio_path = GENERATED_DIR / str(current_user.id) / audio.filename

    if not audio_path.is_file():
        abort(404)

    return send_file(
        audio_path,
        mimetype="audio/wav",
        as_attachment=False,
        conditional=True
    )


# DOWNLOAD GENERATED AUDIO

@app.route("/audio/<int:audio_id>/download")
@login_required
def download_audio(audio_id):

    audio = GeneratedAudio.query.filter_by(
        id=audio_id,
        user_id=current_user.id
    ).first_or_404()

    audio_path = GENERATED_DIR / str(current_user.id) / audio.filename

    if not audio_path.is_file():
        abort(404)

    return send_file(
        audio_path,
        mimetype="audio/wav",
        as_attachment=True,
        download_name="NEWSVOICE_AUDIO.wav"
    )


# SUBSCRIPTION PLANS

@app.route("/plans")
@login_required
def plans():

    return render_template(
        "plans.html",
        plans=SUBSCRIPTION_PLANS,
        current_plan=current_user.plan,
        free_credits=current_user.free_credits
    )


# SUBSCRIPTION STATUS

@app.route("/subscription")
@login_required
def subscription():

    return render_template(
        "subscription.html",
        current_plan=current_user.plan,
        free_credits=current_user.free_credits
    )


# ADMIN LOGIN

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():

    if session.get("is_admin"):
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        correct_username = os.getenv("ADMIN_USERNAME", "")
        correct_password = os.getenv("ADMIN_PASSWORD", "")

        username_ok = hmac.compare_digest(
            username.encode("utf-8"),
            correct_username.encode("utf-8")
        )

        password_ok = hmac.compare_digest(
            password.encode("utf-8"),
            correct_password.encode("utf-8")
        )

        if correct_username and correct_password and username_ok and password_ok:

            session.clear()
            session["is_admin"] = True
            session["admin_username"] = correct_username

            flash("Admin login successful.", "success")
            return redirect(url_for("admin_dashboard"))

        flash("Invalid admin username or password.", "error")

    return render_template("admin_login.html")


# ADMIN DASHBOARD

@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():

    total_users = User.query.count()
    total_audio = GeneratedAudio.query.count()

    users = User.query.order_by(
        User.created_at.desc()
    ).limit(100).all()

    return render_template(
        "admin_dashboard.html",
        total_users=total_users,
        total_audio=total_audio,
        users=users
    )


# ADMIN LOGOUT

@app.route("/admin/logout", methods=["POST"])
@admin_required
def admin_logout():

    session.clear()

    flash("Admin logged out successfully.", "success")

    return redirect(url_for("admin_login"))


# USER LOGOUT

@app.route("/logout", methods=["POST"])
@login_required
def logout():

    logout_user()

    flash("You have logged out successfully.", "success")

    return redirect(url_for("home"))


# DATABASE INITIALIZATION

with app.app_context():
    db.create_all()


# RUN APPLICATION

if __name__ == "__main__":
    app.run(
        debug=False,
        use_reloader=False
    )
