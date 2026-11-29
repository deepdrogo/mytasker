from __future__ import annotations

from django.conf import settings
from django.db import models

from common.models import SoftDeleteModel, TimeStampedModel


class Countdown(TimeStampedModel, SoftDeleteModel):
    """A dated commitment (a diet, a no-sugar month): days counted down from start to end, slips marked per day."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="countdowns")
    title = models.CharField(max_length=120)
    start_date = models.DateField()
    end_date = models.DateField()
    show_on_dashboard = models.BooleanField(default=True)
    order = models.IntegerField(default=0)

    class Meta:
        db_table = "countdowns_countdown"
        ordering = ["order", "start_date", "id"]
        indexes = [models.Index(fields=["owner", "order"], name="countdown_owner_order")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")), name="countdown_end_after_start"
            )
        ]

    def __str__(self) -> str:
        return self.title


class CountdownLapse(models.Model):
    """A day the commitment was broken. No row = the day was kept."""

    countdown = models.ForeignKey(Countdown, on_delete=models.CASCADE, related_name="lapses")
    date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "countdowns_lapse"
        ordering = ["date"]
        constraints = [models.UniqueConstraint(fields=["countdown", "date"], name="uniq_countdown_lapse")]

    def __str__(self) -> str:
        return f"CountdownLapse({self.countdown_id}, {self.date})"
