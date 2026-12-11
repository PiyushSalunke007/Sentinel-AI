from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class CameraConfiguration(Base):
    __tablename__ = "camera_configuration"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    stream_url: Mapped[str] = mapped_column(String(2048), nullable=False)
