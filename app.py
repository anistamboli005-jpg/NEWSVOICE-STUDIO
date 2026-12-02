
import os
import uuid
import hmac
from pathlib import Path
from functools import wraps
from datetime import datetime, timedelta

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
from sqlalchemy import func, inspect

from voice_service import generate_audio


# ==========================================
# ENVIRONMENT
# ==========================================

load_dotenv()

ADMIN_LOGIN_PATH = os.getenv(
    "ADMIN_LOGIN_PATH",
    "/control-room-7x9p"
).strip()

if (
    not ADMIN_LOGIN_PATH.startswith("/")
    or ADMIN_LOGIN_PATH.startswith("//")
    or ADMIN_LOGIN_PATH == "/admin/login"
):
    raise RuntimeError(
        "Invalid ADMIN_LOGIN_PATH. Use a custom path starting with one slash."
    )

if len(ADMIN_LOGIN_PATH) > 1:
    ADMIN_LOGIN_PATH = ADMIN_LOGIN_PATH.rstrip("/")

app = Flask(__name__, instance_relative_config=True)

BASE_DIR = Path(__file__).resolve().parent

GENERATED_DIR = BASE_DIR / "generated"
PAYMENT_DIR = BASE_DIR / "payment_proofs"

GENERATED_DIR.mkdir(parents=True, exist_ok=True)
PAYMENT_DIR.mkdir(parents=True, exist_ok=True)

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


# ==========================================
# SUBSCRIPTION CONFIGURATION
# ==========================================

SUBSCRIPTION_PLANS = {
    "monthly": {
        "name": "Monthly Plan",
        "price": 500,
        "days": 30
    },
    "quarterly": {
        "name": "Quarterly Plan",
        "price": 1400,
        "days": 90
    },
    "yearly": {
        "name": "Yearly Plan",
        "price": 5999,
        "days": 365
    }
}

UPI_ID = os.getenv(
    "UPI_ID",
    "anistamboli005@okaxis"
)

ALLOWED_PAYMENT_EXTENSIONS = {
    "png", "jpg", "jpeg", "webp"
}


# ==========================================
# DATABASE MODELS
# ==========================================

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
        db.String(30),
        nullable=False,
        default="Free"
    )

    is_blocked = db.Column(
        db.Boolean,
        nullable=False,
        default=False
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


class PaymentRequest(db.Model):

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False,
        index=True
    )

    plan_key = db.Column(db.String(30), nullable=False)
    amount = db.Column(db.Integer, nullable=False)

    utr_number = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    screenshot_filename = db.Column(db.String(255))

    status = db.Column(
        db.String(20),
        nullable=False,
        default="Pending"
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )

    reviewed_at = db.Column(db.DateTime)
    reviewed_by = db.Column(db.String(80))

    user = db.relationship("User", backref="payment_requests")


class Subscription(db.Model):

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False,
        index=True
    )

    plan_key = db.Column(db.String(30), nullable=False)
    amount = db.Column(db.Integer, nullable=False)

    start_date = db.Column(db.DateTime, nullable=False)
    end_date = db.Column(db.DateTime, nullable=False)

    status = db.Column(
        db.String(20),
        nullable=False,
        default="Active"
    )

    user = db.relationship("User", backref="subscriptions")


class AdminAction(db.Model):

    id = db.Column(db.Integer, primary_key=True)

    admin_username = db.Column(
        db.String(80),
        nullable=False
    )

    action = db.Column(
        db.String(255),
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )


# ==========================================
# DATABASE INITIALIZATION AND MIGRATION
# ==========================================

with app.app_context():

    db.create_all()

    user_columns = {
        column["name"]
        for column in inspect(db.engine).get_columns("user")
    }

    if "is_blocked" not in user_columns:

        with db.engine.begin() as connection:

            connection.exec_driver_sql(
                "ALTER TABLE user "
                "ADD COLUMN is_blocked BOOLEAN NOT NULL DEFAULT 0"
            )


