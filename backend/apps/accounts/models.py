from __future__ import annotations

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone

from common.models import Source, TimeStampedModel


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra):
        if not email:
            raise ValueError("Email is required")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra)
        user.set_password(password)
        user.save(using=self._db)
        UserPreference.objects.get_or_create(user=user)
        return user

    def create_user(self, email: str, password: str | None = None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra)

    def create_superuser(self, email: str, password: str | None = None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("is_active", True)
        extra.setdefault("email_verified_at", timezone.now())
        return self._create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin, TimeStampedModel):
    email = models.EmailField(unique=True, max_length=254)
    full_name = models.CharField(max_length=120, blank=True)
    timezone = models.CharField(max_length=64, default="UTC")
    locale = models.CharField(max_length=10, default="en")
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    # Assistant accounts: a restricted login that works on behalf of a principal user. An assistant
    # may add tasks to the principal's personal/business lists and projects but only ever sees the
    # tasks it created itself (see `visible_to` scoping in each app + common.permissions).
    assistant_for = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="assistants"
    )

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        db_table = "accounts_user"
        indexes = [models.Index(fields=["email"])]

    def __str__(self) -> str:
        return self.email

    @property
    def display_name(self) -> str:
        return self.full_name.strip() or self.email.split("@")[0]

    @property
    def is_email_verified(self) -> bool:
        return self.email_verified_at is not None

    @property
    def is_assistant(self) -> bool:
        return self.assistant_for_id is not None

    @property
    def principal_id(self) -> int:
        """The user whose data this account operates on: the principal for assistants, self otherwise."""
        return self.assistant_for_id or self.pk


class UserPreference(TimeStampedModel):
    class TaskType(models.TextChoices):
        PERSONAL = "personal", "Personal"
        BUSINESS = "business", "Business"

    class TimeFormat(models.TextChoices):
        H24 = "24h", "24-hour"
        H12 = "12h", "12-hour"

    class HomeView(models.TextChoices):
        DASHBOARD = "dashboard", "Dashboard"
        PROJECTS = "projects", "Working projects"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="preferences")

    # Which page is "home" after login. `projects` lands on the Working projects catalog and keeps the
    # rest of the modules out of the primary navigation; `dashboard` is the classic full experience.
    home_view = models.CharField(max_length=12, choices=HomeView.choices, default=HomeView.DASHBOARD)

    first_day_of_week = models.PositiveSmallIntegerField(default=1)  # 0 = Sunday, 1 = Monday
    time_format = models.CharField(max_length=3, choices=TimeFormat.choices, default=TimeFormat.H24)
    default_task_type = models.CharField(max_length=10, choices=TaskType.choices, default=TaskType.PERSONAL)
    default_reminder_minutes = models.PositiveIntegerField(default=30)

    # Daily targets
    business_hours_target_minutes = models.PositiveIntegerField(default=600)
    sleep_target_minutes = models.PositiveIntegerField(default=480)
    # The 24-hour cycle: sleep and work above, plus fun and exercise. Counted over the last 24 hours, not the
    # calendar day, so split or shifted sleep still adds up.
    fun_target_minutes = models.PositiveIntegerField(default=240)
    exercise_target_minutes = models.PositiveIntegerField(default=120)
    # Saturday and Sunday overrides for the four targets above. Empty = the same as a weekday.
    weekend_business_target_minutes = models.PositiveIntegerField(null=True, blank=True)
    weekend_sleep_target_minutes = models.PositiveIntegerField(null=True, blank=True)
    weekend_fun_target_minutes = models.PositiveIntegerField(null=True, blank=True)
    weekend_exercise_target_minutes = models.PositiveIntegerField(null=True, blank=True)
    # "Reset" on the 24-hour cycle: the ring counts from this moment until it falls out of the 24-hour window.
    # Nothing is deleted - history keeps every entry.
    cycle_reset_at = models.DateTimeField(null=True, blank=True)
    planned_bedtime = models.TimeField(null=True, blank=True)
    planned_wake_time = models.TimeField(null=True, blank=True)

    # Summaries (local time)
    morning_summary_enabled = models.BooleanField(default=True)
    morning_summary_time = models.TimeField(default="08:00")
    evening_summary_enabled = models.BooleanField(default=True)
    evening_summary_time = models.TimeField(default="22:00")
    weekly_review_enabled = models.BooleanField(default=True)
    monthly_review_enabled = models.BooleanField(default=True)

    # The everyday routine pauses on Saturday and Sunday unless this is on. Rules are not affected -
    # they are principles and count every day.
    routine_on_weekends = models.BooleanField(default=False)

    # Crypto world is a private task list, not a project, so its place on the project timeline is kept here.
    # No start = not on the calendar; no end = runs on with no finish date.
    crypto_world_start = models.DateField(null=True, blank=True)
    crypto_world_end = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "accounts_user_preference"

    def __str__(self) -> str:
        return f"Preferences({self.user_id})"


