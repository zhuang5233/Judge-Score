from django.db import models


class Feed(models.Model):
    graphics_key=models.CharField(max_length=64,blank=True,null=True)
    cue=models.JSONField(null=True)
    graphics_units=models.JSONField(null=True)
    code=models.CharField(max_length=12,unique=True)
    revision=models.PositiveBigIntegerField()
    payload=models.JSONField()
    received_at=models.DateTimeField(auto_now=True)


class EntryCatalog(models.Model):
    code = models.UUIDField(primary_key=True)
    generation = models.PositiveIntegerField()
    enabled = models.BooleanField()
    payload = models.JSONField()
    synced_at = models.DateTimeField()


class EntrySubmission(models.Model):
    id = models.UUIDField(primary_key=True)
    catalog = models.ForeignKey(EntryCatalog, on_delete=models.CASCADE)
    grant = models.CharField(max_length=64)
    generation = models.PositiveIntegerField()
    fields = models.JSONField()
    error = models.CharField(max_length=240, blank=True)
    applied = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["catalog", "applied", "created"])]
