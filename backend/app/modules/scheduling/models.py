from sqlalchemy import Integer, JSON
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class OfficeCalendar(Base):
    __tablename__ = "office_calendar"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=0)
    settings: Mapped[dict] = mapped_column(JSON)