TARGET_DEFAULTS = {"sleep": 480, "business": 600, "fun": 240, "exercise": 120}
_TARGET_FIELDS = {
    "sleep": ("sleep_target_minutes", "weekend_sleep_target_minutes"),
    "business": ("business_hours_target_minutes", "weekend_business_target_minutes"),
    "fun": ("fun_target_minutes", "weekend_fun_target_minutes"),
    "exercise": ("exercise_target_minutes", "weekend_exercise_target_minutes"),
}


def daily_targets(prefs: UserPreference | None, day) -> dict[str, int]:
    """Minutes per kind for `day`: on Saturday and Sunday a weekend override wins where one is set."""
    weekend = day.weekday() >= 5
    out = {}
    for kind, (field, weekend_field) in _TARGET_FIELDS.items():
        value = getattr(prefs, weekend_field, None) if weekend else None
        if value is None:
            value = getattr(prefs, field, TARGET_DEFAULTS[kind]) if prefs is not None else TARGET_DEFAULTS[kind]
        out[kind] = int(value or 0)
    return out


class EmailToken(TimeStampedModel):
    """Single-use tokens for email verification and password reset (hash stored, never the token)."""

    class Purpose(models.TextChoices):
        VERIFY_EMAIL = "verify_email", "Verify email"
        RESET_PASSWORD = "reset_password", "Reset password"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="email_tokens")
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "accounts_email_token"
        indexes = [models.Index(fields=["user", "purpose", "used_at"])]

    @property
    def is_usable(self) -> bool:
        return self.used_at is None and self.expires_at > timezone.now()


class AssistantLink(models.Model):
    """
    An ordinary account that writes tasks for someone else, keeping its own account untouched.

    The helper adds tasks straight into the principal's personal / business lists and only ever sees
    the ones it wrote there. Unlike `User.assistant_for` it is not a restricted login.
    """

    principal = models.ForeignKey(User, on_delete=models.CASCADE, related_name="assistant_links")
    helper = models.ForeignKey(User, on_delete=models.CASCADE, related_name="helping_links")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "accounts_assistant_link"
        constraints = [
            models.UniqueConstraint(fields=["principal", "helper"], name="uniq_assistant_link"),
            models.CheckConstraint(condition=~models.Q(principal=models.F("helper")), name="assistant_link_not_self"),
        ]

    def __str__(self) -> str:
        return f"assistant:{self.helper_id}->{self.principal_id}"


def helped_principal_ids(user) -> set[int]:
    """Principals this account writes tasks for as a linked assistant."""
    return set(AssistantLink.objects.filter(helper_id=user.pk).values_list("principal_id", flat=True))


class LoginEvent(models.Model):
    """Lightweight session/login audit (no credentials stored)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="login_events")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.WEB)
    ip_hash = models.CharField(max_length=64, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    success = models.BooleanField(default=True)

    class Meta:
        db_table = "accounts_login_event"
        indexes = [models.Index(fields=["user", "-created_at"])]

    def __str__(self) -> str:
        return f"login:{self.user_id}:{self.source}"