# ==========================================
# LOGIN MANAGER
# ==========================================

@login_manager.user_loader
def load_user(user_id):

    return db.session.get(User, int(user_id))


# ==========================================
# COMMON HELPERS
# ==========================================

def admin_required(function):

    @wraps(function)
    def decorated_function(*args, **kwargs):

        if not session.get("is_admin"):
            flash("Admin login required.", "error")
            return redirect(url_for("admin_login"))

        return function(*args, **kwargs)

    return decorated_function


def log_admin_action(action):

    record = AdminAction(
        admin_username=session.get(
            "admin_username",
            "Admin"
        ),
        action=action
    )

    db.session.add(record)


def get_active_subscription(user_id):

    now = datetime.utcnow()

    subscription = Subscription.query.filter(
        Subscription.user_id == user_id,
        Subscription.status == "Active",
        Subscription.end_date > now
    ).order_by(
        Subscription.end_date.desc()
    ).first()

    if not subscription:

        expired = Subscription.query.filter(
            Subscription.user_id == user_id,
            Subscription.status == "Active",
            Subscription.end_date <= now
        ).all()

        for item in expired:
            item.status = "Expired"

        user = db.session.get(User, user_id)

        if user and user.plan != "Free":
            user.plan = "Free"

        if expired:
            db.session.commit()

    return subscription


def has_active_premium(user):

    return get_active_subscription(user.id) is not None


def allowed_payment_file(filename):

    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in ALLOWED_PAYMENT_EXTENSIONS
    )


# ==========================================
# HOME
# ==========================================

@app.route("/")
def home():

    return render_template("index.html")


# ==========================================
# LOGIN CHOICE
# ==========================================

@app.route("/login-choice")
def login_choice():

    return render_template("login_choice.html")


# ==========================================
# SIGNUP
# ==========================================

