"""Pydantic models for DineTonight AI (unofficial classroom prototype)."""

from datetime import date, time
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


# Reusable validated types
NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Quantity = Annotated[int, Field(strict=True, ge=1, le=20)]
PartySize = Annotated[int, Field(strict=True, ge=1, le=10)]
PositivePrice = Annotated[int, Field(strict=True, gt=0)]
DeliveryFee = Annotated[int, Field(strict=True, ge=0)]


class InputModel(BaseModel):
    """Reject extra fields, e.g. a price supplied by the customer."""

    model_config = ConfigDict(extra="forbid")


# ---------- Models for the existing JSON data ----------

class MenuItem(BaseModel):
    item_id: NonEmptyText
    name: NonEmptyText
    category: NonEmptyText
    variant: str | None = None
    price_pkr: PositivePrice | None = None
    description: str | None = None
    allergens: list[str] | None = None
    vegetarian_verified: bool | None = None
    availability: bool | None = None
    source_url: NonEmptyText
    description_source_url: str | None = None
    description_scope: str | None = None
    price_note: str | None = None
    price_verified: bool
    demo_orderable: bool

    @model_validator(mode="after")
    def check_price(self):
        if self.price_verified != (self.price_pkr is not None):
            raise ValueError("Price verification does not match price.")
        if self.demo_orderable and self.price_pkr is None:
            raise ValueError("An unpriced item is not demo-orderable.")
        return self


class DeliveryArea(InputModel):
    name: NonEmptyText
    fee_pkr: DeliveryFee
    eta_min_minutes: Annotated[int, Field(strict=True, gt=0)]
    eta_max_minutes: Annotated[int, Field(strict=True, gt=0)]

    @model_validator(mode="after")
    def check_time_range(self):
        if self.eta_max_minutes < self.eta_min_minutes:
            raise ValueError("Maximum ETA must be at least the minimum ETA.")
        return self


class RestaurantTable(InputModel):
    table_id: Annotated[int, Field(strict=True, gt=0)]
    seats: PartySize
    location: NonEmptyText


# ---------- Models for future Pydantic AI tools ----------

class OrderItem(InputModel):
    item_id: NonEmptyText
    quantity: Quantity


class OrderRequest(InputModel):
    customer_name: NonEmptyText
    phone: NonEmptyText
    area: NonEmptyText
    address: NonEmptyText
    items: Annotated[list[OrderItem], Field(min_length=1)]

    @model_validator(mode="after")
    def check_duplicate_items(self):
        ids = [item.item_id.upper() for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("Combine duplicate menu items into one quantity.")
        return self


class ReservationRequest(InputModel):
    customer_name: NonEmptyText
    phone: NonEmptyText
    guests: PartySize
    booking_date: date
    booking_time: time

    @model_validator(mode="after")
    def check_local_time(self):
        if self.booking_time.tzinfo is not None:
            raise ValueError("Use local Pakistan time without a UTC offset.")
        return self


class ComplaintRequest(InputModel):
    order_id: NonEmptyText
    description: NonEmptyText


class CancelOrderRequest(InputModel):
    order_id: NonEmptyText


class CancelReservationRequest(InputModel):
    reservation_id: NonEmptyText


if __name__ == "__main__":
    from pydantic import ValidationError

    valid = OrderItem(item_id="BBQ-001", quantity=2)
    print("Valid input:", valid.model_dump())

    try:
        OrderItem(item_id="BBQ-001", quantity=25)
    except ValidationError as error:
        print("\nInvalid input rejected:")
        print(error.errors()[0]["msg"])

    print("\nPydantic models are working.")
