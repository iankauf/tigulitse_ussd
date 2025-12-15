from django.db import models

class Farmer(models.Model):
    phone_number = models.CharField(max_length=32, unique=True)
    full_name = models.CharField(max_length=150, blank=True)
    district = models.CharField(max_length=100, blank=True)
    language = models.CharField(max_length=10, choices=[('en','English'), ('ny','Chichewa')], default='en')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.full_name or self.phone_number} ({self.phone_number})"


class USSDSession(models.Model):
    """
    Stores ephemeral USSD session state for multi-step flows.
    We key by session_id from the gateway (or fallback to phone_number).
    `data` stores temporary state (dict).
    """
    session_id = models.CharField(max_length=128, db_index=True)
    phone_number = models.CharField(max_length=32, db_index=True)
    step = models.CharField(max_length=80, blank=True)   # e.g. 'register_lang', 'sell_category', ...
    data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['session_id']),
            models.Index(fields=['phone_number']),
        ]

    def __str__(self):
        return f"USSDSession {self.session_id} ({self.phone_number})"


class Listing(models.Model):
    STATUS_CHOICES = [
        ('active','Active'),
        ('sold','Sold'),
        ('removed','Removed'),
    ]
    farmer = models.ForeignKey(Farmer, on_delete=models.CASCADE, related_name='listings')
    item_category = models.CharField(max_length=50)
    item_name = models.CharField(max_length=100)
    quantity = models.IntegerField()
    unit = models.CharField(max_length=30)
    price = models.PositiveIntegerField(help_text="Price per unit in MWK")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.quantity} {self.unit} {self.item_name} @ {self.price} ({self.status})"


class Order(models.Model):
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name='orders')
    buyer_name = models.CharField(max_length=150, blank=True)
    buyer_phone = models.CharField(max_length=32)
    quantity = models.IntegerField()
    status = models.CharField(max_length=80, default='Awaiting Pickup')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Order {self.id}: {self.quantity} x {self.listing.item_name} -> {self.buyer_phone}"


class MarketPrice(models.Model):
    produce_name = models.CharField(max_length=100)
    location = models.CharField(max_length=100, blank=True)
    unit = models.CharField(max_length=50, blank=True)
    price = models.PositiveIntegerField()  # MWK
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.produce_name} in {self.location} = {self.price}"



