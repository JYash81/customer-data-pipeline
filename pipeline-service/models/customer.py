"""
SQLAlchemy ORM model for the *customers* table.
"""

from sqlalchemy import Column, String, Text, Date, DECIMAL, TIMESTAMP
from sqlalchemy.sql import func
from database import Base


class Customer(Base):
    """Maps to the public.customers table in PostgreSQL."""

    __tablename__ = "customers"

    customer_id     = Column(String(50),      primary_key=True, index=True)
    first_name      = Column(String(100),     nullable=False)
    last_name       = Column(String(100),     nullable=False)
    email           = Column(String(255),     nullable=False)
    phone           = Column(String(20),      nullable=True)
    address         = Column(Text,            nullable=True)
    date_of_birth   = Column(Date,            nullable=True)
    account_balance = Column(DECIMAL(15, 2),  nullable=True, default=0.00)
    created_at      = Column(TIMESTAMP(timezone=True), nullable=True,
                             server_default=func.now())

    def to_dict(self) -> dict:
        """Serialise the ORM row to a plain Python dictionary."""
        return {
            "customer_id":     self.customer_id,
            "first_name":      self.first_name,
            "last_name":       self.last_name,
            "email":           self.email,
            "phone":           self.phone,
            "address":         self.address,
            "date_of_birth":   str(self.date_of_birth) if self.date_of_birth else None,
            "account_balance": (
                float(self.account_balance)
                if self.account_balance is not None
                else None
            ),
            "created_at": (
                self.created_at.isoformat()
                if self.created_at
                else None
            ),
        }

    def __repr__(self) -> str:
        return f"<Customer {self.customer_id} – {self.first_name} {self.last_name}>"
