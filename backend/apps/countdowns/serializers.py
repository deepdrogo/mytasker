from __future__ import annotations

from rest_framework import serializers

from apps.countdowns.models import Countdown


class CountdownSerializer(serializers.ModelSerializer):
    """Expects `summaries` ({countdown id: services.summarize(...)}) in the context."""

    summary = serializers.SerializerMethodField()

    class Meta:
        model = Countdown
        fields = ["id", "title", "start_date", "end_date", "show_on_dashboard", "order", "summary"]
        read_only_fields = fields

    def get_summary(self, obj) -> dict:
        summary = dict(self.context["summaries"][obj.pk])
        summary["today"] = summary["today"].isoformat()
        summary["broken_dates"] = [d.isoformat() for d in summary["broken_dates"]]
        return summary


class CountdownInputSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=120, required=False)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)
    show_on_dashboard = serializers.BooleanField(required=False)
    order = serializers.IntegerField(required=False)


class CountdownCreateSerializer(CountdownInputSerializer):
    title = serializers.CharField(max_length=120)
    start_date = serializers.DateField()
    end_date = serializers.DateField()


class BrokenSerializer(serializers.Serializer):
    broken = serializers.BooleanField()
    date = serializers.DateField(required=False)
