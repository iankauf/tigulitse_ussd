from django.contrib import admin
from .models import Farmer, USSDSession, Listing, Order, MarketPrice

@admin.register(Farmer)
class FarmerAdmin(admin.ModelAdmin):
    list_display = ('full_name','phone_number','district','language','created_at')
    search_fields = ('full_name','phone_number','district')

@admin.register(USSDSession)
class USSDSessionAdmin(admin.ModelAdmin):
    list_display = ('session_id','phone_number','step','updated_at')

@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ('item_name','farmer','quantity','unit','price','status','created_at')
    list_filter = ('status','item_name')

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id','listing','buyer_phone','quantity','status','created_at')

@admin.register(MarketPrice)
class MarketPriceAdmin(admin.ModelAdmin):
    list_display = ('produce_name','location','price','updated_at')

