
import os

from flask import Flask, render_template, redirect, url_for, flash, request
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

app = Flask(__name__, instance_relative_config=True)

os.makedirs(app.instance_path, exist_ok=True)

app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY",
    "dev-only-change-this-secret-key"
)

app.config["SQLALCHEMY_DATABASE_URI"] = (
    "sqlite:///" + os.path.join(app.instance_path, "newsvoice.db")
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
csrf = CSRFProtect(app)

login_manager.login_view = "login"
login_manager.login_message = "Please login to access your dashboard."


# DATABASE MODEL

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


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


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

            if next_page and next_page.startswith("/") and not next_page.startswith("//"):
                return redirect(next_page)

            return redirect(url_for("dashboard"))

        flash("Invalid email or password.", "error")

    return render_template("login.html")


# DASHBOARD

@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html")


@app.route("/studio", methods=["GET", "POST"])
@login_required
def studio():

    if request.method == "POST":

        script = request.form.get("script", "").strip()
        language = request.form.get("language", "")
        voice = request.form.get("voice", "")
        style = request.form.get("style", "")

        allowed_languages = ["Marathi", "Hindi", "English"]
        allowed_voices = ["Male", "Female"]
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

        if len(script) > 10000:
            flash("Script is too long. Maximum 10,000 characters.", "error")
            return redirect(url_for("studio"))

        if language not in allowed_languages:
            flash("Invalid language selected.", "error")
            return redirect(url_for("studio"))

        if voice not in allowed_voices:
            flash("Invalid voice selected.", "error")
            return redirect(url_for("studio"))

        if style not in allowed_styles:
            flash("Invalid news style selected.", "error")
            return redirect(url_for("studio"))

        # AI voice generation will be connected in the next step.
        # No credits are deducted here.

        return render_template(
            "studio.html",
            script=script,
            language=language,
            voice=voice,
            style=style,
            submitted=True
        )

    return render_template("studio.html", submitted=False)

# LOGOUT

@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have logged out successfully.", "success")
    return redirect(url_for("home"))


# DATABASE INITIALIZATION

with app.app_context():
    db.create_all()


if __name__ == "__main__":
    app.run(debug=True)
