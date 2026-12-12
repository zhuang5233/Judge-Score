from django.db import models


class Feed(models.Model):
    code=models.CharField(max_length=12,unique=True)
    revision=models.PositiveBigIntegerField()
    payload=models.JSONField()
    received_at=models.DateTimeField(auto_now=True)
