from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utc_now():
    return datetime.now(timezone.utc)


class UserModel(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(
        db.String(20), nullable=False, default="user", server_default="user"
    )

    categories = db.relationship(
        "CategoryModel",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    records = db.relationship(
        "RecordModel",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class CategoryModel(db.Model):
    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )

    user = db.relationship("UserModel", back_populates="categories")
    records = db.relationship(
        "RecordModel",
        back_populates="category",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class RecordModel(db.Model):
    __tablename__ = "records"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    category_id = db.Column(
        db.Integer,
        db.ForeignKey("categories.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_at = db.Column(
        db.DateTime(timezone=True), default=utc_now, nullable=False
    )
    amount = db.Column(db.Numeric(12, 2), nullable=False)

    user = db.relationship("UserModel", back_populates="records")
    category = db.relationship("CategoryModel", back_populates="records")