@app.route("/signup", methods=["GET", "POST"])
def signup():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        username = request.form.get(
            "username", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get("password", "")
        confirm_password = request.form.get(
            "confirm_password", ""
        )

        if not username or not email or not password:

            flash("Please fill all required fields.", "error")
            return redirect(url_for("signup"))

        if len(username) < 3:

            flash(
                "Username must contain at least 3 characters.",
                "error"
            )
            return redirect(url_for("signup"))

        if len(password) < 8:

            flash(
                "Password must contain at least 8 characters.",
                "error"
            )
            return redirect(url_for("signup"))

        if password != confirm_password:

            flash("Passwords do not match.", "error")
            return redirect(url_for("signup"))

        if User.query.filter_by(email=email).first():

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

        flash(
            "Account created successfully! Please login.",
            "success"
        )

        return redirect(url_for("login"))

    return render_template("signup.html")


# ==========================================
# USER LOGIN
# ==========================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()

        if user and user.check_password(password):

            if user.is_blocked:

                flash(
                    "Your account has been suspended. Contact support.",
                    "error"
                )

                return redirect(url_for("login"))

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


# ==========================================
# USER DASHBOARD
# ==========================================

@app.route("/dashboard")
@login_required
def dashboard():

    if current_user.is_blocked:

        logout_user()

        flash("Your account has been suspended.", "error")
        return redirect(url_for("login"))

    return render_template("dashboard.html")


# ==========================================
# NEWSVOICE STUDIO
# ==========================================

@app.route("/studio", methods=["GET", "POST"])
@login_required
def studio():

    if current_user.is_blocked:

        logout_user()

        flash("Your account has been suspended.", "error")
        return redirect(url_for("login"))

    premium_active = has_active_premium(current_user)

    if request.method == "POST":

        script = request.form.get(
            "script", ""
        ).strip()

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

            flash(
                "Currently only Marathi language is available.",
                "error"
            )
            return redirect(url_for("studio"))

        if voice != "Female":

            flash(
                "Currently only Female voice is available.",
                "error"
            )
            return redirect(url_for("studio"))

        if style not in allowed_styles:

            flash("Invalid news style selected.", "error")
            return redirect(url_for("studio"))

        if not premium_active and current_user.free_credits <= 0:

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

            if (
                not output_path.exists()
                or output_path.stat().st_size == 0
            ):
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

            if not premium_active:

                updated = User.query.filter(
                    User.id == current_user.id,
                    User.free_credits > 0
                ).update(
                    {
                        User.free_credits:
                            User.free_credits - 1
                    },
                    synchronize_session=False
                )

                if updated != 1:

                    db.session.rollback()
                    output_path.unlink(missing_ok=True)

                    flash(
                        "No free credits remaining.",
                        "error"
                    )

                    return redirect(url_for("plans"))

            db.session.commit()
            db.session.refresh(current_user)

            flash(
                "Your news audio was generated successfully!",
                "success"
            )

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

    return render_template(
        "studio.html",
        submitted=False
    )


# ==========================================
# PLAY AUDIO
# ==========================================

@app.route("/audio/<int:audio_id>")
@login_required
def play_audio(audio_id):

    audio = GeneratedAudio.query.filter_by(
        id=audio_id,
        user_id=current_user.id
    ).first_or_404()

    audio_path = (
        GENERATED_DIR
        / str(current_user.id)
        / audio.filename
    )

    if not audio_path.is_file():
        abort(404)

    return send_file(
        audio_path,
        mimetype="audio/wav",
        as_attachment=False,
        conditional=True
    )


# ==========================================
# DOWNLOAD AUDIO
# ==========================================

@app.route("/audio/<int:audio_id>/download")
@login_required
def download_audio(audio_id):

    audio = GeneratedAudio.query.filter_by(
        id=audio_id,
        user_id=current_user.id
    ).first_or_404()

    audio_path = (
        GENERATED_DIR
        / str(current_user.id)
        / audio.filename
    )

    if not audio_path.is_file():
        abort(404)

    return send_file(
        audio_path,
        mimetype="audio/wav",
        as_attachment=True,
        download_name="NEWSVOICE_AUDIO.wav"
    )


# ==========================================
# SUBSCRIPTION PLANS
# ==========================================

@app.route("/plans")
@login_required
def plans():

    active_subscription = get_active_subscription(
        current_user.id
    )

    return render_template(
        "plans.html",
        plans=SUBSCRIPTION_PLANS,
        current_plan=current_user.plan,
        free_credits=current_user.free_credits,
        active_subscription=active_subscription
    )


# ==========================================
# SUBSCRIPTION STATUS
# ==========================================

@app.route("/subscription")
@login_required
def subscription():

    active_subscription = get_active_subscription(
        current_user.id
    )

    return render_template(
        "subscription.html",
        current_plan=current_user.plan,
        free_credits=current_user.free_credits,
        active_subscription=active_subscription
    )


# ==========================================
# USER PAYMENT REQUEST
# ==========================================

@app.route(
    "/payment/request",
    methods=["GET", "POST"]
)
@login_required
def payment_request():

    if current_user.is_blocked:
        abort(403)

    if request.method == "POST":

        plan_key = request.form.get(
            "plan_key", ""
        ).strip()

        utr_number = request.form.get(
            "utr_number", ""
        ).strip()

        screenshot = request.files.get("screenshot")

        plan = SUBSCRIPTION_PLANS.get(plan_key)

        if not plan:

            flash("Please select a valid subscription plan.", "error")
            return redirect(url_for("plans"))

        if not utr_number or len(utr_number) < 6:

            flash("Please enter a valid UTR number.", "error")
            return redirect(url_for("payment_request"))

        if PaymentRequest.query.filter_by(
            utr_number=utr_number
        ).first():

            flash(
                "This UTR number has already been submitted.",
                "error"
            )

            return redirect(url_for("payment_request"))

        if not screenshot or not screenshot.filename:

            flash("Please upload your payment screenshot.", "error")
            return redirect(url_for("payment_request"))

        if not allowed_payment_file(screenshot.filename):

            flash(
                "Only PNG, JPG, JPEG and WEBP screenshots are allowed.",
                "error"
            )

            return redirect(url_for("payment_request"))

        extension = screenshot.filename.rsplit(".", 1)[1].lower()

        saved_filename = (
            f"{uuid.uuid4().hex}.{extension}"
        )

        screenshot_path = PAYMENT_DIR / saved_filename

        try:

            screenshot.save(screenshot_path)

            payment = PaymentRequest(
                user_id=current_user.id,
                plan_key=plan_key,
                amount=plan["price"],
                utr_number=utr_number,
                screenshot_filename=saved_filename,
                status="Pending"
            )

            db.session.add(payment)
            db.session.commit()

        except IntegrityError:

            db.session.rollback()
            screenshot_path.unlink(missing_ok=True)

            flash(
                "This UTR number has already been submitted.",
                "error"
            )

            return redirect(url_for("payment_request"))

        except Exception:

            db.session.rollback()
            screenshot_path.unlink(missing_ok=True)

            app.logger.exception("Payment request failed")

            flash(
                "Payment request could not be submitted.",
                "error"
            )

            return redirect(url_for("payment_request"))

        flash(
            "Payment request submitted. Waiting for admin verification.",
            "success"
        )

        return redirect(url_for("subscription"))

    return render_template(
        "payment_request.html",
        plans=SUBSCRIPTION_PLANS,
        upi_id=UPI_ID
    )


# ==========================================
# ADMIN LOGIN - HIDDEN URL
# ==========================================

@app.route(ADMIN_LOGIN_PATH, methods=["GET", "POST"])
def admin_login():

    if session.get("is_admin"):
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":

        username = request.form.get(
            "username", ""
        ).strip()

        password = request.form.get("password", "")

        correct_username = os.getenv(
            "ADMIN_USERNAME", ""
        )

        correct_password = os.getenv(
            "ADMIN_PASSWORD", ""
        )

        username_ok = hmac.compare_digest(
            username.encode("utf-8"),
            correct_username.encode("utf-8")
        )

        password_ok = hmac.compare_digest(
            password.encode("utf-8"),
            correct_password.encode("utf-8")
        )

        if (
            correct_username
            and correct_password
            and username_ok
            and password_ok
        ):

            session.clear()

            session["is_admin"] = True
            session["admin_username"] = correct_username

            flash("Admin login successful.", "success")

            return redirect(url_for("admin_dashboard"))

        flash(
            "Invalid admin username or password.",
            "error"
        )

    return render_template("admin_login.html")


# ==========================================
# ADMIN DASHBOARD
# ==========================================

@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():

    total_users = User.query.count()
    total_audio = GeneratedAudio.query.count()

    pending_payments = PaymentRequest.query.filter_by(
        status="Pending"
    ).count()

    active_subscriptions = Subscription.query.filter(
        Subscription.status == "Active",
        Subscription.end_date > datetime.utcnow()
    ).count()

    total_revenue = db.session.query(
        func.coalesce(
            func.sum(PaymentRequest.amount),
            0
        )
    ).filter(
        PaymentRequest.status == "Approved"
    ).scalar()

    users = User.query.order_by(
        User.created_at.desc()
    ).limit(100).all()

    return render_template(
        "admin_dashboard.html",
        total_users=total_users,
        total_audio=total_audio,
        users=users,
        pending_payments=pending_payments,
        active_subscriptions=active_subscriptions,
        total_revenue=total_revenue
    )


# ==========================================
# ADMIN SUBSCRIPTION PLANS
# ==========================================

@app.route("/admin/plans")
@admin_required
def admin_plans():

    return render_template(
        "admin_plans.html",
        plans=SUBSCRIPTION_PLANS
    )

# ==========================================
# ADMIN USER MANAGEMENT
# ==========================================

@app.route("/admin/users")
@admin_required
def admin_users():

    search = request.args.get(
        "search", ""
    ).strip()

    query = User.query

    if search:

        query = query.filter(
            db.or_(
                User.username.ilike(f"%{search}%"),
                User.email.ilike(f"%{search}%")
            )
        )

    users = query.order_by(
        User.created_at.desc()
    ).all()

    return render_template(
        "admin_users.html",
        users=users,
        search=search
    )


@app.route(
    "/admin/users/<int:user_id>/toggle",
    methods=["POST"]
)
@admin_required
def admin_toggle_user(user_id):

    user = db.session.get(User, user_id)

    if not user:
        abort(404)

    user.is_blocked = not user.is_blocked

    action = (
        "Blocked user "
        if user.is_blocked
        else "Unblocked user "
    ) + str(user.id)

    log_admin_action(action)

    db.session.commit()

    flash(
        "User account status updated.",
        "success"
    )

    return redirect(url_for("admin_users"))


# ==========================================
# ADMIN PAYMENT MANAGEMENT
# ==========================================

@app.route("/admin/payments")
@admin_required
def admin_payments():

    payments = PaymentRequest.query.order_by(
        PaymentRequest.created_at.desc()
    ).all()

    return render_template(
        "admin_payments.html",
        payments=payments
    )


@app.route(
    "/admin/payment/<int:payment_id>/proof"
)
@admin_required
def admin_payment_proof(payment_id):

    payment = db.session.get(
        PaymentRequest,
        payment_id
    )

    if not payment:
        abort(404)

    if not payment.screenshot_filename:
        abort(404)

    path = PAYMENT_DIR / payment.screenshot_filename

    if not path.is_file():
        abort(404)

    return send_file(path)


@app.route(
    "/admin/payment/<int:payment_id>/action",
    methods=["POST"]
)
@admin_required
def admin_payment_action(payment_id):

    payment = db.session.get(
        PaymentRequest,
        payment_id
    )

    if not payment:
        abort(404)

    if payment.status != "Pending":

        flash(
            "This payment request has already been reviewed.",
            "error"
        )

        return redirect(url_for("admin_payments"))

    action = request.form.get("action", "")

    if action == "approve":

        user = db.session.get(
            User,
            payment.user_id
        )

        plan = SUBSCRIPTION_PLANS.get(
            payment.plan_key
        )

        if not user or not plan:

            flash(
                "Payment or user information is invalid.",
                "error"
            )

            return redirect(url_for("admin_payments"))

        # Verify the actual UPI/bank transaction manually
        # before approving the payment.

        now = datetime.utcnow()

        existing = Subscription.query.filter(
            Subscription.user_id == user.id,
            Subscription.status == "Active",
            Subscription.end_date > now
        ).all()

        for subscription in existing:
            subscription.status = "Expired"

        new_subscription = Subscription(
            user_id=user.id,
            plan_key=payment.plan_key,
            amount=payment.amount,
            start_date=now,
            end_date=now + timedelta(
                days=plan["days"]
            ),
            status="Active"
        )

        db.session.add(new_subscription)

        payment.status = "Approved"
        payment.reviewed_at = now
        payment.reviewed_by = session.get(
            "admin_username"
        )

        user.plan = plan["name"]

        log_admin_action(
            f"Approved payment #{payment.id} for user #{user.id}"
        )

        db.session.commit()

        flash(
            "Payment approved and subscription activated.",
            "success"
        )

    elif action == "reject":

        payment.status = "Rejected"
        payment.reviewed_at = datetime.utcnow()
        payment.reviewed_by = session.get(
            "admin_username"
        )

        log_admin_action(
            f"Rejected payment #{payment.id}"
        )

        db.session.commit()

        flash(
            "Payment request rejected.",
            "success"
        )

    else:

        flash("Invalid payment action.", "error")

    return redirect(url_for("admin_payments"))


# ==========================================
# ADMIN SUBSCRIPTION MANAGEMENT
# ==========================================

@app.route("/admin/subscriptions")
@admin_required
def admin_subscriptions():

    subscriptions = Subscription.query.order_by(
        Subscription.start_date.desc()
    ).all()

    return render_template(
        "admin_subscriptions.html",
        subscriptions=subscriptions,
        now=datetime.utcnow()
    )


@app.route(
    "/admin/subscription/<int:subscription_id>/cancel",
    methods=["POST"]
)
@admin_required
def admin_cancel_subscription(subscription_id):

    subscription = db.session.get(
        Subscription,
        subscription_id
    )

    if not subscription:
        abort(404)

    subscription.status = "Cancelled"

    user = db.session.get(
        User,
        subscription.user_id
    )

    if user:

        active = Subscription.query.filter(
            Subscription.user_id == user.id,
            Subscription.status == "Active",
            Subscription.id != subscription.id,
            Subscription.end_date > datetime.utcnow()
        ).first()

        if not active:
            user.plan = "Free"

    log_admin_action(
        f"Cancelled subscription #{subscription.id}"
    )

    db.session.commit()

    flash(
        "Subscription cancelled.",
        "success"
    )

    return redirect(url_for("admin_subscriptions"))


# ==========================================
# ADMIN AUDIO MANAGEMENT
# ==========================================

@app.route("/admin/audio")
@admin_required
def admin_audio():

    audios = GeneratedAudio.query.order_by(
        GeneratedAudio.created_at.desc()
    ).all()

    user_ids = {audio.user_id for audio in audios}

    users = {}

    if user_ids:
        user_records = User.query.filter(
            User.id.in_(user_ids)
        ).all()

        users = {
            user.id: user.username
            for user in user_records
        }

    return render_template(
        "admin_audio.html",
        audios=audios,
        users=users
    )


@app.route("/admin/audio/<int:audio_id>/play")
@admin_required
def admin_play_audio(audio_id):

    audio = db.session.get(
        GeneratedAudio,
        audio_id
    )

    if not audio:
        abort(404)

    audio_path = (
        GENERATED_DIR
        / str(audio.user_id)
        / audio.filename
    )

    if not audio_path.is_file():
        abort(404)

    return send_file(
        audio_path,
        as_attachment=False
    )


@app.route(
    "/admin/audio/<int:audio_id>/delete",
    methods=["POST"]
)
@admin_required
def admin_delete_audio(audio_id):

    audio = db.session.get(
        GeneratedAudio,
        audio_id
    )

    if not audio:
        abort(404)

    audio_path = (
        GENERATED_DIR
        / str(audio.user_id)
        / audio.filename
    )

    if audio_path.is_file():
        audio_path.unlink(missing_ok=True)

    db.session.delete(audio)

    log_admin_action(
        f"Deleted audio record #{audio.id}"
    )

    db.session.commit()

    flash(
        "Audio record deleted.",
        "success"
    )

    return redirect(url_for("admin_audio"))


# ==========================================
# ADMIN LOGOUT
# ==========================================

@app.route("/admin/logout", methods=["POST"])
@admin_required
def admin_logout():

    session.clear()

    flash(
        "Admin logged out successfully.",
        "success"
    )

    return redirect(url_for("admin_login"))


# ==========================================
# USER LOGOUT
# ==========================================

@app.route("/logout", methods=["POST"])
@login_required
def logout():

    logout_user()

    flash(
        "You have logged out successfully.",
        "success"
    )

    return redirect(url_for("home"))


# ==========================================
# RUN APPLICATION
# ==========================================

if __name__ == "__main__":

    app.run(
        debug=False,
        use_reloader=False
    )
