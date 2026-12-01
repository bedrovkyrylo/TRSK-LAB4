import os
from datetime import datetime, timedelta, timezone

from flask import Flask, jsonify, request
from flask_jwt_extended import JWTManager, create_access_token
from flask_migrate import Migrate
from marshmallow import ValidationError
from sqlalchemy import or_, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.auth import hash_password, verify_password
from app.models import CategoryModel, RecordModel, UserModel, db
from app.schemas import (
    CategoryInSchema,
    CategoryOutSchema,
    CategoryQuerySchema,
    LoginSchema,
    RecordInSchema,
    RecordOutSchema,
    RecordQuerySchema,
    RegisterSchema,
    UserOutSchema,
)

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ["DATABASE_URL"]
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)
migrate = Migrate(app, db)
app.config["JWT_SECRET_KEY"] = os.environ["JWT_SECRET_KEY"]
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=1)
jwt = JWTManager(app)

register_in = RegisterSchema()
login_in = LoginSchema()
category_in = CategoryInSchema()
category_query = CategoryQuerySchema()
record_in = RecordInSchema()
record_query = RecordQuerySchema()
user_out = UserOutSchema()
category_out = CategoryOutSchema()
record_out = RecordOutSchema()


def utc_now_iso():
    return datetime.now(timezone.utc).isoformat()


def error_response(error, message, status):
    return jsonify({"error": error, "message": message}), status


def validation_error(messages):
    return jsonify({
        "error": "invalid_request",
        "message": "Validation failed",
        "errors": messages,
    }), 400


@app.route("/healthz/live", methods=["GET"])
def liveness_check():
    return jsonify({
        "status": "alive",
        "timestamp": utc_now_iso(),
    }), 200


@app.route("/healthz/ready", methods=["GET"])
def readiness_check():
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({
            "status": "not_ready",
            "database": "unavailable",
            "timestamp": utc_now_iso(),
        }), 503
    return jsonify({
        "status": "ready",
        "database": "connected",
        "timestamp": utc_now_iso(),
    }), 200


@app.route("/users", methods=["GET"])
def get_users():
    items = UserModel.query.order_by(UserModel.id).all()
    return jsonify(user_out.dump(items, many=True)), 200


@app.route("/user/<int:user_id>", methods=["GET"])
def get_user(user_id):
    user = db.session.get(UserModel, user_id)
    if user is None:
        return error_response("not_found", f"User {user_id} not found", 404)
    return jsonify(user_out.dump(user)), 200

@app.route("/user/<int:user_id>", methods=["DELETE"])
def delete_user(user_id):
    user = db.session.get(UserModel, user_id)
    if user is None:
        return error_response("not_found", f"User {user_id} not found", 404)
    db.session.delete(user)
    db.session.commit()
    return "", 204

@app.route("/register", methods=["POST"])
def register():
    try:
        data = register_in.load(request.get_json(silent=True))
    except ValidationError as err:
        return validation_error(err.messages)

    user = UserModel(
        name=data["name"],
        password_hash=hash_password(data["password"]),
        role="user",
    )
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return error_response(
            "conflict", f"User '{data['name']}' already exists", 409
        )
    return jsonify(user_out.dump(user)), 201


@app.route("/login", methods=["POST"])
def login():
    try:
        data = login_in.load(request.get_json(silent=True))
    except ValidationError as err:
        return validation_error(err.messages)

    user = UserModel.query.filter_by(name=data["name"]).first()
    if user is None or not verify_password(data["password"], user.password_hash):
        return error_response("unauthorized", "Invalid name or password", 401)

    token = create_access_token(
        identity=str(user.id), additional_claims={"roles": [user.role]}
    )
    return jsonify({"access_token": token, "token_type": "Bearer"}), 200


@app.route("/category", methods=["GET"])
def get_categories():
    try:
        params = category_query.load(request.args.to_dict())
    except ValidationError as err:
        return validation_error(err.messages)

    query = CategoryModel.query
    user_id = params.get("user_id")
    if user_id is None:
        query = query.filter(CategoryModel.user_id.is_(None))
    else:
        if db.session.get(UserModel, user_id) is None:
            return error_response("not_found", f"User {user_id} not found", 404)
        query = query.filter(
            or_(CategoryModel.user_id.is_(None), CategoryModel.user_id == user_id)
        )

    items = query.order_by(CategoryModel.id).all()
    return jsonify(category_out.dump(items, many=True)), 200


@app.route("/category", methods=["POST"])
def create_category():
    try:
        data = category_in.load(request.get_json(silent=True))
    except ValidationError as err:
        return validation_error(err.messages)

    user_id = data.get("user_id")
    if user_id is not None and db.session.get(UserModel, user_id) is None:
        return error_response("not_found", f"User {user_id} not found", 404)

    category = CategoryModel(**data)
    db.session.add(category)
    db.session.commit()
    return jsonify(category_out.dump(category)), 201


@app.route("/category/<int:category_id>", methods=["DELETE"])
def delete_category(category_id):
    category = db.session.get(CategoryModel, category_id)
    if category is None:
        return error_response(
            "not_found", f"Category {category_id} not found", 404
        )
    db.session.delete(category)
    db.session.commit()
    return "", 204


@app.route("/record", methods=["POST"])
def create_record():
    try:
        data = record_in.load(request.get_json(silent=True))
    except ValidationError as err:
        return validation_error(err.messages)

    if db.session.get(UserModel, data["user_id"]) is None:
        return error_response(
            "not_found", f"User {data['user_id']} not found", 404
        )
    category = db.session.get(CategoryModel, data["category_id"])
    if category is None or category.user_id not in (None, data["user_id"]):
        return error_response(
            "not_found", f"Category {data['category_id']} not found", 404
        )

    record = RecordModel(**data)
    db.session.add(record)
    db.session.commit()
    return jsonify(record_out.dump(record)), 201


@app.route("/record/<int:record_id>", methods=["GET"])
def get_record(record_id):
    record = db.session.get(RecordModel, record_id)
    if record is None:
        return error_response("not_found", f"Record {record_id} not found", 404)
    return jsonify(record_out.dump(record)), 200


@app.route("/record/<int:record_id>", methods=["DELETE"])
def delete_record(record_id):
    record = db.session.get(RecordModel, record_id)
    if record is None:
        return error_response("not_found", f"Record {record_id} not found", 404)
    db.session.delete(record)
    db.session.commit()
    return "", 204


@app.route("/record", methods=["GET"])
def get_records():
    try:
        filters = record_query.load(request.args.to_dict())
    except ValidationError as err:
        return validation_error(err.messages)

    if not filters:
        return error_response(
            "invalid_request",
            "At least one query parameter ('user_id' or 'category_id') "
            "is required for filtration",
            400,
        )

    items = (
        RecordModel.query.filter_by(**filters).order_by(RecordModel.id).all()
    )
    return jsonify(record_out.dump(items, many=True)), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
